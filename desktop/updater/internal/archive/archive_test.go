package archive

import (
	"archive/tar"
	"bytes"
	"os"
	"path/filepath"
	"runtime"
	"testing"

	"github.com/ulikunitz/xz"
)

type entry struct {
	name, content string
	kind          byte
	mode          int64
}

func pack(t *testing.T, entries []entry) []byte {
	t.Helper()
	var data bytes.Buffer
	packer, _ := xz.NewWriter(&data)
	archive := tar.NewWriter(packer)
	for _, e := range entries {
		header := &tar.Header{Name: e.name, Typeflag: e.kind, Mode: e.mode, Size: int64(len(e.content))}
		if e.kind == tar.TypeSymlink || e.kind == tar.TypeLink {
			header.Linkname, header.Size = e.content, 0
		}
		if err := archive.WriteHeader(header); err != nil {
			t.Fatal(err)
		}
		if header.Size > 0 {
			archive.Write([]byte(e.content))
		}
	}
	archive.Close()
	packer.Close()
	return data.Bytes()
}

func unpack(t *testing.T, data []byte, limit int64) (string, error) {
	t.Helper()
	folder := t.TempDir()
	file := filepath.Join(folder, "a.tar.xz")
	os.WriteFile(file, data, 0o600)
	return folder, Unpack(file, filepath.Join(folder, "in/../out"), limit)
}

func TestGood(t *testing.T) {
	data := pack(t, []entry{{"top/", "", tar.TypeDir, 0o755}, {"top/program", "hello", tar.TypeReg, 0o4777},
		{"top/a/b/text", "there", tar.TypeReg, 0o666}})
	folder, err := unpack(t, data, 10)
	if err != nil {
		t.Fatal(err)
	}
	if hello, err := os.ReadFile(filepath.Join(folder, "out/program")); string(hello) != "hello" {
		t.Error("content", string(hello), err)
	}
	if runtime.GOOS == "windows" {
		return // It has no such permissions.
	}
	program, err := os.Stat(filepath.Join(folder, "out/program"))
	if err != nil || program.Mode() != 0o755 {
		t.Error("program", program.Mode(), err)
	}
	text, _ := os.Stat(filepath.Join(folder, "out/a/b/text"))
	if text.Mode() != 0o644 {
		t.Error("text", text.Mode())
	}
}

func TestBad(t *testing.T) {
	file := entry{"top/a", "x", tar.TypeReg, 0o644}
	for name, entries := range map[string][]entry{
		"leads out":     {file, {"top/../../evil", "x", tar.TypeReg, 0o644}},
		"absolute":      {{"/evil", "x", tar.TypeReg, 0o644}},
		"second folder": {file, {"evil/a", "x", tar.TypeReg, 0o644}},
		"no folder":     {{"evil", "x", tar.TypeReg, 0o644}},
		"link":          {file, {"top/evil", "/etc/passwd", tar.TypeSymlink, 0o777}},
		"hard link":     {file, {"top/evil", "top/a", tar.TypeLink, 0o644}},
		"device":        {file, {"top/evil", "", tar.TypeChar, 0o644}},
		"twice":         {file, file},
		"empty":         {},
		"too much":      {{"top/a", string(make([]byte, 5<<20)), tar.TypeReg, 0o644}},
	} {
		folder, err := unpack(t, pack(t, entries), 100)
		if err == nil {
			t.Errorf("accepted: %s", name)
		}
		if _, err := os.Lstat(filepath.Join(folder, "evil")); err == nil {
			t.Errorf("%s: wrote outside", name)
		}
	}
	data := pack(t, []entry{file})
	if _, err := unpack(t, data[:len(data)-20], 100); err == nil {
		t.Error("accepted a cut archive")
	}
}
