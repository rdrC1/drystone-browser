package fetch

import (
	"context"
	"crypto/sha256"
	"encoding/hex"
	"fmt"
	"net/http"
	"net/http/httptest"
	"os"
	"path/filepath"
	"strings"
	"testing"
	"time"
)

func TestUnencryptedIsRefused(t *testing.T) {
	plain := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, _ *http.Request) { fmt.Fprint(w, "x") }))
	defer plain.Close()
	secure := httptest.NewTLSServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		if r.URL.Path == "/good" {
			fmt.Fprint(w, "x")
			return
		}
		http.Redirect(w, r, plain.URL, http.StatusFound)
	}))
	defer secure.Close()
	before := client.Transport
	client.Transport = secure.Client().Transport
	defer func() { client.Transport = before }()
	for address, good := range map[string]bool{secure.URL + "/good": true, secure.URL + "/away": false, plain.URL: false} {
		if _, err := Small(context.Background(), address, 10); (err == nil) != good {
			t.Errorf("%s: %v", address, err)
		}
	}
	// The same server with a certificate that nobody vouches for.
	client.Transport = before
	if _, err := Small(context.Background(), secure.URL+"/good", 10); err == nil || !strings.Contains(err.Error(), "certificate") {
		t.Errorf("unknown certificate: %v", err)
	}
}

func TestDownload(t *testing.T) {
	content := strings.Repeat("0123456789", 1000)
	sum := sha256.Sum256([]byte(content))
	want := hex.EncodeToString(sum[:])
	mode := ""
	server := httptest.NewTLSServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		switch mode {
		case "ignores ranges":
			fmt.Fprint(w, content)
		case "wrong range":
			w.Header().Set("Content-Range", "bytes 0-9999/10000")
			w.WriteHeader(http.StatusPartialContent)
			fmt.Fprint(w, content)
		case "endless":
			for {
				if _, err := fmt.Fprint(w, content); err != nil {
					return
				}
			}
		case "missing":
			http.NotFound(w, r)
		default:
			http.ServeContent(w, r, "", time.Time{}, strings.NewReader(content))
		}
	}))
	defer server.Close()
	before := client.Transport
	client.Transport = server.Client().Transport
	defer func() { client.Transport = before }()
	for _, test := range []struct {
		mode, have string
		good, left bool
	}{
		{"", "", true, true}, {"", content[:77], true, true}, {"", content, true, true},
		{"", content + "more", true, true}, {"", "wrong" + content[5:77], false, false},
		{"ignores ranges", content[:77], true, true}, {"wrong range", content[:77], false, true},
		{"endless", "", false, false}, {"missing", content[:77], false, true},
	} {
		mode = test.mode
		path := filepath.Join(t.TempDir(), "file")
		os.WriteFile(path, []byte(test.have), 0o600)
		err := File(context.Background(), server.URL, path, int64(len(content)), want)
		_, missing := os.Stat(path)
		if (err == nil) != test.good || (missing == nil) != test.left {
			t.Errorf("%q with %d bytes: %v, file %v", test.mode, len(test.have), err, missing)
		}
	}
}
