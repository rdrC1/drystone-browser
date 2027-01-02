//go:build windows

package windows

import (
	"runtime"
	"strings"
	"syscall"
	"testing"
)

const key = `Software\DrystoneTestRegistry`

func TestRegistry(t *testing.T) {
	defer DeleteKey(key)
	stop := make(chan bool)
	defer close(stop)
	go func() { // Memory that nobody holds is gone at once.
		for {
			select {
			case <-stop:
				return
			default:
				runtime.GC()
			}
		}
	}()
	for range 300 {
		want := strings.Repeat("ő", 100)
		if err := SetValue(key, "name", want); err != nil {
			t.Fatal(err)
		}
		if got, err := Value(syscall.HKEY_CURRENT_USER, key, "name"); got != want || err != nil {
			t.Fatalf("%q, %v", got, err)
		}
	}
	if err := DeleteValue(key, "name"); err != nil {
		t.Error(err)
	}
	if got, err := Value(syscall.HKEY_CURRENT_USER, key, "name"); got != "" || err != nil {
		t.Errorf("%q, %v", got, err)
	}
}

func TestRefusesEmptyKeys(t *testing.T) {
	for _, wrong := range []string{"", `\`, "a\x00b"} {
		// Not with DeleteKey itself: if this failed, it would delete everything.
		if checkKey(wrong) == nil || SetValue(wrong, "DrystoneTest", "x") == nil {
			t.Errorf("%q was accepted", wrong)
		}
	}
}
