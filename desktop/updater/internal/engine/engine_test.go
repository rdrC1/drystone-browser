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
	"fmt"
	"net/http"
	"net/http/httptest"
	"os"
	"os/exec"
	"path/filepath"
	"slices"
	"strings"
	"testing"
	"time"

	"github.com/ulikunitz/xz"

	"drystone/updater/internal/config"
	"drystone/updater/internal/manifest"
	"drystone/updater/internal/profile"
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
func launch(t *testing.T, c *computer, arguments ...string) (int, string) {
	t.Helper()
	command := exec.Command(os.Args[0], "-test.run=TestLaunchHelper")
	command.Env = append(os.Environ(), "HELPER_ROOT="+c.Root, "HELPER_ARGUMENTS="+strings.Join(arguments, "\n"),
		"XDG_CONFIG_HOME="+c.Root)
	text, _ := command.CombinedOutput()
	return command.ProcessState.ExitCode(), string(text)
}

func TestLaunchHelper(t *testing.T) {
	root := os.Getenv("HELPER_ROOT")
	if root == "" {
		t.Skip("only for the other tests")
	}
	config.Proven = time.Second
	code, err := Engine{root}.Launch(strings.Fields(os.Getenv("HELPER_ARGUMENTS")))
	if err != nil {
		os.Stderr.WriteString(err.Error())
	}
	os.Exit(code)
}

func TestLaunch(t *testing.T) {
	// The file "starts" has the arguments of each start of the new version.
	count := "cd \"$(dirname \"$0\")\"; echo \"$*\" >> ../../starts; n=$(wc -l < ../../starts)\n"
	page := []string{"--incognito", "--proxy-server=p", "address"}
	const plain, full = "--incognito --proxy-server=p\n", "--incognito --proxy-server=p address\n"
	for name, test := range map[string]struct {
		program   string
		arguments []string
		previous  string
		version   string
		starts    string
		unproven  bool
	}{
		"works":                 {"sleep 1.5", page, older, newer, full, false},
		"ends at once":          {"exit 0", page, older, newer, full, true},
		"fails politely":        {"exit 3", page, older, newer, full, true},
		"ended by the user":     {"kill -TERM $$", page, older, newer, full, true},
		"killed":                {"kill -KILL $$", page, older, newer, full, true},
		"crashes once":          {"[ $n -gt 1 ] && sleep 1.5 && exit; kill -SEGV $$", page, older, newer, full + plain, false},
		"crashes with one page": {"case $* in *address*) kill -SEGV $$;; esac; exit 0", page, older, newer, full + plain, true},
		"always crashes":        {"kill -ABRT $$", page, older, older, full + plain + plain, false},
		"crashes without page":  {"kill -ABRT $$", page[:2], older, older, plain + plain, false},
		"library missing":       {"exit 127", page, older, older, full + plain + plain, false},
		"crashes later":         {"sleep 1.5; kill -SEGV $$", page, older, newer, full, false},
		"nothing to go back to": {"kill -SEGV $$", page, "", newer, full + plain + plain, true},
		"previous version gone": {"kill -SEGV $$", page, "159.0.8154.11299", newer, full + plain + plain, true},
	} {
		t.Run(name, func(t *testing.T) {
			t.Parallel()
			c := &computer{Engine: Engine{t.TempDir()}}
			os.MkdirAll(c.path("state"), 0o700)
			c.put(t, older, browser(older, shows, "echo \"old version: $*\""))
			c.put(t, newer, browser(newer, shows, count+test.program))
			os.MkdirAll(c.path("updater"), 0o755)
			os.WriteFile(c.path("updater", updater), []byte("#!/bin/sh\n"), 0o755)
			c.switchTo(newer)
			state.Save(c.versionsFile(), state.Versions{Previous: test.previous, Unproven: newer})
			_, text := launch(t, c, test.arguments...)
			c.expect(t, test.version)
			starts, _ := os.ReadFile(c.path("starts"))
			if string(starts) != test.starts {
				t.Errorf("starts: %q", starts)
			}
			var versions state.Versions
			state.Load(c.versionsFile(), &versions)
			if (versions.Unproven != "") != test.unproven {
				t.Errorf("%+v", versions)
			}
			// The page that crashed the new version must not reach the old one.
			if (test.version == older) != strings.Contains(text, "old version: "+plain) {
				t.Errorf("output: %q", text)
			}
			if copies := c.allCopies(newer); (len(copies) > 0) != (test.unproven || test.version == older) {
				t.Errorf("copies: %q", copies)
			}
		})
	}
}

func TestWithoutPages(t *testing.T) {
	got := withoutPages([]string{"a", "--proxy-server=http://p", "--app=https://a", " -app-id=x", "--restore-last-session",
		"-", "--user-data-dir=/x", "--", "--incognito", "b"})
	if want := []string{"--proxy-server=http://p", "--user-data-dir=/x"}; !slices.Equal(got, want) {
		t.Errorf("%q", got)
	}
}

func TestDataFolder(t *testing.T) {
	home := t.TempDir()
	os.Mkdir(filepath.Join(home, "real"), 0o700)
	os.Symlink("real", filepath.Join(home, "link"))
	at := func(name string) string { return filepath.Join(home, name) }
	for _, test := range []struct {
		folder, config, want string
		arguments            []string
	}{
		{"", "", "xdg/drystone", nil},
		{"", at("c"), "c/drystone", nil},
		{at("d"), at("c"), "d", nil},
		{at("d"), at("c"), "b", []string{"--user-data-dir=" + at("a"), "-user-data-dir=" + at("b"), "x"}},
		{at("d"), "", "a", []string{"--user-data-dir=" + at("a"), "--", "--user-data-dir=" + at("b")}},
		{at("d"), "", "d", []string{"--user-data-dir=" + at("a"), "--user-data-dir="}},
		{"", "", "real", []string{"--user-data-dir=" + at("x/../link/")}},
	} {
		t.Setenv("XDG_CONFIG_HOME", at("xdg"))
		t.Setenv("CHROME_USER_DATA_DIR", test.folder)
		t.Setenv("CHROME_CONFIG_HOME", test.config)
		if test.config == "" {
			os.Unsetenv("CHROME_CONFIG_HOME")
		}
		if got := dataFolder(test.arguments); got != at(test.want) {
			t.Errorf("%+v: %s", test, got)
		}
	}
}

// database writes one with a mark of its owner.
func database(t *testing.T, folder, owner, version string) {
	t.Helper()
	os.MkdirAll(filepath.Join(folder, "Default"), 0o700)
	path := filepath.Join(folder, "Default/Web Data")
	os.Remove(path)
	text, err := exec.Command("python3", "-c", `import sqlite3, sys
c = sqlite3.connect(sys.argv[1])
c.execute("create table meta (key, value)")
c.executemany("insert into meta values (?, ?)", [("version", sys.argv[3]), ("last_compatible_version", sys.argv[3]), ("owner", sys.argv[2])])
c.commit()`, path, owner, version).CombinedOutput()
	if err != nil {
		t.Fatal(string(text))
	}
}

func TestFoldersStayApart(t *testing.T) {
	c := Engine{t.TempDir()}
	os.MkdirAll(c.path("state"), 0o700)
	folders := map[string]string{"Anna": t.TempDir(), "Bela": t.TempDir(), "in use": t.TempDir()}
	for owner, folder := range folders {
		database(t, folder, owner, "100")
		if err := profile.Save(folder, c.copies(newer, folder)); err != nil {
			t.Fatal(err)
		}
		database(t, folder, owner+" later", "200")
	}
	// A browser of this installation: a copy of a program that waits.
	os.MkdirAll(c.path("versions", newer), 0o755)
	sleep, _ := exec.LookPath("sleep")
	data, _ := os.ReadFile(sleep)
	os.WriteFile(c.path("versions", newer, "sleep"), data, 0o755)
	waits := exec.Command(c.path("versions", newer, "sleep"), "60")
	if err := waits.Start(); err != nil {
		t.Fatal(err)
	}
	defer waits.Process.Kill()
	os.Symlink(fmt.Sprintf("host-%d", waits.Process.Pid), filepath.Join(folders["in use"], "SingletonLock"))
	// Left over from a crash: its number belongs to another program now.
	os.Symlink(fmt.Sprintf("host-%d", os.Getpid()), filepath.Join(folders["Anna"], "SingletonLock"))

	c.putBack(newer)
	for owner, want := range map[string]string{"Anna": "Anna", "Bela": "Bela", "in use": "in use later"} {
		data, _ := os.ReadFile(filepath.Join(folders[owner], "Default/Web Data"))
		if !bytes.Contains(data, []byte("owner"+want)) || bytes.Contains(data, []byte("later")) != strings.Contains(want, "later") {
			t.Errorf("%s has the wrong data", owner)
		}
	}
}

func TestNewestPerKey(t *testing.T) {
	c := setUp(t)
	public, spare, _ := ed25519.GenerateKey(rand.Reader)
	config.Keys = append(config.Keys, base64.StdEncoding.EncodeToString(public))
	first := c.key
	announce := func(version string, keys ...ed25519.PrivateKey) error {
		text, err := manifest.Seal(manifest.Update{Platform: Platform, Version: version, Tag: "t", File: "none",
			Size: 1, SHA256: strings.Repeat("0", 64), Unpacked: 1, Issued: time.Now()}, keys...)
		if err != nil {
			t.Fatal(err)
		}
		c.files["/"+Platform+".json"] = text
		return c.Run(context.Background(), true)
	}
	refused := func(err error) bool { return err != nil && strings.Contains(err.Error(), "already announced") }
	announce("9999.0.0.0", first)
	if !refused(announce(newer, first)) {
		t.Error("an older version with the same key was not refused")
	}
	// The spare key repairs it, alone or together with the first.
	if err := announce("159.0.8154.11390", first, spare); refused(err) {
		t.Error(err)
	}
	if !refused(announce(newer, spare)) || !refused(announce(newer, first, spare)) {
		t.Error("the spare key does not remember its newest version")
	}
	if err := announce(older, spare); !refused(err) {
		t.Error(err)
	}
	c.key = spare
	state.Save(c.stateFile(), state.Updates{Newest: map[string]string{config.Keys[0]: "9999.0.0.0"}})
	c.announce(t, browser(newer, shows, ""), finds)
	if err := c.Run(context.Background(), true); err != nil {
		t.Error("the repair was refused: ", err)
	}
	c.expect(t, newer)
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

// start runs a program from the folder of a version, as the browser does.
func start(t *testing.T, c *computer) (end func()) {
	t.Helper()
	program, err := exec.LookPath("sleep")
	if err != nil {
		t.Fatal(err)
	}
	data, _ := os.ReadFile(program)
	file := c.path("versions", older, "sleep")
	if err := os.WriteFile(file, data, 0o755); err != nil {
		t.Fatal(err)
	}
	command := exec.Command(file, "60")
	if err := command.Start(); err != nil {
		t.Fatal(err)
	}
	return func() { command.Process.Kill(); command.Wait() }
}

func TestStay(t *testing.T) {
	before := look
	t.Cleanup(func() { look = before })
	look = 50 * time.Millisecond
	stay := func(c *computer) chan bool {
		ended := make(chan bool)
		go func() { c.Stay(context.Background()); close(ended) }()
		return ended
	}
	endsSoon := func(ended chan bool) {
		t.Helper()
		select {
		case <-ended:
		case <-time.After(3 * time.Second):
			t.Fatal("still runs after the browser was closed")
		}
	}

	t.Run("nothing to do", func(t *testing.T) {
		c := setUp(t)
		end := start(t, c)
		ended := stay(c)
		select {
		case <-ended:
			t.Error("ended before the browser")
		case <-time.After(10 * look):
		}
		end()
		endsSoon(ended)
	})

	t.Run("download", func(t *testing.T) {
		c := setUp(t)
		c.announce(t, browser(newer, shows, "exit 0"), finds)
		asked, whole := make(chan bool, 9), c.files
		server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
			if strings.HasSuffix(r.URL.Path, ".json") {
				w.Write(whole[r.URL.Path])
				return
			}
			asked <- true
			<-r.Context().Done() // Never sends anything.
		}))
		defer server.Close()
		good := config.Updates
		config.Updates, config.Downloads = server.URL+"/", server.URL+"/"
		end := start(t, c)
		ended := stay(c)
		<-asked
		end()
		endsSoon(ended)
		c.expect(t, older)
		config.Updates, config.Downloads = good, good
		if err := c.Run(context.Background(), false); err != nil {
			t.Error(err)
		}
		c.expect(t, newer) // Without waiting for an hour.
	})

	for page, version := range map[string]string{shows: newer, fails: older} {
		t.Run("installation, then "+version, func(t *testing.T) {
			c := setUp(t)
			trying := filepath.Join(t.TempDir(), "trying")
			c.announce(t, browser(newer, "touch "+trying+"; sleep 1; "+page, "exit 0"), finds)
			end := start(t, c)
			ended := stay(c)
			for !exists(trying) {
				time.Sleep(10 * time.Millisecond)
			}
			end()
			<-ended
			// If the test were interrupted, both versions would fail, which counts as a fault of the computer.
			c.expect(t, version)
			var known state.Updates
			state.Load(c.stateFile(), &known)
			if time.Until(known.NextCheck) < interval-time.Minute {
				t.Errorf("tries again at %v", known.NextCheck)
			}
		})
	}
}
