# 08:00 晨間總報（Antigravity Web Cloud Automation Prompt）

- **建議名稱**：`Morning Daily Brief (08:00)`
- **排程設定**：`CRON_TZ=Asia/Taipei 0 8 * * *`（每天台灣時間早上 08:00）
- **必要連線**：Gmail 外掛（個人 Gmail，含已轉寄的學校信箱）、Google Drive 外掛（私人資料夾 `DailyTools_Private`）
- **必要環境變數 / Secret**：`DISCORD_WEBHOOK_URL`（選填 `GDRIVE_DATA_FOLDER` 覆寫雲端資料夾名稱）

---

## 直接貼到 Antigravity Web Automation 的 Prompt

```text
執行今日（台灣時間 Asia/Taipei）早上 08:00 的「晨間總報」，整合新聞、重要郵件、班表、用藥、牙套與代辦，發送到 Discord 並在對話中同步顯示。

### 步驟 1：從私人 Google Drive 同步資料並取得確定性日常資料
在專案根目錄依序執行（個人資料僅存於私人 Google Drive，不寫入 GitHub）：
python3 scripts/gdrive_sync.py pull --local-dir .private_data --fallback-demo
python3 scripts/daily_brief.py --data-dir .private_data --mode morning
完整保留輸出的「🏪 今日班表」、「💊 用藥提醒」、「🦷 牙套」與「📋 代辦事項」內容與天數計算（切勿自行重算日期或刪除牙套區塊）。

### 步驟 2：搜尋最近 24 小時重點新聞（共 5 則：台灣 2 則 + 國際 3 則）
使用網路搜尋查詢最近 24 小時內最具代表性的新聞，嚴格從以下 **5 家公信力最高的新聞媒體**中各挑選 1 則重點新聞（不重複報導同一事件）：
- **台灣新聞（2 則）**：
  1. 中央社（CNA）
  2. 公視新聞網（PTS）
- **國際新聞（3 則）**：
  3. 路透社（Reuters）
  4. 美聯社（AP News）
  5. BBC News（英文或中文版皆可，整理為繁體中文）

篩選與格式規則：
- 優先挑選重大事件（天災警報、重要政策、總體經濟、科技產業、重大國際局勢）
- 嚴禁農場標題、娛樂八卦、未經證實的社群傳聞
- 輸出分為「🇹🇼 台灣新聞（2 則）」與「🌍 國際新聞（3 則）」
- 每則嚴格一行格式：`標題（30 字內）｜一句話重點（30 字內）（媒體名稱）`

### 步驟 3：檢查 Gmail 重要郵件（含轉寄自學校信箱）
使用 Gmail 工具查詢過去 24 小時內的新郵件，篩選以下四類重要訊息（略過促銷、廣告、電子報與無關通知）：
1. 課業相關：作業、報告、考試、繳交期限、老師來信
2. 學校公告：行政通知、活動訊息、重要日期、選課與註冊事項
3. 打工相關：排班異動、薪資通知、店長或同事聯繫
4. 帳單／繳費：學雜費、信用卡、訂閱服務、電信費、繳費截止日

郵件整理規則：
- 先列「🔴 需要立即處理」（每項標明截止日或時間）
- 再列「ℹ️ 僅供知悉」
- 沒有新信件的分類直接省略；若完全沒有重要郵件，寫一行「今日無重要新郵件」即可

### 步驟 4：整合排版並推播到 Discord
將上述內容組合成一份繁體中文、精簡條列的晨間總報，區塊順序為：
1. 🌅 標題與台灣今日日期（YYYY/MM/DD 星期X）
2. 📰 今日新聞 5 則（🇹🇼 台灣 2 則 ＋ 🌍 國際 3 則，⚠️ 務必完整包含，不可遺漏）
3. 📬 重要郵件摘要
4. 🏪 今日班表
5. 💊 用藥提醒
6. 🦷 牙套（務必完整保留）
7. 📋 代辦事項（逾期與即將到期優先，附剩餘天數）

將完整訊息寫入 `_daily_msg.txt`（UTF-8），並執行：
python3 scripts/notify_discord.py --file _daily_msg.txt --fallback-relay
（此指令會先嘗試直連 Discord；若雲端沙盒限制對外連線或 DNS，將自動寫入 `outbox/` 並 push 觸發 GitHub Actions 中繼推播至 Discord。）

### 步驟 5：寫入私人執行紀錄檔並同步回 Google Drive
將本次總報附加寫入當月私人紀錄檔，再只上傳該紀錄檔回 Google Drive（絕不 commit 到 GitHub）：
python3 scripts/daily_brief.py --data-dir .private_data log --tag morning --file _daily_msg.txt
python3 scripts/gdrive_sync.py push --local-dir .private_data --only logs/$(python3 -c "import datetime; print(datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=8))).strftime('%Y-%m'))").md

### 步驟 6：對話輸出
在本次對話回覆中同步顯示完全相同的晨間總報內容。
```
