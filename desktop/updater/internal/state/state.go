// Package state keeps small files that survive a crash, and locks between our processes.
package state

import (
	"encoding/json"
	"errors"
	"io/fs"
	"os"
	"path/filepath"
	"time"
)

// Updates is what the updater remembers. Only the updater writes it. The browser may read it.
type Updates struct {
	// Newest is the highest version that each key ever announced. Whoever steals one key can announce
	// an enormous version and so stop all updates with that key, but not those with the other.
	Newest map[string]string `json:"newest,omitempty"`
	// Issued is the date of that announcement. An old one means that updates stopped.
	Issued    time.Time `json:"issued,omitzero"`
	LastCheck time.Time `json:"lastCheck,omitzero"`
	NextCheck time.Time `json:"nextCheck,omitzero"`
	Problem   string    `json:"problem,omitempty"`
}

// Versions tells which version starts. The launcher and the updater write it.
type Versions struct {
	Previous string `json:"previous,omitempty"`
	// Unproven has been switched to, but has not run for a while yet.
	Unproven string `json:"unproven,omitempty"`
	Crashes  int    `json:"crashes,omitempty"`
	// Broken versions are never installed again. Only a newer one helps.
	Broken []string `json:"broken,omitempty"`
}

// Load reads a file into the value. A missing or damaged file leaves it empty.
func Load(path string, into any) error {
	data, err := os.ReadFile(path)
	if errors.Is(err, fs.ErrNotExist) {
		return nil
	}
	if err != nil {
		return err
	}
	if json.Unmarshal(data, into) != nil {
		os.Rename(path, path+".damaged")
	}
	return nil
}

// Save replaces the file in one step.
func Save(path string, value any) error {
	data, err := json.MarshalIndent(value, "", "  ")
	if err != nil {
		return err
	}
	return WriteFile(path, append(data, '\n'), 0o600)
}

// WriteFile replaces a file in one step, so that a crash leaves the old or the new one.
func WriteFile(path string, data []byte, mode fs.FileMode) error {
	file, err := os.CreateTemp(filepath.Dir(path), ".new-*")
	if err != nil {
		return err
	}
	defer os.Remove(file.Name())
	_, err = file.Write(data)
	err = errors.Join(err, file.Chmod(mode), file.Sync(), file.Close())
	if err != nil {
		return err
	}
	return os.Rename(file.Name(), path)
}
