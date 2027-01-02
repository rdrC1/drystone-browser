//go:build windows

// Package windows has the few calls of Windows that Go's standard library lacks.
package windows

import (
	"fmt"
	"os"
	"path/filepath"
	"strings"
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

// text returns a pointer, because Go only keeps memory until the end of a call if the pointer becomes a
// number within the call itself: uintptr(unsafe.Pointer(text(x))).
func text(value string) *uint16 {
	pointer, err := syscall.UTF16PtrFromString(value)
	if err != nil {
		pointer = new(uint16)
	}
	return pointer
}

// checkKey refuses what Windows would take for all settings of the user.
func checkKey(key string) error {
	if strings.Trim(key, `\`) == "" || strings.ContainsRune(key, 0) {
		return fmt.Errorf("not a key of the registry: %q", key)
	}
	return nil
}

func result(code uintptr) error {
	if code != 0 {
		return syscall.Errno(code)
	}
	return nil
}

// Value reads a text from the registry. It is empty if there is none.
func Value(root syscall.Handle, key, name string) (string, error) {
	if err := checkKey(key); err != nil {
		return "", err
	}
	buffer := make([]uint16, 32<<10)
	size := uint32(len(buffer) * 2)
	code, _, _ := regGetValue.Call(uintptr(root), uintptr(unsafe.Pointer(text(key))), uintptr(unsafe.Pointer(text(name))), onlyText, 0,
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
	if err := checkKey(key); err != nil {
		return err
	}
	data, err := syscall.UTF16FromString(value)
	if err != nil {
		return err
	}
	code, _, _ := regSetKeyValue.Call(uintptr(syscall.HKEY_CURRENT_USER), uintptr(unsafe.Pointer(text(key))), uintptr(unsafe.Pointer(text(name))),
		syscall.REG_SZ, uintptr(unsafe.Pointer(&data[0])), uintptr(len(data)*2))
	return result(code)
}

// DeleteValue removes a value of the current user.
func DeleteValue(key, name string) error {
	if err := checkKey(key); err != nil {
		return err
	}
	code, _, _ := regDeleteKeyValue.Call(uintptr(syscall.HKEY_CURRENT_USER), uintptr(unsafe.Pointer(text(key))), uintptr(unsafe.Pointer(text(name))))
	if syscall.Errno(code) == notFound {
		return nil
	}
	return result(code)
}

// DeleteKey removes a key of the current user with everything in it.
func DeleteKey(key string) error {
	if err := checkKey(key); err != nil {
		return err
	}
	code, _, _ := regDeleteTree.Call(uintptr(syscall.HKEY_CURRENT_USER), uintptr(unsafe.Pointer(text(key))))
	if syscall.Errno(code) == notFound {
		return nil
	}
	return result(code)
}
