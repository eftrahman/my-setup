#!/bin/sh
# Installs (or removes, with --remove) the root side of Network Center's
# per-app routing. Network Center runs this through pkexec once; it can also
# be run by hand: sudo sh install.sh  |  sudo sh install.sh --remove
set -eu

src=$(cd -- "$(dirname -- "$0")" && pwd -P)
helper=/usr/local/libexec/netroute-helper
policy=/usr/share/polkit-1/actions/dev.eftear.netroute.policy
dispatcher=/etc/NetworkManager/dispatcher.d/90-netroute

[ "$(id -u)" -eq 0 ] || { echo "install.sh: run as root (pkexec or sudo)" >&2; exit 1; }

if [ "${1:-}" = "--remove" ]; then
  [ -x "$helper" ] && "$helper" clear >/dev/null 2>&1 || true
  rm -f "$helper" "$policy" "$dispatcher"
  echo "netroute: removed"
  exit 0
fi

command -v nft >/dev/null || { echo "install.sh: nftables is missing (apt install nftables)" >&2; exit 1; }
install -d -m 0755 -o root -g root /usr/local/libexec
install -m 0755 -o root -g root "$src/netroute-helper" "$helper"
install -m 0644 -o root -g root "$src/dev.eftear.netroute.policy" "$policy"
if [ -d /etc/NetworkManager/dispatcher.d ]; then
  install -m 0755 -o root -g root "$src/90-netroute" "$dispatcher"
fi
echo "netroute: installed helper version $("$helper" version)"
