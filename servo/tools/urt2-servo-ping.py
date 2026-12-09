#!/usr/bin/env python3
"""Ping Feetech STS/SCS servos on the FE-URT-2 TTL header, and measure the host UART.

The URT-2 switches the half-duplex bus direction itself: its header needs only
TXD, RXD and GND from the host (plus the servo supply on V1), and DTR stays
unconnected.  What this tool exists for is the other half of that link -- proving
the host really transmits and receives at the rate the servos are set to.

Modes (pick one):
  default      Ping servo IDs and print any status packet that comes back.
  --loopback   Jumper host TX to host RX; proves the UART works at --baud.
  --send-hex   Send bytes (optionally wait for --expect-hex back) to measure a
               peer's decoding, e.g. 16 x 55 read at 1 Mbps comes back as 20 x 4B
               when the sender is really at 750 kbps.
  --listen     Hex-dump whatever arrives, transmitting nothing.
"""

from pathlib import Path
import argparse
import sys
import time


def make_ping(servo_id):
    length = 2
    instruction = 0x01
    checksum = ~(servo_id + length + instruction) & 0xFF
    return bytes((0xFF, 0xFF, servo_id, length, instruction, checksum))


def parse_status_packet(buffer, expected_id):
    """Pop one valid status packet for `expected_id` off `buffer`, or None.

    A status frame is `FF FF ID LEN ERR CHK` followed by LEN-2 parameter bytes,
    so the smallest legal LEN is **2** -- which is exactly what a PING reply
    carries (no parameters).  Anything under 2 cannot be a frame.
    """
    while True:
        start = buffer.find(b"\xff\xff")
        if start < 0:
            return None
        if start:
            del buffer[:start]
        if len(buffer) < 4:
            return None
        length = buffer[3]
        if length < 2:
            del buffer[0]
            continue
        packet_size = length + 4
        if len(buffer) < packet_size:
            return None
        packet = buffer[:packet_size]
        if sum(packet[2:]) & 0xFF != 0xFF:
            del buffer[0]
            continue
        del buffer[:packet_size]
        if packet[2] == expected_id:
            return packet[4], packet[5:-1]


def read_for(port, expected, timeout):
    received = bytearray()
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline and len(received) < len(expected):
        chunk = port.read(len(expected) - len(received))
        if chunk:
            received.extend(chunk)
    return received


def ping(port, servo_id, timeout, retries, verbose):
    request = make_ping(servo_id)
    if verbose:
        print(f"TX ID {servo_id}: {request.hex(' ')}")
    for attempt in range(1, retries + 1):
        port.reset_input_buffer()
        port.write(request)
        port.flush()
        deadline = time.monotonic() + timeout
        response = bytearray()
        # Kept apart from `response`, which the parser consumes: what is printed
        # has to be the bytes that came off the wire, not what is left of them.
        wire = bytearray()
        while time.monotonic() < deadline:
            chunk = port.read(64)
            if not chunk:
                continue
            wire.extend(chunk)
            response.extend(chunk)
            packet = parse_status_packet(response, servo_id)
            if packet is not None:
                error, params = packet
                detail = (
                    f"reply params={params.hex(' ')}" if params
                    else "reply ok (PING answer carries no parameters)"
                )
                if error:
                    detail += f", servo_error=0x{error:02x}"
                return True, f"{detail} (attempt {attempt})"
        if verbose:
            raw = wire.hex(" ") if wire else "(nothing)"
            print(f"RX ID {servo_id} attempt {attempt}: {raw}")
        if attempt < retries:
            time.sleep(0.02)
    return False, f"no valid reply at {port.baudrate} baud after {retries} attempt(s)"


def loopback(port, timeout, verbose):
    request = make_ping(30)
    port.reset_input_buffer()
    port.write(request)
    port.flush()
    received = read_for(port, request, timeout)
    if verbose:
        print(f"TX: {request.hex(' ')}")
        print(f"RX: {received.hex(' ') if received else '(nothing)'}")
    if bytes(received) == request:
        return 0, "loopback OK - host UART TX/RX works at this baud"
    return 1, (
        f"loopback FAIL - expected {request.hex(' ')}, "
        f"got {received.hex(' ') if received else '(nothing)'}"
    )


def send_pattern(port, payload, repeat, expected, timeout, verbose):
    port.reset_input_buffer()
    for _ in range(repeat):
        port.write(payload)
        port.flush()
    if verbose:
        print(f"TX x{repeat}: {(payload * repeat).hex(' ')}")
    if expected is None:
        return 0, f"sent {len(payload) * repeat} byte(s) at {port.baudrate} baud"
    received = read_for(port, expected, timeout)
    if verbose:
        print(f"RX: {received.hex(' ') if received else '(nothing)'}")
    if bytes(received) == expected:
        return 0, f"peer test OK - received back {len(expected)} byte(s)"
    if not received:
        return 1, "peer test FAIL - nothing came back (check the peer's wiring/baud)"
    return 1, (
        f"peer test FAIL - expected {expected.hex(' ')}, got {received.hex(' ')} "
        "- a different byte count or value means a baud mismatch"
    )


def listen(port, seconds):
    deadline = time.monotonic() + seconds
    print(f"listening on {port.port} at {port.baudrate} baud for {seconds:.1f} s")
    try:
        while time.monotonic() < deadline:
            data = port.read(256)
            if data:
                print(f"{time.monotonic():10.3f}  {data.hex(' ')}", flush=True)
    except KeyboardInterrupt:
        pass
    return 0


def parse_hex(text, option):
    try:
        value = bytes.fromhex(text.replace(" ", ""))
    except ValueError as exc:
        raise SystemExit(f"{option}: {exc}")
    if not value:
        raise SystemExit(f"{option} must not be empty")
    return value


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--port", default="/dev/ttyS2", help="UART device (default: /dev/ttyS2)")
    parser.add_argument(
        "--baud", type=int, default=1_000_000,
        help="UART baud rate, 1 Mbps by default — the HD-1910 factory rate and the "
             "rate this board and its bus IMU both run at",
    )
    parser.add_argument(
        "--id", dest="ids", type=int, nargs="+", default=[1],
        help="servo ID(s) to ping (default: 1)",
    )
    parser.add_argument("--timeout", type=float, default=0.15, help="reply timeout in seconds")
    parser.add_argument("--retries", type=int, default=2, help="attempts per servo")
    parser.add_argument("--verbose", action="store_true", help="print TX and raw RX bytes")

    modes = parser.add_mutually_exclusive_group()
    modes.add_argument(
        "--loopback", action="store_true",
        help="jumper host TX to host RX and verify the host UART alone",
    )
    modes.add_argument(
        "--send-hex", metavar="HEX",
        help="send these bytes, e.g. 55 for a square wave; implies no Ping",
    )
    modes.add_argument(
        "--listen", action="store_true",
        help="read and hex-dump UART traffic without transmitting",
    )
    parser.add_argument("--repeat", type=int, default=1, help="repeats for --send-hex")
    parser.add_argument(
        "--expect-hex", metavar="HEX", help="bytes expected back after --send-hex",
    )
    parser.add_argument("--listen-seconds", type=float, default=5.0, help="listen duration")

    args = parser.parse_args()

    payload = parse_hex(args.send_hex, "--send-hex") if args.send_hex is not None else None
    expected = parse_hex(args.expect_hex, "--expect-hex") if args.expect_hex is not None else None
    if expected is not None and payload is None:
        parser.error("--expect-hex needs --send-hex")
    if args.repeat < 1:
        parser.error("--repeat must be >= 1")
    if args.baud <= 0:
        parser.error("--baud must be positive")
    if args.timeout <= 0 or args.retries <= 0:
        parser.error("--timeout and --retries must be positive")
    if payload is None and not args.listen and not args.loopback:
        if not 0 <= min(args.ids) <= max(args.ids) <= 0xFC:
            parser.error("servo IDs must be between 0 and 252 (broadcast ID is not pingable)")

    try:
        import serial

        with serial.Serial(
            args.port, baudrate=args.baud, timeout=0.01, write_timeout=1
        ) as port:
            if args.listen:
                return listen(port, args.listen_seconds)
            if args.loopback:
                rc, detail = loopback(port, args.timeout, args.verbose)
                print(detail)
                return rc
            if payload is not None:
                rc, detail = send_pattern(
                    port, payload, args.repeat, expected, args.timeout, args.verbose
                )
                print(detail)
                return rc

            print(f"UART {args.port}: {args.baud} baud, 8N1")
            failures = 0
            for servo_id in args.ids:
                ok, detail = ping(port, servo_id, args.timeout, args.retries, args.verbose)
                print(f"ID {servo_id}: {'OK' if ok else 'FAIL'} - {detail}")
                failures += not ok
            return 1 if failures else 0
    except OSError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2
    except ImportError:
        print(
            "Install dependencies with: sudo apt install python3-serial",
            file=sys.stderr,
        )
        return 2


if __name__ == "__main__":
    raise SystemExit(main())