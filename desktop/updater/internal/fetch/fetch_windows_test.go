package fetch

import (
	"net/http"
	"net/http/httptest"
	"os"
	"os/exec"
	"strings"
	"testing"
)

// Changes the settings of the user, so it only runs on a machine that is thrown away.
func TestSystemProxy(t *testing.T) {
	if os.Getenv("CI") == "" {
		t.Skip("only on GitHub")
	}
	for _, name := range []string{"HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY"} {
		t.Setenv(name, "")
	}
	const settings = `HKCU\Software\Microsoft\Windows\CurrentVersion\Internet Settings`
	set := func(name, kind, value string) {
		t.Helper()
		if text, err := exec.Command("reg", "add", settings, "/f", "/v", name, "/t", kind, "/d", value).CombinedOutput(); err != nil {
			t.Fatalf("%v: %s", err, text)
		}
	}
	remove := func(name string) { exec.Command("reg", "delete", settings, "/f", "/v", name).Run() }
	defer func() {
		set("ProxyEnable", "REG_DWORD", "0")
		for _, name := range []string{"ProxyServer", "ProxyOverride", "AutoConfigURL"} {
			remove(name)
		}
	}()
	expect := func(address, want string) {
		t.Helper()
		request, _ := http.NewRequest("GET", address, nil)
		found, err := proxy(request)
		got := ""
		if found != nil {
			got = found.String()
		}
		if got != want || err != nil {
			t.Errorf("%s: %q, %v", address, got, err)
		}
	}
	remove("AutoConfigURL")
	set("ProxyEnable", "REG_DWORD", "0")
	expect("https://github.com/", "")
	set("ProxyEnable", "REG_DWORD", "1")
	set("ProxyServer", "REG_SZ", "http=a:80;https=b:81")
	set("ProxyOverride", "REG_SZ", "*.example.org;<local>")
	expect("https://github.com/", "http://b:81")
	expect("https://www.example.org/", "")

	server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, _ *http.Request) {
		w.Header().Set("Content-Type", "application/x-ns-proxy-autoconfig")
		w.Write([]byte(`function FindProxyForURL(url, host) { return host == "github.com" ? "PROXY c:82" : "DIRECT"; }`))
	}))
	defer server.Close()
	set("AutoConfigURL", "REG_SZ", strings.Replace(server.URL, "127.0.0.1", "localhost", 1)+"/proxy.pac")
	expect("https://github.com/", "http://c:82")
	expect("https://www.example.net/", "")
}
