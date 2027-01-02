// Package profile keeps the user's data usable when a new version of the browser has to be undone.
//
// A new main version may change its databases so that an older browser deletes them: going back from
// Chromium 160 to 159 would lose saved addresses, payment cards and search engines. So they are
// copied before a new version starts for the first time, and only a database that the older browser
// can't use any more is put back.
package profile

import (
	"errors"
	"io"
	"io/fs"
	"os"
	"path/filepath"

	"drystone/updater/internal/state"
)

var databases = []string{"Web Data", "Login Data", "Login Data For Account", "History", "Cookies",
	"Network/Cookies"}

// origin is the file in a copy that names the folder it came from.
const origin = "folder"

// Folder returns the folder that a copy was made of.
func Folder(copies string) (string, error) {
	name, err := os.ReadFile(filepath.Join(copies, origin))
	return string(name), err
}

// Save copies the databases of all profiles in the folder, unless there is a copy already: the new
// version may have changed them since.
func Save(data, copies string) error {
	if _, err := os.Stat(copies); err == nil {
		return nil
	}
	part := copies + ".part"
	if err := os.RemoveAll(part); err != nil {
		return err
	}
	if err := os.MkdirAll(part, 0o700); err != nil {
		return err
	}
	if err := os.WriteFile(filepath.Join(part, origin), []byte(data), 0o600); err != nil {
		return err
	}
	found, err := find(data)
	if err != nil {
		return err
	}
	for _, name := range found {
		target := filepath.Join(part, name)
		err := os.MkdirAll(filepath.Dir(target), 0o700)
		if err == nil {
			err = copyFile(filepath.Join(data, name), target)
		}
		// The rest of an unfinished change, which the browser takes back at its next start.
		if journal := copyFile(filepath.Join(data, name+"-journal"), target+"-journal"); err == nil && !errors.Is(journal, fs.ErrNotExist) {
			err = journal
		}
		if err != nil {
			os.RemoveAll(part)
			return err
		}
	}
	return state.Rename(part, copies)
}

// Restore puts back what an older browser would delete, and returns the names.
func Restore(data, copies string) (restored []string, err error) {
	found, err := find(copies)
	if err != nil {
		return nil, err
	}
	for _, name := range found {
		version, _, broken := format(filepath.Join(copies, name))
		if broken != nil {
			continue
		}
		file := filepath.Join(data, name)
		if _, compatible, err := format(file); err == nil && compatible <= version {
			continue
		}
		// First the old journal, which belongs to the other content.
		problem := errors.Join(remove(file+"-journal"), remove(file+"-wal"), remove(file+"-shm"))
		if problem == nil {
			problem = replace(filepath.Join(copies, name), file)
		}
		if problem == nil {
			if journal := replace(filepath.Join(copies, name+"-journal"), file+"-journal"); !errors.Is(journal, fs.ErrNotExist) {
				problem = journal
			}
		}
		err = errors.Join(err, problem)
		if problem == nil {
			restored = append(restored, name)
		}
	}
	return restored, err
}

// find returns the databases of all profiles, relative to the folder.
func find(folder string) (names []string, err error) {
	profiles, err := os.ReadDir(folder)
	if errors.Is(err, fs.ErrNotExist) {
		return nil, nil
	}
	for _, profile := range profiles {
		for _, database := range databases {
			name := filepath.Join(profile.Name(), filepath.FromSlash(database))
			if info, err := os.Lstat(filepath.Join(folder, name)); err == nil && info.Mode().IsRegular() {
				names = append(names, name)
			}
		}
	}
	return names, err
}

func remove(path string) error {
	if err := state.Remove(path); !errors.Is(err, fs.ErrNotExist) {
		return err
	}
	return nil
}

func replace(source, target string) error {
	part := target + ".drystone-part"
	if err := copyFile(source, part); err != nil {
		os.Remove(part)
		return err
	}
	return state.Rename(part, target)
}

func copyFile(source, target string) error {
	from, err := os.Open(source)
	if err != nil {
		return err
	}
	defer from.Close()
	to, err := os.OpenFile(target, os.O_CREATE|os.O_TRUNC|os.O_WRONLY, 0o600)
	if err != nil {
		return err
	}
	_, err = io.Copy(to, from)
	return errors.Join(err, to.Sync(), to.Close())
}
