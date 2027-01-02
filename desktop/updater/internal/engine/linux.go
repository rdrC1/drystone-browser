//go:build linux

package engine

import (
	"bytes"
	"context"
	"errors"
	"fmt"
	"io/fs"
	"log"
	"os"
	"os/exec"
	"path/filepath"
	"runtime"
	"strings"
	"syscall"
	"time"

	"drystone/updater/internal/archive"
	"drystone/updater/internal/manifest"
	"drystone/updater/internal/state"
)

// Platform is the name of this system in the descriptions of updates.
const Platform = "linux-x64"

const (
	program = "drystone"
	updater = "drystone-updater"
)

// Current returns the version that starts.
func (e Engine) Current() (string, error) {
	target, err := os.Readlink(e.path("current"))
	if err != nil {
		return "", err
	}
	version := filepath.Base(target)
	if !manifest.IsVersion(version) {
		return "", fmt.Errorf("%s does not lead to a version", e.path("current"))
	}
	return version, nil
}

func (e Engine) install(ctx context.Context, update *manifest.Update, file, current string) error {
	// Until the last step, everything happens in a folder that nothing uses.
	fresh := e.path("versions", ".new")
	if err := os.RemoveAll(fresh); err != nil {
		return err
	}
	defer os.RemoveAll(fresh)
	if err := archive.Unpack(file, fresh, update.Unpacked); err != nil {
		return err
	}
	if err := e.try(ctx, fresh, current, update.Version); err != nil {
		return err
	}
	target := e.path("versions", update.Version)
	if running(target) {
		return fmt.Errorf("%s is running", target)
	}
	if err := os.RemoveAll(target); err != nil {
		return err
	}
	if err := os.Rename(fresh, target); err != nil {
		return err
	}
	if err := syncFolder(e.path("versions")); err != nil {
		return err
	}
	// The launcher in use must know the new version's files, so the updater comes first.
	if err := e.replaceUpdater(filepath.Join(target, updater)); err != nil {
		return err
	}
	return e.mutate(func(versions *state.Versions) error {
		// The version may be older than the last one that worked, if that one was never started.
		previous := current
		if versions.Unproven == current && versions.Previous != "" && exists(e.path("versions", versions.Previous)) {
			previous = versions.Previous
		}
		versions.Previous, versions.Unproven, versions.Crashes = previous, update.Version, 0
		// Written before the switch: a new version is never taken for a proven one.
		if err := state.Save(e.versionsFile(), versions); err != nil {
			return err
		}
		return e.switchTo(update.Version)
	})
}

func (e Engine) switchTo(version string) error {
	link := e.path(".current-new")
	os.Remove(link)
	if err := os.Symlink(filepath.Join("versions", version), link); err != nil {
		return err
	}
	if err := os.Rename(link, e.path("current")); err != nil {
		return err
	}
	return syncFolder(e.Root)
}

func (e Engine) replaceUpdater(source string) error {
	data, err := os.ReadFile(source)
	if err != nil {
		return err
	}
	if err := os.MkdirAll(e.path("updater"), 0o755); err != nil {
		return err
	}
	return state.WriteFile(e.path("updater", updater), data, 0o755)
}

// try makes sure that the unpacked version is the announced one and works on this computer.
func (e Engine) try(ctx context.Context, folder, current, version string) error {
	reported, err := output(ctx, filepath.Join(folder, program), "--version")
	if err != nil {
		return fmt.Errorf("the new version does not start: %w", err)
	}
	if fields := strings.Fields(reported); len(fields) < 2 || fields[len(fields)-1] != version {
		return fmt.Errorf("the package contains %q", strings.TrimSpace(reported))
	}
	// A version whose own updater is broken could never be replaced.
	reported, err = output(ctx, filepath.Join(folder, updater), "selftest")
	if err != nil {
		return fmt.Errorf("the new updater does not work: %w", err)
	}
	if manifest.Compare(strings.TrimSpace(reported), version) < 0 {
		return errors.New("the new updater does not find the newest version")
	}
	if err := e.showPage(ctx, folder); err != nil {
		// If the installed version fails as well, it is this test that does not work here. That must
		// not keep security updates away.
		if e.showPage(ctx, e.path("versions", current)) == nil {
			return fmt.Errorf("the new version can't show a page: %w", err)
		}
		log.Printf("No version passes the test on this computer, going on: %v", err)
	}
	return nil
}

// showPage lets a version run a small page with an empty profile, without a window or a network.
func (e Engine) showPage(ctx context.Context, folder string) error {
	profile, err := os.MkdirTemp(e.path("state"), "test-")
	if err != nil {
		return err
	}
	defer os.RemoveAll(profile)
	page := "data:text/html,<p></p><script>document.querySelector('p').textContent='works-'+6*7</script>"
	text, err := output(ctx, filepath.Join(folder, program), "--headless", "--no-first-run",
		"--user-data-dir="+profile, "--password-store=basic", "--disable-breakpad",
		"--host-resolver-rules=MAP * ~NOTFOUND", "--dump-dom", page)
	if err != nil {
		return err
	}
	if !strings.Contains(text, "<p>works-42</p>") {
		return errors.New("the test page is wrong")
	}
	return nil
}

func output(ctx context.Context, name string, arguments ...string) (string, error) {
	ctx, cancel := context.WithTimeout(ctx, time.Minute)
	defer cancel()
	var text, problems bytes.Buffer
	command := exec.CommandContext(ctx, name, arguments...)
	command.Stdout, command.Stderr = &text, &problems
	// The whole group has to end, not only the first process.
	// If the updater is ended, the browser it tries ends as well. This needs the same thread all along.
	runtime.LockOSThread()
	defer runtime.UnlockOSThread()
	command.SysProcAttr = &syscall.SysProcAttr{Setpgid: true, Pdeathsig: syscall.SIGKILL}
	command.Cancel = func() error { return syscall.Kill(-command.Process.Pid, syscall.SIGKILL) }
	command.WaitDelay = 2 * time.Second
	err := command.Run()
	if command.Process != nil {
		// Helpers can outlive the browser. They must not keep its files in use.
		syscall.Kill(-command.Process.Pid, syscall.SIGKILL)
	}
	if err != nil && !errors.Is(err, exec.ErrWaitDelay) {
		lines := strings.Split(strings.TrimSpace(problems.String()), "\n")
		return "", fmt.Errorf("%w: %s", err, lines[len(lines)-1])
	}
	return text.String(), nil
}

// clean removes what an interrupted update left, and versions that nothing needs any more.
func (e Engine) clean() {
	os.RemoveAll(e.path("versions", ".new"))
	leftovers, _ := filepath.Glob(e.path("state", "test-*"))
	for _, folder := range leftovers {
		os.RemoveAll(folder)
	}
	current, err := e.Current()
	if err != nil {
		return
	}
	e.mutate(func(versions *state.Versions) error {
		if versions.Unproven == "" {
			copies, _ := filepath.Glob(e.path("state", "data-before-*"))
			for _, folder := range copies {
				os.RemoveAll(folder)
			}
		}
		entries, err := os.ReadDir(e.path("versions"))
		for _, entry := range entries {
			name := entry.Name()
			folder := e.path("versions", name)
			if manifest.IsVersion(name) && name != current && name != versions.Previous && !running(folder) {
				os.RemoveAll(folder)
			}
		}
		return err
	})
}

// running tells whether a process was started from the folder.
func running(folder string) bool {
	folder, err := filepath.EvalSymlinks(folder)
	if err != nil {
		return false
	}
	programs, _ := filepath.Glob("/proc/[0-9]*/exe")
	for _, link := range programs {
		if target, err := os.Readlink(link); err == nil && strings.HasPrefix(target, folder+"/") {
			return true
		}
	}
	return false
}

func syncFolder(path string) error {
	folder, err := os.Open(path)
	if err != nil {
		return err
	}
	return errors.Join(folder.Sync(), folder.Close())
}

func enoughSpace(folder string, need int64) error {
	var disk syscall.Statfs_t
	if err := syscall.Statfs(folder, &disk); err != nil {
		return err
	}
	// Some room has to be left for everything else.
	if free := int64(disk.Bavail) * int64(disk.Bsize); free < need+(500<<20) {
		return fmt.Errorf("not enough free space: %d MB, the update needs %d MB", free>>20, (need+(500<<20))>>20)
	}
	return nil
}

// Register sets up a version that was copied into place by hand, and the regular checks.
func (e Engine) Register(source string) error {
	if _, err := e.Current(); err != nil {
		return err
	}
	if err := os.MkdirAll(e.path("state"), 0o700); err != nil {
		return err
	}
	if err := e.replaceUpdater(source); err != nil {
		return err
	}
	link := e.path(".drystone-new")
	os.Remove(link)
	if err := os.Symlink(filepath.Join("updater", updater), link); err != nil {
		return err
	}
	if err := os.Rename(link, e.path(program)); err != nil {
		return err
	}
	// Somebody chose this version, so nothing that happened before counts.
	if err := e.mutate(func(versions *state.Versions) error { *versions = state.Versions{}; return nil }); err != nil {
		return err
	}
	if err := e.startTimer(); err != nil {
		// Without the timer's files, the launcher looks for updates itself.
		log.Print("Can't set up a timer, so Drystone looks for updates while it runs: ", err)
		return e.Unregister()
	}
	return nil
}

func unitFolder() (string, error) {
	folder, err := os.UserConfigDir()
	return filepath.Join(folder, "systemd", "user"), err
}

const (
	service = "drystone-update.service"
	timer   = "drystone-update.timer"
)

// startTimer uses systemd where it is there. Elsewhere, the launcher looks for updates.
func (e Engine) startTimer() error {
	if exec.Command("systemctl", "--user", "show-environment").Run() != nil {
		return nil
	}
	folder, err := unitFolder()
	if err != nil {
		return err
	}
	if err := os.MkdirAll(folder, 0o755); err != nil {
		return err
	}
	// systemd replaces % and $, and reads \ and " in quotes.
	command := strings.NewReplacer(`\`, `\\`, `"`, `\"`, "%", "%%", "$", "$$").Replace(e.path("updater", updater))
	files := map[string]string{
		service: "[Unit]\nDescription=Look for a new version of Drystone\n\n" +
			"[Service]\nType=oneshot\nExecStart=\"" + command + "\" run\nNice=10\n",
		timer: "[Unit]\nDescription=Look for a new version of Drystone\n\n" +
			"[Timer]\nOnStartupSec=5min\nOnUnitInactiveSec=1h\n\n[Install]\nWantedBy=timers.target\n",
	}
	for name, text := range files {
		if err := state.WriteFile(filepath.Join(folder, name), []byte(text), 0o644); err != nil {
			return err
		}
	}
	exec.Command("systemctl", "--user", "daemon-reload").Run()
	return exec.Command("systemctl", "--user", "enable", "--now", timer).Run()
}

// Unregister ends the regular checks.
func (e Engine) Unregister() error {
	folder, err := unitFolder()
	if err != nil || !exists(filepath.Join(folder, timer)) && !exists(filepath.Join(folder, service)) {
		return err
	}
	exec.Command("systemctl", "--user", "disable", "--now", timer).Run()
	err = nil
	for _, name := range []string{timer, service} {
		if problem := os.Remove(filepath.Join(folder, name)); !errors.Is(problem, fs.ErrNotExist) {
			err = errors.Join(err, problem)
		}
	}
	exec.Command("systemctl", "--user", "daemon-reload").Run()
	return err
}

// Stay checks again and again as long as the browser runs, for systems without systemd.
func (e Engine) Stay(ctx context.Context) error {
	unlock, err := state.Lock(e.path("state", "stay.lock"), false)
	if err != nil {
		return nil
	}
	defer unlock()
	for {
		if err := e.Run(ctx, false); err != nil {
			log.Print(err)
		}
		time.Sleep(10 * time.Minute)
		if !running(e.path("versions")) {
			return nil
		}
	}
}

func hasTimer() bool {
	folder, err := unitFolder()
	return err == nil && exists(filepath.Join(folder, timer))
}

// inBackground starts the updater without tying it to the browser, which would never collect it when
// it ends. So another short process is in between.
func (e Engine) inBackground(arguments ...string) {
	command := exec.Command(e.path("updater", updater), append([]string{"background"}, arguments...)...)
	err := command.Run()
	if command.Process != nil {
		// Helpers can outlive the browser. They must not keep its files in use.
		syscall.Kill(-command.Process.Pid, syscall.SIGKILL)
	}
	if err != nil && !errors.Is(err, exec.ErrWaitDelay) {
		log.Print("Can't look for updates: ", err)
	}
}

// Background starts this program again with the arguments, and does not wait for it.
func Background(arguments []string) error {
	self, err := os.Executable()
	if err != nil {
		return err
	}
	command := exec.Command(self, arguments...)
	command.SysProcAttr = &syscall.SysProcAttr{Setsid: true}
	return command.Start()
}
