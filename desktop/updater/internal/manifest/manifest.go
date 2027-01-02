// Package manifest reads and writes the signed description of an update.
package manifest

import (
	"bytes"
	"crypto/ed25519"
	"encoding/base64"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"regexp"
	"strconv"
	"strings"
	"time"
)

// Context is signed together with the description, so that a signature made for anything else with
// the same key is worth nothing here.
const Context = "drystone pc update v1\n"

// MaxSize is far more than a description needs.
const MaxSize = 64 << 10

const (
	maxFile     = 1 << 30
	maxUnpacked = 4 << 30
)

// Update describes one release for one system.
type Update struct {
	// Signers are the keys that signed it, as far as they are known here.
	Signers []string `json:"-"`

	Platform string    `json:"platform"`
	Version  string    `json:"version"`
	Tag      string    `json:"tag"`
	File     string    `json:"file"`
	Size     int64     `json:"size"`
	SHA256   string    `json:"sha256"`
	Unpacked int64     `json:"unpacked"`
	Issued   time.Time `json:"issued"`
}

type envelope struct {
	Update     []byte   `json:"update"`
	Signatures [][]byte `json:"signatures"`
}

var (
	versionForm = regexp.MustCompile(`^[1-9]\d{0,3}\.\d{1,5}\.\d{1,5}\.\d{1,5}$`)
	tagForm     = regexp.MustCompile(`^[a-z0-9][A-Za-z0-9.-]{0,80}$`)
	fileForm    = regexp.MustCompile(`^[A-Za-z0-9][A-Za-z0-9._-]{0,100}$`)
	sumForm     = regexp.MustCompile(`^[0-9a-f]{64}$`)
)

// ErrSignature means that no trusted key signed the description.
var ErrSignature = errors.New("the update is not signed by Drystone")

// Open returns the description if one of the keys signed it and it is meant for this system.
func Open(data []byte, keys []string, platform string) (*Update, error) {
	if len(data) > MaxSize {
		return nil, errors.New("the description of the update is too long")
	}
	var signed envelope
	if err := strict(data, &signed); err != nil {
		return nil, fmt.Errorf("the description of the update is damaged: %w", err)
	}
	signers := trusted(signed, keys)
	if len(signers) == 0 {
		return nil, ErrSignature
	}
	update := Update{Signers: signers}
	if err := strict(signed.Update, &update); err != nil {
		return nil, fmt.Errorf("the description of the update is damaged: %w", err)
	}
	if update.Platform != platform {
		return nil, fmt.Errorf("the update is for %q, not for %s", update.Platform, platform)
	}
	return &update, update.check()
}

func trusted(signed envelope, keys []string) (signers []string) {
	message := append([]byte(Context), signed.Update...)
	for _, text := range keys {
		key, err := base64.StdEncoding.DecodeString(text)
		if err != nil || len(key) != ed25519.PublicKeySize {
			continue
		}
		for _, signature := range signed.Signatures {
			if ed25519.Verify(key, message, signature) {
				signers = append(signers, text)
				break
			}
		}
	}
	return signers
}

// Seal signs a description with all keys.
func Seal(update Update, keys ...ed25519.PrivateKey) ([]byte, error) {
	if err := update.check(); err != nil {
		return nil, err
	}
	text, err := json.Marshal(update)
	if err != nil {
		return nil, err
	}
	signed := envelope{Update: text}
	for _, key := range keys {
		signed.Signatures = append(signed.Signatures, ed25519.Sign(key, append([]byte(Context), text...)))
	}
	return json.Marshal(signed)
}

func (u *Update) check() error {
	switch {
	case !versionForm.MatchString(u.Version):
		return fmt.Errorf("not a version: %q", u.Version)
	case !tagForm.MatchString(u.Tag):
		return fmt.Errorf("not a tag: %q", u.Tag)
	case !fileForm.MatchString(u.File):
		return fmt.Errorf("not a file name: %q", u.File)
	case !sumForm.MatchString(u.SHA256):
		return fmt.Errorf("not a checksum: %q", u.SHA256)
	case u.Size <= 0 || u.Size > maxFile || u.Unpacked <= 0 || u.Unpacked > maxUnpacked:
		return errors.New("the update has an impossible size")
	case u.Issued.IsZero():
		return errors.New("the update has no date")
	}
	return nil
}

// IsVersion tells whether the text has the form of a version, and nothing else such as a path.
func IsVersion(text string) bool { return versionForm.MatchString(text) }

// Compare orders versions: negative if a is older than b. Anything that is not a version is the oldest.
func Compare(a, b string) int {
	x, y := numbers(a), numbers(b)
	for i := range x {
		if x[i] != y[i] {
			return x[i] - y[i]
		}
	}
	return 0
}

func numbers(version string) (result [4]int) {
	if !IsVersion(version) {
		return
	}
	for i, part := range strings.Split(version, ".") {
		result[i], _ = strconv.Atoi(part)
	}
	return
}

func strict(data []byte, into any) error {
	decoder := json.NewDecoder(bytes.NewReader(data))
	decoder.DisallowUnknownFields()
	if err := decoder.Decode(into); err != nil {
		return err
	}
	if _, err := decoder.Token(); err != io.EOF {
		return errors.New("something follows the end")
	}
	return nil
}
