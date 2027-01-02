package engine

import (
	"context"
	"errors"
	"os"
	"strings"
)

// showPage lets a version run a small page with an empty profile, without a window or a network.
func (e Engine) showPage(ctx context.Context, program string) error {
	profile, err := os.MkdirTemp(e.path("state"), "test-")
	if err != nil {
		return err
	}
	defer os.RemoveAll(profile)
	page := "data:text/html,<p></p><script>document.querySelector('p').textContent='works-'+6*7</script>"
	text, err := output(ctx, program, "--headless", "--no-first-run",
		"--user-data-dir="+profile, "--password-store=basic", "--disable-breakpad",
		"--host-resolver-rules=MAP * ~NOTFOUND", "--dump-dom", page)
	if err != nil {
		return err
	}
	if !strings.Contains(text, "<p>works-42</p>") {
		return errors.New("the test page is wrong")
	}
	return nil
}
