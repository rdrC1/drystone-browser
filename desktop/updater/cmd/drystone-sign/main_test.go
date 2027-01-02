package main

import (
	"archive/tar"
	"bytes"
	"os"
	"path/filepath"
	"strings"
	"testing"

	"github.com/ulikunitz/xz"
)

func TestContent(t *testing.T) {
	const right = "drystone-159.0.8154.11300-linux-x64"
	for names, good := range map[string]bool{
		right + "/a " + right + "/b/c":              true,
		"drystone-159.0.8154.11200-linux-x64/a":     false,
		"drystone-159.0.8154.11300-windows-x64/a":   false,
		right + "/a other/b":                        false,
		"drystone-159.0.8154.11300-linux-x64-old/a": false,
		"": false,
	} {
		var data bytes.Buffer
		packer, _ := xz.NewWriter(&data)
		archive := tar.NewWriter(packer)
		for _, name := range strings.Fields(names) {
			archive.WriteHeader(&tar.Header{Name: name, Typeflag: tar.TypeReg, Size: 3})
			archive.Write([]byte("abc"))
		}
		archive.Close()
		packer.Close()
		total, err := content(bytes.NewReader(data.Bytes()), right)
		if (err == nil) != good || good && total != 6 {
			t.Errorf("%q: %d, %v", names, total, err)
		}
	}
}

func TestNames(t *testing.T) {
	path := filepath.Join(t.TempDir(), "x.exe")
	os.WriteFile(path, []byte("MZ\x00\x001\x005\x009\x00.\x000\x00.\x001\x00.\x001\x000\x000\x00\x00\x00"), 0o600)
	if err := names(path, "159.0.1.100"); err != nil {
		t.Error(err)
	}
	for _, wrong := range []string{"159.0.1.10", "59.0.1.100", "159.0.1.101"} {
		if names(path, wrong) == nil {
			t.Errorf("%s was accepted", wrong)
		}
	}
}
