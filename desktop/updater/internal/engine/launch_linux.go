package engine

import (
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
			e.proven(version)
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

func switchName(argument string) (name string, isSwitch bool) {
	name, _, _ = strings.Cut(strings.TrimLeft(argument, "-"), "=")
	return name, strings.HasPrefix(argument, "-") && argument != "-"
}

func (e Engine) canGoBack(version string) bool {
	return exists(e.path("versions", version, program))
}
