package engine

import (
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
		data := dataFolder(arguments)
		// A browser that restarts itself is still ending.
		for i := 0; i < 50 && slices.Contains(arguments, "--restart") && inUse(data); i++ {
			time.Sleep(200 * time.Millisecond)
		}
		// If Drystone runs already, this start only hands over an address, and the data is changing.
		if !inUse(data) {
			if err := profile.Save(data, e.copies(version)); err != nil {
				log.Print("Can't copy the browser's databases: ", err)
			}
		}
		code, crashed := e.watch(version, binary, arguments)
		if !crashed {
			return code, nil
		}
		again, err := e.crashed(version, data)
		if err != nil || !again {
			return code, err
		}
	}
}

// copies is where the databases from before the first start of a version are.
func (e Engine) copies(version string) string { return e.path("state", "data-before-"+version) }

// dataFolder is where the browser keeps its profiles.
func dataFolder(arguments []string) string {
	for _, argument := range arguments {
		if folder, ok := strings.CutPrefix(argument, "--user-data-dir="); ok {
			return folder
		}
	}
	folder, err := os.UserConfigDir()
	if err != nil {
		return ""
	}
	return filepath.Join(folder, "drystone")
}

// inUse tells whether a browser has the folder open. Its link there ends with the process number.
func inUse(data string) bool {
	owner, err := os.Readlink(filepath.Join(data, "SingletonLock"))
	return err == nil && exists("/proc/"+owner[strings.LastIndex(owner, "-")+1:])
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
					return os.RemoveAll(e.copies(version))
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
func (e Engine) crashed(version, data string) (again bool, err error) {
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
		restored, err := profile.Restore(data, e.copies(version))
		if len(restored) > 0 {
			log.Printf("Put back from before the update: %q", restored)
		}
		if err != nil {
			log.Print("Can't put back all of the browser's databases: ", err)
		}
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
