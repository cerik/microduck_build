#!/bin/sh
# Prepare this machine to cross-compile the daemons for a Radxa Zero 3W.
#
#   ./build/01-toolchain.sh            # install / repair, then verify
#   ./build/01-toolchain.sh --check    # verify only; exit 1 if anything is missing
#
# Runs on the *build machine* (x86_64 Ubuntu). Nothing here is ever run on the robot: the board
# has one job — receive the package this kit produces.
#
# Why each piece is needed:
#
#   rust 1.94.1      the workspace declares rust-version 1.89 and CI builds on 1.94.1. A floating
#                    toolchain is how a release starts needing a compiler nothing pinned.
#   aarch64 target   the robot is aarch64; without it cargo has no std to link against.
#   cargo-zigbuild   `cargo board` is `zigbuild --release --target aarch64-...-gnu.2.31`, and the
#                    2.31 pins glibc *below* every Armbian userland so the binary loads there.
#                    Unpinned, the build links against this machine's glibc and dies on the board
#                    with nothing in the output to say why.
#   zig              supplies the C compiler and sysroot cargo-zigbuild drives.
#   cross-sysroot    `padd` links libudev and `mediad` links GStreamer — two C dependencies, so
#                    the compiler needs the target's headers and .pc files. Without it the build
#                    dies inside libudev-sys with "pkg-config has not been configured to support
#                    cross-compilation", which names neither the package nor the fix.
set -eu

# The source repository this kit builds. It is a *separate checkout* from this one: the kit lives
# in `microduck_build`, the daemons live in `microduck`, and `02-make-package.sh` calls the
# repository's own `scripts/make-deploy-bundle.sh` rather than re-implementing what a bundle holds.
REPO="${DUCK_REPO:-$HOME/dev/microduck}"
[ -f "$REPO/Cargo.toml" ] || {
    printf '\033[31merror:\033[0m %s is not a microduck checkout.\n  Set DUCK_REPO to one, e.g. DUCK_REPO=$HOME/dev/microduck\n' "$REPO" >&2
    exit 1
}
# Not `cd`. This script's job is to check the toolchain, so it must not leave the caller's shell
# in another directory and must not depend on where it was started from. The repository-relative
# work below runs in `( cd "$REPO" && ... )` subshells instead.
printf '  repo     : %s\n' "$REPO"

# A non-interactive shell (ssh, cron, `sh script.sh`) does not read ~/.profile, so rustup's and
# pip's install directories are simply absent from PATH. Putting them back here is what makes the
# script behave the same run by hand and run from 02-make-package.sh.
[ -f "$HOME/.cargo/env" ] && . "$HOME/.cargo/env"
PATH="$HOME/.cargo/bin:$HOME/.local/bin:$PATH"
export PATH

CHECK_ONLY=no
[ "${1:-}" = "--check" ] && CHECK_ONLY=yes

# A sysroot under /tmp does not survive a reboot, and a package built without one quietly loses
# `mediad`, `padd` and `netpadd` — the build still "succeeds". So if a sysroot was kept in the
# home directory, prefer it over the default under $TMPDIR. `cross-sysroot.sh` reads this.
if [ -z "${DUCK_SYSROOT:-}" ] && [ -d "$HOME/duck-aarch64-sysroot" ]; then
    DUCK_SYSROOT="$HOME/duck-aarch64-sysroot"
    export DUCK_SYSROOT
fi

say()  { printf '\033[1m==>\033[0m %s\n' "$*"; }
warn() { printf '\033[33mwarn:\033[0m %s\n' "$*" >&2; }
die()  { printf '\033[31merror:\033[0m %s\n' "$*" >&2; exit 1; }

RUST_VERSION=1.94.1
missing=""
need() { missing="$missing|$1"; }

# ── rust ──────────────────────────────────────────────────────────────────────────────
rust_ok() {
    command -v cargo >/dev/null 2>&1 || return 1
    v="$(cargo --version | awk '{print $2}')"
    [ "$(printf '%s\n%s\n' 1.89 "$v" | sort -V | head -1)" = "1.89" ]
}

if ! rust_ok; then
    if [ "$CHECK_ONLY" = yes ]; then
        need "rust ${RUST_VERSION} (rustup default ${RUST_VERSION})"
    else
        say "installing rust ${RUST_VERSION}"
        if ! command -v rustup >/dev/null 2>&1; then
            curl --proto '=https' --tlsv1.2 -sSf https://sh.rustup.rs |
                sh -s -- -y --default-toolchain "$RUST_VERSION" ||
                die "rustup install failed (no network?)"
            # shellcheck disable=SC1091
            . "$HOME/.cargo/env"
        fi
        rustup toolchain install "$RUST_VERSION"
        rustup default "$RUST_VERSION"
    fi
fi

# ── aarch64 target ────────────────────────────────────────────────────────────────────
if ! rustup target list --installed 2>/dev/null | grep -qx aarch64-unknown-linux-gnu; then
    if [ "$CHECK_ONLY" = yes ]; then
        need "rustup target add aarch64-unknown-linux-gnu"
    else
        say "adding the aarch64 target"
        rustup target add aarch64-unknown-linux-gnu
    fi
fi

# ── cargo-zigbuild + zig ──────────────────────────────────────────────────────────────
if ! command -v cargo-zigbuild >/dev/null 2>&1; then
    if [ "$CHECK_ONLY" = yes ]; then
        need "cargo-zigbuild (cargo install cargo-zigbuild --locked)"
    else
        say "installing cargo-zigbuild"
        cargo install cargo-zigbuild --locked || die "cargo install cargo-zigbuild failed"
    fi
fi

if ! command -v zig >/dev/null 2>&1; then
    if [ "$CHECK_ONLY" = yes ]; then
        need "zig on PATH (pip install --user ziglang, then symlink it)"
    else
        say "installing zig via pip (the wheel has no console script; symlink it)"
        python3 -m pip install --user --quiet ziglang || die "pip install ziglang failed"
        mkdir -p "$HOME/.local/bin"
        found="$(find "$HOME/.local/lib" -type f -name zig -perm -u+x 2>/dev/null | head -1)"
        [ -n "$found" ] || die "ziglang installed but no zig binary found under ~/.local"
        ln -sfn "$found" "$HOME/.local/bin/zig"
        case ":$PATH:" in
            *":$HOME/.local/bin:"*) : ;;
            *) warn "add ~/.local/bin to PATH, or export CARGO_ZIGBUILD_ZIG_PATH=$found" ;;
        esac
    fi
fi

# ── the target sysroot: libudev (padd) and GStreamer (mediad) ─────────────────────────
if ! ( cd "$REPO" && sh scripts/cross-sysroot.sh --check ) >/dev/null 2>&1; then
    if [ "$CHECK_ONLY" = yes ]; then
        need "the aarch64 sysroot (cd $REPO && sh scripts/cross-sysroot.sh — downloads Debian trixie/arm64)"
    else
        say "building the aarch64 sysroot (the board's own Debian packages)"
        ( cd "$REPO" && sh scripts/cross-sysroot.sh ) || die "cross-sysroot.sh failed"
    fi
fi

if [ "$CHECK_ONLY" = yes ] && [ -n "$missing" ]; then
    printf '\033[31mmissing:\033[0m\n' >&2
    printf '%s\n' "$missing" | tr '|' '\n' | grep . | sed 's/^/  - /' >&2
    exit 1
fi

say "toolchain ready"
printf '  rustc    : %s\n' "$(rustc --version)"
printf '  zig      : %s\n' "$(zig version 2>/dev/null || echo '(not on PATH)')"
printf '  zigbuild : %s\n' "$(cargo-zigbuild --version 2>/dev/null | head -1)"
printf '  target   : aarch64-unknown-linux-gnu\n'
printf '  sysroot  : %s\n' "${DUCK_SYSROOT:-${TMPDIR:-/tmp}/duck-aarch64-sysroot}"
printf '\n  Next: ./build/02-make-package.sh\n'
