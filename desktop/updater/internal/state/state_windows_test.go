package state

import (
	"os"
	"path/filepath"
	"syscall"
	"testing"
	"time"
)

// A virus scanner opens new files for a moment, and nobody can move or delete them meanwhile.
func TestFilesInUse(t *testing.T) {
	for name, change := range map[string]func(string) error{
		"rename": func(path string) error { return Rename(path, path+"-moved") },
		"remove": Remove,
	} {
		path := filepath.Join(t.TempDir(), "file")
		os.WriteFile(path, nil, 0o600)
		text, _ := syscall.UTF16PtrFromString(path)
		file, err := syscall.CreateFile(text, syscall.GENERIC_READ, syscall.FILE_SHARE_READ, nil,
			syscall.OPEN_EXISTING, 0, 0)
		if err != nil {
			t.Fatal(err)
		}
		time.AfterFunc(2*time.Second, func() { syscall.CloseHandle(file) })
		if err := change(path); err != nil {
			t.Errorf("%s: %v", name, err)
		}
		if _, err := os.Stat(path); err == nil {
			t.Errorf("%s: still there", name)
		}
		begin := time.Now()
		if change(path) == nil || time.Since(begin) > time.Second {
			t.Errorf("%s: waits for a file that does not exist", name)
		}
	}
}
