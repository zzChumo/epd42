# dsEPD42 Watchdog (KernelSU module)

针对 `app.chumo.epd42` 的watchdog模块。
（别问我为什么要针对保活问题专门走root搞个模块 问就是精神病犯了正在放飞自我

## 实现方案

- 通过 `/storage/emulated/0/DTMF/.running` 是否存在判断App生前是否在运行常态化刷新
- 当大狗大狗叫叫叫时broadcast `app.chumo.epd42.RESUME_LOOP` 化身死灵法师复活App常态化运行
- 日志存放于 `/data/adb/dsEPD42-watchdog.log`
