// Package engine finds, checks and installs updates, and starts the browser.
//
// The folder of an installation:
//
//	drystone                  link to the updater, which is also the launcher
//	updater/drystone-updater
//	versions/<version>/       the browser
//	current                   link to the version that starts
//	state/
package engine

import (
	"context"
	"errors"
	"fmt"
	"io/fs"
	"log"
	"math/rand/v2"
	"os"
	"path/filepath"
	"slices"
	"time"

	"drystone/updater/internal/config"
	"drystone/updater/internal/fetch"
	"drystone/updater/internal/manifest"
	"drystone/updater/internal/state"
)

const (
	interval = 6 * time.Hour
	// spread keeps computers from asking all at once.
	spread = 2 * time.Hour
	// retry is the pause when there is no answer, for example without a network.
	retry = time.Hour
)

var errInstall = errors.New("can't install")

// Engine works on one installation.
type Engine struct{ Root string }

func (e Engine) path(parts ...string) string {
	return filepath.Join(append([]string{e.Root}, parts...)...)
}

func (e Engine) stateFile() string    { return e.path("state", "updates.json") }
func (e Engine) versionsFile() string { return e.path("state", "versions.json") }

// Run checks for an update if it is time to, or at once if forced.
func (e Engine) Run(ctx context.Context, force bool) error {
	if len(config.Keys) == 0 && !force {
		// Nothing could be accepted, so don't ask.
		return nil
	}
	if err := os.MkdirAll(e.path("state"), 0o700); err != nil {
		return err
	}
	unlock, err := state.Lock(e.path("state", "update.lock"), false)
	if errors.Is(err, state.ErrLocked) && !force {
		return nil
	}
	if err != nil {
		return err
	}
	defer unlock()

	var known state.Updates
	if err := state.Load(e.stateFile(), &known); err != nil {
		return err
	}
	now := time.Now()
	// A next check far in the future comes from a clock that was wrong.
	if !force && now.Before(known.NextCheck) && known.NextCheck.Before(now.Add(interval+spread)) {
		return nil
	}
	err = e.update(ctx, &known)
	known.LastCheck = now
	known.NextCheck = now.Add(interval + rand.N(spread))
	known.Problem = ""
	if err != nil {
		known.Problem = err.Error()
		// Unpacking and trying a version costs more than asking.
		if !errors.Is(err, errInstall) {
			known.NextCheck = now.Add(retry)
			if ctx.Err() != nil {
				known.NextCheck = now // The browser was closed. The download goes on when it starts again.
			}
		}
	}
	return errors.Join(err, state.Save(e.stateFile(), known))
}

// Announced downloads the description of the newest release and checks its signature.
func Announced(ctx context.Context) (*manifest.Update, error) {
	data, err := fetch.Small(ctx, config.Updates+Platform+".json", manifest.MaxSize)
	if err != nil {
		return nil, fmt.Errorf("can't look for updates: %w", err)
	}
	return manifest.Open(data, config.Keys, Platform)
}

func (e Engine) update(ctx context.Context, known *state.Updates) error {
	e.clean()
	update, err := Announced(ctx)
	if err != nil {
		return err
	}
	// Old descriptions are really signed, but somebody could send them again to hide a newer one.
	newest, fresh := "", false
	for _, key := range update.Signers {
		newest = known.Newest[key]
		fresh = fresh || manifest.Compare(update.Version, newest) >= 0
	}
	if !fresh {
		return fmt.Errorf("refused %s, because %s was already announced", update.Version, newest)
	}
	if known.Newest == nil {
		known.Newest = map[string]string{}
	}
	for _, key := range update.Signers {
		if manifest.Compare(update.Version, known.Newest[key]) > 0 {
			known.Newest[key] = update.Version
		}
	}
	known.Issued = update.Issued
	// Remember it even if the computer is switched off during the download.
	if err := state.Save(e.stateFile(), known); err != nil {
		return err
	}
	current, err := e.Current()
	if err != nil {
		return err
	}
	if manifest.Compare(update.Version, current) <= 0 {
		return e.keep(ctx, update, current)
	}
	var versions state.Versions
	if err := state.Load(e.versionsFile(), &versions); err != nil {
		return err
	}
	if slices.Contains(versions.Broken, update.Version) {
		return fmt.Errorf("%s did not work on this computer, waiting for a newer version", update.Version)
	}

	log.Printf("Updating from %s to %s", current, update.Version)
	part, err := e.download(ctx, update)
	if err != nil {
		return err
	}
	// From here on it finishes, also if nobody waits any more: an interrupted test says nothing.
	if err := e.install(context.WithoutCancel(ctx), update, part, current); err != nil {
		return fmt.Errorf("%w %s: %w", errInstall, update.Version, err)
	}
	log.Printf("%s is installed", update.Version)
	if err := os.Remove(part); !errors.Is(err, fs.ErrNotExist) {
		return err
	}
	return nil
}

func (e Engine) download(ctx context.Context, update *manifest.Update) (string, error) {
	part := e.path("state", "download-"+update.SHA256[:16])
	e.removeOtherDownloads(part)
	if err := enoughSpace(e.Root, update.Size+update.Unpacked); err != nil {
		return "", err
	}
	address := config.Downloads + update.Tag + "/" + update.File
	if err := fetch.File(ctx, address, part, update.Size, update.SHA256); err != nil {
		return "", fmt.Errorf("can't download %s: %w", update.Version, err)
	}
	return part, nil
}

func (e Engine) removeOtherDownloads(keep string) {
	parts, _ := filepath.Glob(e.path("state", "download-*"))
	for _, part := range parts {
		if part != keep {
			os.Remove(part)
		}
	}
}

// mutate changes the file that says which version starts, while nobody else does.
func (e Engine) mutate(change func(*state.Versions) error) error {
	unlock, err := state.Lock(e.path("state", "versions.lock"), true)
	if err != nil {
		return err
	}
	defer unlock()
	var versions state.Versions
	if err := state.Load(e.versionsFile(), &versions); err != nil {
		return err
	}
	if err := change(&versions); err != nil {
		return err
	}
	return state.Save(e.versionsFile(), versions)
}

func exists(path string) bool {
	_, err := os.Stat(path)
	return !errors.Is(err, fs.ErrNotExist)
}
