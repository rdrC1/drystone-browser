package manifest

import (
	"crypto/ed25519"
	"encoding/base64"
	"reflect"
	"strings"
	"testing"
	"time"
)

func key(seed byte) (string, ed25519.PrivateKey) {
	private := ed25519.NewKeyFromSeed([]byte(strings.Repeat(string(rune(seed)), 32)))
	return base64.StdEncoding.EncodeToString(private.Public().(ed25519.PublicKey)), private
}

func example() Update {
	return Update{Platform: "linux-x64", Version: "159.0.8154.11300", Tag: "linux-159.0.8154.113",
		File: "a.tar.xz", Size: 5, SHA256: strings.Repeat("0a", 32), Unpacked: 9, Issued: time.Unix(1, 0)}
}

func TestOpen(t *testing.T) {
	first, one := key(1)
	spare, two := key(2)
	_, stranger := key(3)
	for name, test := range map[string]struct {
		signers []ed25519.PrivateKey
		keys    []string
		good    bool
	}{
		"first key":            {[]ed25519.PrivateKey{one}, []string{first, spare}, true},
		"spare key":            {[]ed25519.PrivateKey{two}, []string{first, spare}, true},
		"one of two is known":  {[]ed25519.PrivateKey{stranger, two}, []string{first, spare}, true},
		"stranger":             {[]ed25519.PrivateKey{stranger}, []string{first, spare}, false},
		"nobody":               {nil, []string{first, spare}, false},
		"no key built in":      {[]ed25519.PrivateKey{one}, nil, false},
		"empty and broken key": {[]ed25519.PrivateKey{one}, []string{"", "AAAA", "?"}, false},
	} {
		data, err := Seal(example(), test.signers...)
		if err != nil {
			t.Fatal(err)
		}
		if update, err := Open(data, test.keys, "linux-x64"); (err == nil) != test.good || (test.good && update.Size != 5) {
			t.Errorf("%s: %v", name, err)
		}
		if _, err := Open(data, test.keys, "windows-x64"); err == nil {
			t.Errorf("%s: accepted for another system", name)
		}
	}
}

func TestEveryChangedCharacterIsRefused(t *testing.T) {
	public, private := key(1)
	data, _ := Seal(example(), private)
	good, _ := Open(data, []string{public}, "linux-x64")
	for i := range data {
		for _, mask := range []byte{1, 2, 4, 32} {
			bad := append([]byte{}, data...)
			bad[i] ^= mask
			// JSON reads some changes as the same, such as another case in a name.
			if update, err := Open(bad, []string{public}, "linux-x64"); err == nil && !reflect.DeepEqual(update, good) {
				t.Fatalf("accepted a change of character %d", i)
			}
		}
	}
}

func TestImpossibleContent(t *testing.T) {
	_, private := key(1)
	for name, change := range map[string]func(*Update){
		"path as version":   func(u *Update) { u.Version = "../../x" },
		"three numbers":     func(u *Update) { u.Version = "159.0.8154" },
		"path as file":      func(u *Update) { u.File = "../a" },
		"hidden file":       func(u *Update) { u.File = ".a" },
		"address in tag":    func(u *Update) { u.Tag = "a/../../b" },
		"no checksum":       func(u *Update) { u.SHA256 = "" },
		"negative size":     func(u *Update) { u.Size = -1 },
		"endless unpacking": func(u *Update) { u.Unpacked = 1 << 50 },
		"no date":           func(u *Update) { u.Issued = time.Time{} },
	} {
		update := example()
		change(&update)
		if _, err := Seal(update, private); err == nil {
			t.Errorf("accepted: %s", name)
		}
	}
}

func TestCompare(t *testing.T) {
	order := []string{"", "99.0.0.0", "159.0.8154.11200", "159.0.8154.11201", "159.0.8154.11300", "160.0.1.0"}
	for i := range order {
		for j := range order {
			if got := Compare(order[i], order[j]); (got < 0) != (i < j) || (got > 0) != (i > j) {
				t.Errorf("%q and %q: %d", order[i], order[j], got)
			}
		}
	}
}
