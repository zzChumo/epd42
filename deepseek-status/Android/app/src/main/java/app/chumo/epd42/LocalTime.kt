package app.chumo.epd42

import java.text.SimpleDateFormat
import java.util.Calendar
import java.util.Date
import java.util.Locale
import java.util.TimeZone

/**
 * 时间与时区工具。
 * 峰谷规则：星期/节假日按北京日期，时段按 UTC 时刻；展示时间跟随系统时区。
 *   峰时：UTC 01:00–04:00 与 06:00–10:00，周一至周五（北京日期），不含中国法定节假日
 *   谷时：周六、周日全天；法定节假日全天；其余时间
 */
object LocalTime {
    private val BEIJING = TimeZone.getTimeZone("Asia/Shanghai")
    private val UTC = TimeZone.getTimeZone("UTC")

    /** 峰时段（UTC）：[sh, sm] 到 [eh, em]。 */
    private val PEAK_WINDOWS_UTC = listOf(
        intArrayOf(1, 0, 4, 0),
        intArrayOf(6, 0, 10, 0),
    )

    /** 中国法定节假日（放假日期；调休上班的周末不算，周六日本身就是谷时）。 */
    private val HOLIDAYS: Map<Int, List<String>> = mapOf(
        2025 to listOf(
            "01-01",
            "01-28", "01-29", "01-30", "01-31", "02-01", "02-02", "02-03", "02-04",
            "04-04", "04-05", "04-06",
            "05-01", "05-02", "05-03", "05-04", "05-05",
            "05-31", "06-01", "06-02",
            "10-01", "10-02", "10-03", "10-04", "10-05", "10-06", "10-07", "10-08",
        ),
        2026 to listOf(
            "01-01", "01-02", "01-03",
            "02-15", "02-16", "02-17", "02-18", "02-19", "02-20", "02-21", "02-22", "02-23",
            "04-04", "04-05", "04-06",
            "05-01", "05-02", "05-03", "05-04", "05-05",
            "06-19", "06-20", "06-21",
            "09-25", "09-26", "09-27",
            "10-01", "10-02", "10-03", "10-04", "10-05", "10-06", "10-07",
        ),
    )

    /** 系统时区的 IANA 名称，如 Asia/Shanghai。 */
    fun tzName(): String = TimeZone.getDefault().id ?: "Local"

    fun nowLocal(): Date = Date()

    fun nowBeijing(): Calendar = Calendar.getInstance(BEIJING).apply { time = Date() }

    /** 是否谷时（用当前 UTC 时刻判断）。 */
    fun isOffpeak(): Boolean = isOffpeakAt(Calendar.getInstance(UTC))

    fun isOffpeakAt(nowUtc: Calendar): Boolean {
        val bj = Calendar.getInstance(BEIJING).apply { timeInMillis = nowUtc.timeInMillis }
        val dow = bj.get(Calendar.DAY_OF_WEEK)
        if (dow == Calendar.SATURDAY || dow == Calendar.SUNDAY) return true
        val md = String.format(
            Locale.US, "%02d-%02d",
            bj.get(Calendar.MONTH) + 1, bj.get(Calendar.DAY_OF_MONTH)
        )
        if (HOLIDAYS[bj.get(Calendar.YEAR)]?.contains(md) == true) return true
        val hm = nowUtc.get(Calendar.HOUR_OF_DAY) * 60 + nowUtc.get(Calendar.MINUTE)
        for (w in PEAK_WINDOWS_UTC) {
            val start = w[0] * 60 + w[1]
            val end = w[2] * 60 + w[3]
            if (hm >= start && hm < end) return false   // 峰时
        }
        return true
    }

    /** 右上角时段文案：峰时显示各时段换算到系统本地时区的钟点；谷时显示 00:00-24:00。 */
    /** 今天（北京日期）是否全天谷时：周六日或法定节假日。 */
    private fun isFullOffpeakDay(nowUtc: Calendar): Boolean {
        val bj = Calendar.getInstance(BEIJING).apply { timeInMillis = nowUtc.timeInMillis }
        val dow = bj.get(Calendar.DAY_OF_WEEK)
        if (dow == Calendar.SATURDAY || dow == Calendar.SUNDAY) return true
        val md = String.format(
            Locale.US, "%02d-%02d",
            bj.get(Calendar.MONTH) + 1, bj.get(Calendar.DAY_OF_MONTH)
        )
        return HOLIDAYS[bj.get(Calendar.YEAR)]?.contains(md) == true
    }

    /** 峰时（UTC）区间，单位：分钟。 */
    private fun peakWindowsUtcMinutes(): List<IntArray> =
        PEAK_WINDOWS_UTC.map { intArrayOf(it[0] * 60 + it[1], it[2] * 60 + it[3]) }

    /** UTC 区间 → 系统时区区间（0..1440，跨午夜自动拆分）。 */
    private fun toLocalMinutes(intervals: List<IntArray>): List<IntArray> {
        val off = localOffsetSec() / 60
        val out = mutableListOf<IntArray>()
        for (iv in intervals) {
            var start = iv[0] + off
            var end = iv[1] + off
            while (end > 1440) {
                if (start < 1440) out.add(intArrayOf(maxOf(0, start), 1440))
                start = 0
                end -= 1440
            }
            if (end > start) out.add(intArrayOf(start, end))
        }
        out.sortBy { it[0] }
        return out
    }

    /** 0..1440 内不属于给定区间的部分（谷时区间）。 */
    private fun complementMinutes(intervals: List<IntArray>): List<IntArray> {
        val out = mutableListOf<IntArray>()
        var cursor = 0
        for (iv in intervals.sortedBy { it[0] }) {
            if (iv[0] > cursor) out.add(intArrayOf(cursor, iv[0]))
            if (iv[1] > cursor) cursor = iv[1]
        }
        if (cursor < 1440) out.add(intArrayOf(cursor, 1440))
        return out
    }

    private fun fmtMinutes(value: Int): String {
        if (value >= 1440) return "24:00"
        val v = value % 1440
        return String.format(Locale.US, "%02d:%02d", v / 60, v % 60)
    }

    /**
     * 右上角时段文案：按系统时区显示。
     * 峰时：今日峰时窗口；谷时且全天谷时（周末/节假日）：00:00-24:00；
     * 谷时但今天是工作日：峰时窗口之外的所有时段。
     */
    fun windowTextLocal(peak: Boolean): String {
        val peakLocal = toLocalMinutes(peakWindowsUtcMinutes())
        if (!peak && isFullOffpeakDay(Calendar.getInstance(UTC))) {
            return "谷时 00:00-24:00"
        }
        val intervals = if (peak) peakLocal else complementMinutes(peakLocal)
        val label = if (peak) "峰时" else "谷时"
        return label + " " + intervals.joinToString(", ") { "${fmtMinutes(it[0])}-${fmtMinutes(it[1])}" }
    }

    fun stampNow(): String =
        SimpleDateFormat("yyyy-MM-dd HH:mm:ss", Locale.US).format(Date())

    fun todayDate(): String =
        SimpleDateFormat("yyyy-MM-dd", Locale.US).format(Date())

    /** 本地当天 0 点的时间戳（秒）。 */
    fun dayStartEpochSec(): Long {
        val c = Calendar.getInstance().apply {
            time = Date()
            set(Calendar.HOUR_OF_DAY, 0)
            set(Calendar.MINUTE, 0)
            set(Calendar.SECOND, 0)
            set(Calendar.MILLISECOND, 0)
        }
        return c.timeInMillis / 1000
    }

    fun nowEpochSec(): Long = System.currentTimeMillis() / 1000

    /** 本地时区相对 UTC 的偏移（秒）。 */
    fun localOffsetSec(): Int = TimeZone.getDefault().getOffset(System.currentTimeMillis()) / 1000
}
