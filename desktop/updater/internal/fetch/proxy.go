package fetch

import (
	"net/url"
	"path"
	"strings"
)

// chooseProxy reads proxies as Windows writes them, such as "http=a:80;https=b:81" or "a:80", and the
// exceptions, such as "*.example.org;<local>". It returns nil for a direct connection.
func chooseProxy(target *url.URL, proxies, exceptions string) *url.URL {
	split := func(text string) []string {
		return strings.FieldsFunc(text, func(r rune) bool { return r == ';' || r == ' ' || r == '\t' || r == ',' })
	}
	host := strings.ToLower(target.Hostname())
	for _, exception := range split(strings.ToLower(exceptions)) {
		if exception == "<local>" && !strings.Contains(host, ".") {
			return nil
		}
		if _, rest, ok := strings.Cut(exception, "://"); ok {
			exception = rest
		}
		if match, _ := path.Match(exception, host); match {
			return nil
		}
	}
	var fallback *url.URL
	for _, proxy := range split(proxies) {
		kind, address, named := strings.Cut(proxy, "=")
		if !named {
			kind, address = target.Scheme, proxy
		}
		scheme := "http"
		if before, after, ok := strings.Cut(address, "://"); ok {
			scheme, address = strings.ToLower(before), after
		}
		switch strings.ToLower(kind) {
		case target.Scheme:
			return &url.URL{Scheme: scheme, Host: strings.TrimSuffix(address, "/")}
		case "socks":
			if fallback == nil {
				fallback = &url.URL{Scheme: "socks5", Host: strings.TrimSuffix(address, "/")}
			}
		}
	}
	return fallback
}
