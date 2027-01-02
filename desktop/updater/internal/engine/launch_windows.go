package engine

import (
	"errors"
	"log"
	"os"
	"os/exec"
	"path/filepath"
	"slices"
	"strings"
	"sync"
	"syscall"
	"time"

	"drystone/updater/internal/config"
	"drystone/updater/internal/profile"
	"drystone/updater/internal/state"
	"drystone/updater/internal/windows"
)

// Launch starts a version that has not proven itself yet, and watches it. The browser calls it at its own
// start as long as the file unproven-<its version> is there. raw are the arguments exactly as they were
// written: an address from Windows can have quotes that do not survive anything else.
func (e Engine) Launch(arguments []string, raw string) (int, error) {
	data := dataFolder(arguments)
	for {
		// Nobody goes back to another version between this look and the start.
		unlock, err := state.Lock(e.path("state", "versions.lock"), true)
		if err != nil {
			return 0, errors.Join(err, e.browser(arguments, raw).Start())
		}
		version, err := e.Current()
		if err != nil {
			unlock()
			return 0, errors.Join(err, e.browser(arguments, raw).Start())
		}
		var versions state.Versions
		if err := state.Load(e.versionsFile(), &versions); err != nil {
			unlock()
			return 0, errors.Join(err, e.browser(arguments, raw).Start())
		}
		if versions.Unproven != version {
			defer unlock()
			// Otherwise every start would take the long way.
			os.Remove(e.marker(version))
			return 0, e.browser(arguments, raw).Start()
		}
		// A browser that restarts itself is still ending.
		for i := 0; i < 50 && slices.Contains(arguments, "--restart") && inUse(data); i++ {
			time.Sleep(200 * time.Millisecond)
		}
		// If Drystone runs already, this start only hands over an address, and the data is changing.
		if data != "" && !inUse(data) {
			if err := profile.Save(data, e.copies(version, data)); err != nil {
				log.Print("Can't copy the browser's databases: ", err)
			}
		}
		code, crashed := e.watch(version, e.browser(arguments, raw), data, sync.OnceFunc(unlock))
		if !crashed {
			return code, nil
		}
		// One bad page must not lead back to an older version, and must never be opened there. So only
		// starts without a page count, and everything after the first crash starts without one.
		plain := withoutPages(arguments)
		if len(plain) < len(arguments) {
			arguments, raw = plain, ""
			continue
		}
		again, err := e.crashed(version)
		if err != nil || !again {
			return code, err
		}
	}
}

func (e Engine) browser(arguments []string, raw string) *exec.Cmd {
	command := exec.Command(e.application(program), arguments...)
	command.Env = append(os.Environ(), started)
	if raw != "" {
		command.SysProcAttr = &syscall.SysProcAttr{CmdLine: syscall.EscapeArg(command.Path) + " " + raw}
	}
	return command
}

// watch waits until the version crashes, ends or has proven itself. It unlocks the versions as soon as
// everybody can see that the browser uses its data.
func (e Engine) watch(version string, command *exec.Cmd, data string, unlock func()) (code int, crashed bool) {
	if err := command.Start(); err != nil {
		unlock()
		return 1, true
	}
	done := make(chan error, 1)
	go func() { done <- command.Wait() }()
	works := time.After(config.Proven)
	look := time.NewTicker(100 * time.Millisecond)
	defer look.Stop()
	for begin := time.Now(); ; {
		select {
		case <-look.C:
			if data == "" || inUse(data) || time.Since(begin) > 10*time.Second {
				unlock()
				look.Stop()
			}
		case <-works:
			unlock()
			e.proven(version)
			os.Remove(e.marker(version))
			return 0, false
		case <-done:
			unlock()
			code = command.ProcessState.ExitCode()
			return code, isCrash(uint32(code))
		}
	}
}

// isCrash knows the codes that Windows gives a program that crashed. Ending it in the task manager or
// signing out gives others.
func isCrash(code uint32) bool {
	switch code {
	case 0xC000013A, 0xC0000142: // Ended from outside, or started while signing out.
		return false
	case 0x80000003: // How Chromium ends itself when something is wrong.
		return true
	}
	return code >= 0xC0000000 && code < 0xD0000000
}

func switchName(argument string) (name string, isSwitch bool) {
	for _, prefix := range []string{"--", "-", "/"} {
		if rest, ok := strings.CutPrefix(argument, prefix); ok {
			name, _, _ = strings.Cut(rest, "=")
			return strings.ToLower(name), rest != ""
		}
	}
	return "", false
}

// dataFolder is where the browser keeps its profiles. It looks in the same places in the same order as
// Chromium's install_static::GetUserDataDirectory. It is empty if that can't be known.
func dataFolder(arguments []string) string {
	folder := ""
	named, headless := false, false
	for _, argument := range arguments {
		if argument == "--" {
			break
		}
		headless = headless || argument == "--headless" || strings.HasPrefix(argument, "--headless=")
		// The first one counts.
		name, value, _ := strings.Cut(argument, "=")
		if name == "--user-data-dir" && !named {
			folder, named = value, true
		}
	}
	for _, root := range []syscall.Handle{syscall.HKEY_LOCAL_MACHINE, syscall.HKEY_CURRENT_USER} {
		policy, err := windows.Value(root, strings.Replace(productKey, `Software\`, `Software\Policies\`, 1), "UserDataDir")
		if err == nil && policy != "" {
			if strings.Contains(policy, "${") {
				return "" // Chromium's own names for folders.
			}
			folder = policy
			break
		}
	}
	if folder == "" && headless {
		return "" // A new folder for each start.
	}
	folder = strings.TrimRight(folder, `\/`)
	if folder == "" || os.MkdirAll(folder, 0o700) != nil {
		local := os.Getenv("LOCALAPPDATA")
		if local == "" {
			return ""
		}
		folder = filepath.Join(local, "Drystone", "User Data")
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

// inUse tells whether a browser has the folder open. Then it has a file there that nobody else can
// write, and that Windows deletes with it.
func inUse(data string) bool {
	name, err := syscall.UTF16PtrFromString(filepath.Join(data, "lockfile"))
	if err != nil {
		return false
	}
	file, err := syscall.CreateFile(name, syscall.GENERIC_WRITE,
		syscall.FILE_SHARE_READ|syscall.FILE_SHARE_WRITE|syscall.FILE_SHARE_DELETE, nil, syscall.OPEN_EXISTING, 0, 0)
	if err == nil {
		syscall.CloseHandle(file)
		return false
	}
	return !errors.Is(err, syscall.ERROR_FILE_NOT_FOUND) && !errors.Is(err, syscall.ERROR_PATH_NOT_FOUND)
}

func (e Engine) inUse(data string) bool { return inUse(data) }
