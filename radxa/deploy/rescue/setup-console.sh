#!/bin/sh
# Give this board a debug console that does not depend on the network, on HDMI, or on the servo
# bus eating the SoC debug UART.
#
#   sudo ./setup-console.sh                 # UART3 on header pins 3/5 + USB-C serial gadget
#   sudo ./setup-console.sh --uart5         # UART5 on header pins 32/33 instead (see NOTE)
#   sudo ./setup-console.sh --no-uart        # USB-C gadget only
#   sudo ./setup-console.sh --no-usb         # UART console only
#   sudo ./setup-console.sh --dry-run        # print what would change
#   sudo ./setup-console.sh --status         # where things stand now
#
# NOTE on pins: the RPI Robot HAT keeps its audio codec (and ToF/BMI088) on header pins 3/5 via
# I2C3. Those pins are ALSO the RK3566's UART3-M0 mux, so a UART3 console and the HAT's I2C3
# cannot both exist. Pins 32/33 (UART5-M1) are not claimed by the HAT, which is why `--uart5`
# exists: same console, no lost hardware. Pick per what the robot needs.
#
# Everything is idempotent: running it twice changes nothing the second time.
set -eu

UART=pins35
USB=yes
DRY=no
MODE=apply

for arg in "$@"; do
    case "$arg" in
        --uart5)     UART=pins3233 ;;
        --uart3)     UART=pins35 ;;
        --no-uart)   UART=none ;;
        --no-usb)    USB=no ;;
        --dry-run)   DRY=yes ;;
        --status)    MODE=status ;;
        -h|--help)   sed -n '2,21p' "$0" | sed 's/^# \{0,1\}//'; exit 0 ;;
        *) echo "unknown option: $arg" >&2; exit 2 ;;
    esac
done

say()  { printf '\033[1m==>\033[0m %s\n' "$*"; }
warn() { printf '\033[33mwarn:\033[0m %s\n' "$*" >&2; }
die()  { printf '\033[31merror:\033[0m %s\n' "$*" >&2; exit 1; }
run()  {
    if [ "$DRY" = yes ]; then printf '    would run: %s\n' "$*"; else "$@"; fi
}

ENV=/boot/armbianEnv.txt
HELPER=/usr/local/sbin/usb-gadget-acm
UNIT=/etc/systemd/system/usb-console.service
HERE="$(cd "$(dirname "$0")" && pwd)"

case "$UART" in
    pins35)   OVLAYER=uart3-m0; TTY=ttyS3; PINS="3 (RX) / 5 (TX)" ;;
    pins3233) OVLAYER=uart5-m1; TTY=ttyS5; PINS="32 (TX) / 33 (RX)" ;;
    none)     OVLAYER="";       TTY="" ;;
esac

# ── --status ──────────────────────────────────────────────────────────────────────────
if [ "$MODE" = status ]; then
    printf '%-22s %s\n' "armbianEnv" "$ENV"
    grep -E '^(overlays|overlay_prefix|console|extraargs)=' "$ENV" 2>/dev/null | sed 's/^/  /'
    printf '%-22s %s\n' "kernel cmdline" "$(cat /proc/cmdline)"
    for t in ttyS2 ttyS3 ttyS5 ttyGS0; do
        if [ -e "/dev/$t" ]; then
            printf '%-22s %s\n' "/dev/$t" "present, held by: $(fuser "/dev/$t" 2>/dev/null | tr -d ' ' || echo nobody)"
        else
            printf '%-22s %s\n' "/dev/$t" "absent"
        fi
    done
    printf '%-22s %s\n' "UDC" "$(ls /sys/class/udc 2>/dev/null | head -1 || echo none)"
    printf '%-22s %s\n' "UDC state" "$(cat /sys/class/udc/*/state 2>/dev/null || echo -)"
    printf '%-22s %s\n' "usb-console" "$(systemctl is-enabled usb-console.service 2>&1) / $(systemctl is-active usb-console.service 2>&1)"
    g=/sys/kernel/config/usb_gadget/microduck
    printf '%-22s %s\n' "gadget vid:pid" "$(cat $g/idVendor 2>/dev/null)/$(cat $g/idProduct 2>/dev/null)"
    printf '%-22s %s\n' "gadget class" "$(cat $g/bDeviceClass 2>/dev/null) (0x02 = serial)"
    exit 0
fi

[ "$(id -u)" = 0 ] || die "run as root: sudo $0"
[ -f "$ENV" ] || die "no $ENV — this is not an Armbian image. Enable a spare UART however this
  image does it, then use the USB half only (--no-uart)."

# ── 1. device tree: a free UART, and USB-C in device mode ─────────────────────────────
#
# Three separate facts, each of which silently does nothing on its own:
#
#   overlay_prefix  Armbian writes `rk35xx`, the image ships `rk3568-*.dtbo`. Wrong prefix loads
#                   nothing and still boots — no /dev/ttyS3, no error.
#   overlays        the actual mux. uart3-m0 puts UART3 on header pins 3/5 and *also* disables
#                   the Rockchip FIQ debugger that otherwise owns UART2.
#   dwc3-peripheral the USB-C port defaults to `dr_mode = "otg"`, i.e. host, unless a hardware
#                   ID pin says otherwise. A gadget bound to a host-mode port enumerates on
#                   nothing: the PC sees no device at all, not even an unknown one. That is
#                   exactly why the first attempt looked like nothing happened.
say "device tree overlays"
if [ "$DRY" = yes ]; then
    printf '    would edit %s: overlay_prefix, overlays, console, extraargs\n' "$ENV"
else
    cp -a "$ENV" "$ENV.before-console"
fi

# overlay_prefix
if grep -q '^overlay_prefix=rk35xx$' "$ENV"; then
    run sed -i 's/^overlay_prefix=rk35xx$/overlay_prefix=rk3568/' "$ENV"
elif ! grep -q '^overlay_prefix=' "$ENV"; then
    run sh -c "printf 'overlay_prefix=rk3568\n' >> $ENV"
fi

# overlays: build the desired list once, then write it. Doing add-one-at-a-time would also work
# on a real run but makes --dry-run print an impossible sequence (two `overlays=` lines), and a
# confusing dry run is worse than none.
want_overlays=""
add_overlay() {
    case " $want_overlays " in
        *" $1 "*) return 0 ;;
    esac
    want_overlays="${want_overlays:+$want_overlays }$1"
}
[ -n "$OVLAYER" ] && add_overlay "$OVLAYER"
[ "$USB" = yes ] && add_overlay dwc3-peripheral

if [ -n "$want_overlays" ]; then
    have="$(grep '^overlays=' "$ENV" 2>/dev/null | sed 's/^overlays=//' || true)"
    merged="$have"
    for o in $want_overlays; do
        case " $merged " in
            *" $o "*) ;;
            *) merged="${merged:+$merged }$o" ;;
        esac
    done
    if [ "$merged" != "$have" ]; then
        if grep -q '^overlays=' "$ENV"; then
            run sed -i "s|^overlays=.*\$|overlays=$merged|" "$ENV"
        else
            run sh -c "printf 'overlays=$merged\n' >> $ENV"
        fi
    fi
fi

# console: take the kernel off the servo UART. `both` and `serial` both mean `console=ttyS2`.
if grep -Eq '^console=(both|serial)$' "$ENV"; then
    run sed -i 's/^console=both$/console=display/' "$ENV"
    run sed -i 's/^console=serial$/console=display/' "$ENV"
fi

# extraargs: the debug UART as a kernel console and, because systemd's serial-getty-generator
# reads console= from the cmdline, a login prompt on it too. 115200 on purpose — a 1.5 Mbaud
# console is unreadable on a PL2303 and most CP2102 clones.
if [ -n "$TTY" ]; then
    if grep '^extraargs=' "$ENV" | grep -q "console=${TTY},"; then
        :
    else
        run sed -i "s|^extraargs=\(.*\)\$|extraargs=\1 console=${TTY},115200n8|" "$ENV"
    fi
fi

# ── 2. USB-C serial gadget ────────────────────────────────────────────────────────────
if [ "$USB" = yes ]; then
    [ -e /sys/class/udc ] || warn "no USB device controller on this board; skipping the gadget"
    [ -e /sys/class/udc ] || USB=no
fi

if [ "$USB" = yes ]; then
    say "USB-C serial console"
    [ -f "$HERE/usb-gadget-acm" ] || die "missing $HERE/usb-gadget-acm"
    run install -m 755 "$HERE/usb-gadget-acm" "$HELPER"
    run install -m 644 "$HERE/usb-console.service" "$UNIT"
    if [ "$DRY" = no ]; then
        systemctl daemon-reload
        systemctl enable --now usb-console.service
        "$HELPER" || warn "gadget did not bind; see: journalctl -u usb-console -n 30"
    fi
fi

# ── 3. what happens next ──────────────────────────────────────────────────────────────
say "done"
if [ -n "$TTY" ]; then
    printf '  UART console : /dev/%s on header pins %s (%s)\n' "$TTY" "$PINS" "$OVLAYER"
fi
[ "$USB" = yes ] && printf '  USB console  : /dev/ttyGS0 over the USB-C port\n'
cat <<'TXT'

  The device-tree change takes effect on the next boot:
    sudo reboot

  After the reboot, from this shell:
    sudo sh -c "$(dirname $0)/setup-console.sh --status"

  From a PC:
    UART : USB-TTL adapter, RX<->pin 3, TX<->pin 5, GND<->pin 6, 115200 8N1
           (do NOT also connect the HAT's servo leads to the same pins — see the doc)
    USB-C: data cable, look for "microduck rescue console" (Windows), /dev/ttyACM* (Linux)
TXT
