#!/usr/bin/env python3
"""Proves that a Windows build has no H.264 or AAC decoder or encoder of its own.

The Windows counterpart of scripts/check_codecs.py. chrome.dll carries no list of its names, so
this reads the names that the compiled files which go into it define.

    desktop/windows/check_codecs.py <work folder> [--nm <llvm-nm>]

Exit code: 0 = none found, 1 = found some, 2 = the check could not run.
"""

import argparse
import pathlib
import re
import subprocess
import sys
import tempfile

# FFmpeg's decoders and Cisco's OpenH264, as Windows names them. FFmpeg's reader for .aac files
# may stay: it only finds the start of each packet.
FORBIDDEN = re.compile(
    r"^(ff|avpriv)_\w*h264"
    r"|^ff_aac(?!_(parser|demuxer|ac3_parse)$)"
    r"|^ff_(sbr|ps_)"
    r"|^Wels|^\?[^@]*Wels|@Wels\w*@"
    r"|OpenH264(VideoEncoder|EncoderTemplate)")

# These have to be there. If not, the names are missing and the check proves nothing.
EXPECTED = {"ff_flac_decoder", "ff_mp3_decoder", "ff_vorbis_decoder", "ff_aac_parser",
            "ff_mov_demuxer"}

# Where codecs and their users are compiled.
FOLDERS = ["third_party/ffmpeg", "third_party/openh264", "media"]


def names_in(objects, nm):
    with tempfile.TemporaryDirectory() as folder:
        arguments = pathlib.Path(folder, "files.txt")
        arguments.write_text("".join(f'"{path.as_posix()}"\n' for path in objects))
        output = subprocess.run(
            [nm, "--defined-only", "--format=just-symbols", f"@{arguments}"],
            check=True, capture_output=True, text=True, errors="replace").stdout
    # Some names carry a suffix from the optimiser, such as ff_flac_decoder.llvm.123.
    return {line.split(".llvm.")[0] for line in output.splitlines()
            if line and not line.endswith(":")}


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("work", type=pathlib.Path)
    parser.add_argument("--nm")
    options = parser.parse_args()
    source = options.work / "src"
    nm = options.nm or source / "third_party/llvm-build/Release+Asserts/bin/llvm-nm.exe"
    objects = [path for folder in FOLDERS
               for path in sorted((source / "out/release/obj" / folder).rglob("*.obj"))]
    if not objects:
        raise ValueError("no compiled files found")
    names = names_in(objects, str(nm))

    if missing := EXPECTED - names:
        raise ValueError(f"names missing: {', '.join(sorted(missing))}")
    if found := sorted(name for name in names if FORBIDDEN.search(name)):
        print(f"{len(found)} parts of H.264 or AAC codecs are in the build:")
        print("\n".join(f"  {name}" for name in found[:20]))
        return 1
    print(f"No H.264 or AAC codec among {len(names)} names in {len(objects)} compiled files.")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (OSError, ValueError, subprocess.CalledProcessError) as error:
        print(f"Could not check: {error}", file=sys.stderr)
        sys.exit(2)
