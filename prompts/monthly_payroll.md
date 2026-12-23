# 每月月底 21:00 工時與預估薪資結算（Antigravity Web Cloud Automation Prompt）

- **建議名稱**：`Monthly Payroll Settlement (Month-End 21:00)`
- **排程設定**：`CRON_TZ=Asia/Taipei 0 21 28-31 * *`（每月 28–31 日台灣時間 21:00 觸發，由腳本內建 `--only-month-end` 閘門自動判斷「是否為當月最後一天」，完美相容 28／29 閏年／30／31 日）
- **必要連線**：Google Drive 外掛（私人資料夾 `DailyTools_Private`）
- **必要環境變數 / Secret**：`DISCORD_WEBHOOK_URL`（選填 `GDRIVE_DATA_FOLDER` 覆寫雲端資料夾名稱）
- **相關設定檔**：私人 Google Drive 的 `payroll.json`（時薪與加班倍率）與 `schedules/Work_Schedule_*.ics`（本月班表）

---

## 直接貼到 Antigravity Web Automation 的 Prompt

```text
執行每月月底（台灣時間 Asia/Taipei）21:00 的「月結工時與預估薪資結算」，僅在當月最後一天發送到 Discord 並在對話中顯示。

### 步驟 1：從私人 Google Drive 同步資料並執行月底閘門與薪資結算
在專案根目錄依序執行（個人班表與時薪設定僅存於私人 Google Drive，不寫入 GitHub）：
python3 scripts/gdrive_sync.py pull --local-dir .private_data --fallback-demo
python3 scripts/daily_brief.py --data-dir .private_data payroll --only-month-end

### 步驟 2：檢查是否為當月最後一天
- 若輸出以 `NOT_MONTH_END` 開頭：表示今天不是本月最後一天，**請立即結束任務，不要發送任何訊息到 Discord**，僅於對話簡短回覆「今日非月底，已略過結算」。
- 若輸出為本月工時與預估薪資結算報表：請繼續步驟 3。

### 步驟 3：整理並推播到 Discord
保留腳本產出的精準數據（出勤天數、總工時、一般／國定假日雙倍薪／加班工時、時薪設定、預估應領、2026 勞保自付試算、預估實領金額與逐日出勤明細，切勿自行改算數字），可補充一行簡短的本月辛苦總結。
將完整繁體中文報表寫入 `_payroll_msg.txt`（UTF-8），並執行：
python3 scripts/notify_discord.py --file _payroll_msg.txt --fallback-relay
（此指令會先嘗試直連 Discord；若雲端沙盒限制對外連線或 DNS，將自動寫入 `outbox/` 並 push 觸發 GitHub Actions 中繼推播至 Discord。）

### 步驟 4：寫入私人執行紀錄檔並同步回 Google Drive
將本次月底結算報表寫入當月私人紀錄檔並同步回 Google Drive（絕不 commit 到 GitHub）：
python3 scripts/daily_brief.py --data-dir .private_data log --tag payroll --file _payroll_msg.txt
python3 scripts/gdrive_sync.py push --local-dir .private_data --only logs/$(python3 -c "import datetime; print(datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=8))).strftime('%Y-%m'))").md

### 步驟 5：對話輸出
在本次對話回覆中同步顯示完全相同的月底結算內容。
```
