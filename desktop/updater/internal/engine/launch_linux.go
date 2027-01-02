package engine

import (
	"crypto/sha256"
	"encoding/hex"
	"errors"
	"log"
	"os"
	"os/exec"
	"os/signal"
	"path/filepath"
	"slices"
	"strings"
	"syscall"
	"time"

	"drystone/updater/internal/config"
	"drystone/updater/internal/profile"
	"drystone/updater/internal/state"
)

// maxCrashes at the start of a new version lead back to the one before.
const maxCrashes = 2

// Launch starts the browser and returns only if that fails or if it watched a new version.
func (e Engine) Launch(arguments []string) (int, error) {
	if hasTimer() {
		e.inBackground("run")
	} else {
		e.inBackground("run", "--stay")
	}
	os.Setenv("CHROME_WRAPPER", e.path(program))
	os.Setenv("CHROME_DESKTOP", "drystone.desktop")
	data := dataFolder(arguments)
	for {
		version, err := e.Current()
		if err != nil {
			return 1, err
		}
		var versions state.Versions
		if err := state.Load(e.versionsFile(), &versions); err != nil {
			return 1, err
		}
		binary := e.path("versions", version, program)
		if versions.Unproven != version {
			err := syscall.Exec(binary, append([]string{binary}, arguments...), os.Environ())
			return 1, err
		}
		// A browser that restarts itself is still ending.
		for i := 0; i < 50 && slices.Contains(arguments, "--restart") && e.inUse(data); i++ {
			time.Sleep(200 * time.Millisecond)
		}
		// If Drystone runs already, this start only hands over an address, and the data is changing.
		if data != "" && !e.inUse(data) {
			if err := profile.Save(data, e.copies(version, data)); err != nil {
				log.Print("Can't copy the browser's databases: ", err)
			}
		}
		code, crashed := e.watch(version, binary, arguments)
		if !crashed {
			return code, nil
		}
		// One bad page must not lead back to an older version, and must never be opened there. So only
		// starts without a page count, and everything after the first crash starts without one.
		plain := withoutPages(arguments)
		if len(plain) < len(arguments) {
			arguments = plain
			continue
		}
		again, err := e.crashed(version)
		if err != nil || !again {
			return code, err
		}
	}
}

// withoutPages leaves out everything that makes the browser open a page.
func withoutPages(arguments []string) (rest []string) {
	for _, argument := range arguments {
		argument = strings.TrimSpace(argument)
		if argument == "--" {
			break
		}
		name, _, _ := strings.Cut(strings.TrimLeft(argument, "-"), "=")
		if !strings.HasPrefix(argument, "-") || argument == "-" || slices.Contains(opensPages, name) {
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

// dataFolder is where the browser keeps its profiles. It looks in the same places in the same order as
// Chromium: ChromeMainDelegate and GetDefaultUserDataDirectory.
func dataFolder(arguments []string) string {
	folder := ""
	for _, argument := range arguments {
		argument = strings.TrimSpace(argument)
		if argument == "--" {
			break
		}
		for _, prefix := range []string{"--user-data-dir", "-user-data-dir"} {
			if argument == prefix {
				folder = ""
			} else if value, ok := strings.CutPrefix(argument, prefix+"="); ok {
				folder = value
			}
		}
	}
	if folder == "" {
		folder = os.Getenv("CHROME_USER_DATA_DIR")
	}
	if folder == "" {
		config, set := os.LookupEnv("CHROME_CONFIG_HOME")
		if !set {
			var err error
			if config, err = os.UserConfigDir(); err != nil {
				return ""
			}
		}
		folder = filepath.Join(config, "drystone")
	}
	folder, err := filepath.Abs(folder)
	if err != nil {
		return ""
	}
	// The same folder by another name must not get a second copy, made after the new version ran.
	if real, err := filepath.EvalSymlinks(folder); err == nil {
		folder = real
	}
	return folder
}

// inUse tells whether a browser of this installation has the folder open. Its link there ends with the
// process number, and stays after a crash, when another program can have got that number.
func (e Engine) inUse(data string) bool {
	owner, err := os.Readlink(filepath.Join(data, "SingletonLock"))
	if err != nil {
		return false
	}
	process := "/proc/" + owner[strings.LastIndex(owner, "-")+1:]
	binary, err := os.Readlink(process + "/exe")
	if err != nil {
		return exists(process)
	}
	versions, err := filepath.EvalSymlinks(e.path("versions"))
	return err != nil || strings.HasPrefix(binary, versions+"/")
}

// watch runs a version that has not proven itself yet.
func (e Engine) watch(version, binary string, arguments []string) (code int, crashed bool) {
	command := exec.Command(binary, arguments...)
	command.Stdin, command.Stdout, command.Stderr = os.Stdin, os.Stdout, os.Stderr
	signals := make(chan os.Signal, 4)
	signal.Notify(signals, syscall.SIGTERM, syscall.SIGINT, syscall.SIGHUP)
	defer signal.Stop(signals)
	if err := command.Start(); err != nil {
		return 127, true
	}
	done := make(chan error, 1)
	go func() { done <- command.Wait() }()
	works := time.After(config.Proven)
	young := true
	for {
		select {
		case signal := <-signals:
			command.Process.Signal(signal)
		case <-works:
			young = false
			e.mutate(func(versions *state.Versions) error {
				if versions.Unproven == version {
					versions.Unproven, versions.Crashes = "", 0
					for _, copies := range e.allCopies(version) {
						os.RemoveAll(copies)
					}
				}
				return nil
			})
		case <-done:
			status := command.ProcessState.Sys().(syscall.WaitStatus)
			if status.Signaled() {
				return 128 + int(status.Signal()), young && isCrash(status.Signal())
			}
			// 127: a library is missing.
			return status.ExitStatus(), young && status.ExitStatus() == 127
		}
	}
}

// isCrash leaves out the signals that people and systems use to end a program.
func isCrash(signal syscall.Signal) bool {
	return slices.Contains([]syscall.Signal{syscall.SIGSEGV, syscall.SIGILL, syscall.SIGABRT,
		syscall.SIGTRAP, syscall.SIGBUS, syscall.SIGFPE, syscall.SIGSYS}, signal)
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
		previous := versions.Previous
		if previous == "" || !exists(filepath.Join(e.path("versions", previous), program)) {
			return errors.New("there is no version to go back to")
		}
		e.putBack(version)
		if err := e.switchTo(previous); err != nil {
			return err
		}
		versions.Broken = append(versions.Broken, version)
		versions.Previous, versions.Unproven, versions.Crashes = "", "", 0
		again = true
		return nil
	})
	return again, err
}
