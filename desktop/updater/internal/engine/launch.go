package engine

import (
	"crypto/sha256"
	"encoding/hex"
	"errors"
	"log"
	"os"
	"path/filepath"
	"slices"
	"strings"

	"drystone/updater/internal/profile"
	"drystone/updater/internal/state"
)

// maxCrashes at the start of a new version lead back to the one before.
const maxCrashes = 2

// withoutPages leaves out everything that makes the browser open a page.
func withoutPages(arguments []string) (rest []string) {
	for _, argument := range arguments {
		argument = strings.TrimSpace(argument)
		if argument == "--" {
			break
		}
		name, isSwitch := switchName(argument)
		if name == "single-argument" {
			// Windows passes an address like this. Everything after it is one argument.
			break
		}
		if !isSwitch || slices.Contains(opensPages, name) {
			continue
		}
		rest = append(rest, argument)
	}
	return rest
}

var opensPages = []string{"app", "app-id", "app-launch-url-for-shortcuts-menu-item", "restart", "restore-last-session"}

// copies is where the databases from before the first start of a version are, for one data folder.
func (e Engine) copies(version, data string) string {
	sum := sha256.Sum256([]byte(data))
	return e.path("state", "data-before-"+version+"-"+hex.EncodeToString(sum[:8]))
}

// allCopies returns the copies of all data folders.
func (e Engine) allCopies(version string) []string {
	folders, _ := filepath.Glob(e.path("state", "data-before-"+version+"-*"))
	return slices.DeleteFunc(folders, func(folder string) bool { return strings.HasSuffix(folder, ".part") })
}

// putBack makes the data of all folders usable for the older version again.
func (e Engine) putBack(version string) {
	for _, copies := range e.allCopies(version) {
		data, err := profile.Folder(copies)
		if err == nil && e.inUse(data) {
			err = errors.New("another browser uses them")
		}
		if err == nil {
			var restored []string
			restored, err = profile.Restore(data, copies)
			if len(restored) > 0 {
				log.Printf("Put back from before the update: %q", restored)
			}
		}
		if err != nil {
			log.Print("Can't put back all of the browser's databases: ", err)
		}
	}
}

// crashed counts, goes back if it was too often, and tells whether to start again.
func (e Engine) crashed(version string) (again bool, err error) {
	err = e.mutate(func(versions *state.Versions) error {
		if versions.Unproven != version {
			// Another launcher went back already.
			again = true
			return nil
		}
		versions.Crashes++
		if versions.Crashes < maxCrashes {
			again = true
			return nil
		}
		if err := e.giveUp(versions, version); err != nil {
			return err
		}
		again = true
		return nil
	})
	return again, err
}

var errInUse = errors.New("not going back to the version before while a browser is open")

// giveUp goes back to the version before. This one is never installed again.
func (e Engine) giveUp(versions *state.Versions, version string) error {
	previous := versions.Previous
	if previous == "" || !e.canGoBack(previous) {
		return errors.New("there is no version to go back to")
	}
	// The version before would delete databases that it can't use, so all of them must be put back first.
	for _, copies := range e.allCopies(version) {
		if data, err := profile.Folder(copies); err == nil && e.inUse(data) {
			return errInUse
		}
	}
	e.putBack(version)
	if err := e.switchTo(previous); err != nil {
		return err
	}
	versions.Broken = append(versions.Broken, version)
	versions.Previous, versions.Unproven, versions.Crashes = "", "", 0
	return nil
}

// proven ends the trial of a version.
func (e Engine) proven(version string) {
	e.mutate(func(versions *state.Versions) error {
		if versions.Unproven == version {
			versions.Unproven, versions.Crashes = "", 0
			for _, copies := range e.allCopies(version) {
				os.RemoveAll(copies)
			}
		}
		return nil
	})
}
