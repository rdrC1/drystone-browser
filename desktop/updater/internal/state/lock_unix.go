//go:build unix

package state

import (
	"errors"
	"os"
	"syscall"
)

// ErrLocked means that another process of ours is at it.
var ErrLocked = errors.New("another process is already at it")

// Rename and Remove only differ on Windows.
func Rename(from, to string) error { return os.Rename(from, to) }

func Remove(path string) error { return os.Remove(path) }

// Lock takes a lock that ends with the process at the latest.
func Lock(path string, wait bool) (unlock func(), err error) {
	file, err := os.OpenFile(path, os.O_CREATE|os.O_RDWR, 0o600)
	if err != nil {
		return nil, err
	}
	how := syscall.LOCK_EX
	if !wait {
		how |= syscall.LOCK_NB
	}
	for {
		err = syscall.Flock(int(file.Fd()), how)
		if err != syscall.EINTR {
			break
		}
	}
	if err != nil {
		file.Close()
		if err == syscall.EWOULDBLOCK {
			err = ErrLocked
		}
		return nil, err
	}
	return func() { file.Close() }, nil
}
