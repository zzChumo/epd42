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
  case "$old" in
    ''|*[!0-9]*)
      rm -f "$PIDFILE"
      ;;
    *)
      if kill -0 "$old" 2>/dev/null && [ -r "/proc/$old/cmdline" ]; then
        cmd=$(tr '\0' ' ' < "/proc/$old/cmdline" 2>/dev/null)
        case "$cmd" in
          *watchdog.sh*)
            log "watchdog 已在运行 (pid=$old)，跳过"
            exit 0
            ;;
          *)
            log "检测到陈旧 PID 文件 (pid=$old 已被复用: $cmd)，清理并重新启动"
            rm -f "$PIDFILE"
            ;;
        esac
      else
        rm -f "$PIDFILE"
      fi
      ;;
  esac
fi

log "启动 watchdog 守护"
setsid sh "$MODDIR/watchdog.sh" >> "$LOG" 2>&1 &
