#!/system/bin/sh
# 模块被移除时停止 watchdog 守护
PIDFILE=/data/adb/dsEPD42-watchdog.pid
if [ -f "$PIDFILE" ]; then
  pid=$(cat "$PIDFILE" 2>/dev/null)
  [ -n "$pid" ] && kill "$pid" 2>/dev/null
  rm -f "$PIDFILE"
fi
# 清理可能残留的守护进程
for p in $(pgrep -f "dsEPD42-watchdog/watchdog.sh" 2>/dev/null); do
  kill "$p" 2>/dev/null
done
rm -f /data/adb/dsEPD42-watchdog.log
