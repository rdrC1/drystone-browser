#!/usr/bin/env bash
# Installs Android's build tools in the version that our scripts use, if they are not there yet.
# GitHub's machines come with some versions, but these change.
# Usage: scripts/install_build_tools.sh
set -euo pipefail

version=37.0.0
tools=$ANDROID_HOME/build-tools/$version
if [ ! -x "$tools/apksigner" ]; then
  # "yes" always ends with an error here, which must not count.
  set +o pipefail
  yes 2> /dev/null | "$ANDROID_HOME/cmdline-tools/latest/bin/sdkmanager" --install \
    "build-tools;$version" > /dev/null
  set -o pipefail
fi
for tool in aapt2 apksigner zipalign; do
  [ -x "$tools/$tool" ] || { echo "$tools/$tool is missing." >&2; exit 1; }
done
