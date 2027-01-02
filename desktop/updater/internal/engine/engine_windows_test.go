package engine

import (
	"bytes"
	"context"
	"crypto/ed25519"
	"crypto/rand"
	"crypto/sha256"
	"encoding/base64"
	"encoding/hex"
	"encoding/json"
	"fmt"
	"net/http"
	"net/http/httptest"
	"os"
	"os/exec"
	"path/filepath"
	"slices"
	"strings"
	"syscall"
	"testing"
	"time"

	"drystone/updater/internal/config"
	"drystone/updater/internal/manifest"
	"drystone/updater/internal/profile"
	"drystone/updater/internal/state"
	"drystone/updater/internal/windows"
)

const older, newer = "159.0.8154.11300", "159.0.8154.11301"

// A role is written behind the end of a copy of this test program, which then plays the installer, the
// browser or the updater.
type role struct {
	Kind, Version, Key string
	// What the browser does: start and page. What the updater reports, or how the installer fails.
	Start, Page, Updater, Install string
}

// mark is put together at run time, so that the program itself does not contain it.
var mark = strings.Repeat("ROLE", 3) + ":"

func TestMain(m *testing.M) {
	self, _ := os.Executable()
	data, _ := os.ReadFile(self)
	if i := bytes.LastIndex(data, []byte(mark)); i >= 0 {
		var r role
		if err := json.Unmarshal(data[i+len(mark):], &r); err != nil {
			panic(err)
		}
		os.Exit(r.play(self, data[:i]))
	}
	if root := os.Getenv("HELPER_ROOT"); root != "" {
		config.Proven = 2 * time.Second
		productKey = os.Getenv("HELPER_KEY")
		raw := os.Getenv("HELPER_RAW")
		code, err := Engine{root}.Launch(strings.Fields(raw), raw)
		if err != nil {
			fmt.Println(err)
		}
		os.Exit(code)
	}
	os.Exit(m.Run())
}

func (r role) write(program []byte, path string) {
	text, _ := json.Marshal(r)
	if err := os.WriteFile(path, slices.Concat(program, []byte(mark), text), 0o700); err != nil {
		panic(err)
	}
}

func (r role) play(self string, program []byte) int {
	arguments := os.Args[1:]
	switch r.Kind {
	case "installer":
		return r.install(self, program, arguments)
	case "updater":
		if slices.Equal(arguments, []string{"run"}) {
			os.WriteFile(filepath.Join(filepath.Dir(self), "ran"), nil, 0o600)
		}
		if r.Updater == "wait" {
			time.Sleep(4 * time.Second)
			r.Updater = ""
		}
		fmt.Println(r.Updater)
		if r.Updater == "" {
			return 1
		}
		return 0
	}
	if slices.Contains(arguments, "--headless") {
		if os.Getenv("DRYSTONE_STARTED") == "" {
			return 9
		}
		fmt.Print(r.Page)
		return 0
	}
	folder := filepath.Dir(self)
	starts, _ := os.OpenFile(filepath.Join(folder, "starts"), os.O_APPEND|os.O_CREATE|os.O_WRONLY, 0o600)
	line := windows.CommandLine()
	_, line, _ = strings.Cut(line, "chrome.exe")
	line = strings.TrimPrefix(line, `"`)
	fmt.Fprintf(starts, "%s:%s\n", r.Version[len(r.Version)-1:], line)
	starts.Close()
	all, _ := os.ReadFile(filepath.Join(folder, "starts"))
	crash := uint32(0xC0000005)
	page := strings.Contains(line, "address")
	switch r.Start {
	case "works":
		time.Sleep(3 * time.Second)
		return 0
	case "crash":
		return int(crash)
	case "really crash":
		var nothing *int
		*nothing = 1
	case "check":
		return 0x80000003
	case "crash with page":
		if page {
			return int(crash)
		}
	case "crash once":
		if bytes.Count(all, []byte("\n")) == 1 {
			return int(crash)
		}
		time.Sleep(3 * time.Second)
	case "ended":
		return 1
	case "crash later":
		time.Sleep(3 * time.Second)
		return int(crash)
	}
	return 0
}

// install does what Chromium's installer does, as far as the updater can tell.
func (r role) install(self string, test []byte, arguments []string) int {
	productKey = r.Key
	root := filepath.Dir(filepath.Dir(filepath.Dir(filepath.Dir(self)))) // <root>\Updater\state\installers
	application := filepath.Join(root, "Application")
	now, _ := windows.Value(syscall.HKEY_CURRENT_USER, r.Key, "pv")
	switch {
	case !slices.Contains(arguments, "--do-not-launch-chrome") || os.Getenv("DRYSTONE_UPDATING") == "":
		return 99
	case r.Install == "fails":
		return 7
	case r.Install == "does nothing":
		return 0
	case manifest.Compare(now, r.Version) > 0 && !slices.Contains(arguments, "--allow-downgrade"):
		return 4
	}
	os.MkdirAll(filepath.Join(application, r.Version), 0o700)
	r.Kind = "updater"
	r.write(test, filepath.Join(application, r.Version, updater))
	r.Kind = "browser"
	target := filepath.Join(application, program)
	if err := os.Remove(target); err != nil && exists(target) {
		target = filepath.Join(application, waiting) // The old one runs.
	}
	r.write(test, target)
	if err := windows.SetValue(r.Key, "pv", r.Version); err != nil {
		return 98
	}
	return 0
}

type computer struct {
	Engine
	files map[string][]byte
	key   ed25519.PrivateKey
	self  []byte
}

const shows = "<p>works-42</p>"

func setUp(t *testing.T) *computer {
	root := filepath.Join(t.TempDir(), "Dry stöne")
	self, _ := os.Executable()
	program, err := os.ReadFile(self)
	if err != nil {
		t.Fatal(err)
	}
	c := &computer{Engine{filepath.Join(root, "Updater")}, map[string][]byte{}, nil, program}
	server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		if data, ok := c.files[r.URL.Path]; ok {
			w.Write(data)
			return
		}
		http.NotFound(w, r)
	}))
	t.Cleanup(server.Close)
	t.Setenv("LOCALAPPDATA", root)
	public, private, _ := ed25519.GenerateKey(rand.Reader)
	c.key = private
	config.Keys = []string{base64.StdEncoding.EncodeToString(public)}
	config.Updates, config.Downloads, config.AllowHTTP = server.URL+"/", server.URL+"/", true
	productKey = `Software\DrystoneTest` + fmt.Sprint(time.Now().UnixNano())
	t.Cleanup(func() { windows.DeleteKey(productKey) })
	os.MkdirAll(c.path("state", "installers"), 0o700)
	os.WriteFile(c.path(updater), []byte("old updater"), 0o700)
	c.put(role{Version: older, Page: shows, Updater: older})
	return c
}

// put installs a version and keeps its installer, as an update does.
func (c *computer) put(r role) {
	r.Kind, r.Key = "installer", productKey
	r.write(c.self, c.installer(r.Version))
	if err := c.runInstaller(r.Version); err != nil {
		panic(err)
	}
}

func (c *computer) announce(t *testing.T, r role) {
	t.Helper()
	r.Kind, r.Key = "installer", productKey
	file := filepath.Join(t.TempDir(), "f.exe")
	r.write(c.self, file)
	data, _ := os.ReadFile(file)
	sum := sha256.Sum256(data)
	text, err := manifest.Seal(manifest.Update{Platform: Platform, Version: r.Version, Tag: "t", File: "f.exe",
		Size: int64(len(data)), SHA256: hex.EncodeToString(sum[:]), Unpacked: int64(len(data)), Issued: time.Now()}, c.key)
	if err != nil {
		t.Fatal(err)
	}
	c.files["/"+Platform+".json"], c.files["/t/f.exe"] = text, data
}

func (c *computer) expect(t *testing.T, version string) {
	t.Helper()
	if current, err := c.Current(); current != version {
		t.Errorf("%s starts, not %s (%v)", current, version, err)
	}
}

func (c *computer) versions() (versions state.Versions) {
	state.Load(c.versionsFile(), &versions)
	return versions
}

func TestUpdate(t *testing.T) {
	good := role{Version: newer, Page: shows, Updater: newer}
	with := func(change func(*role)) role { r := good; change(&r); return r }
	for name, test := range map[string]struct {
		oldPage string
		offer   role
		problem string
		broken  bool
	}{
		"good":                   {shows, good, "", false},
		"no page":                {shows, with(func(r *role) { r.Page = "" }), "can't show a page", true},
		"no page in any version": {"", with(func(r *role) { r.Page = "" }), "", false},
		"broken updater":         {shows, with(func(r *role) { r.Updater = "" }), "new updater does not work", true},
		"updater finds only old": {shows, with(func(r *role) { r.Updater = older }), "does not find", true},
		"installer fails":        {shows, with(func(r *role) { r.Install = "fails" }), "the installer failed", false},
		"installer does nothing": {shows, with(func(r *role) { r.Install = "does nothing" }), "left " + older, false},
	} {
		t.Run(name, func(t *testing.T) {
			c := setUp(t)
			c.put(role{Version: older, Page: test.oldPage, Updater: older})
			c.announce(t, test.offer)
			err := c.Run(context.Background(), true)
			versions := c.versions()
			if slices.Contains(versions.Broken, newer) != test.broken {
				t.Errorf("%+v", versions)
			}
			if test.problem != "" {
				if err == nil || !strings.Contains(err.Error(), test.problem) {
					t.Fatal(err)
				}
				c.expect(t, older)
				if kept, _ := os.ReadFile(c.path(updater)); string(kept) != "old updater" {
					t.Error("the updater was replaced")
				}
				if versions.Unproven != "" {
					t.Errorf("%+v", versions)
				}
				// The way back is still there for the next update.
				c.clean()
				if again, _ := filepath.Glob(c.path("state", "download-*")); (len(again) == 1) == test.broken {
					t.Errorf("downloads: %q", again)
				}
				if !exists(c.installer(older)) || exists(c.installer(newer)) || exists(c.marker(newer)) {
					t.Error("clean leaves the wrong files")
				}
				return
			}
			if err != nil {
				t.Fatal(err)
			}
			c.expect(t, newer)
			if versions.Unproven != newer || versions.Previous != older || !exists(c.marker(newer)) {
				t.Errorf("%+v", versions)
			}
			if kept, _ := os.ReadFile(c.path(updater)); !bytes.Contains(kept, []byte(`"Kind":"updater"`)) {
				t.Error("the updater was not replaced")
			}
			c.clean()
			if !exists(c.installer(older)) || !exists(c.installer(newer)) || !exists(c.marker(newer)) {
				t.Error("clean removes the way back")
			}
			c.proven(newer)
			c.clean()
			if exists(c.installer(older)) || !exists(c.installer(newer)) || exists(c.marker(newer)) {
				t.Error("clean leaves old files")
			}
		})
	}
}

// Somebody who installed Drystone by hand gets a way back at the first check.
func TestKeepsTheInstaller(t *testing.T) {
	c := setUp(t)
	c.announce(t, role{Version: older, Page: shows, Updater: older})
	os.Remove(c.installer(older))
	for range 2 {
		if err := c.Run(context.Background(), true); err != nil {
			t.Fatal(err)
		}
		if !exists(c.installer(older)) {
			t.Error("no installer")
		}
		delete(c.files, "/t/f.exe") // Once is enough.
	}
}

func TestUpdateWhileRunning(t *testing.T) {
	c := setUp(t)
	c.put(role{Version: older, Page: shows, Updater: older, Start: "works"})
	running := exec.Command(c.application(program))
	if err := running.Start(); err != nil {
		t.Fatal(err)
	}
	defer running.Wait()
	// The new program waits beside the old one and is the one that gets tested.
	c.announce(t, role{Version: newer, Page: "", Updater: newer})
	if err := c.Run(context.Background(), true); err == nil || !strings.Contains(err.Error(), "can't show a page") {
		t.Error(err)
	}
	c.expect(t, older)
}

// openAs opens a data folder as the browser does.
func openAs(t *testing.T, folder string) (end func()) {
	t.Helper()
	name, _ := syscall.UTF16PtrFromString(filepath.Join(folder, "lockfile"))
	file, err := syscall.CreateFile(name, syscall.GENERIC_WRITE, syscall.FILE_SHARE_READ, nil, syscall.CREATE_ALWAYS,
		syscall.FILE_ATTRIBUTE_NORMAL|0x04000000, 0)
	if err != nil {
		t.Fatal(err)
	}
	return func() { syscall.CloseHandle(file) }
}

// The new version is there before it is tested, so somebody can use it while the test fails.
func TestUsedBeforeTheTestFails(t *testing.T) {
	for _, name := range []string{"open", "closed again", "proven"} {
		t.Run(name, func(t *testing.T) {
			c := setUp(t)
			c.announce(t, role{Version: newer, Page: shows, Updater: "wait"})
			result := make(chan error)
			go func() { result <- c.Run(context.Background(), true) }()
			for now := ""; now != newer; now, _ = c.Current() {
				time.Sleep(20 * time.Millisecond)
			}
			database, _ := os.ReadFile("testdata/web-data.db")
			folder := t.TempDir()
			file := filepath.Join(folder, "Default", "Web Data")
			os.MkdirAll(filepath.Dir(file), 0o700)
			os.WriteFile(file, database, 0o600)
			if err := profile.Save(folder, c.copies(newer, folder)); err != nil {
				t.Fatal(err)
			}
			os.WriteFile(file, []byte("newer"), 0o600)
			end := openAs(t, folder)
			switch name {
			case "closed again":
				end()
			case "proven":
				c.proven(newer)
			}
			if err := <-result; err == nil || !strings.Contains(err.Error(), "new updater does not work") {
				t.Error(err)
			}
			c.clean()
			data, _ := os.ReadFile(file)
			switch name {
			case "open":
				c.expect(t, newer)
				if versions := c.versions(); versions.Unproven != newer || len(c.allCopies(newer)) != 1 ||
					!exists(c.marker(newer)) || !exists(c.installer(older)) {
					t.Errorf("not protected any more: %+v", versions)
				}
				end()
			case "closed again":
				c.expect(t, older)
				if !bytes.Equal(data, database) {
					t.Error("the database was not put back")
				}
			case "proven":
				c.expect(t, newer)
				end()
			}
			if kept, _ := os.ReadFile(c.path(updater)); string(kept) != "old updater" {
				t.Error("the updater was replaced")
			}
		})
	}
}

// Nothing starts while another process goes back.
func TestLaunchWaits(t *testing.T) {
	c := setUp(t)
	c.put(role{Version: newer, Page: shows, Updater: newer})
	state.Save(c.versionsFile(), state.Versions{Previous: older, Unproven: newer})
	unlock, err := state.Lock(c.path("state", "versions.lock"), true)
	if err != nil {
		t.Fatal(err)
	}
	done := make(chan bool)
	go func() { launch(c, "--incognito"); close(done) }()
	time.Sleep(2 * time.Second)
	if exists(c.application("starts")) {
		t.Error("started in between")
	}
	unlock()
	<-done
	if !exists(c.application("starts")) {
		t.Error("never started")
	}
}

func launch(c *computer, raw string) {
	command := exec.Command(os.Args[0])
	command.Env = append(os.Environ(), "HELPER_ROOT="+c.Root, "HELPER_KEY="+productKey, "HELPER_RAW="+raw)
	command.Run()
	time.Sleep(500 * time.Millisecond) // A proven version goes on alone.
}

func TestLaunch(t *testing.T) {
	const page = `--incognito --proxy-server=p "address  one"`
	const full, plain = "1: " + page + "\n", "1: --incognito --proxy-server=p\n"
	const old = "0: --incognito --proxy-server=p\n"
	for name, test := range map[string]struct {
		start, raw string
		wayBack    bool
		version    string
		starts     string
		unproven   bool
	}{
		"works":                 {"works", page, true, newer, full, false},
		"ends at once":          {"", page, true, newer, full, true},
		"ended by the user":     {"ended", page, true, newer, full, true},
		"crashes once":          {"crash once", page, true, newer, full + plain, false},
		"crashes with one page": {"crash with page", page, true, newer, full + plain, true},
		"always crashes":        {"crash", page, true, older, full + plain + plain + old, false},
		"really crashes":        {"check", page, true, older, full + plain + plain + old, false},
		"crashes without page":  {"crash", "--incognito --proxy-server=p", true, older, plain + plain + old, false},
		"crashes later":         {"crash later", page, true, newer, full, false},
		"nothing to go back to": {"crash", page, false, newer, full + plain + plain, true},
	} {
		t.Run(name, func(t *testing.T) {
			c := setUp(t)
			c.put(role{Version: newer, Page: shows, Updater: newer, Start: test.start})
			os.WriteFile(c.marker(newer), nil, 0o600)
			state.Save(c.versionsFile(), state.Versions{Previous: older, Unproven: newer})
			if !test.wayBack {
				os.Remove(c.installer(older))
			}
			launch(c, test.raw)
			c.expect(t, test.version)
			starts, _ := os.ReadFile(c.application("starts"))
			if string(starts) != test.starts {
				t.Errorf("starts: %q", starts)
			}
			versions := c.versions()
			if (versions.Unproven != "") != test.unproven {
				t.Errorf("%+v", versions)
			}
			if slices.Contains(versions.Broken, newer) != (test.version == older) {
				t.Errorf("%+v", versions)
			}
			if test.version == newer && exists(c.marker(newer)) != test.unproven {
				t.Error("the marker is wrong")
			}
		})
	}
}

func TestWithoutPages(t *testing.T) {
	got := withoutPages([]string{"a", "--proxy-server=http://p", "--APP=https://a", "/app-id=x", "/incognito", "-",
		"--user-data-dir=C:\\x", "--single-argument", "--incognito", "b"})
	if want := []string{"--proxy-server=http://p", "/incognito", "--user-data-dir=C:\\x"}; !slices.Equal(got, want) {
		t.Errorf("%q", got)
	}
}

func TestDataFolder(t *testing.T) {
	home, _ := filepath.EvalSymlinks(t.TempDir())
	t.Setenv("LOCALAPPDATA", home)
	productKey = `Software\DrystoneTest` + fmt.Sprint(time.Now().UnixNano())
	policies := strings.Replace(productKey, `Software\`, `Software\Policies\`, 1)
	at := func(name string) string { return filepath.Join(home, name) }
	os.WriteFile(at("file"), nil, 0o600)
	usual := `Drystone\User Data`
	check := func(want string, arguments ...string) {
		t.Helper()
		if want != "" {
			want = at(want)
		}
		if got := dataFolder(arguments); !strings.EqualFold(got, want) {
			t.Errorf("%q: %s", arguments, got)
		}
	}
	check(usual)
	check("a", "--user-data-dir="+at("a"), "--user-data-dir="+at("b"))
	check("a", "--user-data-dir="+at("a")+`\\`)
	check(usual, "--user-data-directory="+at("a"), "--", "--user-data-dir="+at("b"))
	check(usual, "--user-data-dir", "--user-data-dir="+at("b"))
	check(usual, "--user-data-dir="+at("file"))
	check("", "--headless=new")
	check("a", "--headless", "--user-data-dir="+at("a"))
	if err := windows.SetValue(policies, "UserDataDir", at("policy")); err != nil {
		// GitHub's machine allows it. Ordinary users can't write their own policies.
		t.Logf("policies not tested: %v", err)
		return
	}
	defer windows.DeleteKey(policies)
	check("policy", "--user-data-dir="+at("a"))
	windows.SetValue(policies, "UserDataDir", `${local_app_data}\x`)
	check("")
}

func TestFoldersStayApart(t *testing.T) {
	c := setUp(t)
	database, err := os.ReadFile("testdata/web-data.db") // Format 100.
	if err != nil {
		t.Fatal(err)
	}
	folders := map[string]string{"free": t.TempDir(), "in use": t.TempDir()}
	for _, folder := range folders {
		os.MkdirAll(filepath.Join(folder, "Default"), 0o700)
		os.WriteFile(filepath.Join(folder, "Default", "Web Data"), database, 0o600)
		if err := profile.Save(folder, c.copies(newer, folder)); err != nil {
			t.Fatal(err)
		}
		os.WriteFile(filepath.Join(folder, "Default", "Web Data"), []byte("newer"), 0o600)
	}
	end := openAs(t, folders["in use"])
	// Left over after a power cut.
	os.WriteFile(filepath.Join(folders["free"], "lockfile"), nil, 0o600)
	c.putBack(newer)
	for owner, restored := range map[string]bool{"free": true, "in use": false} {
		data, _ := os.ReadFile(filepath.Join(folders[owner], "Default", "Web Data"))
		if (string(data) != "newer") != restored {
			t.Errorf("%s: %d bytes", owner, len(data))
		}
	}
	end()
	if inUse(folders["in use"]) {
		t.Error("still in use after the end of the browser")
	}
}

func TestRegister(t *testing.T) {
	c := setUp(t)
	os.Remove(c.path(updater))
	source := c.application(older, updater)
	os.WriteFile(c.marker(newer), nil, 0o600)
	state.Save(c.versionsFile(), state.Versions{Unproven: newer, Broken: []string{older}})
	t.Setenv("DRYSTONE_UPDATING", "1")
	if err := c.Register(source); err != nil || hasTask() || exists(c.path(updater)) {
		t.Errorf("an update registered: %v", err)
	}
	t.Setenv("DRYSTONE_UPDATING", "")
	before, _ := windows.Value(syscall.HKEY_CURRENT_USER, runKey, "Drystone Update")
	if err := c.Register(source); err != nil {
		t.Fatal(err)
	}
	run, _ := windows.Value(syscall.HKEY_CURRENT_USER, runKey, "Drystone Update")
	if before != "" || hasTask() == (run != "") {
		t.Errorf("task: %v, at sign-in: %q", hasTask(), run)
	}
	if os.Getenv("CI") != "" {
		// Windows really starts the updater, with the right argument.
		name, _, _ := taskName()
		if err := schtasks("/Run", "/TN", name); err != nil {
			t.Error(err)
		}
		for i := 0; i < 300 && !exists(c.path("ran")); i++ {
			time.Sleep(100 * time.Millisecond)
		}
		if !exists(c.path("ran")) {
			t.Error("the task did not start the updater")
		}
		time.Sleep(time.Second) // Until it has ended, its file can't be deleted.
	}
	if versions := c.versions(); versions.Unproven != "" || versions.Broken != nil || !exists(c.path(updater)) {
		t.Errorf("%+v", versions)
	}
	if err := c.Unregister(); err != nil {
		t.Error(err)
	}
	run, _ = windows.Value(syscall.HKEY_CURRENT_USER, runKey, "Drystone Update")
	if hasTask() || run != "" || exists(c.Root) {
		t.Errorf("still there: task %v, at sign-in %q, folder %v", hasTask(), run, exists(c.Root))
	}
}

func TestRepair(t *testing.T) {
	c := setUp(t)
	source := filepath.Join(t.TempDir(), "new")
	os.WriteFile(source, []byte("new"), 0o700)
	trial := state.Versions{Previous: older, Unproven: newer, Crashes: 1}
	state.Save(c.versionsFile(), trial)
	repair := func(want string) {
		t.Helper()
		if err := c.Repair(source); err != nil {
			t.Error(err)
		}
		if text, _ := os.ReadFile(c.path(updater)); string(text) != want {
			t.Errorf("updater %q, not %q", text, want)
		}
	}
	t.Cleanup(func() { c.Unregister() }) // The task is real.
	repair("old updater")
	os.Remove(c.path(updater))
	unlock, err := state.Lock(c.path("state", "update.lock"), false)
	if err != nil {
		t.Fatal(err)
	}
	repair("") // An update is at it.
	unlock()
	repair("new")
	if now := c.versions(); now.Previous != older || now.Unproven != newer || now.Crashes != 1 {
		t.Errorf("the trial is over: %+v", now)
	}
}

// The running updater can be replaced.
func TestReplaceTheRunningUpdater(t *testing.T) {
	c := setUp(t)
	role{Kind: "browser", Version: older, Start: "works"}.write(c.self, c.path(updater))
	running := exec.Command(c.path(updater), "chrome.exe")
	if err := running.Start(); err != nil {
		t.Fatal(err)
	}
	source := filepath.Join(t.TempDir(), "new")
	os.WriteFile(source, []byte("new"), 0o700)
	// As a virus scanner that looks at it.
	name, _ := syscall.UTF16PtrFromString(c.path(updater))
	file, err := syscall.CreateFile(name, syscall.GENERIC_READ, syscall.FILE_SHARE_READ, nil, syscall.OPEN_EXISTING, 0, 0)
	if err != nil {
		t.Fatal(err)
	}
	time.AfterFunc(time.Second, func() { syscall.CloseHandle(file) })
	if err := c.replaceUpdater(source); err != nil {
		t.Error(err)
	}
	if text, _ := os.ReadFile(c.path(updater)); string(text) != "new" {
		t.Error("not replaced")
	}
	running.Wait()
	c.clean()
	if left, _ := filepath.Glob(c.path("state", "updater-*")); len(left) > 0 {
		t.Errorf("left: %q", left)
	}
}

// Nothing that a test started goes on afterwards.
func TestOutputEndsHelpers(t *testing.T) {
	ctx, cancel := context.WithTimeout(context.Background(), 3*time.Second)
	defer cancel()
	begin := time.Now()
	_, err := output(ctx, filepath.Join(windows.Folder(), "cmd.exe"), "/c", "ping -n 60 127.0.0.1")
	if err == nil || time.Since(begin) > 10*time.Second {
		t.Errorf("%v after %v", err, time.Since(begin))
	}
}

func TestNotEnoughSpace(t *testing.T) {
	if err := enoughSpace(t.TempDir(), 1<<60); err == nil || !strings.Contains(err.Error(), "not enough") {
		t.Error(err)
	}
}
