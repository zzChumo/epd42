package app.chumo.epd42

import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent

/**
 * KernelSU watchdog 唤醒入口。
 *
 * 触发条件（由模块脚本判断）：App 进程已死 且 /storage/emulated/0/epd42/.running 存在。
 * 收到广播后只恢复「常态化刷新」循环，不会重放被杀死前的单次刷新或自定义图像传输。
 */
class LoopResumeReceiver : BroadcastReceiver() {
    override fun onReceive(context: Context, intent: Intent) {
        if (intent.action != LoopService.ACTION_RESUME_LOOP) return
        // 用户没有开启常驻刷新 → 不处理
        if (!LoopMarker.isRunning()) return
        // 循环已在运行 → 无需处理
        if (LoopStatus.running) return

        val pending = goAsync()
        try {
            LoopService.start(context)
        } catch (t: Throwable) {
            // Android 12+ 后台启动前台服务可能被拦：退化为打开界面，
            // MainActivity 检测到 .running 存在会自动恢复常驻刷新
            runCatching {
                context.startActivity(
                    Intent(context, MainActivity::class.java)
                        .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
                )
            }
        } finally {
            runCatching { pending.finish() }
        }
    }
}
