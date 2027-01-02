package fetch

import (
	"net/http"
	"net/url"

	"drystone/updater/internal/windows"
)

// proxy looks at the environment first and then at Windows' settings, which Go does not know.
func proxy(request *http.Request) (*url.URL, error) {
	found, err := http.ProxyFromEnvironment(request)
	if found != nil || err != nil {
		return found, err
	}
	proxies, exceptions := windows.Proxy(request.URL.String())
	return chooseProxy(request.URL, proxies, exceptions), nil
}
