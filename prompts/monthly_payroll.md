# 每月月底 21:00 工時與預估薪資結算（Antigravity Web Cloud Automation Prompt）

- **建議名稱**：`Monthly Payroll Settlement (Month-End 21:00)`
- **排程設定**：`CRON_TZ=Asia/Taipei 0 21 28-31 * *`（每月 28–31 日台灣時間 21:00 觸發，由腳本內建 `--only-month-end` 閘門自動判斷「是否為當月最後一天」，完美相容 28／29 閏年／30／31 日）
- **必要環境變數 / Secret**：`DISCORD_WEBHOOK_URL`
- **相關設定檔**：`data/payroll.json`（時薪與加班倍率）、`data/schedules/Work_Schedule_*.ics`（本月班表）

---

## 直接貼到 Antigravity Web Automation 的 Prompt

```text
執行每月月底（台灣時間 Asia/Taipei）21:00 的「月結工時與預估薪資結算」，僅在當月最後一天發送到 Discord 並在對話中顯示。

### 步驟 1：執行月底閘門與薪資結算腳本
在專案根目錄執行：
python3 scripts/daily_brief.py payroll --only-month-end

### 步驟 2：檢查是否為當月最後一天
- 若輸出以 `NOT_MONTH_END` 開頭：表示今天不是本月最後一天，**請立即結束任務，不要發送任何訊息到 Discord**，僅於對話簡短回覆「今日非月底，已略過結算」。
- 若輸出為本月工時與預估薪資結算報表：請繼續步驟 3。

### 步驟 3：整理並推播到 Discord
保留腳本產出的精準數據（出勤天數、總工時、一般／國定假日雙倍薪／加班工時、時薪設定、預估應領、2026 勞保自付試算、預估實領金額與逐日出勤明細，切勿自行改算數字），可補充一行簡短的本月辛苦總結。
將完整繁體中文報表寫入 `_payroll_msg.txt`（UTF-8），並執行：
python3 scripts/notify_discord.py --file _payroll_msg.txt
（注意：此指令需連線 `discord.com`；若在終端機沙盒中遇到網路或 DNS 解析錯誤如 `Temporary failure in name resolution`，請改在沙盒外 outside sandbox 重新執行此推播指令。）

### 步驟 4：對話輸出
在本次對話回覆中同步顯示完全相同的月底結算內容。
```
