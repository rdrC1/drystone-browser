package main

import (
	"io"
	"log"
	"os"
	"path/filepath"
	"strings"

	"drystone/updater/internal/engine"
	"drystone/updater/internal/windows"
)

// prepare handles what only Windows has. This program has no window and nobody sees what it prints, so
// it also writes problems to a file.
func prepare() {
	name := filepath.Join(install().Root, "state", "log.txt")
	if info, err := os.Stat(name); err == nil && info.Size() > 100<<10 {
		os.Rename(name, name+".old")
	}
	if file, err := os.OpenFile(name, os.O_APPEND|os.O_CREATE|os.O_WRONLY, 0o600); err == nil {
		log.SetOutput(io.MultiWriter(file, os.Stderr))
		log.SetFlags(log.LstdFlags)
	}
	if len(os.Args) > 1 && os.Args[1] == "start" {
		code, err := install().Launch(os.Args[2:], afterWords(windows.CommandLine(), 2))
		if err != nil {
			log.Print("Starting Drystone: ", err)
		}
		os.Exit(code)
	}
	// The browser calls this if it finds no updater.
	if len(os.Args) == 2 && os.Args[1] == "--repair" {
		if err := installed().Repair(executable()); err != nil {
			log.Fatal(err)
		}
		os.Exit(0)
	}
}

// afterWords cuts the first words off a command line and leaves the rest as it was written.
func afterWords(line string, count int) string {
	for range count {
		quoted := false
		end := strings.IndexFunc(line, func(r rune) bool {
			if r == '"' {
				quoted = !quoted
			}
			return !quoted && (r == ' ' || r == '\t')
		})
		if end < 0 {
			return ""
		}
		line = strings.TrimLeft(line[end:], " \t")
	}
	return line
}

// install is the installation this program belongs to: <installation>\Updater\drystone-updater.exe.
func install() engine.Engine { return engine.Engine{Root: filepath.Dir(executable())} }

// installed is the installation that a version belongs to whose updater runs:
// <installation>\Application\<version>\drystone-updater.exe.
func installed() engine.Engine {
	return engine.Engine{Root: filepath.Join(filepath.Dir(filepath.Dir(filepath.Dir(executable()))), "Updater")}
}

func unregister() error {
	// Called from the folder of a version, so that the one in use can be deleted.
	if filepath.Base(filepath.Dir(executable())) == "Updater" {
		return install().Unregister()
	}
	return installed().Unregister()
}
