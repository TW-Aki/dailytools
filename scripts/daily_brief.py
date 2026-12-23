#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
雲端個人每日助理核心腳本（零第三方依賴、鎖定台灣時區 UTC+8）

整合六項確定性模組（可透過 profile.json 自由開關）：
  1. 用藥判斷（data/meds.md）
  2. 打工班表（data/schedules/Work_Schedule_*.ics）
  3. 牙套進度（data/aligner.json）
  4. 通用週期習慣提醒（data/habits.json）
  5. 代辦事項（data/todos.md）
  6. 月底工時與預估薪資結算（data/payroll.json + Work_Schedule_*.ics）

常用指令：
  python scripts/daily_brief.py --mode morning             # 08:00 晨間總報區塊
  python scripts/daily_brief.py --mode evening             # 17:00 傍晚提醒區塊（吃藥置頂、3天內急迫代辦）
  python scripts/daily_brief.py --data-dir .private_data --mode morning
  python scripts/daily_brief.py --mode morning --date 2026-12-22
  python scripts/daily_brief.py --mode morning --json      # 以 JSON 格式輸出（供測試或擴充）
  python scripts/daily_brief.py payroll                    # 結算本月工時與預估薪資
  python scripts/daily_brief.py payroll --month 2026-12    # 結算指定月份（Demo 測試用）
  python scripts/daily_brief.py payroll --only-month-end   # 僅於當月最後一天輸出（供 28-31 日排程使用）
  python scripts/daily_brief.py log --tag morning --file _daily_msg.txt  # 寫入當月執行紀錄檔 logs/YYYY-MM.md
  python scripts/daily_brief.py list                       # 列出全部代辦事項
  python scripts/daily_brief.py add "交期末報告" 2026-12-28 # 新增代辦事項
  python scripts/daily_brief.py done 12                    # 標記第 12 項代辦完成
  python scripts/daily_brief.py med-taken                  # 回報今日已吃藥並更新基準日
"""

import argparse
import datetime
from decimal import Decimal, ROUND_HALF_UP
import glob
import json
import os
import re
import sys
from pathlib import Path

# 台灣固定 UTC+8（無日光節約時間），避免雲端 UTC 容器造成日期錯位
TAIPEI_TZ = datetime.timezone(datetime.timedelta(hours=8))
WEEKDAY_CN = ["一", "二", "三", "四", "五", "六", "日"]

ROOT_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT_DIR / "data"
SCHEDULES_DIR = DATA_DIR / "schedules"
TODO_FILE = DATA_DIR / "todos.md"
MEDS_FILE = DATA_DIR / "meds.md"
ALIGNER_FILE = DATA_DIR / "aligner.json"
PAYROLL_FILE = DATA_DIR / "payroll.json"
PROFILE_FILE = DATA_DIR / "profile.json"
HABITS_FILE = DATA_DIR / "habits.json"

DEFAULT_MORNING_ALERT_DAYS = 14
DEFAULT_EVENING_ALERT_DAYS = 3

DATE_PATTERNS = [
    (
        re.compile(r"^(\d{4})[-/](\d{1,2})[-/](\d{1,2})"),
        lambda m: (int(m.group(1)), int(m.group(2)), int(m.group(3))),
    ),
    (
        re.compile(r"^(\d{1,2})[-/](\d{1,2})"),
        lambda m: (None, int(m.group(1)), int(m.group(2))),
    ),
]
ITEM_RE = re.compile(r"^\s*-\s*\[([ xX])\]\s*(.*)$")


def today_taipei() -> datetime.date:
    return datetime.datetime.now(TAIPEI_TZ).date()


def now_taipei() -> datetime.datetime:
    return datetime.datetime.now(TAIPEI_TZ)


def resolve_data_dir(cli_data_dir: str | None = None) -> Path:
    """解析資料目錄優先順序：--data-dir > 環境變數 DAILY_DATA_DIR > 預設 data/。"""
    if cli_data_dir:
        return Path(cli_data_dir).expanduser().resolve()
    env_dir = os.environ.get("DAILY_DATA_DIR", "").strip()
    if env_dir:
        return Path(env_dir).expanduser().resolve()
    return DATA_DIR


def data_paths(base_dir: Path | None = None) -> dict[str, Path]:
    root = base_dir or DATA_DIR
    return {
        "root": root,
        "profile": root / "profile.json",
        "todos": root / "todos.md",
        "meds": root / "meds.md",
        "aligner": root / "aligner.json",
        "habits": root / "habits.json",
        "payroll": root / "payroll.json",
        "schedules": root / "schedules",
        "logs": root / "logs",
    }


def load_profile_config(profile_file: Path = PROFILE_FILE) -> dict:
    """讀取模組開關與時區設定；若 profile.json 不存在則預設全開（向下相容）。"""
    default_cfg = {
        "display_name": "每日個人 AI 助理",
        "timezone_offset_hours": 8,
        "timezone_name": "Asia/Taipei",
        "morning_alert_days": DEFAULT_MORNING_ALERT_DAYS,
        "evening_alert_days": DEFAULT_EVENING_ALERT_DAYS,
        "modules": {
            "work_schedule": True,
            "payroll": True,
            "meds": True,
            "aligner": True,
            "habits": True,
            "todos": True,
        },
    }
    if not profile_file.exists():
        return default_cfg
    loaded = json.loads(profile_file.read_text(encoding="utf-8-sig"))
    mods = dict(default_cfg["modules"])
    if isinstance(loaded.get("modules"), dict):
        mods.update({k: bool(v) for k, v in loaded["modules"].items()})
    default_cfg.update(loaded)
    default_cfg["modules"] = mods
    return default_cfg


def profile_tz(profile: dict) -> datetime.timezone:
    offset = float(profile.get("timezone_offset_hours", 8))
    return datetime.timezone(datetime.timedelta(hours=offset))


def parse_date_arg(date_str: str | None) -> datetime.date:
    if not date_str:
        return today_taipei()
    return datetime.date.fromisoformat(date_str.strip())


def fmt_date_cn(d: datetime.date | None) -> str:
    if d is None:
        return "無期限"
    return f'{d.strftime("%m/%d")}({WEEKDAY_CN[d.weekday()]})'


# ---------------------------------------------------------------------------
# 1. 用藥模組（data/meds.md）
# ---------------------------------------------------------------------------
def load_meds_config(meds_file: Path = MEDS_FILE) -> dict:
    """從 meds.md 解析基準日、頻率天數與提醒時間。"""
    config = {
        "name": "A酸",
        "base_date": datetime.date(2026, 10, 22),
        "interval_days": 2,
        "time": "17:00",
    }
    if not meds_file.exists():
        return config

    content = meds_file.read_text(encoding="utf-8")

    m_base = re.search(
        r"(?:起始日（基準）|基準日)\s*[：:]\s*\*{0,2}(\d{4}-\d{2}-\d{2})\*{0,2}",
        content,
    )
    if m_base:
        config["base_date"] = datetime.date.fromisoformat(m_base.group(1))

    m_interval = re.search(r"每\s*(\d+)\s*天一次", content)
    if m_interval:
        config["interval_days"] = max(1, int(m_interval.group(1)))

    m_time = re.search(r"時間\s*[：:]\s*\*{0,2}(\d{1,2}:\d{2})\*{0,2}", content)
    if m_time:
        config["time"] = m_time.group(1)

    return config


def evaluate_meds(today: datetime.date, meds_file: Path = MEDS_FILE) -> dict:
    cfg = load_meds_config(meds_file)
    delta = (today - cfg["base_date"]).days
    interval = cfg["interval_days"]
    rem = delta % interval
    is_med_day = rem == 0
    if is_med_day:
        next_date = today + datetime.timedelta(days=interval)
        summary = f"💊 今天要吃 {cfg['name']}（{cfg['time']}）"
    else:
        days_until_next = interval - rem
        next_date = today + datetime.timedelta(days=days_until_next)
        summary = f"今天不用吃 {cfg['name']}，下次 {next_date.strftime('%m/%d')}"

    return {
        "is_med_day": is_med_day,
        "delta_days": delta,
        "base_date": cfg["base_date"].isoformat(),
        "interval_days": interval,
        "time": cfg["time"],
        "next_date": next_date.isoformat(),
        "summary": summary,
    }


def record_med_taken(target_date: datetime.date, meds_file: Path = MEDS_FILE) -> str:
    """將指定日期標記為「已吃」並同步更新基準日。"""
    if not meds_file.exists():
        meds_file.parent.mkdir(parents=True, exist_ok=True)
        meds_file.write_text(
            "# 用藥提醒\n\n"
            "## A酸（口服）\n"
            "- 頻率：**每 2 天一次**（間隔一天）\n"
            "- 時間：**17:00**\n"
            f"- 起始日（基準）：**{target_date.isoformat()}**（已吃）\n\n"
            "### 記錄\n"
            "| 日期 | 狀態 |\n"
            "|---|---|\n"
            f"| {target_date.isoformat()} | ✅ 已吃 |\n",
            encoding="utf-8",
        )
        return f"已建立 {meds_file.name} 並記錄 {target_date.isoformat()} 已吃藥（基準日已更新）。"

    content = meds_file.read_text(encoding="utf-8")
    iso = target_date.isoformat()

    # 更新基準日
    content, count = re.subn(
        r"(起始日（基準）[：:]\s*\*{0,2})\d{4}-\d{2}-\d{2}(\*{0,2})",
        rf"\g<1>{iso}\g<2>",
        content,
        count=1,
    )
    if count == 0:
        content, _ = re.subn(
            r"(基準日[：:]\s*\*{0,2})\d{4}-\d{2}-\d{2}(\*{0,2})",
            rf"\g<1>{iso}\g<2>",
            content,
            count=1,
        )

    # 更新或新增當日記錄列
    row_pattern = re.compile(rf"^\|\s*{re.escape(iso)}\s*\|.*$", re.MULTILINE)
    new_row = f"| {iso} | ✅ 已吃 |"
    if row_pattern.search(content):
        content = row_pattern.sub(new_row, content, count=1)
    else:
        if not content.endswith("\n"):
            content += "\n"
        content += new_row + "\n"

    meds_file.write_text(content, encoding="utf-8")
    return f"已將 {iso} 標記為「✅ 已吃」，並將基準日更新為 {iso}。"


# ---------------------------------------------------------------------------
# 2. 班表模組（純 Python RFC 5545 ICS 解析，免安裝 icalendar 套件）
# ---------------------------------------------------------------------------
def _unfold_ics_lines(raw_text: str) -> list[str]:
    lines: list[str] = []
    for line in raw_text.replace("\r\n", "\n").replace("\r", "\n").split("\n"):
        if line.startswith((" ", "\t")) and lines:
            lines[-1] += line[1:]
        else:
            lines.append(line)
    return lines


def _parse_ics_datetime(value: str) -> datetime.datetime | None:
    value = value.strip()
    is_utc = value.endswith("Z")
    clean = value[:-1] if is_utc else value

    for fmt in ("%Y%m%dT%H%M%S", "%Y%m%dT%H%M"):
        try:
            dt = datetime.datetime.strptime(clean, fmt)
            if is_utc:
                dt = dt.replace(tzinfo=datetime.timezone.utc).astimezone(TAIPEI_TZ)
                dt = dt.replace(tzinfo=None)
            return dt
        except ValueError:
            continue
    return None


def _unescape_ics_text(text: str) -> str:
    return (
        text.replace("\\n", " ")
        .replace("\\,", ",")
        .replace("\\;", ";")
        .replace("\\\\", "\\")
        .strip()
    )


def collect_shifts(schedules_dir: Path = SCHEDULES_DIR) -> dict[datetime.date, list[tuple]]:
    """從 schedules_dir/Work_Schedule_*.ics 解析所有班表。"""
    result: dict[datetime.date, list[tuple]] = {}
    if not schedules_dir.exists():
        return result

    pattern = str(schedules_dir / "Work_Schedule_*.ics")
    seen_uids: set[tuple] = set()

    for path_str in sorted(glob.glob(pattern)):
        try:
            raw = Path(path_str).read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue

        in_event = False
        fields: dict[str, str] = {}
        for line in _unfold_ics_lines(raw):
            upper = line.strip().upper()
            if upper == "BEGIN:VEVENT":
                in_event = True
                fields = {}
            elif upper == "END:VEVENT" and in_event:
                in_event = False
                s = _parse_ics_datetime(fields.get("DTSTART", ""))
                e = _parse_ics_datetime(fields.get("DTEND", ""))
                if not s or not e:
                    continue
                loc = _unescape_ics_text(fields.get("LOCATION", ""))
                dedup_key = (s, e, loc)
                if dedup_key in seen_uids:
                    continue
                seen_uids.add(dedup_key)
                result.setdefault(s.date(), []).append((s, e, loc))
            elif in_event and ":" in line:
                key_part, val = line.split(":", 1)
                prop = key_part.split(";", 1)[0].strip().upper()
                fields[prop] = val.strip()

    for day in result:
        result[day].sort()
    return result


def evaluate_work(today: datetime.date, schedules_dir: Path = SCHEDULES_DIR) -> dict:
    shifts = collect_shifts(schedules_dir)
    if not shifts:
        return {
            "status": "no_data",
            "lines": ["  （尚無班表資料，請新增 Work_Schedule_*.ics 到 data/schedules/）"],
        }

    all_dates = sorted(shifts.keys())
    todays = shifts.get(today)
    lines: list[str] = []

    if todays:
        status = "working"
        for s, e, loc in todays:
            lines.append(f'  ✅ 要上班　{s.strftime("%H:%M")}-{e.strftime("%H:%M")}')
            if loc:
                lines.append(f"       地點：{loc}")
    elif today < all_dates[0]:
        status = "before_range"
        lines.append(f"  ─ 今天無班表紀錄（班表從 {fmt_date_cn(all_dates[0])} 開始）")
    elif today > all_dates[-1]:
        status = "expired"
        lines.append(f"  ⚠ 班表只到 {fmt_date_cn(all_dates[-1])}，請提供新班表")
    else:
        status = "day_off"
        lines.append("  💤 今天休假")

    future = [d for d in all_dates if d > today]
    if future:
        nd = future[0]
        delta = (nd - today).days
        when = "明天" if delta == 1 else f"{delta} 天後"
        parts = "、".join(f'{s.strftime("%H:%M")}-{e.strftime("%H:%M")}' for s, e, _ in shifts[nd])
        lines.append(f"  ⏭ 下次上班：{fmt_date_cn(nd)}　{parts}（{when}）")

    return {"status": status, "lines": lines}


# ---------------------------------------------------------------------------
# 3. 牙套模組（data/aligner.json）
# ---------------------------------------------------------------------------
def load_aligner_config(aligner_file: Path = ALIGNER_FILE) -> dict:
    default_cfg = {
        "start_date": "2026-11-12",
        "first_set": 29,
        "last_set": 33,
        "days_per_set": 10,
        "change_hour": 21,
        "next_visit_datetime": "2026-12-31 17:00",
        "clinic_name": "微笑牙醫診所",
        "visit_items": "帶目前牙套、上一套、牙套盒、健保卡",
    }
    if not aligner_file.exists():
        return default_cfg
    loaded = json.loads(aligner_file.read_text(encoding="utf-8-sig"))
    default_cfg.update(loaded)
    return default_cfg


def evaluate_aligner(today: datetime.date, aligner_file: Path = ALIGNER_FILE) -> dict:
    cfg = load_aligner_config(aligner_file)
    start_date = datetime.date.fromisoformat(cfg["start_date"])
    first_set = int(cfg["first_set"])
    last_set = int(cfg["last_set"])
    days_per_set = int(cfg["days_per_set"])
    change_hour = int(cfg["change_hour"])
    visit_dt = datetime.datetime.strptime(cfg["next_visit_datetime"], "%Y-%m-%d %H:%M")
    clinic = cfg["clinic_name"]
    visit_items = cfg["visit_items"]

    lines: list[str] = []
    if today < start_date:
        days = (start_date - today).days
        lines.append(f'  第 {first_set} 套將於 {start_date.strftime("%m/%d")} 開始（剩 {days} 天）')
        return {"status": "upcoming", "change_tonight": False, "lines": lines}

    if today > visit_dt.date():
        lines.append(f"  第 {last_set} 套療程已結束，等{clinic}回診安排下一階段")
        return {"status": "finished", "change_tonight": False, "lines": lines}

    idx = (today - start_date).days
    set_no = first_set + idx // days_per_set
    day_in_set = idx % days_per_set + 1

    if set_no >= last_set:
        days_to_visit = (visit_dt.date() - today).days
        visit_hint = "★ 今天回診" if days_to_visit == 0 else f"剩 {days_to_visit} 天"
        lines.append(f"  目前第 {last_set} 套（最後一套，第 {day_in_set}/{days_per_set} 天）")
        lines.append(
            f'  戴到 {visit_dt.strftime("%m/%d")} {visit_dt.strftime("%H:%M")} '
            f"{clinic}回診（{visit_hint}；{visit_items}）"
        )
        return {
            "status": "last_set",
            "set_no": last_set,
            "day_in_set": day_in_set,
            "change_tonight": False,
            "lines": lines,
        }

    change_date = start_date + datetime.timedelta(days=idx + (days_per_set - day_in_set))
    next_set = set_no + 1
    days_left = (change_date - today).days
    lines.append(f"  目前第 {set_no} 套（第 {day_in_set}/{days_per_set} 天）")

    if days_left == 0:
        lines.append(
            f"  🔔 今晚 {change_hour}:00 換第 {next_set} 套（第 {set_no} 套已戴滿 {days_per_set} 天）"
        )
        change_tonight = True
    else:
        suffix = "，最後一套" if next_set == last_set else ""
        lines.append(
            f'  下次 {change_date.strftime("%m/%d")}({WEEKDAY_CN[change_date.weekday()]}) '
            f"{change_hour}:00 換第 {next_set} 套（剩 {days_left} 天{suffix}）"
        )
        change_tonight = False

    return {
        "status": "active",
        "set_no": set_no,
        "day_in_set": day_in_set,
        "change_tonight": change_tonight,
        "next_change_date": change_date.isoformat(),
        "days_left": days_left,
        "lines": lines,
    }


# ---------------------------------------------------------------------------
# 3.5 通用週期習慣提醒模組（data/habits.json）
# ---------------------------------------------------------------------------
def evaluate_habits(today: datetime.date, habits_file: Path = HABITS_FILE) -> dict:
    """依 habits.json 計算自訂週期性提醒（每 N 天一次，例如換濾網／隱眼／維他命）。"""
    if not habits_file.exists():
        return {"count": 0, "due_today": 0, "items": [], "lines": []}

    raw_items = json.loads(habits_file.read_text(encoding="utf-8-sig"))
    if not isinstance(raw_items, list) or not raw_items:
        return {"count": 0, "due_today": 0, "items": [], "lines": []}

    lines: list[str] = []
    parsed_items: list[dict] = []
    due_today = 0

    for entry in raw_items:
        if not isinstance(entry, dict) or not entry.get("name") or not entry.get("start_date"):
            continue
        name = str(entry["name"]).strip()
        icon = str(entry.get("icon") or "🔁").strip()
        start = datetime.date.fromisoformat(str(entry["start_date"]).strip())
        interval = max(1, int(entry.get("interval_days", 1)))
        remind_time = str(entry.get("remind_time") or "").strip()
        note = str(entry.get("note") or "").strip()

        delta = (today - start).days
        if delta < 0:
            days_left = abs(delta)
            next_date = start
            is_due = False
        else:
            rem = delta % interval
            is_due = rem == 0
            days_left = 0 if is_due else (interval - rem)
            next_date = today + datetime.timedelta(days=days_left)

        time_tag = f"（{remind_time}）" if remind_time else ""
        note_tag = f" — {note}" if note else ""

        if is_due:
            due_today += 1
            lines.append(f"  {icon} 🔔 今天要：{name}{time_tag}{note_tag}")
        else:
            lines.append(
                f"  {icon} {name}：下次 {fmt_date_cn(next_date)}（剩 {days_left} 天）"
            )

        parsed_items.append(
            {
                "name": name,
                "is_due": is_due,
                "days_left": days_left,
                "next_date": next_date.isoformat(),
            }
        )

    return {
        "count": len(parsed_items),
        "due_today": due_today,
        "items": parsed_items,
        "lines": lines,
    }


# ---------------------------------------------------------------------------
# 4. 代辦模組（data/todos.md）
# ---------------------------------------------------------------------------
def iter_item_lines(lines: list[str]):
    in_comment = False
    for n, line in enumerate(lines):
        work = line
        if in_comment:
            end = work.find("-->")
            if end == -1:
                continue
            in_comment = False
            work = work[end + 3 :]
        while "<!--" in work:
            start = work.find("<!--")
            end = work.find("-->", start)
            if end == -1:
                in_comment = True
                work = work[:start]
                break
            work = work[:start] + work[end + 3 :]

        m = ITEM_RE.match(work)
        if m:
            yield n, m


def parse_todos(today: datetime.date, todo_file: Path = TODO_FILE) -> list[dict]:
    if not todo_file.exists():
        return []
    lines = todo_file.read_text(encoding="utf-8").splitlines(keepends=True)

    items: list[dict] = []
    for idx, (_, m) in enumerate(iter_item_lines(lines), start=1):
        done = m.group(1).lower() == "x"
        rest = m.group(2).strip()

        due = None
        for pat, conv in DATE_PATTERNS:
            dm = pat.match(rest)
            if dm:
                y, mo, d = conv(dm)
                if y is None:
                    y = today.year
                    try:
                        candidate = datetime.date(y, mo, d)
                        if candidate < today - datetime.timedelta(days=180):
                            y += 1
                    except ValueError:
                        pass
                try:
                    due = datetime.date(y, mo, d)
                except ValueError:
                    due = None
                rest = rest[dm.end() :].strip()
                break

        lead = None
        lm = re.search(r"@\s*(\d+)\s*", rest)
        if lm:
            lead = int(lm.group(1))
            rest = (rest[: lm.start()] + rest[lm.end() :]).strip()

        items.append(
            {
                "index": idx,
                "done": done,
                "due": due,
                "text": rest,
                "lead": lead,
            }
        )
    return items


def evaluate_todos(
    today: datetime.date,
    alert_days: int,
    todo_file: Path = TODO_FILE,
    compact_evening: bool = False,
) -> dict:
    items = [i for i in parse_todos(today, todo_file) if not i["done"]]
    if not items:
        return {"open_count": 0, "lines": ["  目前沒有未完成的代辦事項。"]}

    overdue, upcoming, later, someday = [], [], [], []
    for it in items:
        due = it["due"]
        if due is None:
            someday.append(it)
            continue
        delta = (due - today).days
        if compact_evening:
            # 傍晚模式聚焦逾期與 3 天內（或個別 @N 更短者）
            lead = alert_days
        else:
            lead = it["lead"] if it["lead"] is not None else alert_days

        if delta < 0:
            overdue.append(it)
        elif delta <= lead:
            upcoming.append(it)
        else:
            later.append(it)

    lines: list[str] = []
    if overdue:
        lines.append("🔴 已逾期（請盡快處理）")
        for it in sorted(overdue, key=lambda x: x["due"]):
            d = abs((it["due"] - today).days)
            lines.append(f'  [{it["index"]:>2}] {it["text"]} — 截止 {fmt_date_cn(it["due"])}（已逾期 {d} 天）')

    if upcoming:
        title = f"⏰ 即將到期（{alert_days} 天內）" if compact_evening else "⏰ 即將到期（每天提醒）"
        lines.append(title)
        for it in sorted(upcoming, key=lambda x: x["due"]):
            d = (it["due"] - today).days
            if d == 0:
                when = "★ 今天到期"
            elif d == 1:
                when = "明天到期"
            else:
                when = f"剩 {d} 天"
            lines.append(f'  [{it["index"]:>2}] {it["text"]} — 截止 {fmt_date_cn(it["due"])}（{when}）')

    if not compact_evening and later:
        lines.append("📅 之後到期")
        for it in sorted(later, key=lambda x: x["due"]):
            d = (it["due"] - today).days
            lines.append(f'  [{it["index"]:>2}] {it["text"]} — {fmt_date_cn(it["due"])}（剩 {d} 天）')

    if not compact_evening and someday:
        lines.append("⚪ 未定期限")
        for it in someday:
            lines.append(f'  [{it["index"]:>2}] {it["text"]}')

    if compact_evening and not overdue and not upcoming:
        lines.append(f"  無逾期或 {alert_days} 天內到期事項（另有 {len(later) + len(someday)} 項較晚或無期限）。")
    else:
        lines.append(f"（共 {len(items)} 項未完成）")

    return {
        "open_count": len(items),
        "overdue_count": len(overdue),
        "upcoming_count": len(upcoming),
        "lines": lines,
    }


def add_todo_item(text: str, date_str: str | None = None, todo_file: Path = TODO_FILE) -> str:
    due_prefix = ""
    if date_str:
        m = re.match(r"^(\d{4})[-/](\d{1,2})[-/](\d{1,2})$", date_str)
        if m:
            due_prefix = f"{m.group(1)}-{int(m.group(2)):02d}-{int(m.group(3)):02d} "
        else:
            m2 = re.match(r"^(\d{1,2})[-/](\d{1,2})$", date_str)
            if m2:
                due_prefix = f"{int(m2.group(1)):02d}/{int(m2.group(2)):02d} "
            else:
                raise ValueError(f"日期格式無法辨識：{date_str}（請用 YYYY-MM-DD 或 MM/DD）")

    if not todo_file.exists():
        todo_file.parent.mkdir(parents=True, exist_ok=True)
        todo_file.write_text("# 代辦事項清單\n\n## 待完成\n\n", encoding="utf-8")

    content = todo_file.read_text(encoding="utf-8")
    if content and not content.endswith("\n"):
        content += "\n"
    content += f"- [ ] {due_prefix}{text}\n"
    todo_file.write_text(content, encoding="utf-8")
    return f"已新增代辦：{due_prefix}{text}"


def mark_todo_done(index: int, todo_file: Path = TODO_FILE) -> str:
    if not todo_file.exists():
        raise FileNotFoundError(f"找不到 {todo_file}")
    lines = todo_file.read_text(encoding="utf-8").splitlines(keepends=True)

    idx = 0
    for n, m in iter_item_lines(lines):
        idx += 1
        if idx == index:
            if m.group(1).lower() == "x":
                return f"第 {index} 項已經是完成狀態。"
            lines[n] = lines[n].replace("- [ ]", "- [x]", 1)
            todo_file.write_text("".join(lines), encoding="utf-8")
            return f"已標記完成：{m.group(2).strip()}"

    raise ValueError(f"找不到編號 {index} 的事項。")


# ---------------------------------------------------------------------------
# 5. 月底工時與預估薪資結算（data/payroll.json + Work_Schedule_*.ics）
# ---------------------------------------------------------------------------
def is_last_day_of_month(d: datetime.date) -> bool:
    """判斷指定日期是否為當月最後一天（精準支援大小月與閏年 2/29）。"""
    return (d + datetime.timedelta(days=1)).month != d.month


DEFAULT_PART_TIME_TIERS = [
    11100, 12540, 13500, 15840, 16500, 17280, 17880, 19047,
    20008, 21009, 22000, 23100, 24000, 25250, 26400, 27600,
    28590, 29500, 30300, 31800, 33300, 34800, 36300, 38200,
    40100, 42000, 43900, 45800,
]


def _round_half_up(val: float) -> int:
    return int(Decimal(str(val)).quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def load_payroll_config(payroll_file: Path = PAYROLL_FILE) -> dict:
    default_cfg = {
        "hourly_rate": 196,
        "currency": "NT$",
        "overtime_enabled": True,
        "regular_daily_hours": 8.0,
        "overtime_tier1_hours": 2.0,
        "overtime_tier1_multiplier": 1.34,
        "overtime_tier2_multiplier": 1.67,
        "holiday_multiplier": 2.0,
        "holidays": {},
        "health_insurance_enabled": False,
        "labor_insurance": {
            "enabled": True,
            "ordinary_rate": 0.115,
            "employment_rate": 0.01,
            "employee_share": 0.2,
            "fixed_insured_salary": None,
            "part_time_tiers": DEFAULT_PART_TIME_TIERS,
        },
        "notes": "",
    }
    if not payroll_file.exists():
        return default_cfg
    loaded = json.loads(payroll_file.read_text(encoding="utf-8-sig"))
    li_default = dict(default_cfg["labor_insurance"])
    if isinstance(loaded.get("labor_insurance"), dict):
        li_default.update(loaded["labor_insurance"])
    default_cfg.update(loaded)
    default_cfg["labor_insurance"] = li_default
    return default_cfg


def calculate_labor_insurance(gross_pay: int, li_cfg: dict) -> dict:
    """依 2026 台灣勞保局部分工時級距與費率試算員工自付額（普通事故＋就業保險分別四捨五入）。"""
    if not li_cfg.get("enabled", True) or gross_pay <= 0:
        return {
            "enabled": bool(li_cfg.get("enabled", True)),
            "insured_salary": 0,
            "ordinary_fee": 0,
            "employment_fee": 0,
            "employee_fee": 0,
            "fixed": False,
        }

    fixed = li_cfg.get("fixed_insured_salary")
    if fixed is not None:
        insured = int(fixed)
        is_fixed = True
    else:
        tiers = sorted(int(t) for t in (li_cfg.get("part_time_tiers") or DEFAULT_PART_TIME_TIERS))
        insured = tiers[-1]
        for t in tiers:
            if gross_pay <= t:
                insured = t
                break
        is_fixed = False

    ord_rate = float(li_cfg.get("ordinary_rate", 0.115))
    emp_rate = float(li_cfg.get("employment_rate", 0.01))
    share = float(li_cfg.get("employee_share", 0.2))

    ordinary_fee = _round_half_up(insured * ord_rate * share)
    employment_fee = _round_half_up(insured * emp_rate * share)
    total_fee = ordinary_fee + employment_fee

    return {
        "enabled": True,
        "insured_salary": insured,
        "ordinary_fee": ordinary_fee,
        "employment_fee": employment_fee,
        "employee_fee": total_fee,
        "fixed": is_fixed,
    }


def parse_year_month(month_str: str | None, fallback_date: datetime.date) -> tuple[int, int]:
    if not month_str:
        return fallback_date.year, fallback_date.month
    m = re.match(r"^(\d{4})[-/](\d{1,2})$", month_str.strip())
    if not m:
        raise ValueError(f"月份格式錯誤：{month_str}（請使用 YYYY-MM，例如 2026-12）")
    y, mo = int(m.group(1)), int(m.group(2))
    if not (1 <= mo <= 12):
        raise ValueError(f"月份超出範圍：{mo}")
    return y, mo


def evaluate_monthly_payroll(
    year: int,
    month: int,
    schedules_dir: Path = SCHEDULES_DIR,
    payroll_file: Path = PAYROLL_FILE,
) -> dict:
    """結算指定年月的總出勤天數、工時（含國定假日雙倍薪與加班分級）與預估實領薪資。"""
    cfg = load_payroll_config(payroll_file)
    hourly_rate = float(cfg["hourly_rate"])
    currency = cfg["currency"]
    overtime_enabled = bool(cfg["overtime_enabled"])
    reg_cap = float(cfg["regular_daily_hours"])
    ot1_cap = float(cfg["overtime_tier1_hours"])
    ot1_mult = float(cfg["overtime_tier1_multiplier"])
    ot2_mult = float(cfg["overtime_tier2_multiplier"])
    holiday_mult = float(cfg.get("holiday_multiplier", 2.0))
    holidays = cfg.get("holidays") or {}

    shifts = collect_shifts(schedules_dir)
    month_dates = sorted(d for d in shifts if d.year == year and d.month == month)

    regular_hours = 0.0
    holiday_hours = 0.0
    ot1_hours = 0.0
    ot2_hours = 0.0
    shift_count = 0
    details: list[dict] = []

    for d in month_dates:
        day_shifts = shifts[d]
        day_hours = 0.0
        time_parts: list[str] = []
        locations: list[str] = []
        for s, e, loc in day_shifts:
            dur = max(0.0, (e - s).total_seconds() / 3600.0)
            day_hours += dur
            shift_count += 1
            time_parts.append(f'{s.strftime("%H:%M")}-{e.strftime("%H:%M")}')
            if loc and loc not in locations:
                locations.append(loc)

        holiday_name = holidays.get(d.isoformat())
        if overtime_enabled and day_hours > reg_cap:
            base_h = reg_cap
            rem = day_hours - reg_cap
            o1_h = min(rem, ot1_cap)
            o2_h = max(0.0, rem - ot1_cap)
        else:
            base_h, o1_h, o2_h = day_hours, 0.0, 0.0

        if holiday_name:
            holiday_hours += base_h
        else:
            regular_hours += base_h
        ot1_hours += o1_h
        ot2_hours += o2_h
        details.append(
            {
                "date": d.isoformat(),
                "label": fmt_date_cn(d),
                "ranges": "、".join(time_parts),
                "hours": round(day_hours, 2),
                "holiday": holiday_name,
                "location": "／".join(locations),
            }
        )

    total_hours = round(regular_hours + holiday_hours + ot1_hours + ot2_hours, 2)
    overtime_hours = round(ot1_hours + ot2_hours, 2)
    regular_pay = regular_hours * hourly_rate
    holiday_pay = holiday_hours * hourly_rate * holiday_mult
    ot1_pay = ot1_hours * hourly_rate * ot1_mult
    ot2_pay = ot2_hours * hourly_rate * ot2_mult
    estimated_pay = _round_half_up(regular_pay + holiday_pay + ot1_pay + ot2_pay)

    labor_ins = calculate_labor_insurance(estimated_pay, cfg["labor_insurance"])
    net_pay = max(0, estimated_pay - labor_ins["employee_fee"])

    hour_breakdown: list[str] = []
    if holiday_hours > 0 or overtime_hours > 0:
        hour_breakdown.append(f"一般 {regular_hours:g}h")
        if holiday_hours > 0:
            hour_breakdown.append(f"國定假日 {holiday_hours:g}h（{holiday_mult:g}x）")
        if overtime_hours > 0:
            hour_breakdown.append(f"加班 {overtime_hours:g}h")
    hour_suffix = f"（{' ＋ '.join(hour_breakdown)}）" if hour_breakdown else ""

    lines: list[str] = [
        f"=== 💰 {year} 年 {month:02d} 月 工時與預估薪資結算 ===",
        "",
        "📊 本月統計",
        f"  出勤天數：{len(month_dates)} 天（共 {shift_count} 班）",
        f"  總計工時：{total_hours:g} 小時{hour_suffix}",
        f"  時薪設定：{currency}{hourly_rate:g}／小時",
        f"  💵 預估應領（扣保前）：{currency}{estimated_pay:,}",
    ]

    pay_parts: list[str] = []
    if holiday_hours > 0 or overtime_hours > 0:
        pay_parts.append(f"一般 {currency}{_round_half_up(regular_pay):,}")
        if holiday_hours > 0:
            pay_parts.append(f"國定假日雙倍 {currency}{_round_half_up(holiday_pay):,}")
        if overtime_hours > 0:
            pay_parts.append(f"加班費 {currency}{_round_half_up(ot1_pay + ot2_pay):,}")
        lines.append(f"     （{' ＋ '.join(pay_parts)}）")

    if labor_ins["enabled"] and estimated_pay > 0:
        tier_mode = "固定申報級距" if labor_ins["fixed"] else "部分工時對應級距"
        lines.append(
            f"  🛡️ 勞保自付試算：-{currency}{labor_ins['employee_fee']:,}"
            f"（{tier_mode} {currency}{labor_ins['insured_salary']:,}｜普通 11.5%＋就保 1% × 自付 20%）"
        )
        if not cfg.get("health_insurance_enabled", False):
            lines.append("     （健保已自行加保，不重複試算扣除）")
        lines.append(f"  ✅ 預估實領金額：{currency}{net_pay:,}")

    if details:
        lines.append("")
        lines.append("🗓️ 出勤明細")
        for item in details:
            hol_str = f" 🎌{item['holiday']}({holiday_mult:g}x)" if item["holiday"] else ""
            loc_str = f"（{item['location']}）" if item["location"] else ""
            lines.append(
                f"  - {item['label']}　{item['ranges']}　{item['hours']:g}h{hol_str}{loc_str}"
            )
    else:
        lines.append("")
        lines.append("🗓️ 出勤明細")
        lines.append("  （本月尚無班表紀錄，請確認 data/schedules/ 是否已匯入本月 .ics）")

    lines.append("")
    lines.append("※ 預估薪資與勞保自付額僅供參考，實際金額以雇主薪資單與實際申報級距為準。")

    return {
        "year": year,
        "month": month,
        "work_days": len(month_dates),
        "shift_count": shift_count,
        "total_hours": total_hours,
        "regular_hours": round(regular_hours, 2),
        "holiday_hours": round(holiday_hours, 2),
        "overtime_hours": overtime_hours,
        "hourly_rate": hourly_rate,
        "currency": currency,
        "estimated_pay": estimated_pay,
        "labor_insurance": labor_ins,
        "net_pay": net_pay,
        "details": details,
        "text": "\n".join(lines),
    }


# ---------------------------------------------------------------------------
# 6. 執行紀錄檔模組（<data-dir>/logs/YYYY-MM.md）
# ---------------------------------------------------------------------------
def append_run_log(
    content: str,
    tag: str = "daily",
    data_dir: Path = DATA_DIR,
    timestamp: datetime.datetime | None = None,
) -> Path:
    """將本次執行結果附加寫入當月紀錄檔 <data_dir>/logs/YYYY-MM.md。"""
    ts = timestamp or now_taipei()
    logs_dir = data_dir / "logs"
    logs_dir.mkdir(parents=True, exist_ok=True)
    log_file = logs_dir / f"{ts.strftime('%Y-%m')}.md"

    if not log_file.exists():
        header = f"# 每日助理執行紀錄（{ts.year} 年 {ts.month:02d} 月）\n\n"
    else:
        header = ""

    wd = WEEKDAY_CN[ts.weekday()]
    entry = (
        f"## {ts.strftime('%Y/%m/%d')}（{wd}）{ts.strftime('%H:%M')}｜{tag}\n\n"
        f"{content.strip()}\n\n---\n\n"
    )
    with open(log_file, "a", encoding="utf-8") as f:
        if header:
            f.write(header)
        f.write(entry)
    return log_file


# ---------------------------------------------------------------------------
# 輸出組合
# ---------------------------------------------------------------------------
def build_report(
    mode: str = "morning",
    today: datetime.date | None = None,
    alert_days: int | None = None,
    data_dir: Path | None = None,
) -> dict:
    paths = data_paths(data_dir)
    profile = load_profile_config(paths["profile"])
    mods = profile["modules"]
    tz = profile_tz(profile)
    day = today or datetime.datetime.now(tz).date()
    is_evening = mode == "evening"
    default_days = (
        int(profile.get("evening_alert_days", DEFAULT_EVENING_ALERT_DAYS))
        if is_evening
        else int(profile.get("morning_alert_days", DEFAULT_MORNING_ALERT_DAYS))
    )
    effective_days = alert_days if alert_days is not None else default_days

    meds = evaluate_meds(day, meds_file=paths["meds"]) if mods.get("meds", True) else None
    work = evaluate_work(day, schedules_dir=paths["schedules"]) if mods.get("work_schedule", True) else None
    aligner = evaluate_aligner(day, aligner_file=paths["aligner"]) if mods.get("aligner", True) else None
    habits = evaluate_habits(day, habits_file=paths["habits"]) if mods.get("habits", True) else None
    todos = (
        evaluate_todos(
            day,
            alert_days=effective_days,
            todo_file=paths["todos"],
            compact_evening=is_evening,
        )
        if mods.get("todos", True)
        else None
    )

    header = (
        f'=== 傍晚提醒  {day.strftime("%Y/%m/%d")}({WEEKDAY_CN[day.weekday()]}) ==='
        if is_evening
        else f'=== 晨間日常資料  {day.strftime("%Y/%m/%d")}({WEEKDAY_CN[day.weekday()]}) ==='
    )

    sections: list[str] = [header]
    if is_evening:
        if meds is not None:
            sections.append("\n💊 用藥提醒\n  " + meds["summary"])
        if work is not None:
            sections.append("\n🏪 今日班表\n" + "\n".join(work["lines"]))
        if aligner is not None:
            sections.append("\n🦷 牙套\n" + "\n".join(aligner["lines"]))
        if habits is not None and habits["lines"]:
            sections.append("\n🔁 週期習慣\n" + "\n".join(habits["lines"]))
        if todos is not None:
            sections.append("\n📋 代辦事項\n" + "\n".join(todos["lines"]))
    else:
        if work is not None:
            sections.append("\n🏪 今日班表\n" + "\n".join(work["lines"]))
        if meds is not None:
            sections.append("\n💊 用藥提醒\n  " + meds["summary"])
        if aligner is not None:
            sections.append("\n🦷 牙套\n" + "\n".join(aligner["lines"]))
        if habits is not None and habits["lines"]:
            sections.append("\n🔁 週期習慣\n" + "\n".join(habits["lines"]))
        if todos is not None:
            sections.append("\n📋 代辦事項\n" + "\n".join(todos["lines"]))

    return {
        "date": day.isoformat(),
        "weekday": WEEKDAY_CN[day.weekday()],
        "mode": mode,
        "profile": profile,
        "meds": meds,
        "work": work,
        "aligner": aligner,
        "habits": habits,
        "todos": todos,
        "text": "\n".join(sections),
    }


def main(argv: list[str] | None = None) -> int:
    # 確保 Windows 終端也能正常輸出 UTF-8
    if hasattr(sys.stdout, "reconfigure"):
        try:
            sys.stdout.reconfigure(encoding="utf-8")
        except Exception:
            pass

    parser = argparse.ArgumentParser(description="雲端個人每日助理核心工具")
    sub = parser.add_subparsers(dest="command")

    parser.add_argument(
        "--mode",
        choices=("morning", "evening"),
        default="morning",
        help="輸出模式：morning（08:00 晨間）或 evening（17:00 傍晚）",
    )
    parser.add_argument(
        "--data-dir",
        help="指定私人資料目錄路徑（亦可用環境變數 DAILY_DATA_DIR，預設 data/）",
    )
    parser.add_argument("--date", help="指定測試日期（YYYY-MM-DD），預設台灣今日")
    parser.add_argument("--days", type=int, help="覆寫提前提醒天數")
    parser.add_argument("--json", action="store_true", help="改以 JSON 格式輸出")

    sub.add_parser("list", help="列出全部代辦事項")

    p_add = sub.add_parser("add", help="新增代辦事項")
    p_add.add_argument("text", help="事項內容")
    p_add.add_argument("due", nargs="?", default=None, help="截止日（YYYY-MM-DD 或 MM/DD）")

    p_done = sub.add_parser("done", help="標記代辦完成")
    p_done.add_argument("index", type=int, help="代辦編號")

    p_med = sub.add_parser("med-taken", help="回報已吃 A 酸並更新基準日")
    p_med.add_argument("--date", dest="med_date", help="吃藥日期（YYYY-MM-DD），預設台灣今日")

    p_pay = sub.add_parser("payroll", help="結算指定月份工時與預估薪資")
    p_pay.add_argument("--month", help="指定結算月份（YYYY-MM），預設台灣本月")
    p_pay.add_argument("--date", dest="pay_date", help="模擬執行日期（YYYY-MM-DD），預設台灣今日")
    p_pay.add_argument(
        "--only-month-end",
        action="store_true",
        help="僅在當月最後一天執行；非月底時輸出 NOT_MONTH_END 並正常結束（供月底排程防呆）",
    )
    p_pay.add_argument("--json", dest="pay_json", action="store_true", help="改以 JSON 格式輸出")

    p_log = sub.add_parser("log", help="將執行結果附加寫入當月紀錄檔 logs/YYYY-MM.md")
    p_log.add_argument("--tag", default="daily", help="紀錄標籤（如 morning / evening / payroll）")
    p_log.add_argument("--file", dest="log_file", help="從指定文字檔讀取內容")
    p_log.add_argument("--text", dest="log_text", help="直接傳入紀錄文字")
    p_log.add_argument("--date", dest="log_date", help="指定紀錄日期（YYYY-MM-DD），預設台灣今日")

    args = parser.parse_args(argv)
    day = parse_date_arg(args.date)
    active_data_dir = resolve_data_dir(args.data_dir)
    paths = data_paths(active_data_dir)

    if args.command == "list":
        items = parse_todos(day, todo_file=paths["todos"])
        if not items:
            print("清單是空的。")
            return 0
        print("=== 全部代辦事項 ===")
        for it in items:
            mark = "x" if it["done"] else " "
            print(f'  [{it["index"]:>2}] [{mark}] {it["text"]}  ({fmt_date_cn(it["due"])})')
        return 0

    if args.command == "add":
        print(add_todo_item(args.text, args.due, todo_file=paths["todos"]))
        return 0

    if args.command == "done":
        print(mark_todo_done(args.index, todo_file=paths["todos"]))
        return 0

    if args.command == "med-taken":
        target = parse_date_arg(args.med_date)
        print(record_med_taken(target, meds_file=paths["meds"]))
        return 0

    if args.command == "log":
        if args.log_file:
            log_content = Path(args.log_file).read_text(encoding="utf-8")
        elif args.log_text:
            log_content = args.log_text
        elif not sys.stdin.isatty():
            log_content = sys.stdin.read()
        else:
            print("請提供 --file、--text 或透過 stdin 傳入紀錄內容。", file=sys.stderr)
            return 1
        ts = now_taipei()
        if args.log_date:
            d_override = parse_date_arg(args.log_date)
            ts = ts.replace(year=d_override.year, month=d_override.month, day=d_override.day)
        written = append_run_log(log_content, tag=args.tag, data_dir=active_data_dir, timestamp=ts)
        rel = written.relative_to(active_data_dir).as_posix()
        print(f"已寫入執行紀錄：{rel}")
        return 0

    if args.command == "payroll":
        pay_day = parse_date_arg(args.pay_date) if args.pay_date else day
        if args.only_month_end and not is_last_day_of_month(pay_day):
            payload = {
                "skipped": True,
                "reason": "NOT_MONTH_END",
                "date": pay_day.isoformat(),
                "message": f"NOT_MONTH_END: {pay_day.isoformat()} 非本月最後一天，略過結算與推播。",
            }
            if args.pay_json or args.json:
                print(json.dumps(payload, ensure_ascii=False, indent=2))
            else:
                print(payload["message"])
            return 0

        year, month = parse_year_month(args.month, pay_day)
        result = evaluate_monthly_payroll(
            year,
            month,
            schedules_dir=paths["schedules"],
            payroll_file=paths["payroll"],
        )
        if args.pay_json or args.json:
            print(json.dumps(result, ensure_ascii=False, indent=2))
        else:
            print(result["text"])
        return 0

    report = build_report(
        mode=args.mode,
        today=day,
        alert_days=args.days,
        data_dir=active_data_dir,
    )
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        print(report["text"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
