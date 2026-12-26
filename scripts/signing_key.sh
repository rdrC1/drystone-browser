# Reads the key from the secrets SIGNING_KEY and SIGNING_KEY_PASSWORD. For sign.sh and check_key.sh.
# SIGNING_KEY is either the value from the button of tools/signing-key.html, or the whole key file.
# shellcheck shell=bash

# The form of the passwords that the page makes.
password_form='^[A-Z0-9]{4}(-[A-Z0-9]{4}){6}$'

# Prints the content of a block of the key file, whatever happened to its line breaks.
pem_block() {
  local rest=${SIGNING_KEY#*-----BEGIN "$1"-----}
  [ "$rest" != "$SIGNING_KEY" ] || return 1
  tr -d '[:space:]' <<< "${rest%%-----*}"
}

# Writes the encrypted key into a file.
write_signing_key() {
  local text
  text=$(pem_block "ENCRYPTED PRIVATE KEY") || text=$(tr -d '[:space:]' <<< "$SIGNING_KEY")
  base64 --decode <<< "$text" > "$1" 2> /dev/null
}

# Removes what copying can add. Capital letters only if the result is a password of the page.
clean_password() {
  local text
  text=$(sed 's/^[[:space:]]*//; s/[[:space:]]*$//' <<< "$SIGNING_KEY_PASSWORD")
  if [[ ${text^^} =~ $password_form ]]; then text=${text^^}; fi
  export SIGNING_KEY_PASSWORD=$text
}
