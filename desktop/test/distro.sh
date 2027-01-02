#!/bin/sh
# Installs a package with its install.sh as a normal user on a clean system, runs the tests on the
# installed copy and removes it again. Run inside a fresh container as root, from this folder:
#     ./distro.sh <package.tar.xz> <out folder> [options of run.py]
set -e
here=$(cd "$(dirname "$0")" && pwd)
package=$1 out=$2
shift 2
. /etc/os-release
echo "system: $PRETTY_NAME"
if command -v dnf > /dev/null; then
  dnf install -qy python3 xdotool xorg-x11-server-Xvfb xorg-x11-xauth xprop util-linux tar xz which \
    nss atk at-spi2-atk cups-libs libdrm libxkbcommon libXcomposite libXdamage libXrandr mesa-libgbm \
    pango cairo alsa-lib gtk3 dbus-libs liberation-fonts > /dev/null
else
  apt-get -qq update
  DEBIAN_FRONTEND=noninteractive apt-get -qq install -y python3 xdotool xvfb xauth x11-utils xz-utils apparmor \
    libnss3 libatk1.0-0t64 libatk-bridge2.0-0t64 libcups2t64 libdrm2 libxkbcommon0 libxcomposite1 \
    libxdamage1 libxrandr2 libgbm1 libpango-1.0-0 libcairo2 libasound2t64 libgtk-3-0t64 \
    fonts-liberation > /dev/null
fi
useradd -m tester
work=/home/tester/work
mkdir -p $work && cp -r "$here" $work/test && tar -xJf "$package" -C $work && chown -R tester /home/tester
as_tester() { su tester -c "cd $work && $1"; }
as_tester "./drystone-*/install.sh"
app=/home/tester/.local/share/drystone/current/drystone
command -v desktop-file-validate > /dev/null &&
  desktop-file-validate /home/tester/.local/share/applications/drystone.desktop
status=0
as_tester "xvfb-run -a -s '-screen 0 1600x1000x24' python3 -I test/run.py $app --out results $*" || status=$?
mkdir -p "$out" && cp $work/results/report.txt "$out/"
as_tester "./drystone-*/install.sh --remove"
left=$(find /home/tester/.local/share -name '*drystone*' 2> /dev/null)
[ -z "$left" ] && echo "removed cleanly" || echo "left behind: $left"
# Ubuntu: the rule for the sandbox must at least be one that AppArmor accepts.
if command -v apparmor_parser > /dev/null; then
  sed -n '/<< RULE$/,/^RULE$/p' $work/drystone-*/install.sh | sed '1d;$d' |
    sed "s|\$(id -u)|1000|; s|\$home|/home/tester/.local/share/drystone|" > /tmp/rule
  apparmor_parser -Q -K /tmp/rule && echo "sandbox rule: accepted by AppArmor's parser"
fi
exit $status
