package main

import (
	"context"
	"log"
	"os"
	"path/filepath"
	"slices"

	"drystone/updater/internal/engine"
)

// prepare handles what only Linux has.
func prepare() {
	if filepath.Base(os.Args[0]) == "drystone" {
		code, err := install().Launch(os.Args[1:])
		if err != nil {
			log.Print("Drystone can't start: ", err)
		}
		os.Exit(code)
	}
	var err error
	switch {
	case slices.Equal(os.Args[1:], []string{"run", "--stay"}):
		err = install().Stay(context.Background())
	case len(os.Args) > 1 && os.Args[1] == "background":
		err = engine.Background(os.Args[2:])
	default:
		return
	}
	if err != nil {
		log.Fatal(err)
	}
	os.Exit(0)
}

// install is the installation this program belongs to: <installation>/updater/drystone-updater.
func install() engine.Engine {
	return engine.Engine{Root: filepath.Dir(filepath.Dir(executable()))}
}

// installed is the installation that a version belongs to whose updater runs:
// <installation>/versions/<version>/drystone-updater.
func installed() engine.Engine {
	return engine.Engine{Root: filepath.Dir(filepath.Dir(filepath.Dir(executable())))}
}

func unregister() error { return install().Unregister() }
