package profile

import (
	"os"
	"os/exec"
	"path/filepath"
	"testing"
)

// database makes one with Python, so that the reader is tested against SQLite itself.
func database(t *testing.T, path string, tables, version, compatible string) {
	t.Helper()
	os.MkdirAll(filepath.Dir(path), 0o700)
	script := `import sqlite3, sys
c = sqlite3.connect(sys.argv[1])
for i in range(int(sys.argv[2])):
    c.execute(f"create table filler_{i} (a text, {', '.join(f'long_column_name_{n} text' for n in range(80))})")
c.execute("create table meta (key longvarchar not null unique primary key, value longvarchar)")
for i in range(int(sys.argv[2])):
    c.execute("insert into meta values (?, ?)", (f"k{i}", "x" * 300))
c.execute("insert into meta values ('version', ?)", (sys.argv[3],))
c.execute("insert into meta values ('last_compatible_version', ?)", (sys.argv[4],))
c.commit()`
	if text, err := exec.Command("python3", "-c", script, path, tables, version, compatible).CombinedOutput(); err != nil {
		t.Fatalf("%v: %s", err, text)
	}
}

func TestFormat(t *testing.T) {
	for _, tables := range []string{"0", "3", "200"} {
		path := filepath.Join(t.TempDir(), "db")
		database(t, path, tables, "163", "162")
		if version, compatible, err := format(path); version != 163 || compatible != 162 || err != nil {
			t.Errorf("%s tables: %d, %d, %v", tables, version, compatible, err)
		}
	}
}

func TestFormatOfDamagedFiles(t *testing.T) {
	path := filepath.Join(t.TempDir(), "db")
	database(t, path, "3", "163", "162")
	good, _ := os.ReadFile(path)
	// Any answer is fine, but it must come back with one.
	for i := 0; i < len(good); i += 7 {
		bad := append([]byte{}, good...)
		bad[i] ^= 0xff
		os.WriteFile(path, bad, 0o600)
		format(path)
	}
	for _, length := range []int{0, 15, 99, 100, 5000} {
		os.WriteFile(path, good[:length], 0o600)
		if _, _, err := format(path); err == nil {
			t.Errorf("no error with %d bytes", length)
		}
	}
}

func TestRestore(t *testing.T) {
	data, copies := t.TempDir(), filepath.Join(t.TempDir(), "copies")
	web, login := filepath.Join(data, "Default/Web Data"), filepath.Join(data, "Profile 1/Login Data")
	database(t, web, "1", "161", "160")
	database(t, login, "1", "43", "40")
	before, _ := os.ReadFile(web)
	if err := Save(data, copies); err != nil {
		t.Fatal(err)
	}
	os.Remove(web)
	os.Remove(login)
	database(t, web, "2", "163", "162")
	database(t, login, "2", "44", "43")
	os.WriteFile(web+"-journal", []byte("belongs to the newer one"), 0o600)
	// A second start must not replace the copy.
	if err := Save(data, copies); err != nil {
		t.Fatal(err)
	}
	newer, _ := os.ReadFile(login)
	restored, err := Restore(data, copies)
	if err != nil || len(restored) != 1 || restored[0] != filepath.FromSlash("Default/Web Data") {
		t.Fatal(restored, err)
	}
	if after, _ := os.ReadFile(web); string(after) != string(before) {
		t.Error("not the old content")
	}
	if after, _ := os.ReadFile(login); string(after) != string(newer) {
		t.Error("a usable database was replaced")
	}
	if _, err := os.Stat(web + "-journal"); err == nil {
		t.Error("the journal is still there")
	}
}
