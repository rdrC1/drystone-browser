#!/usr/bin/env python3
"""Shows that check_codecs.py can pass and can fail, with small compiled files of our own.
Needs a C compiler (cc) and nm."""

import pathlib
import subprocess
import sys
import tempfile

CHECK = pathlib.Path(__file__).with_name("check_codecs.py")
CLEAN = ["ff_flac_decoder", "ff_mp3_decoder", "ff_vorbis_decoder", "ff_aac_parser",
         "ff_mov_demuxer", "ff_aac_demuxer", "ff_h263_decoder"]


def check(names):
    with tempfile.TemporaryDirectory() as work:
        folder = pathlib.Path(work, "src/out/release/obj/third_party/ffmpeg")
        folder.mkdir(parents=True)
        code = folder / "a.c"
        code.write_text("".join(f"int {name};\n" for name in names))
        subprocess.run(["cc", "-c", code, "-o", folder / "a.obj"], check=True)
        return subprocess.run([sys.executable, CHECK, work, "--nm", "nm"],
                              capture_output=True).returncode


assert check(CLEAN) == 0, "a clean build must pass"
for bad in ["ff_h264_decoder", "ff_h264_idct_add", "ff_aac_decoder", "ff_aac_latm_decoder",
            "ff_sbr_apply", "WelsCreateDecoder"]:
    assert check(CLEAN + [bad]) == 1, f"{bad} must be found"
assert check(["ff_mov_demuxer"]) == 2, "a build without names proves nothing"
print("All checks of check_codecs.py passed.")
