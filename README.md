# DailyTools｜可自行部署的雲端個人 AI 每日助理模板

一套**跨平台、零第三方依賴、模組可自由開關**的雲端個人 AI 每日助理開源模板。任何人都可以透過 GitHub **Use this template / Fork** 一鍵建立自己的版本，免開電腦於每日 **08:00**、**17:00** 與**每月月底 21:00** 自動推播簡報至 Discord，並將**個人真實資料與每月執行紀錄檔完全隔離在私人的 Google Drive**（0% 個資上傳 GitHub）。

---

## 5 分鐘自行部署（任何人都能直接拿來用）

1. **建立自己的專案**：在 GitHub 點右上角 **Use this template**（或 **Fork**）建立屬於你的倉庫。
2. **執行 30 秒初始化精靈**（互動勾選要開哪些模組，輸出到 `.private_data/`，已被 `.gitignore` 隔離）：
   ```powershell
   python scripts/setup.py
   ```
   *(可自由開關 `todos`、`work_schedule`、`payroll`、`meds`、`aligner`、`habits`，以及自訂時區與時薪！)*
3. **上傳私人資料到自己的 Google Drive**（不進 GitHub）：
   ```powershell
   python scripts/gdrive_sync.py push
   ```
4. **設定 Discord Webhook 與雲端排程**：
   - 在 GitHub Repo 的 **Settings → Secrets and variables → Actions** 新增 `DISCORD_WEBHOOK_URL`（供 `.github/workflows/discord_relay.yml` 中繼推播）。
   - 到 [antigravity.google.com](https://antigravity.google.com) 建立 Remote Project 連結你的倉庫、登入 **Gmail** 與 **Google Drive** 外掛，貼上 `prompts/` 內三份排程即可免開電腦運作！

> 💡 **給專案擁有者的建議**：到 GitHub Repo 的 **Settings → General** 勾選 **Template repository**，其他使用者就能直接一鍵產生全新乾淨的倉庫。

---

## 專題重構前後比較

| 比較項目 | 原本架構（本機 WorkBuddy） | 優化後架構（Antigravity Cloud Automations） |
|---|---|---|
| **執行環境** | 本機 Windows 電腦（關機即停止） | Google Antigravity Web 雲端沙盒（免開電腦） |
| **排程數量** | 3 個拆分腳本（受工具限制無法合併） | 整併為 2 個日常排程（08:00／17:00）＋ 1 個月底薪資結算排程 |
| **確定性邏輯** | 吃藥天數交給 LLM 計算、牙套寫死在程式內 | 吃藥、牙套、班表、代辦與月底工時薪資全收斂至 `scripts/daily_brief.py` 與設定檔 |
| **時區安全性** | 依賴本機系統日期 `date.today()` | 強制鎖定 `UTC+8 (Asia/Taipei)`，避免雲端 UTC 容器日期錯位 |
| **套件相依性** | 需安裝 `icalendar`、寫死本機 Python 路徑 | 純 Python 標準函式庫實作 ICS 解析，雲端容器開箱即用 |
| **憑證與資安** | 本機明文檔案與私密憑證解密腳本 | `.gitignore` 隔離金鑰，改用雲端 Secrets 與官方 Gmail OAuth 外掛 |

---

## 系統架構圖

```mermaid
flowchart TD
    subgraph Cloud["Google Antigravity Web（免開電腦雲端執行）"]
        Cron1["排程 1：08:00 晨間總報\nCRON_TZ=Asia/Taipei 0 8 * * *"]
        Cron2["排程 2：17:00 傍晚提醒\nCRON_TZ=Asia/Taipei 0 17 * * *"]
        Cron3["排程 3：月底 21:00 薪資結算\nCRON_TZ=Asia/Taipei 0 21 28-31 * *"]
        Agent["Remote AI Agent\n（語意篩選、新聞整理、郵件分類、排版）"]
    end

    subgraph Repo["GitHub Private Repo（本專案）"]
        Script["scripts/daily_brief.py\n（純 Python、鎖定 UTC+8、月底閘門）"]
        Notify["scripts/notify_discord.py\n（自動分段與重試）"]
        Data["data/\ntodos.md · meds.md · aligner.json · payroll.json · schedules/*.ics"]
    end

    subgraph External["外部服務與資料來源"]
        News["Web Search\n（台灣：中央社/公視｜國際：Reuters/AP/BBC）"]
        Gmail["Gmail Plugin\n（個人信箱＋自動轉寄學校信箱）"]
        Secrets["Cloud Secrets\nDISCORD_WEBHOOK_URL"]
        Discord["Discord 通知頻道"]
    end

    Cron1 --> Agent
    Cron2 --> Agent
    Cron3 --> Agent
    Agent --> Script
    Script --> Data
    Agent --> News
    Agent --> Gmail
    Agent --> Notify
    Secrets --> Notify
    Notify --> Discord
```

---

## 專案目錄結構

```text
.
├── .gitignore                  # 排除所有敏感憑證、.env 與暫存檔
├── .env.example                # 環境變數範本（DISCORD_WEBHOOK_URL）
├── README.md                   # 專題說明、系統架構與部署手冊
├── data/                       # 公開範例資料層（個人真實資料改放私人 Google Drive）
│   ├── profile.json            # 模組開關（Feature Flags）與時區設定檔
│   ├── todos.md                # 代辦事項清單範例
│   ├── meds.md                 # 週期用藥設定範例
│   ├── aligner.json            # 牙套療程參數設定範例
│   ├── habits.json             # 通用週期習慣提醒範例（如換濾網／隱眼）
│   ├── payroll.json            # 時薪、2026 國定假日雙倍薪、加班倍率與勞保級距設定檔
│   └── schedules/              # 打工班表 .ics 範例目錄
│       └── Work_Schedule_sample.ics
├── scripts/                    # 確定性核心程式（純 Python 標準函式庫）
│   ├── setup.py                # 新用戶 30 秒互動式初始化精靈（輸出至 .private_data/）
│   ├── daily_brief.py          # 整合模組開關、用藥、班表、牙套、習慣、代辦、薪資與紀錄檔
│   ├── gdrive_sync.py          # 私人 Google Drive 資料層與執行紀錄檔同步工具（零個資上 GitHub）
│   └── notify_discord.py       # Discord Webhook 推播（直連 ＋ curl ＋ gh workflow run 中繼）
├── prompts/                    # Antigravity Cloud Automations 專用 Prompt
│   ├── morning_brief.md        # 08:00 晨間總報 Prompt
│   ├── evening_reminder.md     # 17:00 傍晚提醒 Prompt
│   └── monthly_payroll.md      # 每月月底 21:00 工時與預估薪資結算 Prompt
└── tests/
    └── test_daily_brief.py     # 單元測試（時區、吃藥、牙套、班表、代辦、分段）
```

---

## 雲端部署步驟（Antigravity Web）

### Step 1：將本專案推上 GitHub Repo
> ⚠️ **隱私與資安提醒**：本公開展示倉庫內的 `data/` 均為**去識別化範例資料**，且 `.gitignore` 已預設排除 `.env`、`discord_webhook.txt`、`token.json` 等敏感金鑰。實際個人日常使用時，建議改為 **Private（私人）** Repository 再替換為真實個人班表與清單。

```powershell
git init
git add .
git commit -m "feat: cloud-ready Antigravity personal daily assistant"
git branch -M main
git remote add origin https://github.com/<你的帳號>/<你的私人Repo名稱>.git
git push -u origin main
```

### Step 2：設定 Discord 推播（直連 ＋ GitHub Actions 中繼雙保險）
1. **在 Antigravity Web 建立 Remote Project**：開啟 [antigravity.google.com](https://antigravity.google.com)，建立 **Remote Project** 並透過 **Add Resource → GitHub** 連結本 Repo。
2. **設定環境變數**：在 Antigravity Web 的 **Environments → Environment variables** 新增 `DISCORD_WEBHOOK_URL`（填入 Discord Webhook URL），並啟用與登入官方 **Gmail** 外掛。
3. **設定 GitHub Actions 中繼 Secret（防沙盒擋 DNS）**：
   - 到 GitHub Repo 的 **Settings → Secrets and variables → Actions → New repository secret** 新增 `DISCORD_WEBHOOK_URL`（填入同一組 Webhook URL）。
   - 當雲端沙盒偶爾阻擋 `discord.com` DNS 時，`notify_discord.py --fallback-relay` 會自動將訊息寫入 `outbox/` 並 push，由 [.github/workflows/discord_relay.yml](.github/workflows/discord_relay.yml) 在數秒內代推至 Discord。
   - ⚠️ **隱私提醒**：若透過 GitHub Actions 中繼推送含真實 Gmail 摘要的訊息，**請務必先將 Repo 切換為 Private（私人）**，避免郵件內容公開在 commit 紀錄中。

### Step 3：建立三個 Cloud Automations
1. 在該 Remote Project 中切到 **Automations** 分頁（或在對話輸入 `/automation`）。
2. 建立第一個排程 **`Morning Daily Brief (08:00)`**：
   - 排程：`CRON_TZ=Asia/Taipei 0 8 * * *`（每天 08:00 台灣時間）
   - Prompt：複製貼上 [prompts/morning_brief.md](prompts/morning_brief.md) 內的 Prompt 區塊
   - 試跑一次確認 Discord 收到推播後，將開關切為 **Enabled**。
3. 建立第二個排程 **`Evening Daily Reminder (17:00)`**：
   - 排程：`CRON_TZ=Asia/Taipei 0 17 * * *`（每天 17:00 台灣時間）
   - Prompt：複製貼上 [prompts/evening_reminder.md](prompts/evening_reminder.md) 內的 Prompt 區塊
   - 試跑一次確認正常後，切為 **Enabled**。
4. 建立第三個排程 **`Monthly Payroll Settlement (Month-End 21:00)`**：
   - 排程：`CRON_TZ=Asia/Taipei 0 21 28-31 * *`（每月 28–31 日 21:00 觸發，透過 `--only-month-end` 精準只在當月最後一天送出，兼容大小月與閏年 2/29）
   - Prompt：複製貼上 [prompts/monthly_payroll.md](prompts/monthly_payroll.md) 內的 Prompt 區塊
   - 試跑確認後切為 **Enabled**。

---

## 隱私保護架構：私人 Google Drive 資料層（個人資料零上傳 GitHub）

本專案採 **Code vs. Data Separation（程式碼與資料分離）** 設計：
- **GitHub 公開倉庫**：僅存放通用程式碼與去識別化範例（`data/`）。
- **個人 Google Drive（預設資料夾 `DailyTools_Private/`）**：存放個人真實的 `todos.md`、`meds.md`、`aligner.json`、`payroll.json`、`schedules/*.ics`，以及每次雲端自動執行的紀錄檔 `logs/YYYY-MM.md`。
- 本機暫存目錄 `.private_data/` 已加入 `.gitignore`，絕對不會被 commit 進 GitHub。

```powershell
# 1. 將本機 .private_data/ 初始資料上傳至個人 Google Drive（自動建立 DailyTools_Private）
python scripts/gdrive_sync.py push

# 2. 檢視 Google Drive 私人資料夾內容
python scripts/gdrive_sync.py status

# 3. 雲端排程執行流程：拉取私人資料 → 運算 → 寫入當月紀錄檔 → 回傳紀錄檔
python scripts/gdrive_sync.py pull --local-dir .private_data --fallback-demo
python scripts/daily_brief.py --data-dir .private_data --mode morning
python scripts/daily_brief.py --data-dir .private_data log --tag morning --file _daily_msg.txt
python scripts/gdrive_sync.py push --local-dir .private_data --only logs/2026-12.md
```

---

## 日常免開電腦管理方式（手機／網頁即可操作）

平常隨時可用手機或瀏覽器開啟 Antigravity Web 進入這個 Remote Project，直接用自然語言請 Agent 更新並推送到 GitHub：
- **新增代辦**：「幫我新增代辦：12/28 交期末專題報告，並 push 到 GitHub」
  （Agent 會執行 `python3 scripts/daily_brief.py add "交期末專題報告" 2026-12-28` 並推送）
- **完成代辦**：「第 12 項代辦完成了，幫我打勾並 push」
  （Agent 會執行 `python3 scripts/daily_brief.py done 12` 並推送）
- **回報已吃藥**：「我今天吃 A 酸了，更新 meds.md 並 push」
  （Agent 會執行 `python3 scripts/daily_brief.py med-taken` 並推送）
- **更新班表**：直接把新班表圖片或 `.ics` 上傳到對話，請 Agent 產出新 `.ics` 放進 `data/schedules/` 並 push。

---

## 本機測試指令（也適合期末 Demo 使用）

```powershell
# 預覽 08:00 晨間模式輸出
python scripts/daily_brief.py --mode morning

# 預覽 17:00 傍晚模式輸出
python scripts/daily_brief.py --mode evening

# 模擬特定日期 Demo（例如測試換牙套日、吃藥日、上班日）
python scripts/daily_brief.py --mode evening --date 2026-11-21

# 預覽月底工時與預估薪資結算（可指定任意月份 Demo）
python scripts/daily_brief.py payroll --month 2026-12

# 測試月底閘門（非月底自動略過、月底正常產出）
python scripts/daily_brief.py payroll --only-month-end --date 2026-12-30
python scripts/daily_brief.py payroll --only-month-end --date 2026-12-31

# 測試 Discord 分段邏輯（不實際推播）
python scripts/daily_brief.py --mode morning | python scripts/notify_discord.py --dry-run

# 執行完整單元測試
python -m unittest discover -s tests -v
```
