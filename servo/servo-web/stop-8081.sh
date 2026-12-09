#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"

# 1) 停 servo-web
if [ -f 8081.pid ]; then
  pid="$(cat 8081.pid 2>/dev/null || true)"
  if [ -n "$pid" ] && kill -0 "$pid" 2>/dev/null; then kill "$pid" 2>/dev/null || true; fi
  rm -f 8081.pid
fi
pkill -f 'python3 server.py --port /dev/ttyS2.*8081' 2>/dev/null || true

# 2) 等 /dev/ttyS2 释放后再把 robotd 拉起来
for i in $(seq 1 20); do
  sudo fuser /dev/ttyS2 >/dev/null 2>&1 || break
  sleep 0.5
done
sudo systemctl start robotd
echo "robotd: $(systemctl is-active robotd)"
