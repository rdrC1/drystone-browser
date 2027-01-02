package fetch

import (
	"net/url"
	"testing"
)

func TestChooseProxy(t *testing.T) {
	for _, test := range []struct{ proxies, exceptions, want string }{
		{"", "", ""},
		{"a:80", "", "http://a:80"},
		{"http=a:80;https=b:81", "", "http://b:81"},
		{"http=a:80", "", ""},
		{"http=a:80;socks=c:1080", "", "socks5://c:1080"},
		{"HTTPS=https://b:81/", "", "https://b:81"},
		{"a:80 b:81", "", "http://a:80"},
		{"a:80", "<local>;*.example.org", "http://a:80"},
		{"a:80", "*.GitHub.com", ""},
		{"a:80", "https://objects.github.com", ""},
		{"a:80", "github.com", "http://a:80"},
	} {
		target, _ := url.Parse("https://objects.github.com/x")
		got := ""
		if proxy := chooseProxy(target, test.proxies, test.exceptions); proxy != nil {
			got = proxy.String()
		}
		if got != test.want {
			t.Errorf("%+v: %q", test, got)
		}
	}
	if local, _ := url.Parse("http://server/x"); chooseProxy(local, "a:80", "<local>") != nil {
		t.Error("<local> does not work")
	}
}
