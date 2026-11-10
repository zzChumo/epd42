#!/system/bin/sh
# KernelSU late_start service: 启动后台 watchdog 守护

MODDIR=${0%/*}
LOG=/data/adb/dsEPD42-watchdog.log
PIDFILE=/data/adb/dsEPD42-watchdog.pid

log() { echo "[$(date '+%F %T')] $*" >> "$LOG"; }

# 等待系统完全启动、存储可用
i=0
while [ "$(getprop sys.boot_completed)" != "1" ] && [ $i -lt 60 ]; do
  sleep 2
  i=$((i+1))
done
sleep 15

# 避免重复启动
if [ -f "$PIDFILE" ]; then
  old=$(cat "$PIDFILE" 2>/dev/null)
  if [ -n "$old" ] && kill -0 "$old" 2>/dev/null; then
    log "watchdog 已在运行 (pid=$old)，跳过"
    exit 0
  fi
fi

log "启动 watchdog 守护"
setsid sh "$MODDIR/watchdog.sh" >> "$LOG" 2>&1 &
