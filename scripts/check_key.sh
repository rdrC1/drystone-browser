#!/usr/bin/env bash
# Checks the two secrets with the signing key, and says what is wrong with them.
# Usage: scripts/check_key.sh <any APK with the final app id> <its version code> [output.pem]
# If SIGNING_KEY is the whole key file, its public certificate is written to output.pem.
# Needs the same things as scripts/sign.sh. Its output is public: it must never contain a value,
# a part of one or its length. So the output of other programs is thrown away as well.
set -euo pipefail

usage="usage: scripts/check_key.sh <any APK with the final app id> <its version code> [output.pem]"
apk=${1:?$usage}
code=${2:?$usage}
output=${3-}
repo=$(cd "$(dirname "$0")/.." && pwd)
certificate=$repo/signing-certificate.pem
. "$repo/scripts/signing_key.sh"

work=$(mktemp -d)
made_certificate=
trap 'rm -rf "$work"; [ -z "$made_certificate" ] || rm -f "$certificate"' EXIT
umask 077

wrong() {
  echo "WRONG: $1"
  exit 1
}

missing=
for name in SIGNING_KEY SIGNING_KEY_PASSWORD; do
  if [ -z "$(tr -d '[:space:]' <<< "${!name-}")" ]; then
    echo "WRONG: $name is missing or empty."
    missing=yes
  fi
done
[ -z "$missing" ] || exit 1
echo "ok: both secrets are there"

original_password=$SIGNING_KEY_PASSWORD
clean_password
if [[ $(tr -d '[:space:]' <<< "${SIGNING_KEY^^}") =~ $password_form &&
      ! $SIGNING_KEY_PASSWORD =~ $password_form ]]; then
  wrong "The two values are swapped: SIGNING_KEY contains the password."
fi
if pem_block "ENCRYPTED PRIVATE KEY" > /dev/null; then
  echo "note: SIGNING_KEY is the whole key file, which works as well"
elif [[ $SIGNING_KEY == *-----* || $SIGNING_KEY == *"Drystone signing key"* ]]; then
  wrong "SIGNING_KEY has a part of the key file, but not the part with the key."
fi
write_signing_key "$work/key.pk8" || wrong "SIGNING_KEY is cut off or damaged."
# The file begins with its own length: 30 82 and two bytes.
read -r -a start <<< "$(od -An -N4 -tu1 "$work/key.pk8")"
if [ "${start[0]-}" != 48 ] || [ "${start[1]-}" != 130 ]; then
  wrong "SIGNING_KEY does not contain the key."
fi
if [ $((start[2] * 256 + start[3] + 4)) != "$(stat -c %s "$work/key.pk8")" ]; then
  wrong "SIGNING_KEY is cut off, or something was added to it."
fi
echo "ok: SIGNING_KEY is complete"

[[ $SIGNING_KEY_PASSWORD =~ $password_form ]] ||
  wrong "SIGNING_KEY_PASSWORD does not look like the password. It has 7 groups of 4 letters or \
digits, with hyphens between them."
if [ "$SIGNING_KEY_PASSWORD" != "$original_password" ]; then
  echo "note: SIGNING_KEY_PASSWORD has extra spaces or small letters, which works as well"
fi
echo "ok: SIGNING_KEY_PASSWORD looks like a password of the page"

openssl pkey -inform DER -in "$work/key.pk8" -passin env:SIGNING_KEY_PASSWORD -pubout \
  -out "$work/public.pem" > /dev/null 2>&1 ||
  wrong "The password does not open the key. One of them is mistyped, or they are from two \
different keys."
echo "ok: the password opens the key"

belongs_to_key() {
  openssl x509 -in "$1" -noout -pubkey 2> /dev/null | cmp -s - "$work/public.pem"
}

if block=$(pem_block CERTIFICATE); then
  # Written anew from its content, so that nothing else can get into the file.
  { base64 --decode <<< "$block" | openssl x509 -inform DER -out "$work/certificate.pem"; } \
    > /dev/null 2>&1 || wrong "The certificate in SIGNING_KEY is cut off or damaged."
  belongs_to_key "$work/certificate.pem" ||
    wrong "The certificate in SIGNING_KEY belongs to another key."
  echo "ok: the certificate in SIGNING_KEY belongs to the key"
  if [ -n "$output" ]; then cp "$work/certificate.pem" "$output"; fi
fi
if [ -f "$certificate" ]; then
  belongs_to_key "$certificate" || wrong "The key does not belong to signing-certificate.pem."
  echo "ok: the key belongs to signing-certificate.pem"
else
  # Only for this test.
  made_certificate=yes
  if [ -f "$work/certificate.pem" ]; then
    cp "$work/certificate.pem" "$certificate"
  else
    openssl req -x509 -new -key "$work/key.pk8" -keyform DER -passin env:SIGNING_KEY_PASSWORD \
      -subj /CN=test -days 1 -out "$certificate" > /dev/null 2>&1 ||
      wrong "OpenSSL cannot sign with the key."
  fi
fi
{ "$repo/scripts/sign.sh" "$apk" "$work/signed.apk" &&
  "$repo/scripts/check_apk.sh" "$work/signed.apk" "$code" signed; } > /dev/null 2>&1 ||
  wrong "Android's tools cannot sign with the key."
echo "ok: a throwaway app was signed the same way as a release"

echo "EVERYTHING IS RIGHT."
if [ -f "$work/certificate.pem" ]; then
  # The page shows the first 16 characters of this.
  echo "Fingerprint of the certificate, SHA-256: \
$(openssl x509 -in "$work/certificate.pem" -outform DER | sha256sum | cut -d' ' -f1)"
fi
echo "Fingerprint of the public key, SHA-256: \
$(openssl pkey -pubin -in "$work/public.pem" -outform DER | sha256sum | cut -d' ' -f1)"
