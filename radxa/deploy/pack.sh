#!/bin/sh
# Freeze this kit, payload included, to hand to someone who does not have this repository.
#
#   ./pack.sh                 # → ../radxazero3w_install.tar.xz
#
# This is a *deliverable*, not how the kit is versioned: the kit itself is committed as plain
# files (see `.gitignore`), and only its derived parts — bundle/, policies/, ort/ — stay out of
# history. Use this when the recipient has no clone and no network.
set -eu

KIT="$(cd "$(dirname "$0")" && pwd)"
REPO="$(cd "$KIT/.." && pwd)"
OUT="$(dirname "$REPO")/$(basename "$KIT").tar.xz"

say()  { printf '\033[1m==>\033[0m %s\n' "$*"; }
warn() { printf '\033[33mwarn:\033[0m %s\n' "$*" >&2; }
die()  { printf '\033[31merror:\033[0m %s\n' "$*" >&2; exit 1; }

[ -f "$KIT/VERSION" ] || warn "no VERSION — run ./build/02-make-package.sh first"
[ -d "$KIT/bundle" ] || warn "no bundle/ — the archive will have no ready-to-install package"

cd "$(dirname "$KIT")"

# Nothing generated and nothing secret. `dist/` belongs to the repository build, not to the kit;
# a key that wandered in here would be the worst thing this script could preserve.
say "packing $OUT"
tar -cJf "$OUT" \
    --exclude='.git' \
    --exclude='bundle/*.tmp' \
    "$(basename "$KIT")"

say "done"
printf '  archive : %s (%s)\n' "$OUT" "$(du -h "$OUT" | cut -f1)"
printf '  contents:\n'
tar -tJf "$OUT" | sed -n '1,12p' | sed 's/^/    /'
printf '  ... %s entries\n' "$(tar -tJf "$OUT" | wc -l | tr -d ' ')"

# What makes the kit usable on a machine that has never seen this repository.
say "before committing, check these by hand once"
printf '  git check-ignore radxazero3w_install/\n'
printf '  git add %s\n' "$(basename "$OUT")"
