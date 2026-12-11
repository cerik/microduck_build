#!/bin/sh
# Push the newest package to the board and install it. Run on the build machine.
#
#   ./deploy.sh                       # → user@192.168.3.182, then install.sh
#   BOARD=user@10.0.0.5 ./deploy.sh    # another board
#   ./deploy.sh --dry-run             # install.sh in preview mode on the board
#
# Two password prompts at most: the board's ssh password (unless `ssh-copy-id` was run) and
# sudo's. Nothing is compiled here — the package was built by ./build/02-make-package.sh.
set -eu

KIT="$(cd "$(dirname "$0")" && pwd)"
BOARD="${BOARD:-user@192.168.3.182}"
REMOTE_DIR=/tmp

say()  { printf '\033[1m==>\033[0m %s\n' "$*"; }
die()  { printf '\033[31merror:\033[0m %s\n' "$*" >&2; exit 1; }

pkg="$(ls -t "$KIT"/bundle/microduck-bundle-*.tar.gz 2>/dev/null | head -1 || true)"
[ -n "$pkg" ] || die "no package in $KIT/bundle — run ./build/02-make-package.sh first"

say "package: $(basename "$pkg") ($(du -h "$pkg" | cut -f1))"
[ -f "$KIT/VERSION" ] && sed 's/^/  /' "$KIT/VERSION"
printf '\n'

say "copying to $BOARD"
scp "$pkg" "$BOARD:$REMOTE_DIR/" || die "scp failed — is the board up, and is the password right?"

say "installing on $BOARD"
# `mkdir -p ~/duck-bundle` and unpack there rather than in /tmp: some images mount /tmp noexec,
# and install.sh runs the payload's own scripts. `status.sh` and `uninstall.sh` arrive inside the
# tarball, so there is nothing else to copy.
ssh -t "$BOARD" "mkdir -p ~/duck-bundle &&
    tar xzf $REMOTE_DIR/$(basename "$pkg") -C ~/duck-bundle &&
    cd ~/duck-bundle && sudo ./install.sh $*"

cat <<TXT

  Next, on the board (or over ssh):
    sudo reboot                     # first install: the UART overlay needs a restart
    sh ~/duck-bundle/status.sh
TXT
