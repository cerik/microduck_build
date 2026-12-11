#!/bin/sh
# provision-emmc.sh - make the system on the eMMC come up headless, at the same address and with
# the same accounts as the SD card system you run this from.
#
# Why: the eMMC carries a never-booted Armbian. Boot it as it stands and you get an address
# nobody knows, no WiFi credentials, no USB console and an interactive first-login wizard - none
# of which is reachable without HDMI. Doing the setup from the SD system costs nothing and needs
# no disassembly: that system already has the network, the accounts and the console working.
#
# What it changes, and only inside the eMMC:
#   - a fresh ext4 UUID (the image ships the same one as the SD, so by-uuid is ambiguous)
#   - /boot/armbianEnv.txt: overlay_prefix=rk3568, console=display, dwc3-peripheral
#   - /etc/netplan: the SD's WiFi credentials, plus a fixed address equal to the SD's
#   - the SD's non-system accounts with their existing password hashes
#   - the SD's SSH host keys, so the same address does not raise a host-key warning
#   - the USB-C rescue console, enabled offline
#
# Nothing on the SD system is modified. --dry-run only reads.

set -eu

EMMC=${EMMC:-/dev/mmcblk0p1}
MNT=${MNT:-/mnt/emmc}
STATIC_NET=yes
USB_CONSOLE=yes
DRY=no
FORCE=no
MOUNTED=no
BOUND=no

say()  { printf '\033[1m==>\033[0m %s\n' "$*"; }
warn() { printf '\033[33mwarning:\033[0m %s\n' "$*" >&2; }
die()  { printf '\033[31merror:\033[0m %s\n' "$*" >&2; exit 1; }
step() { printf '\n\033[1m--- %s\033[0m\n' "$*"; }
plan() { printf '  would: %s\n' "$*"; }

usage() {
    cat <<'USAGE'
usage: provision-emmc.sh [options]

Run as root on the SD card system. Points the eMMC's Armbian at the same address and the
same accounts as this system, so it comes up reachable by ssh.

options:
  --device PATH      eMMC rootfs partition          (default /dev/mmcblk0p1)
  --mount PATH       where to mount it              (default /mnt/emmc)
  --dhcp             leave the eMMC on DHCP instead of pinning this system's address
  --no-usb-console   do not install the USB-C rescue console
  --force            re-provision an eMMC that has already booted (see below)
  --dry-run          print the plan and change nothing
  -h, --help         this

Re-running on an eMMC that has never booted is safe and does nothing new. Once it has booted,
the script refuses: on a live system it would rewrite the boot arguments, the network config and
the accounts, discarding whatever was changed there since. --force says you mean it.
USAGE
}

while [ $# -gt 0 ]; do
    case $1 in
        --device)         EMMC=$2; shift 2 ;;
        --mount)          MNT=$2; shift 2 ;;
        --dhcp)           STATIC_NET=no; shift ;;
        --no-usb-console) USB_CONSOLE=no; shift ;;
        --force)          FORCE=yes; shift ;;
        --dry-run)        DRY=yes; shift ;;
        -h|--help)        usage; exit 0 ;;
        *)                die "unknown argument: $1 (try --help)" ;;
    esac
done

cleanup() {
    set +e
    if [ "$BOUND" = yes ]; then
        umount "$MNT/sys"  2>/dev/null
        umount "$MNT/proc" 2>/dev/null
        umount "$MNT/dev"  2>/dev/null
        BOUND=no
    fi
    if [ "$MOUNTED" = yes ]; then
        sync
        umount "$MNT" 2>/dev/null || umount -l "$MNT" 2>/dev/null
        MOUNTED=no
    fi
}
trap cleanup EXIT INT TERM HUP

# ---------------------------------------------------------------- environment

[ "$(id -u)" = 0 ] || die "run as root: sudo $0 $*"

root_src=$(findmnt -no SOURCE /)
[ "$root_src" != "$EMMC" ] || die "refusing: $EMMC is the running root, that is the SD card"

[ -b "$EMMC" ] || die "$EMMC is not a block device (see --device)"

if mountpoint -q "$MNT"; then
    die "$MNT is already mounted; umount it first (my earlier notes left it mounted)"
fi
if grep -q "^$EMMC " /proc/mounts; then
    die "$EMMC is mounted somewhere; umount it first"
fi

fs=$(blkid -s TYPE -o value "$EMMC" 2>/dev/null || true)
[ "${fs:-}" = ext4 ] || die "$EMMC holds '${fs:-nothing}', not an ext4 rootfs"

say "reading $EMMC (read-only) to confirm it is an Armbian rootfs"
mkdir -p "$MNT"
mount -o ro "$EMMC" "$MNT"
MOUNTED=yes
[ -f "$MNT/boot/armbianEnv.txt" ] || die "$EMMC has no /boot/armbianEnv.txt - wrong partition?"
[ -f "$MNT/etc/fstab" ]          || die "$EMMC has no /etc/fstab - not an Armbian root"
[ -d "$MNT/etc/systemd/system" ] || die "$EMMC has no /etc/systemd/system - not a systemd root"
emmc_os=$(. "$MNT/etc/os-release" 2>/dev/null && printf '%s' "${PRETTY_NAME:-unknown}" || true)

# systemd writes a fresh /etc/machine-id on the first boot, and this script blanks it, so a
# non-empty one is a reliable "this system has run before" marker. That matters because a
# second run would rewrite the boot arguments, the netplan and the accounts, throwing away
# whatever was changed on the eMMC since - the servo bus overlay, a fixed address, a password.
booted=no
if [ -s "$MNT/etc/machine-id" ]; then
    booted=yes
fi
sync; umount "$MNT"; MOUNTED=no
say "target: ${emmc_os}  (label $(blkid -s LABEL -o value "$EMMC" 2>/dev/null || echo none))"
if [ "$booted" = yes ] && [ "$FORCE" = no ]; then
    if [ "$DRY" = yes ]; then
        warn "the eMMC has already booted; a real run needs --force (this is only a plan)"
    else
        die "the eMMC has already booted (its machine-id is set), so it is a live system now.
  Re-running would reset its boot arguments, network config and accounts.
  If that is really what you want: $0 --force"
    fi
fi
[ "$booted" = no ] || [ "$DRY" = yes ] || warn "the eMMC has booted before; --force given, overwriting its config"

# ---------------------------------------------------------------- what to copy from here

wdev=$(ip -4 route show default 2>/dev/null | awk '{print $5; exit}' || true)
addr=""; gw=""
if [ -n "${wdev:-}" ] && [ "${wdev#wlan}" != "$wdev" ]; then
    addr=$(ip -4 -o addr show dev "$wdev" | awk '{print $4; exit}' || true)
    gw=$(ip -4 route show default dev "$wdev" | awk '{print $3; exit}' || true)
fi
if [ -z "${addr:-}" ] || [ -z "${gw:-}" ]; then
    warn "this system is not on IPv4 over wlan*; the eMMC will be left on DHCP"
    STATIC_NET=no
fi

users=$(getent passwd | awk -F: '$3 >= 1000 && $3 < 60000 && $7 !~ /(nologin|false|sync)$/ {print $1}')

say "will replicate: address ${addr:-<dhcp>}${gw:+ via $gw}, accounts: root ${users:-<none>}"

if [ "$DRY" = yes ]; then
    step "dry run - nothing below is executed"
    plan "rotate the eMMC UUID only if it collides with this system's"
    plan "rewrite $MNT/boot/armbianEnv.txt (overlay_prefix=rk3568, console=display)"
    plan "point /etc/fstab and rootdev at the new UUID"
    plan "copy netplan from /etc/netplan, pin ${addr:-dhcp}"
    plan "create accounts in $MNT: root${users:+ $users} with the hashes from this system"
    if [ "$USB_CONSOLE" = yes ]; then
        plan "install and enable the USB-C rescue console in $MNT"
    fi
    plan "copy ssh host keys, blank machine-id, drop .not_logged_in_yet"
    exit 0
fi

# ---------------------------------------------------------------- UUID

step "filesystem UUID for the eMMC rootfs"
old_uuid=$(tune2fs -l "$EMMC" | awk '/^Filesystem UUID:/ {print $3}')
sd_uuid=$(findmnt -no UUID / || true)
new_uuid=$old_uuid
if [ "${sd_uuid:-}" = "$old_uuid" ]; then
    # The image was cloned, so both rootfs carry this UUID and /dev/disk/by-uuid names
    # whichever device udev saw last - possibly the wrong one. That collision is the only
    # reason to rotate, so a second run leaves the UUID alone instead of churning it.
    say "the SD rootfs carries the same UUID ($old_uuid); rotating it"
    tune2fs -U random "$EMMC" >/dev/null
    new_uuid=$(tune2fs -l "$EMMC" | awk '/^Filesystem UUID:/ {print $3}')
    [ -n "$new_uuid" ] || die "tune2fs did not report a new UUID"
fi
say "UUID $new_uuid"

mount "$EMMC" "$MNT"
MOUNTED=yes

# ---------------------------------------------------------------- boot config

step "boot configuration"
envf=$MNT/boot/armbianEnv.txt
fdtfile=$(sed -n 's/^fdtfile=//p' "$envf" | head -1)
[ -n "${fdtfile:-}" ] || fdtfile=rockchip/rk3566-radxa-zero3.dtb

# Keep the factory file once. Re-running must not overwrite the backup with this script's own
# output, or by the second run the backup is worthless.
[ -f "$envf.bak" ] || cp -a "$envf" "$envf.bak"

# Keep whatever else is in extraargs (a second console, a cgroup flag) and only make sure the
# token this board needs is present.
extraargs=$(sed -n 's/^extraargs=//p' "$envf" | head -1)
case " $extraargs " in
    *" cma="*) ;;
    *)         extraargs="${extraargs:+$extraargs }cma=256M" ;;
esac

# Same for overlays: dwc3-peripheral is ours and must be there for the rescue console, but
# everything added since (uart2-m0 for the servo bus, say) has to survive the rewrite.
overlays=""
for o in $(sed -n 's/^overlays=//p' "$envf" | head -1); do
    if [ "$o" != dwc3-peripheral ]; then
        overlays="${overlays:+$overlays }$o"
    fi
done
if [ "$USB_CONSOLE" = yes ]; then
    # dwc3-peripheral turns the USB-C port into a device port, which is what the rescue console
    # needs. Without the overlay the port stays host-only and no ttyGS0 ever appears.
    overlays="${overlays:+$overlays }dwc3-peripheral"
fi

{
    printf '%s\n' \
        'verbosity=1' \
        'bootlogo=false' \
        'console=display' \
        "extraargs=$extraargs" \
        'overlay_prefix=rk3568' \
        "fdtfile=$fdtfile" \
        "rootdev=UUID=$new_uuid" \
        'rootfstype=ext4'
    if [ -n "$overlays" ]; then
        printf '%s\n' "overlays=$overlays"
    fi
} > "$envf"
say "wrote /boot/armbianEnv.txt (factory copy in armbianEnv.txt.bak)"

sed -i "s|^UUID=[^[:space:]]*|UUID=$new_uuid|" "$MNT/etc/fstab"
grep -q "^UUID=$new_uuid[[:space:]]*/[[:space:]]" "$MNT/etc/fstab" \
    || die "/etc/fstab does not have $new_uuid on / - fix it by hand before booting"
say "/etc/fstab now points at $new_uuid"

# ---------------------------------------------------------------- network

step "network"
mkdir -p "$MNT/etc/netplan"
copied=no
for f in /etc/netplan/armbian.yaml /etc/netplan/30-wifis-dhcp.yaml; do
    [ -f "$f" ] || continue
    cp -a "$f" "$MNT/etc/netplan/"
    copied=yes
done
[ "$copied" = yes ] || warn "no WiFi netplan on this system; the eMMC will come up wired-only"

rm -f "$MNT/etc/netplan/zz-emmc-static.yaml"
if [ "$STATIC_NET" = yes ]; then
    # Drop the dhcp keys from the copied files so the static file below is the only word on
    # addressing. Netplan merges file by file in name order, so zz- wins over armbian.yaml.
    for f in "$MNT"/etc/netplan/armbian.yaml "$MNT"/etc/netplan/30-wifis-dhcp.yaml; do
        if [ -f "$f" ]; then
            sed -i '/^[[:space:]]*dhcp[46]:/d' "$f"
        fi
    done
    dns=$gw
    {
        printf '%s\n' \
            'network:' \
            '  version: 2' \
            '  renderer: networkd' \
            '  wifis:' \
            '    wlan0:' \
            '      dhcp4: false' \
            '      addresses:' \
            "        - $addr" \
            '      routes:' \
            '        - to: default' \
            "          via: $gw" \
            '      nameservers:' \
            "        addresses: [$dns, 223.5.5.5]"
    } > "$MNT/etc/netplan/zz-emmc-static.yaml"
    say "pinned wlan0 to $addr via $gw"
fi
chown root:root "$MNT"/etc/netplan/*.yaml
chmod 600 "$MNT"/etc/netplan/*.yaml

if netplan generate --root-dir "$MNT" 2>/tmp/netplan.err; then
    say "netplan config validates"
else
    warn "netplan rejected the config in the eMMC - it will boot without network:"
    sed 's/^/    /' /tmp/netplan.err >&2
    warn "the USB console is the way in; fix /etc/netplan on the eMMC from there"
fi
rm -f /tmp/netplan.err
rm -rf "$MNT/run/netplan"

# ---------------------------------------------------------------- accounts

step "accounts"

mount --bind /dev  "$MNT/dev"
mount --bind /proc "$MNT/proc"
mount --bind /sys  "$MNT/sys"
BOUND=yes

set_hash() {   # set_hash NAME HASH - hash carries ./0-9A-Za-z only, so | is a safe delimiter
    name=$1; hash=$2
    sed -i "s|^${name}:[^:]*:|${name}:${hash}:|" "$MNT/etc/shadow"
    grep -q "^${name}:${hash}:" "$MNT/etc/shadow" || die "could not set the password for $name"
}

root_hash=$(getent shadow root | cut -d: -f2)
set_hash root "$root_hash"
say "root: password taken from this system"

for u in $users; do
    IFS=: read -r _ _ uid gid _ home shell <<EOF
$(getent passwd "$u")
EOF
    pgroup=$(getent group "$gid" | cut -d: -f1 || true)

    inc=$(chroot "$MNT" getent group "$gid" 2>/dev/null | cut -d: -f1 || true)
    if [ -z "${inc:-}" ]; then
        inc=$(chroot "$MNT" getent group "${pgroup:-$u}" 2>/dev/null | cut -d: -f1 || true)
    fi
    if [ -z "${inc:-}" ]; then
        inc=${pgroup:-$u}
        chroot "$MNT" groupadd -g "$gid" "$inc" || die "groupadd $inc failed"
    fi

    if chroot "$MNT" getent passwd "$u" >/dev/null 2>&1; then
        created=no
        say "$u exists already, leaving the account and its password alone"
    else
        chroot "$MNT" useradd -u "$uid" -g "$inc" -d "$home" -m -s "$shell" "$u" \
            || die "useradd $u failed"
        created=yes
    fi

    # A password and a home directory only belong to creating the account. Re-running should
    # not walk over either unless --force says the whole config is fair game.
    if [ "$created" = yes ] || [ "$FORCE" = yes ]; then
        set_hash "$u" "$(getent shadow "$u" | cut -d: -f2)"
        [ -d "$MNT$home" ] || mkdir -p "$MNT$home"
        chown "$uid:$gid" "$MNT$home"
        chmod 700 "$MNT$home"
    fi

    for g in $(id -nG "$u"); do
        if [ "$g" = "$inc" ]; then
            continue
        fi
        if chroot "$MNT" getent group "$g" >/dev/null 2>&1; then
            chroot "$MNT" usermod -aG "$g" "$u" || warn "could not add $u to $g"
        fi
    done
    say "$u: uid $uid, primary group $inc, home $home, groups: $(id -nG "$u" | tr '\n' ' ')"

    if [ -d "$home/.ssh" ]; then
        mkdir -p "$MNT$home/.ssh"
        cp -a "$home/.ssh/." "$MNT$home/.ssh/" 2>/dev/null || warn "could not copy $home/.ssh"
        chown -R "$uid:$gid" "$MNT$home/.ssh"
    fi
done

umount "$MNT/sys"; umount "$MNT/proc"; umount "$MNT/dev"
BOUND=no

# ---------------------------------------------------------------- rescue console

if [ "$USB_CONSOLE" = yes ]; then
    step "USB-C rescue console"
    [ -f /usr/local/sbin/usb-gadget-acm ]         || die "/usr/local/sbin/usb-gadget-acm is missing here"
    [ -f /etc/systemd/system/usb-console.service ] || die "/etc/systemd/system/usb-console.service is missing here"
    install -D -m 0755 /usr/local/sbin/usb-gadget-acm          "$MNT/usr/local/sbin/usb-gadget-acm"
    install -D -m 0644 /etc/systemd/system/usb-console.service "$MNT/etc/systemd/system/usb-console.service"
    # Enabling a unit with the target offline is exactly this symlink; systemctl enable would
    # write the same thing.
    mkdir -p "$MNT/etc/systemd/system/multi-user.target.wants"
    ln -sf /etc/systemd/system/usb-console.service \
        "$MNT/etc/systemd/system/multi-user.target.wants/usb-console.service"
    say "usb-console.service enabled; ttyGS0 appears on the PC at 115200 8N1"
else
    step "USB-C rescue console skipped"
    warn "without it the eMMC has no console at all unless the display or ssh works"
fi

# ---------------------------------------------------------------- first-boot cleanups

step "first-boot cleanups"

# Same image, so same host keys only if we copy them; without this, ssh to the same address
# stops with REMOTE HOST IDENTIFICATION HAS CHANGED the first time the eMMC comes up.
if ls /etc/ssh/ssh_host_*_key >/dev/null 2>&1; then
    cp -a /etc/ssh/ssh_host_* "$MNT/etc/ssh/"
    chmod 600 "$MNT"/etc/ssh/ssh_host_*_key
    chmod 644 "$MNT"/etc/ssh/ssh_host_*_key.pub
    say "copied this system's ssh host keys"
else
    warn "no ssh host keys here; expect a host-key warning, clear it with ssh-keygen -R ${addr%%/*}"
fi

# Two systems sharing a machine-id makes journald and systemd unhappy the moment both have
# ever run. Blank it and the eMMC generates its own on first boot.
: > "$MNT/etc/machine-id"
rm -f "$MNT/var/lib/dbus/machine-id"

# The first-login wizard runs on tty1, which nobody can see, and blocks the console behind
# prompts. Deleting the marker skips it.
rm -f "$MNT/root/.not_logged_in_yet"
say "first-login wizard disabled, machine-id blanked"

# ---------------------------------------------------------------- finish

step "verifying"
grep -E '^(console|overlay_prefix|overlays|rootdev)=' "$MNT/boot/armbianEnv.txt" | sed 's/^/    /'
[ -f "$MNT/boot/dtb/rockchip/overlay/rk3568-dwc3-peripheral.dtbo" ] \
    || warn "rk3568-dwc3-peripheral.dtbo is missing - the USB console will not come up"
[ -L "$MNT/etc/systemd/system/multi-user.target.wants/usb-console.service" ] \
    || warn "usb-console.service is not enabled"

sync
umount "$MNT"
MOUNTED=no
say "eMMC unmounted and synced"

cat <<EOF

ready.

  address   ${addr:-<dhcp, ask your router>}
  accounts  root${users:+ $users} (same passwords as this system)
  ssh keys  same host keys, so no warning at that address
  console   USB-C cable -> COM port at 115200 8N1, if nothing else works

  next:
    1. sudo poweroff
    2. pull the SD card out
    3. power on
    4. ssh root@${addr%%/*}

  booting the SD again is the rollback: u-boot picks the card before the eMMC, so put it
  back in and you are on this system again whatever state the eMMC is in.
EOF
