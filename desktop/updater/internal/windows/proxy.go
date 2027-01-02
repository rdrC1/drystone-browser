//go:build windows

package windows

import (
	"runtime"
	"syscall"
	"unsafe"
)

var (
	winhttp         = System("winhttp.dll")
	winHTTPOpen     = winhttp.NewProc("WinHttpOpen")
	winHTTPClose    = winhttp.NewProc("WinHttpCloseHandle")
	getUserProxy    = winhttp.NewProc("WinHttpGetIEProxyConfigForCurrentUser")
	getProxyForURL  = winhttp.NewProc("WinHttpGetProxyForUrl")
	globalFree      = kernel.NewProc("GlobalFree")
	copyString      = kernel.NewProc("lstrcpynW")
	getStringLength = kernel.NewProc("lstrlenW")
)

// stringAt copies a text that Windows owns.
func stringAt(address uintptr) string {
	if address == 0 {
		return ""
	}
	length, _, _ := getStringLength.Call(address)
	buffer := make([]uint16, length+1)
	copyString.Call(uintptr(unsafe.Pointer(&buffer[0])), address, length+1)
	return syscall.UTF16ToString(buffer)
}

func take(address uintptr) string {
	value := stringAt(address)
	if address != 0 {
		globalFree.Call(address)
	}
	return value
}

// Proxy returns the proxies that the user's settings name for an address, and the exceptions. Both are
// written as in Windows' settings, and empty without a proxy.
func Proxy(address string) (proxies, exceptions string) {
	var user struct {
		detect                      int32
		script, proxies, exceptions uintptr
	}
	if ok, _, _ := getUserProxy.Call(uintptr(unsafe.Pointer(&user))); ok == 0 {
		return "", ""
	}
	script := take(user.script)
	proxies, exceptions = take(user.proxies), take(user.exceptions)
	if user.detect == 0 && script == "" {
		return proxies, exceptions
	}
	// Direct connections for the session itself, so that only the user's settings count.
	session, _, _ := winHTTPOpen.Call(uintptr(unsafe.Pointer(text("Drystone"))), 1, 0, 0, 0)
	if session == 0 {
		return proxies, exceptions
	}
	defer winHTTPClose.Call(session)
	// First what the network says, then the script, then the fixed proxy, as browsers do.
	if user.detect != 0 {
		if found, except, ok := proxyFromScript(session, address, ""); ok {
			return found, except
		}
	}
	if script != "" {
		if found, except, ok := proxyFromScript(session, address, script); ok {
			return found, except
		}
	}
	return proxies, exceptions
}

func proxyFromScript(session uintptr, address, script string) (proxies, exceptions string, ok bool) {
	var options struct {
		flags, detect  uint32
		script         *uint16
		reserved       uintptr
		reserved2      uint32
		logonIfRefused int32
	}
	if script == "" {
		options.flags, options.detect = 1, 1|2 // By DHCP and DNS.
	} else {
		options.flags, options.script = 2, text(script)
	}
	var found struct {
		access              uint32
		proxies, exceptions uintptr
	}
	worked, _, _ := getProxyForURL.Call(session, uintptr(unsafe.Pointer(text(address))), uintptr(unsafe.Pointer(&options)), uintptr(unsafe.Pointer(&found)))
	runtime.KeepAlive(&options) // And with it the address of the script.
	if worked == 0 {
		return "", "", false
	}
	return take(found.proxies), take(found.exceptions), true
}
