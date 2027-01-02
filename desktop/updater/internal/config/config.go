// Package config says where updates come from and whose signature counts.
package config

import "time"

// Keys are the public Ed25519 keys, base64, whose signature makes an update valid. The first one
// signs releases. The second is a spare that is never stored online: with it, a lost or stolen
// first key can be replaced without a new installation.
//
// There is no PC release yet, so there is no key, and every update is refused.
var Keys = []string{}

// Updates is the folder with one signed description per system. Downloads has the files of a
// release under its tag. Neither has to be trusted.
var (
	Updates   = "https://raw.githubusercontent.com/rdrC1/drystone-browser/pc-updates/"
	Downloads = "https://github.com/rdrC1/drystone-browser/releases/download/"
)

// Proven is how long a new version has to run before it counts as working.
var Proven = time.Minute

// AllowHTTP is only true in test builds.
var AllowHTTP = false
