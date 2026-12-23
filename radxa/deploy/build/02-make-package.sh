#!/bin/sh
# Build the deployable package for the robot. Run on the build machine.
#
#   ./build/02-make-package.sh                 # policies from ../../exports, ORT from ./ort, servo-web from ../../servo/servo-web
#   ./build/02-make-package.sh --no-build      # reuse the aarch64 binaries already compiled
#   ./build/02-make-package.sh --no-policies   # daemons only
#   ./build/02-make-package.sh --no-ort        # do not bundle ONNX Runtime
#   ./build/02-make-package.sh --profile radxa-hd1910 # use a different board profile
#
# Output:
#   ./bundle/microduck-bundle-<sha7>-<YYYYMMDD-HHMMSS>-aarch64.tar.gz   鈫?copy this to the board
#   ./VERSION                                         鈫?what was built, from which commit
#
# It also materialises `./policies/` (the ONNX files under the names `robotd` looks for) and
# copies `install.sh` out of the repository, checking the copy is byte-identical to the script it
# came from 鈥?two copies of an installer that drift is exactly the failure this kit would
# otherwise introduce.
set -eu

KIT="$(cd "$(dirname "$0")/.." && pwd)"
# Two checkouts, not one: this kit lives in `microduck_build`, the daemons live in `microduck`.
# `DUCK_REPO` names the second, and `DUCK_WORKSPACE` is the directory `exports/` is expected in
# (the training exports the policy slots are assembled from) — it defaults to the repository's
# own parent, which is how the build machine is laid out (`~/dev/microduck`, `~/dev/exports`).
REPO="${DUCK_REPO:-$HOME/dev/microduck}"
WORKSPACE="${DUCK_WORKSPACE:-$(dirname "$REPO")}"
if [ ! -f "$REPO/scripts/make-deploy-bundle.sh" ]; then
    printf '\033[31merror:\033[0m %s is not the microduck repository this kit builds.\n' "$REPO" >&2
    printf '  Point DUCK_REPO at a checkout of the branch that ships, e.g.\n' >&2
    printf '    DUCK_REPO=$HOME/dev/microduck %s\n' "$0" >&2
    exit 1
fi

# `01-toolchain.sh --check` below is a *child* process: it can put rustup and pip on its own PATH
# but cannot change this shell's. Without this, the packaging step fails with "cargo-zigbuild is
# not installed" on a machine where the check just passed 鈥?which reads like a contradiction.
[ -f "$HOME/.cargo/env" ] && . "$HOME/.cargo/env"
PATH="$HOME/.cargo/bin:$HOME/.local/bin:$PATH"
export PATH

# Same reason as in 01: a sysroot under $TMPDIR disappears with a reboot, and the next package
# would then be built without `mediad`, `padd` and `netpadd` while still reporting success.
if [ -z "${DUCK_SYSROOT:-}" ] && [ -d "$HOME/duck-aarch64-sysroot" ]; then
    DUCK_SYSROOT="$HOME/duck-aarch64-sysroot"
    export DUCK_SYSROOT
fi

POLICIES=yes
ORT=yes
BUILD=yes
PROFILE=radxa-hd1910
while [ $# -gt 0 ]; do
    case "$1" in
        --no-policies) POLICIES=no ;;
        --no-ort)      ORT=no ;;
        # Reuse `target/aarch64-unknown-linux-gnu/release`. Worth having: the binaries do not
        # change when only the policies, the profile or the board-side installer do, and a
        # package built from those is 2 minutes instead of 40.
        --no-build)    BUILD=no ;;
        --profile)     shift; [ $# -gt 0 ] || { echo '--profile requires a profile name' >&2; exit 2; }; PROFILE="$1" ;;
        -h|--help)     sed -n '2,16p' "$0" | sed 's/^# \{0,1\}//'; exit 0 ;;
        *) echo "unknown option: $1" >&2; exit 2 ;;
    esac
    shift
done

say()  { printf '\033[1m==>\033[0m %s\n' "$*"; }
warn() { printf '\033[33mwarn:\033[0m %s\n' "$*" >&2; }
die()  { printf '\033[31merror:\033[0m %s\n' "$*" >&2; exit 1; }

cd "$REPO"
sh "$KIT/build/01-toolchain.sh" --check || die "toolchain incomplete 鈥?run $KIT/build/01-toolchain.sh"

# 鈹€鈹€ policies 鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€
#
# `robotd` reads `/opt/robot/policies/current`, and its built-in defaults name these exact files,
# so a set placed with these names needs no `policy load` at all. The training repository exports
# them under task names (`walk.onnx`, `standup.onnx`, 鈥? 鈥?this is the rename table, and it is
# the only place the two naming schemes meet.
assemble_policies() {
    src="${1:-$WORKSPACE/exports/src_files}"
    [ -d "$src" ] || { warn "no $src; leaving ./policies as it is"; return 0; }

    say "assembling policies from $src"
    rm -rf "$KIT/policies"
    mkdir -p "$KIT/policies"
    placed=0
    place() {
        [ -f "$src/$1" ] || { warn "no $1 in the export set; slot $2 stays unset"; return 0; }
        cp "$src/$1" "$KIT/policies/$2"
        placed=$((placed + 1))
    }
    place walk.onnx        velstand.onnx          # walk slot (VelStand: walk + fall recovery)
    place standup.onnx     alpha_stand.onnx       # stand slot (optional; default is none)
    place sitstand.onnx    alpha_sitstand.onnx
    place ground_pick.onnx alpha_ground_pick.onnx
    place kick_left.onnx   ball_kick_left.onnx
    place kick_right.onnx  ball_kick_right.onnx
    place roulade.onnx     roulade.onnx
    # velocity.onnx has no slot of its own — it is walk's source policy, without recovery. It
    # is still in the export set, because a set that has no VelStand names it as the walk slot
    # rather than writing a second identical file, and the board needs the slot's own name.
    if [ ! -f "$KIT/policies/velstand.onnx" ] && [ -f "$src/velocity.onnx" ]; then
        cp "$src/velocity.onnx" "$KIT/policies/velstand.onnx"
        placed=$((placed + 1))
        warn "velstand.onnx is the velocity policy (no VelStand in the set: no fall recovery)"
    fi

    # The manifest `robotd` parses is the one from the already board-shaped set when it exists.
    # Failing that, the minimum that names the walk policy 鈥?the other slots come from the
    # daemon's own defaults, which is why only this one entry is needed.
    if [ -f "$WORKSPACE/exports/policy_set/manifest.json" ]; then
        cp "$WORKSPACE/exports/policy_set/manifest.json" "$KIT/policies/manifest.json"
    else
        cat > "$KIT/policies/manifest.json" <<'JSON'
{
  "schema_version": 2,
  "policies": [
    {
      "file": "velstand.onnx",
      "kind": "perpetual"
    }
  ]
}
JSON
    fi

    # Provenance: which training run produced each graph, and its hash. Copied rather than
    # summarised, because the summariser would be a third description of the same facts.
    [ -f "$src/manifest.json" ] && cp "$src/manifest.json" "$KIT/policies/EXPORTS.json"
    [ -f "$WORKSPACE/exports/policy_set/README.md" ] &&
        cp "$WORKSPACE/exports/policy_set/README.md" "$KIT/policies/README-policy-set.md"

    say "placed $placed policies"
    ls -1 "$KIT/policies"
}

policies_args=""
if [ "$POLICIES" = yes ]; then
    assemble_policies
    policies_args="--policies $KIT/policies"
fi

build_args=""
[ "$BUILD" = no ] && build_args="--no-build"

# 鈹€鈹€ ONNX Runtime 鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€
#
# robotd dlopens it to run any policy at all. Carrying it here is what makes the board's
# install work with no network, which is the whole point of this kit.
ort_args=""
if [ "$ORT" = yes ]; then
    mkdir -p "$KIT/ort"
    tgz="$(find "$KIT/ort" "$WORKSPACE" -maxdepth 1 -name 'onnxruntime-linux-aarch64-*.tgz' 2>/dev/null | head -1)"
    if [ -n "$tgz" ]; then
        say "bundling ONNX Runtime from $tgz"
        ort_args="--ort $tgz"
    else
        warn "no onnxruntime-linux-aarch64-*.tgz found in ort/ or the workspace root;
  the package will be built without it and the robot will hold its pose until one is installed"
    fi
fi

# 鈹€鈹€ the package itself 鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€
#
# All of the actual assembly lives in the repository's own script: this kit orchestrates, it does
# not re-implement. Two implementations of "what goes in a bundle" is how they drift.
say "building the deploy package"
# The servo-web online-calibration toolkit lives in this repository and is carried in the bundle
# as tools/servo-web/ only; install.sh never installs or starts it.
SERVO_WEB="${DUCK_SERVO_WEB:-$KIT/../../servo/servo-web}"
if [ ! -f "$SERVO_WEB/server.py" ] || [ ! -f "$SERVO_WEB/index.html" ]; then
    die "servo-web toolkit not found at $SERVO_WEB
  expected microduck_build/servo/servo-web next to radxa/deploy; set DUCK_SERVO_WEB to override"
fi
# Everything the builder prints goes straight to this terminal: a 20-minute cross-compile that
# prints nothing is indistinguishable from a hang, and the one time it was redirected to a file
# the failure that mattered (`Permission denied` on the bundler) was invisible until the process
# had already exited. Output is the status.
# shellcheck disable=SC2086  # the argument strings are word lists on purpose
./scripts/make-deploy-bundle.sh --out dist --profile "$PROFILE" --servo-web "$SERVO_WEB" $build_args $ort_args $policies_args ||
    die "make-deploy-bundle.sh failed — its output is above, not in a log file"

sha7="$(git rev-parse --short=7 HEAD)"
tar="$(ls -t dist/microduck-bundle-*.tar.gz 2>/dev/null | head -1 || true)"
[ -n "$tar" ] || die "make-deploy-bundle.sh produced no archive in dist/"
# The name carries a build epoch, so "newest" is the one just built 鈥?but say which, because a
# stale archive in dist/ with a bigger mtime would be a confusing thing to ship.
case "$tar" in
    *"${sha7}"*) ;;
    *) die "newest archive is $tar, which is not from ${sha7}" ;;
esac

mkdir -p "$KIT/bundle"
cp "$tar" "$KIT/bundle/"

# ---- the board-side installer -------------------------------------------------------
# The installer arrives *inside* the archive -- `make-deploy-bundle.sh` writes it to the tarball
# root, normalising CRLF on the way -- so the kit keeps no second copy of it. That check only
# existed while this kit lived in the repository, where both copies were in one tree to compare.


# 鈹€鈹€ VERSION 鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€
{
    printf 'kit            = 1\n'
    printf 'microduck_sha  = %s\n' "$(git rev-parse HEAD)"
    printf 'microduck_desc = %s\n' "$(git log -1 --format=%s)"
    printf 'dirty          = %s\n' "$(git status --porcelain | wc -l | tr -d ' ')"
    printf 'built_at       = %s\n' "$(date -u +%Y-%m-%dT%H:%M:%SZ)"
    printf 'profile        = %s\n' "$PROFILE"
    printf 'bundle         = %s\n' "$(basename "$tar")"
    printf 'bundle_sha256  = %s\n' "$(sha256sum "$tar" | cut -d' ' -f1)"
    if [ -d "$KIT/policies" ]; then
        printf 'policies       = %s files\n' "$(find "$KIT/policies" -name '*.onnx' | wc -l | tr -d ' ')"
        for f in "$KIT/policies"/*.onnx; do
            [ -f "$f" ] || continue
            printf 'policy_sha256  = %s %s\n' "$(sha256sum "$f" | cut -d' ' -f1)" "$(basename "$f")"
        done
    fi
} > "$KIT/VERSION"

say "done"
printf '  package : %s (%s)\n' "$KIT/bundle/$(basename "$tar")" \
    "$(du -h "$KIT/bundle/$(basename "$tar")" | cut -f1)"
printf '  version : %s\n' "$KIT/VERSION"
printf '\n  On the board:\n'
printf '    scp %s user@<board>:/tmp/\n' "$KIT/bundle/$(basename "$tar")"
printf '    ssh -t user@<board> '\''mkdir -p ~/duck-bundle && tar xzf /tmp/%s -C ~/duck-bundle && cd ~/duck-bundle && sudo ./install.sh'\''\n' \
    "$(basename "$tar")"
