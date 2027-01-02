package state

import (
	"errors"
	"syscall"
	"time"
)

// ErrLocked means that another process of ours is at it.
var ErrLocked = errors.New("another process is already at it")

const sharingViolation = syscall.Errno(32)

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
