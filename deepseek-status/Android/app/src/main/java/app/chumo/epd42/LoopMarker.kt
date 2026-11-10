package app.chumo.epd42

import android.os.Environment
import java.io.File

/**
 * 常驻刷新运行标记：/storage/emulated/0/epd42/.running
 *
 * - 常驻刷新开始时创建空文件
 * - 用户主动点「结束」（或通知栏结束）时删除
 * - App 被系统杀死时文件保留，KernelSU watchdog 依据「.running 存在 + 进程已死」决定是否广播唤醒
 *
 * 单次刷新 / 自定义图像传输**不**创建该文件（watchdog 不会为此拉起 App）。
 */
object LoopMarker {
    private const val DIR_NAME = "epd42"
    private const val FILE_NAME = ".running"

    fun file(): File = File(File(Environment.getExternalStorageDirectory(), DIR_NAME), FILE_NAME)

    fun isRunning(): Boolean = runCatching { file().exists() }.getOrDefault(false)

    fun set(running: Boolean) {
        runCatching {
            val f = file()
            if (running) {
                f.parentFile?.mkdirs()
                if (!f.exists()) f.createNewFile()
            } else if (f.exists()) {
                f.delete()
            }
        }
    }
}
