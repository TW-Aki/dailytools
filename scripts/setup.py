#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
DailyTools 互動式初始化精靈（零第三方依賴）

讓任何 Fork 或使用本模板的新用戶，在 30 秒內建立專屬於自己的私人設定檔
至 `.private_data/`（已被 .gitignore 隔離，不會上傳到 GitHub），
完成後可搭配 `python scripts/gdrive_sync.py push` 同步至自己的私人 Google Drive。

用法：
  python scripts/setup.py
  python scripts/setup.py --output-dir .private_data
  python scripts/setup.py --non-interactive --output-dir /tmp/test_init
"""

import argparse
import datetime
import json
import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
DEFAULT_OUT_DIR = ROOT_DIR / ".private_data"
SAMPLE_PAYROLL = ROOT_DIR / "data" / "payroll.json"
TAIPEI_TZ = datetime.timezone(datetime.timedelta(hours=8))


def _ask(prompt: str, default: str) -> str:
    raw = input(f"{prompt} [{default}]: ").strip()
    return raw if raw else default


def _ask_yes_no(prompt: str, default: bool = True) -> bool:
    hint = "Y/n" if default else "y/N"
    raw = input(f"{prompt} [{hint}]: ").strip().lower()
    if not raw:
        return default
    return raw in ("y", "yes", "1", "true", "是")


def create_user_workspace(
    out_dir: Path,
    *,
    display_name: str = "我的每日助理",
    tz_offset: float = 8.0,
    tz_name: str = "Asia/Taipei",
    enable_work: bool = True,
    enable_payroll: bool = True,
    hourly_rate: float = 196.0,
    enable_labor_insurance: bool = True,
    enable_meds: bool = False,
    med_name: str = "每日維他命",
    med_interval: int = 2,
    med_time: str = "17:00",
    enable_aligner: bool = False,
    enable_habits: bool = True,
    enable_todos: bool = True,
    today: datetime.date | None = None,
) -> Path:
    day = today or datetime.datetime.now(TAIPEI_TZ).date()
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "schedules").mkdir(parents=True, exist_ok=True)
    (out_dir / "logs").mkdir(parents=True, exist_ok=True)

    profile = {
        "display_name": display_name,
        "timezone_offset_hours": tz_offset,
        "timezone_name": tz_name,
        "morning_alert_days": 14,
        "evening_alert_days": 3,
        "modules": {
            "work_schedule": enable_work,
            "payroll": enable_payroll,
            "meds": enable_meds,
            "aligner": enable_aligner,
            "habits": enable_habits,
            "todos": enable_todos,
        },
        "news": {
            "enabled": True,
            "local_count": 2,
            "intl_count": 3,
            "local_sources": ["中央社（CNA）", "公視新聞網（PTS）"],
            "intl_sources": ["路透社（Reuters）", "美聯社（AP News）", "BBC News"],
        },
        "gmail": {
            "enabled": True,
            "categories": ["課業相關", "學校公告", "打工／工作", "帳單／繳費"],
        },
    }
    (out_dir / "profile.json").write_text(
        json.dumps(profile, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )

    if enable_todos and not (out_dir / "todos.md").exists():
        (out_dir / "todos.md").write_text(
            "# 代辦事項清單\n\n## 待完成\n\n"
            f"- [ ] {(day + datetime.timedelta(days=3)).isoformat()} 測試你的第一筆代辦事項\n",
            encoding="utf-8",
        )

    if enable_payroll:
        if SAMPLE_PAYROLL.exists():
            payroll_cfg = json.loads(SAMPLE_PAYROLL.read_text(encoding="utf-8-sig"))
        else:
            payroll_cfg = {"currency": "NT$", "overtime_enabled": True, "labor_insurance": {}}
        payroll_cfg["hourly_rate"] = hourly_rate
        payroll_cfg.setdefault("labor_insurance", {})["enabled"] = enable_labor_insurance
        (out_dir / "payroll.json").write_text(
            json.dumps(payroll_cfg, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )

    if enable_meds and not (out_dir / "meds.md").exists():
        (out_dir / "meds.md").write_text(
            "# 用藥提醒\n\n"
            f"## {med_name}\n"
            f"- 頻率：**每 {med_interval} 天一次**\n"
            f"- 時間：**{med_time}**\n"
            f"- 起始日（基準）：**{day.isoformat()}**\n\n"
            "### 記錄\n"
            "| 日期 | 狀態 |\n"
            "|---|---|\n"
            f"| {day.isoformat()} | ⏳ 初始基準日 |\n",
            encoding="utf-8",
        )

    if enable_aligner and not (out_dir / "aligner.json").exists():
        aligner_cfg = {
            "start_date": day.isoformat(),
            "first_set": 1,
            "last_set": 20,
            "days_per_set": 10,
            "change_hour": 21,
            "next_visit_datetime": (day + datetime.timedelta(days=60)).isoformat() + " 17:00",
            "clinic_name": "牙醫診所",
            "visit_items": "帶目前牙套、上一套、牙套盒、健保卡",
        }
        (out_dir / "aligner.json").write_text(
            json.dumps(aligner_cfg, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )

    if enable_habits and not (out_dir / "habits.json").exists():
        habits = [
            {
                "name": "更換濾網／隱形眼鏡（範例）",
                "icon": "🔁",
                "start_date": day.isoformat(),
                "interval_days": 14,
                "remind_time": "21:00",
                "note": "可在 habits.json 自由增減任何週期提醒",
            }
        ]
        (out_dir / "habits.json").write_text(
            json.dumps(habits, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )

    return out_dir


def main(argv: list[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        try:
            sys.stdout.reconfigure(encoding="utf-8")
        except Exception:
            pass

    parser = argparse.ArgumentParser(description="DailyTools 個人化設定初始化精靈")
    parser.add_argument(
        "--output-dir",
        default=str(DEFAULT_OUT_DIR),
        help="輸出私人設定檔目錄（預設 .private_data/，已加入 .gitignore）",
    )
    parser.add_argument(
        "--non-interactive",
        action="store_true",
        help="以預設值非互動產生設定檔（供腳本或測試用）",
    )
    args = parser.parse_args(argv)
    out_dir = Path(args.output_dir).expanduser().resolve()

    if args.non_interactive:
        create_user_workspace(out_dir)
        print(f"已非互動初始化私人設定目錄：{out_dir}")
        return 0

    print("=== 🚀 DailyTools 個人雲端 AI 助理初始化精靈 ===")
    print(f"設定檔將建立於：{out_dir}（不會上傳到 GitHub）\n")

    display_name = _ask("1. 你的助理名稱", "我的每日助理")
    tz_offset = float(_ask("2. 所在時區 UTC 偏移（台灣為 8、日本為 9）", "8"))
    tz_name = _ask("3. IANA 時區名稱", "Asia/Taipei")

    print("\n請選擇要啟用的功能模組：")
    enable_todos = _ask_yes_no("  - 啟用「代辦事項清單（todos.md）」？", True)
    enable_work = _ask_yes_no("  - 啟用「打工／工作班表（schedules/*.ics）」？", True)
    enable_payroll = False
    hourly_rate = 196.0
    enable_li = True
    if enable_work:
        enable_payroll = _ask_yes_no("  - 啟用「月底工時與預估薪資結算」？", True)
        if enable_payroll:
            hourly_rate = float(_ask("    → 時薪金額", "196"))
            enable_li = _ask_yes_no("    → 是否試算台灣 2026 部分工時勞保自付額？", True)

    enable_meds = _ask_yes_no("  - 啟用「隔日／週期用藥提醒（meds.md）」？", False)
    med_name, med_interval, med_time = "口服藥物", 2, "17:00"
    if enable_meds:
        med_name = _ask("    → 藥品名稱", "口服藥物")
        med_interval = int(_ask("    → 每幾天吃一次", "2"))
        med_time = _ask("    → 提醒時間（HH:MM）", "17:00")

    enable_aligner = _ask_yes_no("  - 啟用「隱形牙套換套提醒（aligner.json）」？", False)
    enable_habits = _ask_yes_no("  - 啟用「通用週期習慣提醒（habits.json，如換濾網／隱眼）」？", True)

    create_user_workspace(
        out_dir,
        display_name=display_name,
        tz_offset=tz_offset,
        tz_name=tz_name,
        enable_work=enable_work,
        enable_payroll=enable_payroll,
        hourly_rate=hourly_rate,
        enable_labor_insurance=enable_li,
        enable_meds=enable_meds,
        med_name=med_name,
        med_interval=med_interval,
        med_time=med_time,
        enable_aligner=enable_aligner,
        enable_habits=enable_habits,
        enable_todos=enable_todos,
    )

    print("\n✅ 初始化完成！下一步只要 3 行指令即可上線：")
    print(f"  1. 預覽今日輸出：python scripts/daily_brief.py --data-dir \"{out_dir}\" --mode morning")
    print(f"  2. 同步至你的私人 Google Drive：python scripts/gdrive_sync.py push --local-dir \"{out_dir}\"")
    print("  3. 在 GitHub Actions Secrets 與 Antigravity Web 設定 DISCORD_WEBHOOK_URL 後建立 3 個排程！")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
