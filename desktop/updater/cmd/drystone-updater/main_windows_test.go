package main

import (
	"os"
	"os/exec"
	"path/filepath"
	"strings"
	"syscall"
	"testing"
	"time"

	"drystone/updater/internal/windows"
)

// This test program also plays the browser: it writes down how it was started.
func TestMain(m *testing.M) {
	if self := executable(); filepath.Base(self) == "chrome.exe" {
		os.WriteFile(filepath.Join(filepath.Dir(self), "started"), []byte(windows.CommandLine()+"\n"+os.Getenv("DRYSTONE_STARTED")), 0o600)
		return
	}
	os.Exit(m.Run())
}

func TestAfterWords(t *testing.T) {
	for line, want := range map[string]string{
		`"C:\a b\u.exe" start --x "y  z"`:          `--x "y  z"`,
		`u.exe  start   --single-argument a "b" c`: `--single-argument a "b" c`,
		`u.exe start`: ``,
		`u.exe`:       ``,
	} {
		if got := afterWords(line, 2); got != want {
			t.Errorf("%s: %q", line, got)
		}
	}
}

// The real program, without a window, in the folders of an installation.
func TestProgram(t *testing.T) {
	root := filepath.Join(t.TempDir(), "Dry stöne")
	application := filepath.Join(root, "Application")
	source := filepath.Join(application, "159.0.8154.11300", "drystone-updater.exe")
	os.MkdirAll(filepath.Dir(source), 0o700)
	build := exec.Command("go", "build", "-ldflags=-s -w -H=windowsgui", "-o", source, ".")
	if text, err := build.CombinedOutput(); err != nil {
		t.Fatalf("%v: %s", err, text)
	}
	self, _ := os.ReadFile(executable())
	os.WriteFile(filepath.Join(application, "chrome.exe"), self, 0o700)
	t.Setenv("LOCALAPPDATA", root)

	run := func(program string, arguments ...string) string {
		t.Helper()
		text, err := exec.Command(program, arguments...).CombinedOutput()
		if err != nil {
			t.Fatalf("%q: %v: %s", arguments, err, text)
		}
		return string(text)
	}
	t.Log(run(source, "--register"))
	updater := filepath.Join(root, "Updater", "drystone-updater.exe")
	os.Remove(updater)
	run(source, "--repair")
	run(updater, "run") // Without keys, there is nothing to do.
	if text, err := exec.Command(updater, "selftest").CombinedOutput(); err == nil || len(text) == 0 {
		t.Errorf("selftest without keys: %v, %q", err, text)
	}

	// Nothing says which version is installed here. The browser has to start all the same.
	command := exec.Command(updater)
	command.SysProcAttr = &syscall.SysProcAttr{CmdLine: `"` + updater + `" start --single-argument a  "b" c`}
	if text, err := command.CombinedOutput(); err != nil {
		t.Errorf("%v: %s", err, text)
	}
	var started []byte
	for range 50 {
		if started, _ = os.ReadFile(filepath.Join(application, "started")); len(started) > 0 {
			break
		}
		time.Sleep(100 * time.Millisecond)
	}
	if !strings.HasSuffix(string(started), ` --single-argument a  "b" c`+"\n1") {
		t.Errorf("started: %q", started)
	}
	if text, _ := os.ReadFile(filepath.Join(root, "Updater", "state", "log.txt")); !strings.Contains(string(text), "not installed") {
		t.Errorf("log: %q", text)
	}
	run(source, "--unregister")
	if _, err := os.Stat(filepath.Dir(updater)); err == nil {
		t.Error("the updater is still there")
	}
}
