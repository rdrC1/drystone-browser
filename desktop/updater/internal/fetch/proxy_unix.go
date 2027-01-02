//go:build unix

package fetch

import "net/http"

var proxy = http.ProxyFromEnvironment
