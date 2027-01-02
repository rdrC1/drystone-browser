#!/usr/bin/env bash
# Builds a version of the test app with the Android SDK alone.
# Usage: updater/testapp/build.sh <output.apk> <version code> <keystore> [other package name]
# VERSION_NAME replaces the version name 1.0.0.<version code>.
# ANDROID_HOME must have a platform and build tools. EXTRA_MB adds data, 1 MB by default.
set -euo pipefail

here=$(cd "$(dirname "$0")" && pwd)
output=$(realpath "${1:?output}")
code=${2:?version code}
keystore=$(realpath "${3:?keystore}")
package=${4:-io.github.rdrc1.drystone.updatertest}
platform=$(find "$ANDROID_HOME"/platforms/android-37.0/ -name android.jar)
tools=$ANDROID_HOME/build-tools/37.0.0
updater=$here/..

work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
mkdir "$work"/{assets,classes,dex,gen}
head -c "${EXTRA_MB:-1}M" /dev/urandom > "$work/assets/data"

"$tools/aapt2" compile --dir "$updater/res" -o "$work/updater.zip"
"$tools/aapt2" compile --dir "$here/res" -o "$work/app.zip"
"$tools/aapt2" link -o "$work/app.apk" -I "$platform" --manifest "$here/AndroidManifest.xml" \
  --java "$work/gen" --extra-packages io.github.rdrc1.drystone.updater -A "$work/assets" \
  --rename-manifest-package "$package" --version-code "$code" --version-name "${VERSION_NAME:-1.0.0.$code}" \
  "$work/updater.zip" "$work/app.zip"
find "$updater/java" "$here/src" "$work/gen" -name '*.java' > "$work/sources"
javac --release 17 -Xlint:all,-options,-deprecation -Werror -classpath "$platform" \
  -d "$work/classes" "@$work/sources"
"$tools/d8" --release --min-api 29 --lib "$platform" --output "$work/dex" \
  $(find "$work/classes" -name '*.class')
(cd "$work/dex" && zip -q "$work/app.apk" classes.dex)
"$tools/zipalign" -f 4 "$work/app.apk" "$work/aligned.apk"
"$tools/apksigner" sign --ks "$keystore" --ks-pass pass:updatertest --out "$output" "$work/aligned.apk"
