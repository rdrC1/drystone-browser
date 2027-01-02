#!/usr/bin/env bash
# Installs a package like a user and opens a page, with the sandbox on.
# Usage: desktop/release/test_package.sh <package.tar.xz>
set -euo pipefail

package=$(realpath "${1:?usage: desktop/release/test_package.sh <package.tar.xz>}")
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
export XDG_DATA_HOME=$work/data XDG_CONFIG_HOME=$work/config
name=$(basename "$package" .tar.xz)
version=${name#drystone-}
version=${version%-linux-x64}

tar -xJf "$package" -C "$work"
"$work/$name/install.sh"
drystone=$XDG_DATA_HOME/drystone/drystone
[ "$("$drystone" --version | awk '{print $2}')" = "$version" ]
echo '<p id="p">no</p><script>document.getElementById("p").textContent = 6 * 7</script>' > "$work/page.html"
timeout 120 "$drystone" --headless --dump-dom "file://$work/page.html" > "$work/seen.html"
grep -q '<p id="p">42</p>' "$work/seen.html"
"$work/$name/install.sh" --remove
[ ! -e "$XDG_DATA_HOME/drystone" ]
echo "$name installs, opens a page and can be removed."
