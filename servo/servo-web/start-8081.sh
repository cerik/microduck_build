#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"

# 1) robotd 独占 /dev/ttyS2，先停掉
sudo systemctl stop robotd

# 2) 停掉旧的 servo-web（它可能正占用 /dev/ttyS2）
if [ -f 8081.pid ]; then
  old="$(cat 8081.pid 2>/dev/null || true)"
  if [ -n "$old" ] && kill -0 "$old" 2>/dev/null; then kill "$old" 2>/dev/null || true; fi
  rm -f 8081.pid
fi
pkill -f 'python3 server.py --port /dev/ttyS2.*8081' 2>/dev/null || true

# 3) 等 /dev/ttyS2 真正释放（最多 10 秒）
for i in $(seq 1 20); do
  sudo fuser /dev/ttyS2 >/dev/null 2>&1 || break
  sleep 0.5
done
if sudo fuser /dev/ttyS2 >/dev/null 2>&1; then
  echo "错误：/dev/ttyS2 仍被占用" >&2
  sudo fuser -v /dev/ttyS2 >&2 || true
  exit 1
fi

# 4) 启动并写入真实 PID
nohup python3 server.py --port /dev/ttyS2 --host 0.0.0.0 --http-port 8081 > 8081.log 2>&1 < /dev/null &
pid=$!
echo "$pid" > 8081.pid
sleep 1
for i in $(seq 1 30); do
  if ! kill -0 "$pid" 2>/dev/null; then
    echo "错误：servo-web 进程已退出" >&2
    tail -40 8081.log >&2
    exit 1
  fi
  if ss -ltnp 2>/dev/null | grep -q ':8081'; then
    echo "servo-web: http://$(hostname -I | awk '{print $1}'):8081  (PID $pid)"
    exit 0
  fi
  sleep 0.5
done
echo "错误：8081 15 秒内没监听" >&2
tail -40 8081.log >&2
exit 1
