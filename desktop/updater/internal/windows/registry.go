//go:build windows

// Package windows has the few calls of Windows that Go's standard library lacks.
package windows

import (
	"os"
	"path/filepath"
	"syscall"
	"unsafe"
)

// System loads a library from Windows' own folder only, never from the folder of a program.
func System(name string) *syscall.LazyDLL {
	return syscall.NewLazyDLL(filepath.Join(Folder(), name))
}

// Folder is Windows' folder for programs and libraries.
func Folder() string {
	buffer := make([]uint16, syscall.MAX_PATH)
	length, _, _ := getSystemDirectory.Call(uintptr(unsafe.Pointer(&buffer[0])), uintptr(len(buffer)))
	if length == 0 || int(length) >= len(buffer) {
		return filepath.Join(os.Getenv("SystemRoot"), "System32")
	}
	return syscall.UTF16ToString(buffer)
}

var (
	// Windows always takes kernel32.dll from its own folder.
	getSystemDirectory = syscall.NewLazyDLL("kernel32.dll").NewProc("GetSystemDirectoryW")
	advapi             = System("advapi32.dll")
	regGetValue        = advapi.NewProc("RegGetValueW")
	regSetKeyValue     = advapi.NewProc("RegSetKeyValueW")
	regDeleteKeyValue  = advapi.NewProc("RegDeleteKeyValueW")
	regDeleteTree      = advapi.NewProc("RegDeleteTreeW")
)

const (
	notFound = syscall.Errno(2)
	// onlyText accepts REG_SZ, and REG_EXPAND_SZ without replacing anything in it.
	onlyText = 0x2 | 0x4 | 0x10000000
)

func text(value string) uintptr {
	pointer, err := syscall.UTF16PtrFromString(value)
	if err != nil {
		pointer = new(uint16)
	}
	return uintptr(unsafe.Pointer(pointer))
}

func result(code uintptr) error {
	if code != 0 {
		return syscall.Errno(code)
	}
	return nil
}

// Value reads a text from the registry. It is empty if there is none.
func Value(root syscall.Handle, key, name string) (string, error) {
	buffer := make([]uint16, 32<<10)
	size := uint32(len(buffer) * 2)
	code, _, _ := regGetValue.Call(uintptr(root), text(key), text(name), onlyText, 0,
		uintptr(unsafe.Pointer(&buffer[0])), uintptr(unsafe.Pointer(&size)))
	if syscall.Errno(code) == notFound {
		return "", nil
	}
	if err := result(code); err != nil {
		return "", err
	}
	return syscall.UTF16ToString(buffer), nil
}

// SetValue writes a text for the current user.
func SetValue(key, name, value string) error {
	data, err := syscall.UTF16FromString(value)
	if err != nil {
		return err
	}
	code, _, _ := regSetKeyValue.Call(uintptr(syscall.HKEY_CURRENT_USER), text(key), text(name),
		syscall.REG_SZ, uintptr(unsafe.Pointer(&data[0])), uintptr(len(data)*2))
	return result(code)
}

// DeleteValue removes a value of the current user.
func DeleteValue(key, name string) error {
	code, _, _ := regDeleteKeyValue.Call(uintptr(syscall.HKEY_CURRENT_USER), text(key), text(name))
	if syscall.Errno(code) == notFound {
		return nil
	}
	return result(code)
}

// DeleteKey removes a key of the current user with everything in it.
func DeleteKey(key string) error {
	code, _, _ := regDeleteTree.Call(uintptr(syscall.HKEY_CURRENT_USER), text(key))
	if syscall.Errno(code) == notFound {
		return nil
	}
	return result(code)
}
