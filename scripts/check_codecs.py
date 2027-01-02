#!/usr/bin/env python3
"""Proves that a built app has no H.264 or AAC decoder or encoder of its own.

Both formats are covered by patents, so the app has to use those of the phone or the PC. This
reads the names of all functions and tables in the finished programs, before these are stripped.

    scripts/check_codecs.py <work folder>             the phone app
    scripts/check_codecs.py <browser> [<library>...]  a PC build with everything in its package

Exit code: 0 = none found, 1 = found some, 2 = the check could not run.
"""

import pathlib
import re
import subprocess
import sys

# FFmpeg's decoders and Cisco's OpenH264. FFmpeg's reader for .aac files may stay: it
# only finds the start of each packet.
FORBIDDEN = re.compile(
    r"^(ff|avpriv)_\w*h264"
    r"|^ff_aac(?!_(parser|demuxer|ac3_parse)$)"
    r"|^ff_(sbr|ps_)"
    r"|^_ZNK?\d+Wels|^_ZN12_GLOBAL__N_1\d+Wels|^Wels"
    r"|OpenH264(VideoEncoder|EncoderTemplate)")

# These have to be there. If not, the names are missing and the check proves nothing.
EXPECTED = {"ff_flac_decoder", "ff_mp3_decoder", "ff_vorbis_decoder", "ff_aac_parser",
            "ff_mov_demuxer"}


def names_in(file, nm):
    output = subprocess.run([nm, file], check=True, capture_output=True, text=True).stdout
    names = (line.split()[-1] for line in output.splitlines())
    # Some names carry a suffix from the optimiser, such as ff_flac_decoder.llvm.123.
    names = {name.split(".llvm.")[0] for name in names}
    if not names:
        raise ValueError(f"{file} has no names, so there is nothing to check.")
    return names


def main(files):
    nm = "nm"
    if files[0].is_dir():
        source = files[0] / "src"
        files = [source / "out/release/lib.unstripped/libchrome.so"]
        nm = source / "third_party/llvm-build/Release+Asserts/bin/llvm-nm"
    names = {file: names_in(file, nm) for file in files}

    if missing := EXPECTED - names[files[0]]:
        raise ValueError(f"names missing from {files[0]}: {', '.join(sorted(missing))}")
    found = {file: sorted(filter(FORBIDDEN.search, names[file])) for file in files}
    for file, parts in found.items():
        if parts:
            print(f"{len(parts)} parts of H.264 or AAC codecs are in {file.name}:")
            print("\n".join(f"  {name}" for name in parts[:20]))
    if any(found.values()):
        return 1
    print(f"No H.264 or AAC codec among {sum(map(len, names.values()))} names in "
          f"{len(files)} files.")
    return 0


if __name__ == "__main__":
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    try:
        sys.exit(main([pathlib.Path(name) for name in sys.argv[1:]]))
    except (OSError, ValueError, subprocess.CalledProcessError) as error:
        print(f"Could not check: {error}", file=sys.stderr)
        sys.exit(2)
