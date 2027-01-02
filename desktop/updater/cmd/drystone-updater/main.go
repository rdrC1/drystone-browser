// Keeps Drystone up to date. Started under the name "drystone", it starts the browser.
package main

import (
	"context"
	"fmt"
	"log"
	"os"
	"path/filepath"

	"drystone/updater/internal/engine"
)

const usage = `usage: drystone-updater <command>

  run [--stay]   look for an update if it is time to
  check          look for an update now
  --register     set up regular checks for the version that was just installed
  --unregister   end them
  selftest       print the newest version, if this updater can find it`

func main() {
	log.SetFlags(0)
	if filepath.Base(os.Args[0]) == "drystone" {
		code, err := install().Launch(os.Args[1:])
		if err != nil {
			log.Print("Drystone can't start: ", err)
		}
		os.Exit(code)
	}
	if err := command(os.Args[1:]); err != nil {
		log.Fatal(err)
	}
}

func command(arguments []string) error {
	ctx := context.Background()
	name := ""
	if len(arguments) > 0 {
		name = arguments[0]
	}
	switch name {
	case "run":
		if len(arguments) > 1 && arguments[1] == "--stay" {
			return install().Stay(ctx)
		}
		return install().Run(ctx, false)
	case "background":
		return engine.Background(arguments[1:])
	case "check":
		return install().Run(ctx, true)
	case "--register":
		// Runs from the folder of a version: <installation>/versions/<version>/drystone-updater.
		self := executable()
		return engine.Engine{Root: filepath.Dir(filepath.Dir(filepath.Dir(self)))}.Register(self)
	case "--unregister":
		return install().Unregister()
	case "selftest":
		update, err := engine.Announced(ctx)
		if err == nil {
			fmt.Println(update.Version)
		}
		return err
	}
	return fmt.Errorf("%s", usage)
}

// install is the installation this program belongs to: <installation>/updater/drystone-updater.
func install() engine.Engine {
	return engine.Engine{Root: filepath.Dir(filepath.Dir(executable()))}
}

func executable() string {
	path, err := os.Executable()
	if err == nil {
		path, err = filepath.EvalSymlinks(path)
	}
	if err != nil {
		log.Fatal(err)
	}
	return path
}
