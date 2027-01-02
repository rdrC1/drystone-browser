//go:build drystonetest

package config

import (
	"os"
	"strings"
	"time"
)

// Test builds take all of this from the environment. Release builds do not contain this file.
func init() {
	Keys = strings.Fields(os.Getenv("DRYSTONE_TEST_KEYS"))
	Updates = os.Getenv("DRYSTONE_TEST_SERVER") + "/updates/"
	Downloads = os.Getenv("DRYSTONE_TEST_SERVER") + "/downloads/"
	AllowHTTP = true
	if proven, err := time.ParseDuration(os.Getenv("DRYSTONE_TEST_PROVEN")); err == nil {
		Proven = proven
	}
}
