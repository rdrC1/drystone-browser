package main

import (
	"archive/tar"
	"bytes"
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
