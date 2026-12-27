#!/usr/bin/env bash
# Publishes a signed and tested release. Runs on GitHub, in the checkout the release is built from.
# Usage: scripts/publish.sh <Chromium version> <tag> <folder with the files> [<name and checksum of the output folder> [<checksum of the unsigned app>]]
# The last one is for a release that continued from another: the next one only continues from it if
# a comparison of this app succeeded.
# The files must have been checked before.
set -euo pipefail

usage="usage: scripts/publish.sh <Chromium version> <tag> <folder with the files>"
version=${1:?$usage}
tag=${2:?$usage}
folder=$(realpath "${3:?$usage}")
last_build=${4:-}
app=${5:-}
cd "$(dirname "$0")/.."

# Clear away what a failed attempt left behind. A published release is never touched.
if [ "$(gh release view "$tag" --json isDraft --jq .isDraft 2> /dev/null)" = true ]; then
  gh release delete "$tag" --yes
fi
if gh release view "$tag" > /dev/null 2>&1; then
  echo "$tag is already published." >&2
  exit 1
fi
if git ls-remote --exit-code origin "refs/tags/$tag" > /dev/null; then
  git push origin --delete "refs/tags/$tag"
  git tag --delete "$tag" 2> /dev/null || true
fi

git config user.name "github-actions[bot]"
git config user.email "41898282+github-actions[bot]@users.noreply.github.com"
echo "$version" > chromium-version.txt
grep -qxF "$tag" releases.txt || echo "$tag" >> releases.txt
# The next release continues from this one, or starts from nothing if its folder was not kept.
# The line comes from the machine that built the app, so nothing but the known form gets in.
last_build="$last_build${app:+ $app}"
if ! [[ "$last_build" =~ ^last-build-[A-Za-z0-9_-]+(\ [0-9a-f]{64}){1,2}$ ]]; then last_build=; fi
echo "$last_build" > last-build.txt
# The first release of a new series brings Google's speed profile, and the others keep it:
# scripts/prepare.sh. Without this file they would only take longer to build.
series=$(cut -d . -f 3 <<< "$version")
if ! grep -q "^$series " speed-profile.txt; then
  address=https://chromium.googlesource.com/chromium/src/+/refs/tags/$version/chrome/build/android-arm64.orderfile.txt
  profile=$(curl -fsS --retry 5 "$address?format=TEXT" | base64 -d) || true
  if [[ "$profile" =~ ^[A-Za-z0-9_-]{44}$ ]]; then echo "$series $profile" > speed-profile.txt; fi
fi
git add chromium-version.txt releases.txt speed-profile.txt last-build.txt
git commit -m "Release $tag"
git tag "$tag"
git push origin "refs/tags/$tag"

# A draft first: the updater never sees a release without its files, and once it is
# published, GitHub does not let anyone change it.
gh release create "$tag" --draft --verify-tag --title "Drystone $tag" \
  --notes "Based on Chromium $version. Installed copies update themselves. For a first installation, download Drystone.apk." \
  "$folder"/{Drystone.apk,Drystone.apk.gz,SHA256SUMS,update.json}
gh release edit "$tag" --draft=false --latest

# main may have moved on during the build.
git fetch origin main
git checkout -B main origin/main
git merge --no-edit "$tag"
git push origin main
