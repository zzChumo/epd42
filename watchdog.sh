#!/system/bin/sh
# dsEPD42 Watchdog
# 规则：
#   /storage/emulated/0/epd42/.running 存在 + App 进程已死  → 广播唤醒恢复常态化刷新
#   .running 不存在 → 只监控，不做任何拉起动作
# 单次刷新 / 自定义图像传输不属于常态化刷新（没有 .running），watchdog 不负责重放

PKG=app.chumo.epd42
MARK=/storage/emulated/0/epd42/.running
LOG=/data/adb/dsEPD42-watchdog.log
PIDFILE=/data/adb/dsEPD42-watchdog.pid
INTERVAL=15
USER_ID=0
AM=/system/bin/am
[ -x "$AM" ] || AM=am

echo $$ > "$PIDFILE"

log() { echo "[$(date '+%F %T')] $*" >> "$LOG"; }

cleanup() {
  cur=$(cat "$PIDFILE" 2>/dev/null)
  [ "$cur" = "$$" ] && rm -f "$PIDFILE"
}
trap cleanup EXIT
trap 'log "收到终止信号，退出 (pid=$$)"; exit 0' TERM INT

# 日志超过 256KB 时截断，避免无限增长
trim_log() {
  size=$(wc -c < "$LOG" 2>/dev/null || echo 0)
  if [ "$size" -gt 262144 ]; then
    tail -c 131072 "$LOG" > "$LOG.tmp" 2>/dev/null && mv -f "$LOG.tmp" "$LOG"
  fi
}

# 判断常驻刷新的前台服务是否在运行
loop_running() {
  pidof "$PKG" >/dev/null 2>&1 || return 1
  dumpsys activity services "$PKG" 2>/dev/null | grep -q "LoopService" && return 0
  return 1
}

log "watchdog 已启动 (interval=${INTERVAL}s)"
count=0

while true; do
  if [ -f "$MARK" ]; then
    if ! loop_running; then
      if ! pidof "$PKG" >/dev/null 2>&1; then
        log "App 进程不存在且 .running 存在 → 发送 RESUME_LOOP 广播"
      else
        log "App 进程存在但常驻服务不在 → 发送 RESUME_LOOP 广播"
      fi

      out=$("$AM" broadcast \
        --user "$USER_ID" \
        -f 0x20 \
        -a app.chumo.epd42.RESUME_LOOP \
        -n app.chumo.epd42/.LoopResumeReceiver \
        --allow-background-activity-starts 2>&1)
      rc=$?
      out=$(printf '%s' "$out" | tr '\r\n' '  ')
      if [ "$rc" -ne 0 ] || [ -n "$out" ]; then
        log "am broadcast (rc=$rc): $out"
      fi

      # 给广播/前台服务一点启动时间，再检查一次
      sleep 10
      if ! loop_running; then
        log "广播未恢复常驻刷新 → 直接 start-foreground-service 兜底"
        out=$("$AM" start-foreground-service \
          --user "$USER_ID" \
          -f 0x20 \
          -n app.chumo.epd42/app.chumo.epd42.LoopService \
          -a app.chumo.epd42.RESUME_LOOP \
          --es token dsEPD42-watchdog 2>&1)
        rc=$?
        out=$(printf '%s' "$out" | tr '\r\n' '  ')
        if [ "$rc" -ne 0 ] || [ -n "$out" ]; then
          log "am start-foreground-service (rc=$rc): $out"
        fi
      else
        log "已通过广播恢复常驻刷新"
      fi
    fi
  fi

  count=$((count+1))
  [ $((count % 40)) -eq 0 ] && trim_log
  sleep "$INTERVAL"
done
