//go:build linux

package engine

import (
	"archive/tar"
	"bytes"
	"context"
	"crypto/ed25519"
	"crypto/rand"
	"crypto/sha256"
	"encoding/base64"
	"encoding/hex"
	"net/http"
	"net/http/httptest"
	"os"
	"os/exec"
	"path/filepath"
	"strings"
	"testing"
	"time"

	"github.com/ulikunitz/xz"

	"drystone/updater/internal/config"
	"drystone/updater/internal/manifest"
	"drystone/updater/internal/state"
)

const older, newer = "159.0.8154.11300", "159.0.8154.11301"

// browser and check are small scripts in place of the browser and the updater.
func browser(version, page, start string) string {
	return "#!/bin/sh\ncase \" $* \" in *' --version '*) echo Drystone " + version + "; exit;;\n" +
		"*' --headless '*) " + page + "; exit;; esac\n" + start + "\n"
}

const (
	shows = "echo '<p>works-42</p>'"
	fails = "exit 1"
	finds = "#!/bin/sh\necho " + newer + "\n"
)

type computer struct {
	Engine
	files map[string][]byte
	key   ed25519.PrivateKey
}

func setUp(t *testing.T) *computer {
	t.Setenv("XDG_CONFIG_HOME", t.TempDir())
	c := &computer{Engine{t.TempDir()}, map[string][]byte{}, nil}
	server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		if data, ok := c.files[r.URL.Path]; ok {
			w.Write(data)
			return
		}
		http.NotFound(w, r)
	}))
	t.Cleanup(server.Close)
	public, private, _ := ed25519.GenerateKey(rand.Reader)
	c.key = private
	config.Keys = []string{base64.StdEncoding.EncodeToString(public)}
	config.Updates, config.Downloads, config.AllowHTTP = server.URL+"/", server.URL+"/", true
	c.put(t, older, browser(older, shows, "exit 0"))
	os.MkdirAll(c.path("state"), 0o700)
	os.MkdirAll(c.path("updater"), 0o755)
	os.WriteFile(c.path("updater", updater), []byte("#!/bin/sh\n"), 0o755)
	if err := c.switchTo(older); err != nil {
		t.Fatal(err)
	}
	return c
}

func (c *computer) put(t *testing.T, version, program string) {
	t.Helper()
	os.MkdirAll(c.path("versions", version), 0o755)
	if err := os.WriteFile(c.path("versions", version, "drystone"), []byte(program), 0o755); err != nil {
		t.Fatal(err)
	}
}

// announce offers a new version.
func (c *computer) announce(t *testing.T, program, updater string) {
	t.Helper()
	var data bytes.Buffer
	packer, _ := xz.NewWriter(&data)
	archive := tar.NewWriter(packer)
	for name, content := range map[string]string{"x/drystone": program, "x/drystone-updater": updater} {
		archive.WriteHeader(&tar.Header{Name: name, Typeflag: tar.TypeReg, Mode: 0o755, Size: int64(len(content))})
		archive.Write([]byte(content))
	}
	archive.Close()
	packer.Close()
	sum := sha256.Sum256(data.Bytes())
	text, err := manifest.Seal(manifest.Update{Platform: Platform, Version: newer, Tag: "t", File: "f",
		Size: int64(data.Len()), SHA256: hex.EncodeToString(sum[:]), Unpacked: 10000, Issued: time.Now()}, c.key)
	if err != nil {
		t.Fatal(err)
	}
	c.files["/"+Platform+".json"], c.files["/t/f"] = text, data.Bytes()
}

func (c *computer) expect(t *testing.T, version string) {
	t.Helper()
	if current, err := c.Current(); current != version {
		t.Errorf("%s starts, not %s (%v)", current, version, err)
	}
}

func TestTryBeforeTheSwitch(t *testing.T) {
	for name, test := range map[string]struct {
		old, program, updater, problem string
	}{
		"good":                     {shows, browser(newer, shows, ""), finds, ""},
		"no page":                  {shows, browser(newer, fails, ""), finds, "can't show a page"},
		"no page in any version":   {fails, browser(newer, fails, ""), finds, ""},
		"does not start":           {shows, "#!/bin/sh\nkill -SEGV $$\n", finds, "does not start"},
		"another version":          {shows, browser("159.0.8154.11399", shows, ""), finds, "the package contains"},
		"broken updater":           {shows, browser(newer, shows, ""), "#!/bin/sh\nexit 1\n", "new updater does not work"},
		"updater finds only old":   {shows, browser(newer, shows, ""), "#!/bin/sh\necho " + older + "\n", "does not find"},
		"updater says nothing":     {shows, browser(newer, shows, ""), "#!/bin/sh\n", "does not find"},
		"leaves a process running": {shows, browser(newer, "sleep 99 & "+shows, ""), finds, ""},
	} {
		t.Run(name, func(t *testing.T) {
			c := setUp(t)
			c.put(t, older, browser(older, test.old, "exit 0"))
			c.announce(t, test.program, test.updater)
			err := c.Run(context.Background(), true)
			if test.problem == "" {
				if err != nil {
					t.Fatal(err)
				}
				c.expect(t, newer)
				return
			}
			if err == nil || !strings.Contains(err.Error(), test.problem) {
				t.Fatal(err)
			}
			c.expect(t, older)
			if kept, _ := os.ReadFile(c.path("updater", updater)); string(kept) != "#!/bin/sh\n" {
				t.Error("the updater was replaced")
			}
			var known state.Updates
			state.Load(c.stateFile(), &known)
			if time.Until(known.NextCheck) < interval-time.Minute || known.Problem == "" {
				t.Errorf("tries again too early: %+v", known)
			}
		})
	}
}

func TestWhenToCheck(t *testing.T) {
	now := time.Now()
	for name, test := range map[string]struct {
		next  time.Time
		force bool
		asks  bool
	}{
		"never checked":                {time.Time{}, false, true},
		"not yet":                      {now.Add(time.Hour), false, false},
		"by hand":                      {now.Add(time.Hour), true, true},
		"due":                          {now.Add(-time.Minute), false, true},
		"clock was set back by a year": {now.AddDate(1, 0, 0), false, true},
	} {
		c := setUp(t)
		state.Save(c.stateFile(), state.Updates{NextCheck: test.next})
		c.Run(context.Background(), test.force)
		var known state.Updates
		state.Load(c.stateFile(), &known)
		if known.LastCheck.IsZero() == test.asks {
			t.Errorf("%s: %+v", name, known)
		}
	}
}

func TestDamagedState(t *testing.T) {
	c := setUp(t)
	os.WriteFile(c.stateFile(), []byte("{\"newest\": "), 0o600)
	os.WriteFile(c.versionsFile(), nil, 0o600)
	c.announce(t, browser(newer, shows, ""), finds)
	if err := c.Run(context.Background(), false); err != nil {
		t.Fatal(err)
	}
	c.expect(t, newer)
}

func TestNotEnoughSpace(t *testing.T) {
	if err := enoughSpace(t.TempDir(), 1<<60); err == nil {
		t.Error("an exabyte is free")
	}
}

// launch runs Launch in a process of its own, because it replaces the process in the end.
func launch(t *testing.T, c *computer) (int, string) {
	t.Helper()
	command := exec.Command(os.Args[0], "-test.run=TestLaunchHelper")
	command.Env = append(os.Environ(), "HELPER_ROOT="+c.Root)
	text, _ := command.CombinedOutput()
	return command.ProcessState.ExitCode(), string(text)
}

func TestLaunchHelper(t *testing.T) {
	root := os.Getenv("HELPER_ROOT")
	if root == "" {
		t.Skip("only for the other tests")
	}
	config.Proven = time.Second
	code, err := Engine{root}.Launch([]string{"address"})
	if err != nil {
		os.Stderr.WriteString(err.Error())
	}
	os.Exit(code)
}

func TestLaunch(t *testing.T) {
	// How often it was started is in the file "starts".
	count := "cd \"$(dirname \"$0\")\"; echo $* >> ../../starts; n=$(wc -l < ../../starts)\n"
	for name, test := range map[string]struct {
		program  string
		previous string
		version  string
		starts   int
		unproven bool
	}{
		"works":                 {"sleep 1.5", older, newer, 1, false},
		"ends at once":          {"exit 0", older, newer, 1, true},
		"fails politely":        {"exit 3", older, newer, 1, true},
		"ended by the user":     {"kill -TERM $$", older, newer, 1, true},
		"killed":                {"kill -KILL $$", older, newer, 1, true},
		"crashes once":          {"[ $n -gt 1 ] && sleep 1.5 && exit; kill -SEGV $$", older, newer, 2, false},
		"always crashes":        {"kill -ABRT $$", older, older, 2, false},
		"library missing":       {"exit 127", older, older, 2, false},
		"crashes later":         {"sleep 1.5; kill -SEGV $$", older, newer, 1, false},
		"nothing to go back to": {"kill -SEGV $$", "", newer, 2, true},
		"previous version gone": {"kill -SEGV $$", "159.0.8154.11299", newer, 2, true},
	} {
		t.Run(name, func(t *testing.T) {
			t.Parallel()
			c := &computer{Engine: Engine{t.TempDir()}}
			os.MkdirAll(c.path("state"), 0o700)
			c.put(t, older, browser(older, shows, "echo old version runs"))
			c.put(t, newer, browser(newer, shows, count+test.program))
			os.MkdirAll(c.path("updater"), 0o755)
			os.WriteFile(c.path("updater", updater), []byte("#!/bin/sh\n"), 0o755)
			c.switchTo(newer)
			state.Save(c.versionsFile(), state.Versions{Previous: test.previous, Unproven: newer})
			_, text := launch(t, c)
			c.expect(t, test.version)
			starts, _ := os.ReadFile(c.path("starts"))
			if string(starts) != strings.Repeat("address\n", test.starts) {
				t.Errorf("starts: %q", starts)
			}
			var versions state.Versions
			state.Load(c.versionsFile(), &versions)
			if (versions.Unproven != "") != test.unproven {
				t.Errorf("%+v", versions)
			}
			if (test.version == older) != strings.Contains(text, "old version runs") {
				t.Errorf("output: %q", text)
			}
			if copies, _ := filepath.Glob(c.path("state", "data-before-*")); (len(copies) > 0) != (test.unproven || test.version == older) {
				t.Errorf("copies: %q", copies)
			}
		})
	}
}

func TestRegister(t *testing.T) {
	for name, test := range map[string]struct {
		refuses string
		timer   bool
	}{
		"systemd works":      {"nothing", true},
		"no systemd":         {"show-environment", false},
		"systemd refuses it": {"enable", false},
	} {
		c := setUp(t)
		tools := t.TempDir()
		t.Setenv("PATH", tools+":"+os.Getenv("PATH"))
		script := "#!/bin/sh\n[ \"$2\" != " + test.refuses + " ]\n"
		os.WriteFile(filepath.Join(tools, "systemctl"), []byte(script), 0o755)
		source := c.path("versions", older, updater)
		os.WriteFile(source, []byte("new"), 0o755)
		if err := c.Register(source); err != nil {
			t.Errorf("%s: %v", name, err)
		}
		if hasTimer() != test.timer {
			t.Errorf("%s: timer %v", name, hasTimer())
		}
		if text, err := os.ReadFile(c.path("drystone")); string(text) != "new" {
			t.Errorf("%s: launcher %q, %v", name, text, err)
		}
		if err := c.Unregister(); err != nil || hasTimer() {
			t.Errorf("%s: still there, %v", name, err)
		}
	}
}
