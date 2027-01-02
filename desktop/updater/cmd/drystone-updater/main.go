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

  run            look for an update if it is time to
  check          look for an update now
  --register     set up regular checks for the version that was just installed
  --unregister   end them
  selftest       print the newest version, if this updater can find it`

func main() {
	log.SetFlags(0)
	prepare()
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
		return install().Run(ctx, false)
	case "check":
		return install().Run(ctx, true)
	case "--register":
		return installed().Register(executable())
	case "--unregister":
		return unregister()
	case "selftest":
		update, err := engine.Announced(ctx)
		if err == nil {
			fmt.Println(update.Version)
		}
		return err
	}
	return fmt.Errorf("%s", usage)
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
