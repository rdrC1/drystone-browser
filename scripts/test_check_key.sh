#!/usr/bin/env bash
# Tests scripts/check_key.sh with throwaway keys: does it find each mistake, and keep the secrets?
# Usage: scripts/test_check_key.sh <APK with the final app id> <its version code>
set -euo pipefail

usage="usage: scripts/test_check_key.sh <APK with the final app id> <its version code>"
apk=$(realpath "${1:?$usage}")
code=${2:?$usage}
scripts=$(cd "$(dirname "$0")" && pwd)
certificate=$scripts/../signing-certificate.pem
[ ! -e "$certificate" ] || { echo "Not with a real certificate." >&2; exit 1; }
work=$(mktemp -d)
trap 'rm -rf "$work" "$certificate"' EXIT
mkdir "$work"/{one,two}
node "$scripts/test_signing_key.mjs" "$work/one" > /dev/null
node "$scripts/test_signing_key.mjs" "$work/two" > /dev/null
key=$(cat "$work/one/SIGNING_KEY")
password=$(cat "$work/one/SIGNING_KEY_PASSWORD")
other_key=$(cat "$work/two/SIGNING_KEY")
other_password=$(cat "$work/two/SIGNING_KEY_PASSWORD")

# expect <what> <expected answer> <SIGNING_KEY> <SIGNING_KEY_PASSWORD>
expect() {
  local output status=0 expected_status=1
  if [ "$2" = "EVERYTHING IS RIGHT" ]; then expected_status=0; fi
  output=$(SIGNING_KEY=$3 SIGNING_KEY_PASSWORD=$4 "$scripts/check_key.sh" "$apk" "$code" 2>&1) ||
    status=$?
  if [ "$status" != "$expected_status" ] || ! grep -qF "$2" <<< "$output"; then
    echo "FAILED: $1"
    echo "$output"
    exit 1
  fi
  # No six characters in a row of the key or the password may appear, and nothing may stay behind.
  OUTPUT=$output KEY=$key PASSWORD=$password python3 -I -c '
import os, sys
for value in os.environ["KEY"], os.environ["PASSWORD"]:
    for start in range(len(value) - 5):
        if value[start:start + 6] in os.environ["OUTPUT"]:
            sys.exit(1)' || { echo "LEAKED: $1"; exit 1; }
  [ ! -e "$certificate" ] || { echo "LEFT BEHIND: $1"; exit 1; }
  echo "ok: $1"
}

good="EVERYTHING IS RIGHT"
file=$(cat "$work/one/key-file")
other_file=$(cat "$work/two/key-file")
expect "right values" "$good" "$key" "$password"
expect "line breaks in the key" "$good" "$(fold -w 76 <<< "$key")"$'\n' "$password"
expect "whole key file" "$good" "$file" "$password"
expect "whole key file, Windows line breaks" "$good" "${file//$'\n'/$'\r\n'}" "$password"
expect "whole key file on one line" "$good" "${file//$'\n'/ }" "$password"
expect "whole key file without line breaks" "$good" "${file//$'\n'/}" "$password"
expect "key file without its last line" "$good" "${file%-----END*}" "$password"
expect "only the key's part of the file" "$good" "${file%-----BEGIN*}" "$password"
expect "spaces around the password" "$good" "$key" " $password"$'\n'
expect "small letters" "$good" "$key" "${password,,}"
expect "no key" "SIGNING_KEY is missing" "" "$password"
expect "no password" "SIGNING_KEY_PASSWORD is missing" "$key" ""
expect "nothing" "SIGNING_KEY is missing" "" ""
expect "only a space" "SIGNING_KEY_PASSWORD is missing" "$key" " "
expect "swapped" "are swapped" "$password" "$key"
expect "swapped, whole key file" "are swapped" "$password" "$file"
expect "password twice" "SIGNING_KEY is cut off or damaged" "$password" "$password"
expect "key twice" "SIGNING_KEY_PASSWORD does not look" "$key" "$key"
expect "key cut off" "SIGNING_KEY is cut off" "${key:0:2000}" "$password"
expect "key cut off by one character" "SIGNING_KEY is cut off" "${key:0:-1}" "$password"
expect "key file cut off in the key" "SIGNING_KEY is cut off" "${file:0:1500}" "$password"
expect "key file cut off in the certificate" "certificate in SIGNING_KEY is cut off" \
  "${file:0:-300}" "$password"
expect "beginning of the key missing" "does not contain the key" "${key:4}" "$password"
expect "text instead of the key" "does not contain the key" "c29tZXRoaW5n" "$password"
expect "only the certificate" "not the part with the key" \
  "-----BEGIN CERTIFICATE-----${file#*-----BEGIN CERTIFICATE-----}" "$password"
expect "certificate of another key" "belongs to another key" \
  "${file%-----BEGIN*}-----BEGIN CERTIFICATE-----${other_file#*-----BEGIN CERTIFICATE-----}" \
  "$password"
expect "password cut off" "SIGNING_KEY_PASSWORD does not look" "$key" "${password:0:-1}"
expect "password of another key" "does not open the key" "$key" "$other_password"
expect "another key" "does not open the key" "$other_key" "$password"
last=${password: -1}
if [ "$last" = A ]; then last=B; else last=A; fi
expect "one wrong letter" "does not open the key" "$file" "${password:0:-1}$last"

SIGNING_KEY=$file SIGNING_KEY_PASSWORD=$password \
  "$scripts/check_key.sh" "$apk" "$code" "$work/output.pem" > /dev/null
[ "$(cat "$work/output.pem")" = "$(cat "$work/one/signing-certificate.pem")" ]
echo "ok: writes the certificate and nothing else"

cp "$work/one/signing-certificate.pem" "$certificate"
SIGNING_KEY=$key SIGNING_KEY_PASSWORD=$password "$scripts/check_key.sh" "$apk" "$code" |
  grep -F "belongs to signing-certificate.pem"
! SIGNING_KEY=$other_key SIGNING_KEY_PASSWORD=$other_password \
  "$scripts/check_key.sh" "$apk" "$code" > "$work/output"
grep -F "does not belong to signing-certificate.pem" "$work/output"
echo "All tests passed."
