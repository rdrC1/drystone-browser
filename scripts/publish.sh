#!/usr/bin/env bash
# Publishes a signed and tested release. Runs on GitHub, in the checkout the release is built from.
# Usage: scripts/publish.sh <Chromium version> <tag> <folder with the files>
# The files must have been checked before.
set -euo pipefail

usage="usage: scripts/publish.sh <Chromium version> <tag> <folder with the files>"
version=${1:?$usage}
tag=${2:?$usage}
folder=$(realpath "${3:?$usage}")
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
git add chromium-version.txt releases.txt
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
