#!/system/bin/sh
# 模块被移除时停止 watchdog 守护
PIDFILE=/data/adb/dsEPD42-watchdog.pid
if [ -f "$PIDFILE" ]; then
  pid=$(cat "$PIDFILE" 2>/dev/null)
  case "$pid" in
    ''|*[!0-9]*) ;;
    *)
      if [ -r "/proc/$pid/cmdline" ]; then
        cmd=$(tr '\0' ' ' < "/proc/$pid/cmdline" 2>/dev/null)
        case "$cmd" in
          *watchdog.sh*) kill "$pid" 2>/dev/null ;;
        esac
      fi
      ;;
  esac
  rm -f "$PIDFILE"
fi
# 清理可能残留的守护进程
for p in $(pgrep -f "dsEPD42/watchdog.sh" 2>/dev/null); do
  kill "$p" 2>/dev/null
done
rm -f /data/adb/dsEPD42-watchdog.log
