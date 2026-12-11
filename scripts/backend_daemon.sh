#!/bin/bash
# 后端守护进程的常驻父进程。
#
# 关键：
# 1. 不要用 exec 替换本 shell，保留 bash 父进程 + uvicorn 子进程结构。
# 2. uvicorn 在本环境可能被外部 SIGKILL（观测到 30 秒左右被杀一次），
#    父进程必须自动重启子进程，否则前端代理会持续返回 502。
# 3. 停止服务时 start.sh 会先 TERM 本脚本；trap 里设置 STOP 并结束子进程，
#    避免 stop 后又被自动拉起。
set -u

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
LOG="$ROOT/logs/backend.log"
STOP=0
CHILD=""

trap 'STOP=1; [[ -n "$CHILD" ]] && kill "$CHILD" 2>/dev/null || true' TERM INT

cd "$ROOT/backend" || exit 1
echo "[$(date '+%Y-%m-%d %H:%M:%S')] backend daemon start (pid $$)" >> "$LOG"

while [[ "$STOP" -eq 0 ]]; do
  "$@" >> "$LOG" 2>&1 &
  CHILD=$!
  child_pid="$CHILD"
  wait "$CHILD"
  rc=$?
  CHILD=""
  echo "[$(date '+%Y-%m-%d %H:%M:%S')] backend child exit rc=$rc (pid $child_pid)" >> "$LOG"
  [[ "$STOP" -eq 1 ]] && break
  sleep 1
done

echo "[$(date '+%Y-%m-%d %H:%M:%S')] backend daemon stop (pid $$)" >> "$LOG"
exit 0
