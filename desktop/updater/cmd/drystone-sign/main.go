// Makes keys and signs descriptions of PC releases.
//
//	drystone-sign key                                    prints a new private and public key
//	drystone-sign sign <platform> <version> <tag> <file> prints the signed description
//	drystone-sign check <platform> <version> <tag> <file> <description>
//	                                                     would installed copies take this file?
//
// The private key comes from PC_SIGNING_KEY. Its public half must be one of the updater's keys.
package main

import (
	"archive/tar"
	"bytes"
	"crypto/ed25519"
	"crypto/rand"
	"crypto/sha256"
	"encoding/base64"
	"encoding/hex"
	"errors"
	"fmt"
	"io"
	"log"
	"os"
	"path/filepath"
	"strings"
	"time"

	"github.com/ulikunitz/xz"

	"drystone/updater/internal/config"
	"drystone/updater/internal/manifest"
)

func main() {
	log.SetFlags(0)
	var err error
	switch {
	case len(os.Args) == 2 && os.Args[1] == "key":
		err = newKey()
	case len(os.Args) == 6 && os.Args[1] == "sign":
		err = sign(os.Args[2], os.Args[3], os.Args[4], os.Args[5])
	case len(os.Args) == 7 && os.Args[1] == "check":
		err = check(os.Args[2], os.Args[3], os.Args[4], os.Args[5], os.Args[6])
	default:
		err = errors.New("usage: drystone-sign key | sign <platform> <version> <tag> <file>" +
			" | check <platform> <version> <tag> <file> <description>")
	}
	if err != nil {
		log.Fatal(err)
	}
}

func newKey() error {
	public, private, err := ed25519.GenerateKey(rand.Reader)
	if err == nil {
		fmt.Println("private", base64.StdEncoding.EncodeToString(private.Seed()))
		fmt.Println("public ", base64.StdEncoding.EncodeToString(public))
	}
	return err
}

func sign(platform, version, tag, path string) error {
	seed, err := base64.StdEncoding.DecodeString(strings.TrimSpace(os.Getenv("PC_SIGNING_KEY")))
	if err != nil || len(seed) != ed25519.SeedSize {
		return errors.New("PC_SIGNING_KEY is missing or damaged")
	}
	file, err := os.Open(path)
	if err != nil {
		return err
	}
	defer file.Close()
	hash := sha256.New()
	size, err := io.Copy(hash, file)
	if err != nil {
		return err
	}
	unpacked := size
	if strings.HasSuffix(path, ".tar.xz") {
		if unpacked, err = content(file, "drystone-"+version+"-"+platform); err != nil {
			return err
		}
	}
	if strings.HasSuffix(path, ".exe") {
		if err := names(path, version); err != nil {
			return err
		}
	}
	data, err := manifest.Seal(manifest.Update{
		Platform: platform, Version: version, Tag: tag, File: filepath.Base(path), Size: size,
		SHA256: hex.EncodeToString(hash.Sum(nil)), Unpacked: unpacked, Issued: time.Now().UTC().Truncate(time.Second),
	}, ed25519.NewKeyFromSeed(seed))
	if err != nil {
		return err
	}
	if _, err := manifest.Open(data, config.Keys, platform); err != nil {
		return fmt.Errorf("installed copies would refuse this: %w", err)
	}
	fmt.Println(string(data))
	return nil
}

// check needs no private key. It compares a file with its signed description.
func check(platform, version, tag, path, description string) error {
	data, err := os.ReadFile(description)
	if err != nil {
		return err
	}
	update, err := manifest.Open(data, config.Keys, platform)
	if err != nil {
		return err
	}
	file, err := os.Open(path)
	if err != nil {
		return err
	}
	defer file.Close()
	hash := sha256.New()
	size, err := io.Copy(hash, file)
	if err != nil {
		return err
	}
	if update.Version != version || update.Tag != tag || update.File != filepath.Base(path) ||
		update.Size != size || update.SHA256 != hex.EncodeToString(hash.Sum(nil)) {
		return errors.New("the description belongs to another file or release")
	}
	return nil
}

// names looks for the version in an installer for Windows, which has it in its description as UTF-16.
func names(path, version string) error {
	data, err := os.ReadFile(path)
	if err != nil {
		return err
	}
	text := []byte{0, 0}
	for _, letter := range version {
		text = append(text, byte(letter), 0)
	}
	if !bytes.Contains(data, append(text, 0, 0)) {
		return fmt.Errorf("the installer is not for %s", version)
	}
	return nil
}

// content adds up the sizes in a package. A wrong version in a signed description could stop all later
// updates, so the package has to have the same one in the name of its only top folder.
func content(file io.ReadSeeker, folder string) (total int64, err error) {
	if _, err := file.Seek(0, io.SeekStart); err != nil {
		return 0, err
	}
	unpacked, err := xz.NewReader(file)
	if err != nil {
		return 0, err
	}
	for reader := tar.NewReader(unpacked); ; {
		entry, err := reader.Next()
		if err == io.EOF {
			if total == 0 {
				return 0, errors.New("the package is empty")
			}
			return total, nil
		}
		if err != nil {
			return 0, err
		}
		if top, _, _ := strings.Cut(entry.Name, "/"); top != folder {
			return 0, fmt.Errorf("the package contains %q, not %s", top, folder)
		}
		total += entry.Size
	}
}
