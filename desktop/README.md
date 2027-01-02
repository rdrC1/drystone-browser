# Drystone for PC

Linux and Windows. Work in progress: there is no PC release yet. The phone app is everything
outside this folder, and nothing here changes it.

| Path | What it is |
| --- | --- |
| `chromium-version.txt` | The Chromium release of the PC builds, apart from the phone app's |
| `args/` | Build settings: `common.gn` and one file per system |
| `patches/series` | Which patches apply, in order: the phone app's, then `patches/common`, `patches/linux`, `patches/windows` |
| `scripts/prepare.py` | Downloads Chromium, applies the patches and writes the settings, on Linux and Windows |
| `features/` | Our own code that only PCs have, copied to `src/drystone/desktop/` |
| `updater/` | The PC updater |
| `linux/`, `windows/` | Packages |

## Build

On Linux (x86-64 Ubuntu 24.04, 16 GB of memory, 70 GB of free disk):

    desktop/scripts/prepare.py ~/drystone-pc
    export PATH=~/drystone-pc/depot_tools:$PATH DEPOT_TOOLS_UPDATE=0
    cd ~/drystone-pc/src && build/install-build-deps.sh && autoninja -C out/release chrome

## Package and install (Linux)

    desktop/linux/package.py <folder of the build> <folder for the archive>

Unpack the archive and run its `install.sh`. It installs into `~/.local/share/drystone` and adds
the menu entry. From then on it updates itself, see `updater/README.md`. On Ubuntu 23.10 and newer it asks for the password once, for the rule that
Chromium's sandbox needs there.

## What differs from the phone app

H.264 and AAC: a PC build has no decoder of its own either, because both formats are covered by
patents. H.264 plays where the graphics card decodes it (VA-API). AAC does not play yet, so sites
are told to send other formats.

## H.264 and AAC on Windows

Windows decodes both. AAC goes to Windows' AAC decoder. H.264 goes to the graphics card, and where
that can't take it (old cards, virtual machines) to Windows' own software decoder.
`desktop/windows/check_codecs.py` proves after a build that none of our own is in it.

**Windows N** editions come without these decoders. Sites are then told that AAC can't be played,
and H.264 only plays where the graphics card decodes it. To add them: Settings → System →
Optional features → View features → Media Feature Pack, then restart the PC.
