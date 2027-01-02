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
patents. Linux uses the graphics card (VA-API) and the system's FFmpeg library, see below.


## H.264 and AAC on Linux

AAC, and H.264 where the graphics card can't take it, are decoded with the FFmpeg library of the
system (`libavcodec`, FFmpeg 4.4 to 9). Most systems have it. If sites say that a video can't be
played, install it and restart Drystone:

| System | Command |
| --- | --- |
| Fedora | `sudo dnf install libavcodec-free openh264` |
| Ubuntu, Debian, Mint | `sudo apt install ffmpeg` |
| Arch, Manjaro | `sudo pacman -S ffmpeg` |

Drystone never downloads a decoder by itself. Without one, sites are told so, and most of them send
another format.

How it works: each process with websites gets a decoder process of its own. It loads the library,
then gives up files, network and devices before it sees the first byte of a video, and it ends when
no video has played for a while. Only libraries that belong to the system are loaded. Before
Drystone tells sites that a format plays, it decodes a short clip and checks the result.
The code is in `media/system_codecs` of the patch `linux/0401`. Video calls don't use the library:
there, H.264 needs the graphics card, and VP8, VP9 and AV1 always work.

`scripts/check_codecs.py` proves while packing that no decoder of our own is in any file.
