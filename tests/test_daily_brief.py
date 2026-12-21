# -*- coding: utf-8 -*-
import datetime
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT_DIR / "scripts"))

import daily_brief  # noqa: E402
import notify_discord  # noqa: E402


class TestDailyBrief(unittest.TestCase):
    def test_meds_parity_and_record_update(self):
        with tempfile.TemporaryDirectory() as tmp:
            meds_path = Path(tmp) / "meds.md"
            meds_path.write_text(
                "# 用藥提醒\n- 頻率：**每 2 天一次**\n- 時間：**17:00**\n"
                "- 起始日（基準）：**2026-10-22**（已吃）\n\n"
                "| 日期 | 狀態 |\n|---|---|\n| 2026-10-22 | ✅ 已吃 |\n",
                encoding="utf-8",
            )

            # 2026-12-21 - 2026-10-22 = 60 days -> even -> med day
            r_even = daily_brief.evaluate_meds(datetime.date(2026, 12, 21), meds_path)
            self.assertTrue(r_even["is_med_day"])
            self.assertEqual(r_even["delta_days"], 60)
            self.assertIn("💊 今天要吃 A酸（17:00）", r_even["summary"])

            # 2026-12-22 -> odd -> non-med day, next 12/23
            r_odd = daily_brief.evaluate_meds(datetime.date(2026, 12, 22), meds_path)
            self.assertFalse(r_odd["is_med_day"])
            self.assertIn("下次 12/23", r_odd["summary"])

            # Mark taken on 2026-12-22 -> shifts baseline to 2026-12-22
            daily_brief.record_med_taken(datetime.date(2026, 12, 22), meds_path)
            r_after = daily_brief.evaluate_meds(datetime.date(2026, 12, 22), meds_path)
            self.assertTrue(r_after["is_med_day"])
            self.assertEqual(r_after["base_date"], "2026-12-22")

    def test_aligner_change_tonight_and_last_set(self):
        with tempfile.TemporaryDirectory() as tmp:
            cfg_path = Path(tmp) / "aligner.json"
            cfg_path.write_text(
                json.dumps(
                    {
                        "start_date": "2026-11-12",
                        "first_set": 29,
                        "last_set": 33,
                        "days_per_set": 10,
                        "change_hour": 21,
                        "next_visit_datetime": "2026-12-31 17:00",
                        "clinic_name": "微笑牙醫診所",
                        "visit_items": "帶目前牙套、上一套、牙套盒、健保卡",
                    }
                ),
                encoding="utf-8",
            )

            # Day 10 of set 29 -> 2026-11-21 -> change tonight to set 30
            r_change = daily_brief.evaluate_aligner(datetime.date(2026, 11, 21), cfg_path)
            self.assertTrue(r_change["change_tonight"])
            self.assertTrue(any("今晚 21:00 換第 30 套" in line for line in r_change["lines"]))

            # 2026-12-22 -> idx=40 -> set 33 (last set, day 1/10)
            r_last = daily_brief.evaluate_aligner(datetime.date(2026, 12, 22), cfg_path)
            self.assertEqual(r_last["status"], "last_set")
            self.assertEqual(r_last["set_no"], 33)
            self.assertTrue(any("微笑牙醫診所回診" in line for line in r_last["lines"]))

    def test_ics_shift_parsing(self):
        shifts = daily_brief.collect_shifts(ROOT_DIR / "data" / "schedules")
        self.assertIn(datetime.date(2026, 12, 21), shifts)
        s, e, loc = shifts[datetime.date(2026, 12, 21)][0]
        self.assertEqual(s.strftime("%H:%M"), "17:00")
        self.assertEqual(e.strftime("%H:%M"), "21:30")
        self.assertEqual(loc, "示範門市 A 店")

        work_day = daily_brief.evaluate_work(datetime.date(2026, 12, 21), ROOT_DIR / "data" / "schedules")
        self.assertEqual(work_day["status"], "working")

    def test_todos_morning_vs_evening_and_crud(self):
        with tempfile.TemporaryDirectory() as tmp:
            todo_path = Path(tmp) / "todos.md"
            todo_path.write_text(
                "# 代辦\n"
                "<!-- - [ ] 2026-12-20 註解內不該出現 -->\n"
                "- [ ] 2026-12-20 逾期作業\n"
                "- [ ] 2026-12-23 兩天後報告\n"
                "- [ ] 2026-12-31 十天後回診\n",
                encoding="utf-8",
            )
            today = datetime.date(2026, 12, 21)

            morning = daily_brief.evaluate_todos(today, alert_days=14, todo_file=todo_path, compact_evening=False)
            self.assertEqual(morning["overdue_count"], 1)
            self.assertEqual(morning["upcoming_count"], 2)

            evening = daily_brief.evaluate_todos(today, alert_days=3, todo_file=todo_path, compact_evening=True)
            self.assertEqual(evening["overdue_count"], 1)
            self.assertEqual(evening["upcoming_count"], 1)

            daily_brief.add_todo_item("期末簡報彩排", "2026-12-24", todo_file=todo_path)
            daily_brief.mark_todo_done(1, todo_file=todo_path)
            after = [i for i in daily_brief.parse_todos(today, todo_path) if not i["done"]]
            self.assertEqual(len(after), 3)

    def test_discord_message_splitting_and_bom_env(self):
        long_text = "\n".join([f"第 {i} 行測試訊息內容" for i in range(400)])
        chunks = notify_discord.split_message(long_text, limit=500)
        self.assertGreater(len(chunks), 1)
        for ch in chunks:
            self.assertLessEqual(len(ch), 500)

        with tempfile.TemporaryDirectory() as tmp:
            env_file = Path(tmp) / ".env"
            env_file.write_bytes(
                "\ufeffDISCORD_WEBHOOK_URL=https://discord.com/api/webhooks/DUMMY_ID/DUMMY_TOKEN\n".encode("utf-8")
            )
            self.assertEqual(
                notify_discord._read_env_file_key(env_file, "DISCORD_WEBHOOK_URL"),
                "https://discord.com/api/webhooks/DUMMY_ID/DUMMY_TOKEN",
            )


if __name__ == "__main__":
    unittest.main()
