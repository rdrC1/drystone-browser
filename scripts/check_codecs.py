#!/usr/bin/env python3
"""Proves that a built app has no H.264 or AAC decoder or encoder of its own.

Both formats are covered by patents, so the app has to use the phone's. This reads the
names of all functions and tables in the finished library.

    scripts/check_codecs.py <work folder>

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


def main():
    source = pathlib.Path(sys.argv[1], "src")
    library = source / "out/release/lib.unstripped/libchrome.so"
    nm = source / "third_party/llvm-build/Release+Asserts/bin/llvm-nm"
    output = subprocess.run([nm, "--format=just-symbols", library], check=True,
                            capture_output=True, text=True).stdout
    # Some names carry a suffix from the optimiser, such as ff_flac_decoder.llvm.123.
    names = {line.split(".llvm.")[0] for line in output.splitlines()}

    if missing := EXPECTED - names:
        raise ValueError(f"names missing from {library}: {', '.join(sorted(missing))}")
    if found := sorted(name for name in names if FORBIDDEN.search(name)):
        print(f"{len(found)} parts of H.264 or AAC codecs are in the app:")
        print("\n".join(f"  {name}" for name in found[:20]))
        return 1
    print(f"No H.264 or AAC codec among {len(names)} names.")
    return 0


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    try:
        sys.exit(main())
    except (OSError, ValueError, subprocess.CalledProcessError) as error:
        print(f"Could not check: {error}", file=sys.stderr)
        sys.exit(2)
