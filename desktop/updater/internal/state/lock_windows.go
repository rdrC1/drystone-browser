package state

import (
	"errors"
	"os"
	"syscall"
	"time"
)

// ErrLocked means that another process of ours is at it.
var ErrLocked = errors.New("another process is already at it")

const sharingViolation = syscall.Errno(32)

// patiently tries again while somebody has the file open, such as a virus scanner that looks at every
// new program.
func patiently(change func() error) error {
	for i := 0; ; i++ {
		err := change()
		inUse := errors.Is(err, sharingViolation) || errors.Is(err, syscall.ERROR_ACCESS_DENIED)
		if !inUse || i == 100 {
			return err
		}
		time.Sleep(50 * time.Millisecond)
	}
}

// Rename and Remove wait for up to 5 seconds, because Windows leaves files alone that are in use.
func Rename(from, to string) error { return patiently(func() error { return os.Rename(from, to) }) }

func Remove(path string) error { return patiently(func() error { return os.Remove(path) }) }

// Lock takes a lock that ends with the process at the latest: a file that nobody else can open.
func Lock(path string, wait bool) (unlock func(), err error) {
	name, err := syscall.UTF16PtrFromString(path)
	if err != nil {
		return nil, err
	}
	for {
		handle, err := syscall.CreateFile(name, syscall.GENERIC_WRITE, 0, nil,
			syscall.OPEN_ALWAYS, syscall.FILE_ATTRIBUTE_NORMAL, 0)
		if err == nil {
			return func() { syscall.CloseHandle(handle) }, nil
		}
		if err != sharingViolation {
			return nil, err
		}
		if !wait {
			return nil, ErrLocked
		}
		time.Sleep(50 * time.Millisecond)
	}
}
