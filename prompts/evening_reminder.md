# 17:00 傍晚提醒（Antigravity Web Cloud Automation Prompt）

- **建議名稱**：`Evening Daily Reminder (17:00)`
- **排程設定**：`CRON_TZ=Asia/Taipei 0 17 * * *`（每天台灣時間下午 17:00）
- **必要連線**：Gmail 外掛（個人 Gmail，含已轉寄的學校信箱）、Google Drive 外掛（私人資料夾 `DailyTools_Private`）
- **必要環境變數 / Secret**：`DISCORD_WEBHOOK_URL`（選填 `GDRIVE_DATA_FOLDER` 覆寫雲端資料夾名稱）

---

## 直接貼到 Antigravity Web Automation 的 Prompt

```text
執行今日（台灣時間 Asia/Taipei）下午 17:00 的「傍晚提醒」，聚焦吃藥、今晚牙套換套、班表、當日新增重要郵件與急迫代辦，發送到 Discord 並在對話中同步顯示。不要重複早上的新聞。

### 步驟 1：從私人 Google Drive 同步資料並取得確定性日常資料
在專案根目錄依序執行（個人資料僅存於私人 Google Drive，不寫入 GitHub）：
python3 scripts/gdrive_sync.py pull --local-dir .private_data --fallback-demo
python3 scripts/daily_brief.py --data-dir .private_data --mode evening
完整保留輸出的所有資訊，特別是：
- 吃藥判斷（「💊 今天要吃 A酸（17:00）」或「今天不用吃 A酸，下次 MM/DD」）
- 「🦷 牙套」區塊（目前第幾套、第幾天、下次換套日期與剩餘天數；換套當天會顯示「今晚 21:00 換第 N 套」，務必保留不可刪除）
- 逾期與 3 天內到期代辦（附剩餘天數）

### 步驟 2：檢查今日 08:00 後的新增重要郵件
使用 Gmail 工具查詢今天早上 08:00（台灣時間）之後才收到的新郵件，僅關注以下四類（略過促銷與一般通知）：
1. 課業相關（作業、考試、期限、老師來信）
2. 學校公告（行政、重要日期、選課註冊）
3. 打工相關（排班異動、薪資、主管／同事聯繫）
4. 帳單／繳費（學雜費、信用卡、訂閱、電信費、截止日）

整理規則：
- 優先列出「🔴 需要立即處理」（標明截止日或時間），其次「ℹ️ 僅供知悉」
- 若今天 08:00 後沒有新增重要郵件，直接省略整個郵件區塊（避免重複洗版）

### 步驟 3：整合排版並推播到 Discord
將內容組合成一份繁體中文、精簡條列的傍晚提醒，區塊順序為：
1. 🌆 標題與台灣今日日期（YYYY/MM/DD 星期X）
2. 💊 用藥提醒（放最前面、最顯眼）
3. 🏪 今日班表（今天要不要上班／下次上班）
4. 🦷 牙套（目前套數／今晚是否 21:00 換套）
5. 📬 今日新增重要郵件（僅在有新重要信時顯示）
6. 📋 急迫代辦（逾期與 3 天內優先，附剩餘天數）

將完整訊息寫入 `_evening_msg.txt`（UTF-8），並執行：
python3 scripts/notify_discord.py --file _evening_msg.txt --fallback-relay
（此指令會先嘗試直連 Discord；若雲端沙盒限制對外連線或 DNS，將自動寫入 `outbox/` 並 push 觸發 GitHub Actions 中繼推播至 Discord。）

### 步驟 4：寫入私人執行紀錄檔並同步回 Google Drive
將本次傍晚提醒附加寫入當月私人紀錄檔並同步回 Google Drive（絕不 commit 到 GitHub）：
python3 scripts/daily_brief.py --data-dir .private_data log --tag evening --file _evening_msg.txt
python3 scripts/gdrive_sync.py push --local-dir .private_data --only logs/$(python3 -c "import datetime; print(datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=8))).strftime('%Y-%m'))").md

### 步驟 5：對話輸出
在本次對話回覆中同步顯示完全相同的傍晚提醒內容。
```
