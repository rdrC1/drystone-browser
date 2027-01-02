# Releases for PC

Switched off: there has been no PC release yet. `.github/workflows/desktop-release.yml` has no schedule
and only looks at what it would do.

## What happens

1. **Plan.** `pc_release.py plan` compares the newest stable Chromium for this system, and our own
   changes, with the last release that installed copies know about.
2. **Build.** `desktop-linux.yml` builds the package from nothing. The last output folder can come from
   any branch, so a release does not continue from it.
3. **Sign.** The only job that can read the key. Before the key is there, it compares the updater in the
   package with the one in this source code: installed copies can only be updated by it.
4. **Test.** The signed package is installed, opens a page with the sandbox on and is removed. Then
   copies of it go through `desktop/updater/test/real.py`, with keys that are thrown away.
5. **Publish.** A tag with the exact source code, then the release, then a download of the published file.
   Only if it is the signed one, the description goes to the branch `pc-updates`, and installed
   copies hear about it.

If a step fails, an issue with the label `pc-release-failed` opens. Each release is tried twice, and then
once a day. If a release was published but not announced, nobody gets it. The next run makes one with the
next number. After two of them, nothing more is released until somebody starts the workflow by hand and types
the name of the next release.

## Apart from the phone app

- Nothing here writes to `main`. The phone app's releases do, and would fail if it moved at that moment.
- PC tags begin with `linux-` or `windows-`, which `scripts/release.py` ignores.
- **Never mark a PC release as the latest.** Phones read `releases/latest`. Publishing checks this, and
  marks the phone app's newest release again if GitHub did it on its own.
- It has its own key, environment and group of runs, uses no cache, and does not start or go on with a build while
  the phone app needs the machines.

## Before it is switched on

1. Both public keys are in `desktop/updater/internal/config/config.go`. Without them the plan stops. This
   has to come first: GitHub makes a missing environment by itself, without protection.
2. The environment `pc-release` only allows `main`, and has the secret `PC_SIGNING_KEY`.
3. `PC_RELEASES` is `yes` in the workflow.
4. Somebody starts the workflow by hand and types the name of the first release. A schedule alone never makes
   the first one. Add it afterwards, at other minutes than `release.yml`.

To stop all releases, set `PC_RELEASES` to `no`, and cancel a run that is going: it keeps the old value.
Don't start old runs again.

`test_pc_release.py` takes ten seconds. It goes from the plan to the announcement on copies of a small
repository.
