//go:build windows

package engine

import (
	"bytes"
	"context"
	"encoding/xml"
	"errors"
	"fmt"
	"io/fs"
	"log"
	"os"
	"os/exec"
	"path/filepath"
	"strings"
	"syscall"
	"time"
	"unicode/utf16"

	"drystone/updater/internal/manifest"
	"drystone/updater/internal/state"
	"drystone/updater/internal/windows"
)

// On Windows, Chromium's own installer puts a version into place, beside a running one if necessary.
// Root is <installation>\Updater:
//
//	..\Application\chrome.exe, ..\Application\<version>\  from the installer
//	drystone-updater.exe
//	state\installers\<version>.exe                        the way back
//	state\unproven-<version>                              makes this version start through Launch

// Platform is the name of this system in the descriptions of updates.
const Platform = "windows-x64"

const (
	program = "chrome.exe"
	updater = "drystone-updater.exe"
	// waiting is the new program while the old one runs. The browser renames it at its next start.
	waiting = "new_chrome.exe"
	// installing tells --register that the installer was started by an update.
	installing = "DRYSTONE_UPDATING=1"
	// started tells the browser not to come back to Launch.
	started = "DRYSTONE_STARTED=1"
	// installerTime is enough for a slow disk and a virus scanner.
	installerTime = 30 * time.Minute
	// unpacked is room for an installed version and for the installer's work.
	unpacked = 1500 << 20
)

var errSlow = errors.New("the installer does not come to an end")

// errOffline says nothing about the new version. It is tried again later.
var errOffline = errors.New("lost the connection while testing the new version")

// productKey is where the installer writes the version, under HKEY_CURRENT_USER.
var productKey = `Software\Drystone`

func (e Engine) application(parts ...string) string {
	return filepath.Join(append([]string{filepath.Dir(e.Root), "Application"}, parts...)...)
}

func (e Engine) installer(version string) string {
	return e.path("state", "installers", version+".exe")
}
func (e Engine) marker(version string) string { return e.path("state", "unproven-"+version) }

// Current returns the version that starts next.
func (e Engine) Current() (string, error) {
	version, err := windows.Value(syscall.HKEY_CURRENT_USER, productKey, "pv")
	if err == nil && !manifest.IsVersion(version) {
		err = errors.New("Drystone is not installed for this user")
	}
	return version, err
}

// keep gets the installer of the running version, which is the only way back to it later. Somebody
// who installed Drystone by hand may have deleted theirs.
func (e Engine) keep(ctx context.Context, update *manifest.Update, current string) error {
	if update.Version != current || exists(e.installer(current)) {
		return nil
	}
	part, err := e.download(ctx, update)
	if err != nil {
		return err
	}
	return e.store(part, current)
}

func (e Engine) store(file, version string) error {
	if err := os.MkdirAll(e.path("state", "installers"), 0o700); err != nil {
		return err
	}
	return state.Rename(file, e.installer(version))
}

func (e Engine) install(ctx context.Context, update *manifest.Update, file, current string) error {
	// Whether the test of a page works on this computer at all.
	testWorks := e.showPage(ctx, e.application(program)) == nil
	if err := e.store(file, update.Version); err != nil {
		return err
	}
	var before state.Versions
	err := e.mutate(func(versions *state.Versions) error {
		before = *versions
		previous := current
		if versions.Unproven == current && versions.Previous != "" {
			previous = versions.Previous
		}
		versions.Previous, versions.Unproven, versions.Crashes = previous, update.Version, 0
		// First, because the new version can be started as soon as it is there.
		return os.WriteFile(e.marker(update.Version), nil, 0o600)
	})
	if err != nil {
		return err
	}
	if err := e.runInstaller(update.Version); err != nil {
		if errors.Is(err, errSlow) {
			return err // It can still come to an end, so the new version stays under trial.
		}
		if now, _ := e.Current(); now != update.Version {
			state.Rename(e.installer(update.Version), file) // Not to download it again.
			os.Remove(e.marker(update.Version))
			return errors.Join(err, e.mutate(func(versions *state.Versions) error { *versions = before; return nil }))
		}
		// It is there in spite of the error, so it has to prove itself like any other.
		log.Print(err)
	}
	if err := e.try(ctx, update.Version, testWorks); err != nil {
		return errors.Join(err, e.mutate(func(versions *state.Versions) error {
			if versions.Unproven != update.Version {
				// Somebody has used it for a while already, and the databases from before are gone. The
				// updater from before stays as well, and can replace this version.
				return nil
			}
			broken := versions.Broken
			problem := e.giveUp(versions, update.Version)
			if problem == nil && errors.Is(err, errOffline) {
				versions.Broken = broken
				state.Rename(e.installer(update.Version), file)
			}
			return problem
		}))
	}
	return e.replaceUpdater(e.application(update.Version, updater))
}

// runInstaller puts a version into place, older or newer.
func (e Engine) runInstaller(version string, arguments ...string) error {
	command := exec.Command(e.installer(version), append([]string{"--do-not-launch-chrome"}, arguments...)...)
	command.Env = append(os.Environ(), installing)
	err := command.Start()
	if err != nil {
		return fmt.Errorf("the installer does not start: %w", err)
	}
	done := make(chan error, 1)
	go func() { done <- command.Wait() }()
	select {
	case err = <-done:
	case <-time.After(installerTime):
		// Ending it halfway would do more harm.
		return errSlow
	}
	if err != nil {
		return fmt.Errorf("the installer failed: %w", err)
	}
	if now, err := e.Current(); now != version {
		return errors.Join(fmt.Errorf("the installer left %s in place, not %s", now, version), err)
	}
	return nil
}

// try makes sure that the version that was just installed works on this computer.
func (e Engine) try(ctx context.Context, version string, testWorks bool) error {
	// A version whose own updater is broken could never be replaced.
	reported, err := output(ctx, e.application(version, updater), "selftest")
	if err != nil {
		if _, problem := Announced(ctx); problem != nil {
			return fmt.Errorf("%w: %w", errOffline, problem)
		}
		return fmt.Errorf("the new updater does not work: %w", err)
	}
	if manifest.Compare(strings.TrimSpace(reported), version) < 0 {
		return errors.New("the new updater does not find the newest version")
	}
	binary := e.application(waiting)
	if !exists(binary) {
		binary = e.application(program)
	}
	if err := e.showPage(ctx, binary); err != nil {
		// That must not keep security updates away if it is the test that does not work here.
		if testWorks {
			return fmt.Errorf("the new version can't show a page: %w", err)
		}
		log.Printf("No version passes the test on this computer, going on: %v", err)
	}
	return nil
}

func (e Engine) canGoBack(version string) bool { return exists(e.installer(version)) }

// switchTo goes back to a version whose installer was kept.
func (e Engine) switchTo(version string) error {
	return e.runInstaller(version, "--allow-downgrade")
}

// replaceUpdater works while the old one runs: Windows lets nobody change a running program, but it
// can get another name.
func (e Engine) replaceUpdater(source string) error {
	data, err := os.ReadFile(source)
	if err != nil {
		return err
	}
	target := e.path(updater)
	if old, err := os.ReadFile(target); err == nil && bytes.Equal(old, data) {
		return nil
	}
	fresh := e.path("state", "updater-new")
	if err := state.WriteFile(fresh, data, 0o700); err != nil {
		return err
	}
	old := e.path("state", fmt.Sprintf("updater-old-%d", time.Now().UnixNano()))
	if err := state.Rename(target, old); err != nil && !errors.Is(err, fs.ErrNotExist) {
		return err
	}
	if err := state.Rename(fresh, target); err != nil {
		return errors.Join(err, state.Rename(old, target))
	}
	return nil
}

func output(ctx context.Context, name string, arguments ...string) (string, error) {
	ctx, cancel := context.WithTimeout(ctx, time.Minute)
	defer cancel()
	var text, problems bytes.Buffer
	command := exec.CommandContext(ctx, name, arguments...)
	command.Stdout, command.Stderr = &text, &problems
	command.Env = append(os.Environ(), started)
	command.SysProcAttr = &syscall.SysProcAttr{HideWindow: true}
	command.WaitDelay = 2 * time.Second
	// Helpers can outlive the browser. They end with the job, and also if this updater is ended.
	job, err := windows.NewJob()
	if err != nil {
		return "", err
	}
	defer job.Close()
	if err := command.Start(); err != nil {
		return "", err
	}
	if err := job.Add(command.Process.Pid); err != nil {
		log.Print("Can't watch a test: ", err)
	}
	if err := command.Wait(); err != nil && !errors.Is(err, exec.ErrWaitDelay) {
		lines := strings.Split(strings.TrimSpace(problems.String()), "\n")
		return "", fmt.Errorf("%w: %s", err, lines[len(lines)-1])
	}
	return text.String(), nil
}

// clean removes what an interrupted update left, and what nothing needs any more.
func (e Engine) clean() {
	for _, pattern := range []string{"test-*", "updater-old-*", "updater-new"} {
		leftovers, _ := filepath.Glob(e.path("state", pattern))
		for _, name := range leftovers {
			os.RemoveAll(name) // Fails for an updater that still runs.
		}
	}
	current, err := e.Current()
	if err != nil {
		return
	}
	e.mutate(func(versions *state.Versions) error {
		if versions.Unproven != "" && versions.Unproven != current {
			// The installer was interrupted, or somebody installed another version.
			versions.Unproven, versions.Crashes = "", 0
		}
		if versions.Unproven == "" {
			versions.Previous = ""
		}
		keep := map[string]bool{}
		for _, version := range []string{current, versions.Previous} {
			keep[e.installer(version)] = true
		}
		if versions.Unproven != "" {
			keep[e.marker(versions.Unproven)] = true
			for _, copies := range e.allCopies(versions.Unproven) {
				keep[copies] = true
			}
		}
		for _, pattern := range []string{"installers/*.exe", "unproven-*", "data-before-*"} {
			names, _ := filepath.Glob(e.path("state", filepath.FromSlash(pattern)))
			for _, name := range names {
				if !keep[name] {
					os.RemoveAll(name)
				}
			}
		}
		return nil
	})
}

func enoughSpace(folder string, need int64) error {
	free, err := windows.FreeSpace(folder)
	if err != nil {
		return err
	}
	if need += unpacked; free < need {
		return fmt.Errorf("not enough free space: %d MB, the update needs %d MB", free>>20, need>>20)
	}
	return nil
}

// Register is called by the installer. It sets up the updater and the regular checks.
func (e Engine) Register(source string) error {
	if os.Getenv("DRYSTONE_UPDATING") != "" {
		// The updater itself started the installer, and does all this once the new version is tested.
		return nil
	}
	if err := os.MkdirAll(e.path("state"), 0o700); err != nil {
		return err
	}
	if err := e.replaceUpdater(source); err != nil {
		return err
	}
	// Somebody chose this version, so nothing that happened before counts.
	if err := e.mutate(func(versions *state.Versions) error { *versions = state.Versions{}; return nil }); err != nil {
		return err
	}
	return e.checkRegularly()
}

// Repair puts a missing updater back, and leaves everything else as it is: a version on trial stays so.
func (e Engine) Repair(source string) error {
	if err := os.MkdirAll(e.path("state"), 0o700); err != nil {
		return err
	}
	// An update replaces the updater, and it is missing for a moment.
	unlock, err := state.Lock(e.path("state", "update.lock"), false)
	if errors.Is(err, state.ErrLocked) {
		return nil
	}
	if err != nil {
		return err
	}
	defer unlock()
	if exists(e.path(updater)) {
		return nil
	}
	if err := e.replaceUpdater(source); err != nil {
		return err
	}
	return e.checkRegularly()
}

func (e Engine) checkRegularly() error {
	if err := e.startTask(); err != nil {
		log.Print("Can't set up a task, so Drystone looks for updates when you sign in: ", err)
		return windows.SetValue(runKey, "Drystone Update", `"`+e.path(updater)+`" run`)
	}
	return windows.DeleteValue(runKey, "Drystone Update")
}

const runKey = `Software\Microsoft\Windows\CurrentVersion\Run`

// taskName has the user's number, because all users of a computer share the names.
func taskName() (name, user string, err error) {
	token, err := syscall.OpenCurrentProcessToken()
	if err != nil {
		return "", "", err
	}
	defer token.Close()
	info, err := token.GetTokenUser()
	if err != nil {
		return "", "", err
	}
	user, err = info.User.Sid.String()
	return "Drystone Update " + user, user, err
}

// startTask lets Windows run the updater every hour, also on battery, and later if the computer was off.
// Starting at sign-in would need an administrator.
func (e Engine) startTask() error {
	name, user, err := taskName()
	if err != nil {
		return err
	}
	var program bytes.Buffer
	xml.EscapeText(&program, []byte(e.path(updater)))
	text := `<?xml version="1.0" encoding="UTF-16"?>
<Task version="1.2" xmlns="http://schemas.microsoft.com/windows/2004/02/mit/task">
  <RegistrationInfo><Description>Looks for a new version of Drystone.</Description></RegistrationInfo>
  <Triggers><TimeTrigger>
    <Repetition><Interval>PT1H</Interval></Repetition>
    <StartBoundary>` + time.Now().Add(5*time.Minute).Format("2006-01-02T15:04:05") + `</StartBoundary>
  </TimeTrigger></Triggers>
  <Principals><Principal id="Author">
    <UserId>` + user + `</UserId>
    <LogonType>InteractiveToken</LogonType>
    <RunLevel>LeastPrivilege</RunLevel>
  </Principal></Principals>
  <Settings>
    <MultipleInstancesPolicy>IgnoreNew</MultipleInstancesPolicy>
    <DisallowStartIfOnBatteries>false</DisallowStartIfOnBatteries>
    <StopIfGoingOnBatteries>false</StopIfGoingOnBatteries>
    <StartWhenAvailable>true</StartWhenAvailable>
    <ExecutionTimeLimit>PT6H</ExecutionTimeLimit>
  </Settings>
  <Actions Context="Author"><Exec>
    <Command>` + program.String() + `</Command>
    <Arguments>run</Arguments>
  </Exec></Actions>
</Task>
`
	data := []byte{0xff, 0xfe}
	for _, unit := range utf16.Encode([]rune(text)) {
		data = append(data, byte(unit), byte(unit>>8))
	}
	file := e.path("state", "task.xml")
	if err := os.WriteFile(file, data, 0o600); err != nil {
		return err
	}
	defer os.Remove(file)
	return schtasks("/Create", "/F", "/TN", name, "/XML", file)
}

func schtasks(arguments ...string) error {
	command := exec.Command(filepath.Join(windows.Folder(), "schtasks.exe"), arguments...)
	command.SysProcAttr = &syscall.SysProcAttr{HideWindow: true}
	if text, err := command.CombinedOutput(); err != nil {
		return fmt.Errorf("%w: %s", err, bytes.TrimSpace(text))
	}
	return nil
}

func hasTask() bool {
	name, _, err := taskName()
	return err == nil && schtasks("/Query", "/TN", name) == nil
}

// Unregister is called when Drystone is removed. Nothing of the updater stays.
func (e Engine) Unregister() error {
	if !exists(e.application()) {
		return errors.New("this is not the folder of an installation")
	}
	err := windows.DeleteValue(runKey, "Drystone Update")
	if hasTask() {
		name, _, _ := taskName()
		err = errors.Join(err, schtasks("/Delete", "/F", "/TN", name))
	}
	// An update that is going on must not bring it back.
	unlock, locked := state.Lock(e.path("state", "update.lock"), false)
	if errors.Is(locked, state.ErrLocked) {
		return errors.Join(err, locked)
	}
	if locked == nil {
		unlock()
	}
	// A running updater can't delete itself, so call --unregister from the version's folder.
	return errors.Join(err, os.RemoveAll(e.Root))
}
