#!/usr/bin/env python3
"""Finds the build that the next one can continue from.

    desktop/build/last_build.py <workflow file> <system>

Prints "folder=<run>" for the newest run that kept its output folder, and "compiled=<run>" if a
newer one failed but kept what it had compiled. Needs GH_TOKEN and GITHUB_REPOSITORY.
"""

import json
import os
import subprocess
import sys


def ask(path):
    answer = subprocess.run(["gh", "api", f"repos/{os.environ['GITHUB_REPOSITORY']}/{path}"],
                            check=True, capture_output=True, timeout=60)
    return json.loads(answer.stdout)


def newest(name, workflow):
    """The newest run with this artifact, if possible of the same branch, which has the fewest
    differences. Only runs of our own workflow count: a pull request from
    someone else could upload an artifact with the same name."""
    kept = ask(f"actions/artifacts?name={name}&per_page=30")["artifacts"]
    branch = os.environ.get("GITHUB_REF_NAME")
    for artifact in sorted(kept, reverse=True, key=lambda item: (
            item["workflow_run"]["head_branch"] == branch, item["id"])):
        run = ask(f"actions/runs/{artifact['workflow_run']['id']}")
        if (not artifact["expired"] and run["event"] in ("push", "workflow_dispatch")
                and run["path"] == f".github/workflows/{workflow}"
                and run["head_repository"]["full_name"] == run["repository"]["full_name"]):
            return run["id"]
    return 0


def main(workflow, system):
    folder = newest(f"{system}-folder", workflow)
    compiled = newest(f"{system}-compiled", workflow)
    if folder:
        print(f"folder={folder}")
    if compiled > folder:
        print(f"compiled={compiled}")


if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    main(*sys.argv[1:])
