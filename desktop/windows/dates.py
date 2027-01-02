"""Gives every source file the same old date, as scripts/reuse.py does on Linux: compiler modules
contain the dates, so without this no machine can use what another one compiled.

    python desktop/windows/dates.py <work folder>
"""

import os
import sys

OLD = 1577836800  # 2020-01-01, the same as in scripts/reuse.py

source = os.path.join(os.path.realpath(sys.argv[1]), "src")
count, skipped = 0, []
for folder, folders, files in os.walk(source):
    folders[:] = [name for name in folders
                  if name != ".git" and not (folder == source and name == "out")]
    for name in files:
        if name != ".git":
            path = os.path.join(folder, name)
            try:
                os.utime(path, (OLD, OLD))
                count += 1
            except OSError as error:
                # Links whose target Windows can't open or that was left out of the download.
                skipped.append(str(error))
for error in skipped:
    print(f"Not dated: {error}")
print(f"{count} source files dated, {len(skipped)} not")
if len(skipped) > 1000:
    sys.exit("Too many files can't be dated: other machines could not use what this one compiles.")
