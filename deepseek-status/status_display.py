#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""DeepSeek 状态墨水屏（EPD_4in2 / 400×300）命令行控制端。

用法示例：
    ./refresh.sh                  # 每 60 秒刷新一次
    ./refresh.sh --once           # 只刷新一次
    ./refresh.sh --mock --preview --transport none   # 无网络/无硬件时预览
"""
from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
import time
from datetime import datetime, timedelta, timezone

try:
    import requests
except ImportError:
    raise SystemExit(
        "缺少 requests。请先安装依赖：\n"
        "  python -m pip install pillow requests bleak\n"
        "（如果 pip 提示找不到，检查是否用了 Windows 应用商店的 python3.exe 占位程序）"
    )

import renderer

HERE = os.path.dirname(os.path.abspath(__file__))
API_URL = "https://api.deepseek.com/user/balance"

# Windows 时区名 → IANA 名（只列常见项，查不到时回退显示原值）
WIN_TZ_MAP = {
    "China Standard Time": "Asia/Shanghai",
    "Taipei Standard Time": "Asia/Taipei",
    "Tokyo Standard Time": "Asia/Tokyo",
    "Korea Standard Time": "Asia/Seoul",
    "Singapore Standard Time": "Asia/Singapore",
    "Malay Peninsula Standard Time": "Asia/Kuala_Lumpur",
    "India Standard Time": "Asia/Kolkata",
    "Arabian Standard Time": "Asia/Dubai",
    "Arab Standard Time": "Asia/Riyadh",
    "UTC": "Etc/UTC",
    "GMT Standard Time": "Europe/London",
    "W. Europe Standard Time": "Europe/Berlin",
    "Romance Standard Time": "Europe/Paris",
    "Moscow Standard Time": "Europe/Moscow",
    "Russian Standard Time": "Europe/Moscow",
    "Pacific Standard Time": "America/Los_Angeles",
    "Mountain Standard Time": "America/Denver",
    "Central Standard Time": "America/Chicago",
    "Eastern Standard Time": "America/New_York",
    "AUS Eastern Standard Time": "Australia/Sydney",
    "New Zealand Standard Time": "Pacific/Auckland",
    "Hawaiian Standard Time": "Pacific/Honolulu",
}


def local_tz_name() -> str:
    """返回类似 Asia/Shanghai 的系统时区名（Windows 会做时区名映射）。"""
    # 1) TZ 环境变量
    tz = os.environ.get("TZ")
    if tz and "/" in tz:
        return tz
    # 2) Linux/macOS：/etc/localtime 符号链接或 /etc/timezone
    try:
        real = os.path.realpath("/etc/localtime")
        if "zoneinfo/" in real:
            return real.split("zoneinfo/", 1)[1]
    except Exception:
        pass
    try:
        t = open("/etc/timezone", "r", encoding="utf-8").read().strip()
        if t:
            return t
    except Exception:
        pass
    # 3) tzlocal（若安装）
    try:
        from tzlocal import get_localzone_name
        name = get_localzone_name()
        if name:
            return name
    except Exception:
        pass
    # 4) Windows 注册表
    if sys.platform.startswith("win"):
        try:
            import winreg
            with winreg.OpenKey(
                winreg.HKEY_LOCAL_MACHINE,
                r"SYSTEM\CurrentControlSet\Control\TimeZoneInformation",
            ) as key:
                win_name = winreg.QueryValueEx(key, "TimeZoneKeyName")[0]
            return WIN_TZ_MAP.get(win_name, win_name)
        except Exception:
            pass
    # 5) 兜底：缩写 + UTC 偏移
    now = datetime.now().astimezone()
    off = now.utcoffset() or timedelta(0)
    total = int(off.total_seconds())
    sign = "+" if total >= 0 else "-"
    total = abs(total)
    hh, mm = divmod(total // 60, 60)
    return f"{now.tzname() or 'Local'} (UTC{sign}{hh:02d}:{mm:02d})"


# 时区名在启动时解析一次（跟随系统时间）
TZ_NAME = local_tz_name()

# ── 峰谷规则 ──
# 峰时：UTC 01:00–04:00 与 06:00–10:00，且当天为周一至周五（按北京日期）、非中国法定节假日
# 谷时：周六、周日全天；法定节假日全天；其余时间
BEIJING_TZ = timezone(timedelta(hours=8))
UTC_TZ = timezone.utc
PEAK_WINDOWS_UTC = [
    ((1, 0), (4, 0)),
    ((6, 0), (10, 0)),
]

# 中国法定节假日（放假日期；调休上班的周末不算工作日，周六日本身就是谷时）
# 数据来源：国务院办公厅通知（2025/2026）
CHINESE_HOLIDAYS = {
    2025: [
        "01-01",
        "01-28", "01-29", "01-30", "01-31", "02-01", "02-02", "02-03", "02-04",
        "04-04", "04-05", "04-06",
        "05-01", "05-02", "05-03", "05-04", "05-05",
        "05-31", "06-01", "06-02",
        "10-01", "10-02", "10-03", "10-04", "10-05", "10-06", "10-07", "10-08",
    ],
    2026: [
        "01-01", "01-02", "01-03",
        "02-15", "02-16", "02-17", "02-18", "02-19", "02-20", "02-21", "02-22", "02-23",
        "04-04", "04-05", "04-06",
        "05-01", "05-02", "05-03", "05-04", "05-05",
        "06-19", "06-20", "06-21",
        "09-25", "09-26", "09-27",
        "10-01", "10-02", "10-03", "10-04", "10-05", "10-06", "10-07",
    ],
}


def is_chinese_holiday(date) -> bool:
    md = date.strftime("%m-%d")
    return md in CHINESE_HOLIDAYS.get(date.year, [])


def now_local() -> datetime:
    return datetime.now().astimezone()


def now_beijing() -> datetime:
    return datetime.now(BEIJING_TZ)


def is_offpeak(now_utc: datetime | None = None) -> bool:
    """是否谷时。星期/节假日按北京日期判断，时段按 UTC 时刻判断。"""
    dt = now_utc or datetime.now(UTC_TZ)
    bj_date = dt.astimezone(BEIJING_TZ).date()
    if bj_date.weekday() >= 5:          # 周六/周日全天谷时
        return True
    if is_chinese_holiday(bj_date):     # 法定节假日全天谷时
        return True
    m = dt.hour * 60 + dt.minute
    for (sh, sm), (eh, em) in PEAK_WINDOWS_UTC:
        if sh * 60 + sm <= m < eh * 60 + em:
            return False                # 峰时
    return True


def local_utcoffset() -> timedelta:
    """当前系统 UTC 偏移。可用环境变量 DS_EPD_TZ_OFFSET（秒）覆盖，便于测试。"""
    override = os.environ.get("DS_EPD_TZ_OFFSET")
    if override:
        try:
            return timedelta(seconds=int(float(override)))
        except ValueError:
            pass
    return datetime.now().astimezone().utcoffset() or timedelta(0)


def _full_offpeak_day(now_utc: datetime | None = None) -> bool:
    """今天（北京日期）是否全天谷时：周六日或中国法定节假日。"""
    dt = now_utc or datetime.now(UTC_TZ)
    bj_date = dt.astimezone(BEIJING_TZ).date()
    return bj_date.weekday() >= 5 or is_chinese_holiday(bj_date)


def _peak_utc_minutes():
    """峰时（UTC）区间，单位：分钟。"""
    return [(sh * 60 + sm, eh * 60 + em) for (sh, sm), (eh, em) in PEAK_WINDOWS_UTC]


def _to_local_minutes(intervals):
    """UTC 区间 → 本地时区区间（0..1440，跨午夜自动拆分）。"""
    off = int(local_utcoffset().total_seconds() // 60)
    out = []
    for start, end in intervals:
        start += off
        end += off
        while end > 1440:
            if start < 1440:
                out.append((max(0, start), 1440))
            start = 0
            end -= 1440
        if end > start:
            out.append((start, end))
    return sorted(out)


def _complement_minutes(intervals):
    """0..1440 内不属于给定区间的部分（谷时区间）。"""
    out = []
    cursor = 0
    for start, end in sorted(intervals):
        if start > cursor:
            out.append((cursor, start))
        cursor = max(cursor, end)
    if cursor < 1440:
        out.append((cursor, 1440))
    return out


def _fmt_minutes(start: int, end: int) -> str:
    def hm(value: int) -> str:
        if value >= 1440:
            return "24:00"
        value %= 1440
        return f"{value // 60:02d}:{value % 60:02d}"
    return f"{hm(start)}-{hm(end)}"


def window_text_local(peak: bool, now_utc: datetime | None = None) -> str:
    """右上角文案：按系统时区显示当前计费状态对应的时段。

    峰时：今日峰时窗口；谷时且全天谷时（周末/节假日）：00:00-24:00；
    谷时但今天是工作日：峰时窗口之外的所有时段。
    """
    peak_intervals_local = _to_local_minutes(_peak_utc_minutes())
    if peak:
        intervals = peak_intervals_local
        label = "峰时"
    elif _full_offpeak_day(now_utc):
        return "谷时 00:00-24:00"
    else:
        intervals = _complement_minutes(peak_intervals_local)
        label = "谷时"
    return label + " " + ", ".join(_fmt_minutes(s, e) for s, e in intervals)


def _decode_text_file(data: bytes) -> str:
    """稳健解码文本：兼容 Windows PowerShell 默认的 UTF-16(BOM)、UTF-8(BOM)、GBK。"""
    if data.startswith(b"\xef\xbb\xbf"):
        return data.decode("utf-8-sig", errors="replace")
    if data.startswith(b"\xff\xfe") or data.startswith(b"\xfe\xff"):
        return data.decode("utf-16", errors="replace")
    for enc in ("utf-8", "gbk"):
        try:
            return data.decode(enc)
        except UnicodeDecodeError:
            continue
    # 没有 BOM 但含大量 0x00 → 大概率是 UTF-16LE
    if data.count(b"\x00") > len(data) // 4:
        return data.decode("utf-16-le", errors="replace")
    return data.decode("utf-8", errors="replace")


def read_optional_token(path: str):
    if not os.path.isabs(path):
        path = os.path.join(HERE, path)
    if not os.path.exists(path):
        return None
    try:
        return read_token(path)
    except SystemExit:
        return None


def read_token(path: str) -> str:
    if not os.path.isabs(path):
        path = os.path.join(HERE, path)
    if not os.path.exists(path):
        raise SystemExit(f"未找到 {path}，请把 DeepSeek API Key 写入该文件（一行即可）")
    data = open(path, "rb").read()
    text = _decode_text_file(data).replace("\x00", "")
    token = text.strip().strip('"').strip("'").strip()
    # 只取第一行，去掉可能残留的提示文字
    token = token.splitlines()[0].strip() if token else ""
    if token.startswith("#") or token.startswith("//"):
        token = ""
    if not token:
        raise SystemExit(f"{path} 是空的（或只有注释行）")
    return token


def currency_symbol(currency: str) -> str:
    """货币代码 → 显示符号：USD → $，其余（CNY/未知）→ ¥。"""
    return "$" if (currency or "").upper() == "USD" else "¥"


def fetch_balance(token: str):
    """返回 (原始响应文本, 余额 float, 货币代码)。"""
    resp = requests.get(
        API_URL,
        headers={"Authorization": f"Bearer {token}", "Accept": "application/json"},
        timeout=20,
    )
    raw = resp.text
    resp.raise_for_status()
    data = resp.json()
    infos = data.get("balance_infos") or []
    if not infos:
        raise RuntimeError("余额接口未返回 balance_infos")
    info = next((i for i in infos if i.get("currency") == "CNY"), infos[0])
    currency = info.get("currency") or "CNY"
    return raw, float(info.get("total_balance") or 0), currency


def load_state(path: str) -> dict:
    if not os.path.isabs(path):
        path = os.path.join(HERE, path)
    try:
        return json.load(open(path, "r", encoding="utf-8"))
    except Exception:
        return {}


def save_state(path: str, state: dict):
    if not os.path.isabs(path):
        path = os.path.join(HERE, path)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(state, f, ensure_ascii=False, indent=2)


def update_today_used(state: dict, balance: float, today: str) -> tuple[float, dict]:
    """累计「本机观测到的」当天消费：余额下降累加，余额上升视为充值（不动已用量）。

    注意：保留 state 里的其他字段（displayed_balance 等），否则「无变化跳过刷屏」会失效。
    """
    if state.get("date") != today:
        new_state = dict(state)
        new_state.update({"date": today, "today_used": 0.0, "last_balance": balance})
        return 0.0, new_state

    used = float(state.get("today_used", 0.0))
    last = state.get("last_balance")
    # 兼容旧版本 state（只有 start_balance）
    if last is None and "start_balance" in state:
        used = max(0.0, float(state["start_balance"]) - balance)
    elif last is not None:
        delta = float(last) - balance
        if delta > 0:            # 消费
            used += delta
        # delta <= 0：充值或未变，不加
    used = round(max(0.0, used), 6)
    new_state = dict(state)
    new_state.update({"date": today, "today_used": used, "last_balance": balance})
    return used, new_state


def stamp() -> str:
    return now_local().strftime("%Y-%m-%d %H:%M:%S")


def log(msg: str):
    print(f"[{now_local().strftime('%H:%M:%S')} {TZ_NAME}] {msg}", flush=True)


def render_frame(balance: float, used: float, refreshed: str, peak: bool, symbol: str = "¥"):
    return renderer.render(
        balance_text=f"{symbol}{balance:.2f}",
        today_used_text=f"{symbol}{used:.2f}",
        refreshed_text=f"上次刷新 {refreshed} {TZ_NAME}",
        peak=peak,
        window_text=window_text_local(peak),
    )


async def do_refresh(args, cycle: int, session=None):
    """刷新一次；返回 (是否成功, session)。"""
    t = now_local()
    peak = not is_offpeak()                       # 峰谷：北京日期看星期/节假日，UTC 时刻看时段
    name = "梁文峰" if peak else "梁文谷"
    window = window_text_local(peak)              # 右上角时段：显示为系统本地时间

    log(f"===== 第 {cycle} 次刷新 @ {t.strftime('%Y-%m-%d %H:%M:%S')} =====")
    log(f"计费时段：{name}（{window}）")

    if args.mock:
        raw = '{"is_available":true,"balance_infos":[{"currency":"CNY","total_balance":"12.34","granted_balance":"0.00","topped_up_balance":"12.34"}]}'
        balance = 12.34
        currency = "CNY"
        log(f"余额API原文（mock）：{raw}")
    else:
        token = read_token(args.token_file)
        try:
            raw, balance, currency = fetch_balance(token)
        except Exception as e:
            log(f"余额API请求失败：{e}")
            return False, session
        log(f"余额API原文：{raw}")

    today = t.strftime("%Y-%m-%d")
    state = load_state(args.state_file)
    if args.reset_today:
        state = {"date": today, "today_used": 0.0, "last_balance": balance}
        log("已重置今日起点（--reset-today）")
    used_local, state = update_today_used(state, balance, today)

    # 可选：用 Platform 会话 token 查真实今日消费（API Key 无法查用量）
    used, used_source = used_local, "本机观测"
    platform_token = read_optional_token(args.platform_token_file)
    if platform_token:
        try:
            from deepseek_usage import fetch_today_cost
            raw_usage, cost = fetch_today_cost(platform_token)
            if raw_usage:
                log(f"用量API原文：{raw_usage}")
            if cost is not None:
                used, used_source = cost, "平台用量"
            else:
                log("平台用量接口未返回今日数据，回退本机观测值")
        except Exception as e:
            log(f"平台用量接口失败，回退本机观测值：{e}")
    else:
        log(f"（未提供 {args.platform_token_file}，今日使用为本机观测累计，可能不含首次运行前的消费）")

    state["last_refresh"] = t.strftime("%Y-%m-%d %H:%M:%S")
    save_state(args.state_file, state)

    symbol = currency_symbol(currency)
    log(f"货币单位：{currency}（{symbol}）")
    log(f"余额 {symbol}{balance:.2f} ｜ 今日使用 {symbol}{used:.2f}（{used_source}）")

    # 余额与用量都没变化 → 不刷屏（墨水屏刷新慢且伤屏）
    prev_b = state.get("displayed_balance")
    prev_u = state.get("displayed_used")
    if (not args.force and prev_b is not None and prev_u is not None
            and abs(float(prev_b) - balance) < 1e-9
            and abs(float(prev_u) - used) < 1e-9):
        log("余额与用量均未变化，跳过本次刷屏（如需强制刷新加 --force）")
        state["last_attempt"] = t.strftime("%Y-%m-%d %H:%M:%S")
        save_state(args.state_file, state)
        return True, session

    img = render_frame(balance, used, t.strftime("%Y-%m-%d %H:%M:%S"), peak, symbol)
    plane10, plane13 = renderer.to_planes(img)

    if args.preview:
        out = os.path.join(HERE, "preview", f"frame_{t.strftime('%Y%m%d_%H%M%S')}.png")
        renderer.save_preview(img, out, scale=2)
        log(f"预览图已保存：{out}")

    if args.transport == "none":
        log("未推送硬件（--transport none）")
        state["displayed_balance"] = balance
        state["displayed_used"] = used
        save_state(args.state_file, state)
        return True, session

    try:
        from ds42_ble import Epd42Session
    except ImportError:
        log("未安装 bleak，无法使用蓝牙推送：pip install bleak（或加 --transport none 只渲染）")
        return False, session

    try:
        if args.keep_connected:
            # 长连接模式：连上后跨轮复用
            if session is None:
                session = Epd42Session(args.device_prefix, args.driver, args.device_address, args.retries)
            await session.push(plane10, plane13)
            log("已推送到墨水屏（长连接模式，下一轮复用）")
            state["displayed_balance"] = balance
            state["displayed_used"] = used
            save_state(args.state_file, state)
            return True, session
        else:
            # 一次性模式（默认）：连上 → 推图 → 断开，不占用蓝牙连接
            one = Epd42Session(args.device_prefix, args.driver, args.device_address, args.retries)
            await one.push_once(plane10, plane13)
            log("已推送到墨水屏（本轮连接已释放）")
            state["displayed_balance"] = balance
            state["displayed_used"] = used
            save_state(args.state_file, state)
            return True, None
    except Exception as e:
        log(f"蓝牙推送失败：{type(e).__name__}: {e}")
        if getattr(args, "debug", False):
            import traceback
            log(traceback.format_exc())
        log("提示：设备可能已休眠（需 NFC/无线充唤醒），或蓝牙不稳定；本轮结束后会自动重试下一轮。")
        try:
            if session is not None:
                await session.disconnect()
        except Exception:
            pass
        return False, None


async def run_loop(args):
    cycle = 0
    session = None
    while True:
        cycle += 1
        try:
            ok, session = await do_refresh(args, cycle, session)
        except Exception as e:
            log(f"本次刷新异常：{e}")
        if args.once:
            if session is not None:
                await session.disconnect()
            return
        log(f"下次刷新：{args.interval} 秒后（Ctrl+C 退出）")
        await asyncio.sleep(args.interval)


def main():
    ap = argparse.ArgumentParser(description="DeepSeek 状态墨水屏控制端（EPD_4in2, 400x300）")
    ap.add_argument("--once", action="store_true", help="只刷新一次（默认每 60 秒循环）")
    ap.add_argument("--interval", type=int, default=60, help="刷新间隔秒数（默认 60）")
    ap.add_argument("--token-file", default=".dstoken", help="API Key 文件（默认同目录 .dstoken）")
    ap.add_argument("--state-file", default=".dsstate.json", help="本地状态文件（默认同目录 .dsstate.json）")
    ap.add_argument("--platform-token-file", default=".dptoken", help="可选：Platform 会话 userToken 文件（可查真实今日消费）")
    ap.add_argument("--reset-today", action="store_true", help="把当天已用量清零，以当前余额为起点重新累计")
    ap.add_argument("--transport", choices=["ble", "none"], default="ble", help="输出方式：ble 蓝牙 / none 仅渲染")
    ap.add_argument("--device-prefix", default="NRF_EPD_", help="蓝牙设备名前缀")
    ap.add_argument("--device-address", default=None, help="可选：直接指定 BLE MAC 地址（跳过扫描）")
    ap.add_argument("--preview", action="store_true", help="同时保存 2 倍预览图到 preview/")
    ap.add_argument("--driver", type=int, default=1, choices=[1, 2, 3], help="1=EPD_4in2(默认) 2=EPD_4in2_V2 3=EPD_4in2b_V2")
    ap.add_argument("--mock", action="store_true", help="使用假数据（调试排版/预览用）")
    ap.add_argument("--debug", action="store_true", help="出错时打印完整 traceback")
    ap.add_argument("--force", action="store_true", help="即使余额/用量未变化也强制刷新屏幕")
    ap.add_argument("--retries", type=int, default=2, help="蓝牙推送失败后的重连重试次数（默认 2）")
    ap.add_argument("--keep-connected", action="store_true", help="保持蓝牙长连接跨轮复用（默认每轮推完即断开）")
    args = ap.parse_args()

    log("DeepSeek 状态墨水屏控制端启动")
    log(f"间隔 {args.interval}s ｜ 传输 {args.transport} ｜ token 文件 {args.token_file}")
    log(f"系统时区：{TZ_NAME}（界面时间按此显示；峰谷按北京日期星期/节假日 + UTC 时段判断）")
    if args.transport == "ble":
        try:
            import bleak  # noqa: F401
            log(f"bleak 已就绪（{getattr(bleak, '__version__', '?')}）")
        except ImportError:
            log("错误：当前 Python 缺少 bleak，无法使用蓝牙推送。")
            log(f"请运行： {sys.executable} -m pip install pillow requests bleak")
            log("（先加 --transport none 可以只渲染预览图）")
            return

    try:
        asyncio.run(run_loop(args))
    except KeyboardInterrupt:
        log("已停止")


if __name__ == "__main__":
    main()
