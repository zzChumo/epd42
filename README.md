# dsEPD42 Watchdog (KernelSU module)

针对 `app.chumo.epd42` 的常驻刷新守护模块。

## 规则

- `/storage/emulated/0/DTMF/.running` 存在 + App 进程已死（或常驻前台服务不在）
  → 发送 `app.chumo.epd42.RESUME_LOOP` 广播唤醒 App 恢复常态化刷新
- `.running` 不存在 → 只监控，不拉起 App（单次刷新 / 自定义图像传输不在此列）

## 安装

KernelSU 管理器 → 模块 → 从存储安装 `dsEPD42-watchdog.zip` → 重启。

## 日志

`/data/adb/dsEPD42-watchdog.log`
