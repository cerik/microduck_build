#!/bin/sh
# Install (or remove) the USB-C rescue console on this board. Run on the board, as root.
#
#   sudo ./rescue/install-rescue.sh            # install + enable + start
#   sudo ./rescue/install-rescue.sh --remove   # back out
#   sudo ./rescue/install-rescue.sh --check    # what state is it in
#
# What you get: with a USB-C **data** cable from the board to a PC, the board appears as a serial
# port (Windows: a COM port named "microduck rescue console"; Linux: /dev/ttyACM*; macOS:
# /dev/tty.usbmodem*). Opening it at 115200 gives a login prompt. No network, no HDMI, no UART
# pins — which matters because UART2 is the servo bus on this robot.
set -eu

HERE="$(cd "$(dirname "$0")" && pwd)"
SCRIPT=/usr/local/sbin/usb-gadget-acm
UNIT=/etc/systemd/system/usb-console.service

say()  { printf '\033[1m==>\033[0m %s\n' "$*"; }
warn() { printf '\033[33mwarn:\033[0m %s\n' "$*" >&2; }
die()  { printf '\033[31merror:\033[0m %s\n' "$*" >&2; exit 1; }

case "${1:-}" in
    --remove)
        [ "$(id -u)" = 0 ] || die "run as root"
        say "stopping and removing the USB rescue console"
        systemctl disable --now usb-console.service 2>/dev/null || true
        rm -f "$UNIT" "$SCRIPT"
        systemctl daemon-reload
        say "done — /dev/ttyGS0 will disappear on the next unplug/replug (or reboot)"
        exit 0
        ;;
    --check)
        printf 'unit file   : %s\n' "$([ -f "$UNIT" ] && echo present || echo absent)"
        printf 'helper      : %s\n' "$([ -x "$SCRIPT" ] && echo present || echo absent)"
        printf 'enabled     : %s\n' "$(systemctl is-enabled usb-console.service 2>&1)"
        printf 'active      : %s\n' "$(systemctl is-active usb-console.service 2>&1)"
        printf 'UDC         : %s\n' "$(ls /sys/class/udc 2>/dev/null | head -1 || echo none)"
        printf 'port        : %s\n' "$([ -e /dev/ttyGS0 ] && echo /dev/ttyGS0 || echo absent)"
        printf 'bound       : %s\n' "$(cat /sys/kernel/config/usb_gadget/microduck/UDC 2>/dev/null || echo no)"
        [ -e /sys/class/udc ] || echo "note: this image has no USB device-mode port; nothing to do here"
        exit 0
        ;;
    "") ;;
    *) die "unknown option: $1" ;;
esac

[ "$(id -u)" = 0 ] || die "run as root: sudo $0"
[ -e /sys/class/udc ] || die "no USB device controller on this board (/sys/class/udc is empty).
  The USB-C port is host-only here, so a gadget console is not possible. Use the network."

say "installing the gadget helper"
install -m 755 "$HERE/usb-gadget-acm" "$SCRIPT"

say "installing the unit"
install -m 644 "$HERE/usb-console.service" "$UNIT"
systemctl daemon-reload

say "enabling and starting"
systemctl enable usb-console.service >/dev/null
systemctl restart usb-console.service

sleep 2
printf '\n'
"$SCRIPT" || warn "the gadget did not come up; see 'journalctl -u usb-console -n 30'"
printf '\n'
say "state"
systemctl --no-pager --lines=0 status usb-console.service 2>&1 | sed -n '1,6p'

cat <<'TXT'

  Now: a USB-C **data** cable from the board to a PC gives a login console.
    Windows : Device Manager → Ports → "microduck rescue console" → open at 115200
    Linux   : screen /dev/ttyACM0 115200   (or cu, minicom)
    macOS   : screen /dev/tty.usbmodem* 115200

  It shares the port with power, so the same cable can do both, and it is not affected by the
  servo bus, the IP address, or whether the robot is running.

  Remove it with: sudo ./rescue/install-rescue.sh --remove
TXT
