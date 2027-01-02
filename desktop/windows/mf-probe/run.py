"""Runs probe.exe on every clip, on broken copies too, and compares pictures with FFmpeg's."""
import hashlib, pathlib, random, subprocess, sys

here = pathlib.Path(__file__).resolve().parent
probe, work = sys.argv[1], pathlib.Path(sys.argv[2])
work.mkdir(parents=True, exist_ok=True)


def run(*args):
    result = subprocess.run([probe, *map(str, args)], capture_output=True, text=True, timeout=120)
    print(result.stdout, end="")
    if result.returncode:
        print(f"  EXIT CODE {result.returncode:#x}")


def hashes(path):
    return [line.split(",")[-1].strip() for line in path.read_text().splitlines() if not line.startswith("#")]


for clip in sorted((here / "clips").glob("*.aac")):
    run(clip)
for clip in sorted((here / "clips").glob("*.h264")):
    dump = work / (clip.stem + ".nv12")
    run(clip, dump)
    wanted = hashes(clip.with_suffix(".md5"))
    size = int([l for l in clip.with_suffix(".md5").read_text().splitlines() if not l.startswith("#")][0].split(",")[4])
    data = dump.read_bytes() if dump.exists() else b""
    got = [hashlib.md5(data[i:i + size]).hexdigest() for i in range(0, len(data), size)]
    print(f"  PICTURES equal to FFmpeg: {sum(a == b for a, b in zip(got, wanted))} of {len(wanted)}")

random.seed(1)
print("BROKEN AND CUT FILES")
for name in ["lc.aac", "he2.aac", "frag360.h264"]:
    original = (here / "clips" / name).read_bytes()
    for number in range(4):
        data = bytearray(original)
        if number == 0:
            data = data[: len(data) // 2]
        else:
            for _ in range(20 * number * number):
                data[random.randrange(20, len(data))] = random.randrange(256)
        broken = work / f"broken{number}-{name}"
        broken.write_bytes(data)
        run(broken)
