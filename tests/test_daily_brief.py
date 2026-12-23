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
import gdrive_sync  # noqa: E402
import notify_discord  # noqa: E402
import setup as setup_wizard  # noqa: E402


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

    def test_github_relay_queue_files_without_push(self):
        with tempfile.TemporaryDirectory() as tmp:
            orig_dir = notify_discord.OUTBOX_DIR
            orig_msg = notify_discord.OUTBOX_MSG_FILE
            orig_meta = notify_discord.OUTBOX_META_FILE
            try:
                outbox = Path(tmp) / "outbox"
                notify_discord.OUTBOX_DIR = outbox
                notify_discord.OUTBOX_MSG_FILE = outbox / "discord_message.txt"
                notify_discord.OUTBOX_META_FILE = outbox / "relay_meta.json"

                ok = notify_discord.queue_github_relay("測試中繼訊息", source_label="unit-test", push=False)
                self.assertTrue(ok)
                self.assertEqual(notify_discord.OUTBOX_MSG_FILE.read_text(encoding="utf-8").strip(), "測試中繼訊息")
                meta = json.loads(notify_discord.OUTBOX_META_FILE.read_text(encoding="utf-8"))
                self.assertEqual(meta["source"], "unit-test")
                self.assertEqual(meta["length"], len("測試中繼訊息"))
            finally:
                notify_discord.OUTBOX_DIR = orig_dir
                notify_discord.OUTBOX_MSG_FILE = orig_msg
                notify_discord.OUTBOX_META_FILE = orig_meta

    def test_custom_data_dir_and_run_log(self):
        with tempfile.TemporaryDirectory() as tmp:
            priv = Path(tmp) / "priv"
            (priv / "schedules").mkdir(parents=True)
            (priv / "todos.md").write_text("- [ ] 2026-12-25 私人測試代辦\n", encoding="utf-8")
            (priv / "meds.md").write_text(
                "- 頻率：**每 2 天一次**\n- 起始日（基準）：**2026-12-23**\n",
                encoding="utf-8",
            )
            (priv / "aligner.json").write_bytes(
                "\ufeff{\"start_date\":\"2026-11-12\",\"first_set\":29,\"last_set\":33,"
                "\"days_per_set\":10,\"change_hour\":21,\"next_visit_datetime\":\"2026-12-31 17:00\","
                "\"clinic_name\":\"私人診所\",\"visit_items\":\"牙套盒\"}".encode("utf-8")
            )

            report = daily_brief.build_report(
                mode="morning",
                today=datetime.date(2026, 12, 23),
                data_dir=priv,
            )
            self.assertIn("私人測試代辦", report["text"])
            self.assertIn("私人診所", report["text"])
            self.assertTrue(report["meds"]["is_med_day"])

            log_ts = datetime.datetime(2026, 12, 23, 8, 0, tzinfo=daily_brief.TAIPEI_TZ)
            log_path = daily_brief.append_run_log("測試推播內容", tag="morning", data_dir=priv, timestamp=log_ts)
            self.assertEqual(log_path.name, "2026-12.md")
            log_text = log_path.read_text(encoding="utf-8")
            self.assertIn("2026/12/23（三）08:00｜morning", log_text)
            self.assertIn("測試推播內容", log_text)

            targets = dict(gdrive_sync._collect_local_targets(priv))
            self.assertIn("todos.md", targets)
            self.assertIn("logs/2026-12.md", targets)

    def test_profile_module_flags_habits_and_setup_wizard(self):
        with tempfile.TemporaryDirectory() as tmp:
            out_dir = Path(tmp) / "new_user"
            setup_wizard.create_user_workspace(
                out_dir,
                display_name="一般用戶測試",
                enable_work=False,
                enable_payroll=False,
                enable_meds=False,
                enable_aligner=False,
                enable_habits=True,
                enable_todos=True,
                today=datetime.date(2026, 12, 23),
            )

            report = daily_brief.build_report(
                mode="morning",
                today=datetime.date(2026, 12, 23),
                data_dir=out_dir,
            )
            # 關閉的模組不該出現在輸出裡
            self.assertIsNone(report["work"])
            self.assertIsNone(report["meds"])
            self.assertIsNone(report["aligner"])
            self.assertNotIn("🏪 今日班表", report["text"])
            self.assertNotIn("🦷 牙套", report["text"])
            self.assertNotIn("💊 用藥提醒", report["text"])
            # 開啟的模組（週期習慣＋代辦）應正常顯示且當天觸發習慣提醒
            self.assertIn("🔁 週期習慣", report["text"])
            self.assertIn("今天要：更換濾網／隱形眼鏡", report["text"])
            self.assertIn("📋 代辦事項", report["text"])
            self.assertIn("測試你的第一筆代辦事項", report["text"])

    def test_is_last_day_of_month_across_calendar_cases(self):
        # 31-day month
        self.assertFalse(daily_brief.is_last_day_of_month(datetime.date(2026, 12, 30)))
        self.assertTrue(daily_brief.is_last_day_of_month(datetime.date(2026, 12, 31)))
        # 30-day month
        self.assertFalse(daily_brief.is_last_day_of_month(datetime.date(2026, 4, 29)))
        self.assertTrue(daily_brief.is_last_day_of_month(datetime.date(2026, 4, 30)))
        # Non-leap Feb
        self.assertTrue(daily_brief.is_last_day_of_month(datetime.date(2026, 2, 28)))
        # Leap Feb (2028)
        self.assertFalse(daily_brief.is_last_day_of_month(datetime.date(2028, 2, 28)))
        self.assertTrue(daily_brief.is_last_day_of_month(datetime.date(2028, 2, 29)))

    def test_monthly_payroll_sample_and_overtime(self):
        # Sample Dec 2026: regular 18.0h (4.5+4.0+5.0+4.5) + holiday 12/25 4.0h (2x)
        # Gross pay = 18 * 196 + 4 * 196 * 2 = 3528 + 1568 = 5096
        # Labor insurance (<= 11,100 part-time tier): 255 + 22 = 277
        res = daily_brief.evaluate_monthly_payroll(
            2026,
            12,
            schedules_dir=ROOT_DIR / "data" / "schedules",
            payroll_file=ROOT_DIR / "data" / "payroll.json",
        )
        self.assertEqual(res["work_days"], 5)
        self.assertEqual(res["shift_count"], 5)
        self.assertEqual(res["total_hours"], 22.0)
        self.assertEqual(res["regular_hours"], 18.0)
        self.assertEqual(res["holiday_hours"], 4.0)
        self.assertEqual(res["overtime_hours"], 0.0)
        self.assertEqual(res["estimated_pay"], 5096)
        self.assertEqual(res["labor_insurance"]["insured_salary"], 11100)
        self.assertEqual(res["labor_insurance"]["employee_fee"], 277)
        self.assertEqual(res["net_pay"], 5096 - 277)
        self.assertIn("行憲紀念日(2x)", res["text"])

        # Tier boundary test: 11,564 -> 12,540 tier -> 288 + 25 = 313
        li_12540 = daily_brief.calculate_labor_insurance(11564, daily_brief.load_payroll_config()["labor_insurance"])
        self.assertEqual(li_12540["insured_salary"], 12540)
        self.assertEqual(li_12540["employee_fee"], 313)

        # Zero gross pay -> 0 labor insurance
        li_zero = daily_brief.calculate_labor_insurance(0, daily_brief.load_payroll_config()["labor_insurance"])
        self.assertEqual(li_zero["employee_fee"], 0)

        # Overtime test: 11-hour single day @ NT$200/hr -> 8*200 + 2*200*1.34 + 1*200*1.67 = 2470
        with tempfile.TemporaryDirectory() as tmp:
            sched_dir = Path(tmp) / "schedules"
            sched_dir.mkdir()
            (sched_dir / "Work_Schedule_ot.ics").write_text(
                "BEGIN:VCALENDAR\nBEGIN:VEVENT\n"
                "DTSTART:20261110T090000\nDTEND:20261110T200000\n"
                "LOCATION:測試門市\nEND:VEVENT\nEND:VCALENDAR\n",
                encoding="utf-8",
            )
            pay_cfg = Path(tmp) / "payroll.json"
            pay_cfg.write_text(
                json.dumps(
                    {
                        "hourly_rate": 200,
                        "currency": "NT$",
                        "overtime_enabled": True,
                        "regular_daily_hours": 8.0,
                        "overtime_tier1_hours": 2.0,
                        "overtime_tier1_multiplier": 1.34,
                        "overtime_tier2_multiplier": 1.67,
                    }
                ),
                encoding="utf-8",
            )
            ot_res = daily_brief.evaluate_monthly_payroll(
                2026, 11, schedules_dir=sched_dir, payroll_file=pay_cfg
            )
            self.assertEqual(ot_res["total_hours"], 11.0)
            self.assertEqual(ot_res["regular_hours"], 8.0)
            self.assertEqual(ot_res["overtime_hours"], 3.0)
            self.assertEqual(ot_res["estimated_pay"], 2470)


if __name__ == "__main__":
    unittest.main()
