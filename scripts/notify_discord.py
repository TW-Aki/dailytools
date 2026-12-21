#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Discord Webhook 推播工具（零第三方依賴，支援雲端環境變數、自動分段與重試）

Webhook URL 讀取順序：
  1. 命令列參數 --webhook URL
  2. 環境變數 DISCORD_WEBHOOK_URL（雲端環境建議方式）
  3. 專案根目錄 .env 檔中的 DISCORD_WEBHOOK_URL（僅供本機測試）
  4. 專案根目錄 discord_webhook.txt（相容舊版，已加入 .gitignore）

用法：
  python scripts/notify_discord.py --file message.txt
  python scripts/notify_discord.py --dry-run --file message.txt
  cat message.txt | python scripts/notify_discord.py
  python scripts/notify_discord.py "直接傳送的訊息"
"""

import argparse
import datetime
import json
import os
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
ENV_FILE = ROOT_DIR / ".env"
LEGACY_WEBHOOK_FILE = ROOT_DIR / "discord_webhook.txt"
OUTBOX_DIR = ROOT_DIR / "outbox"
OUTBOX_MSG_FILE = OUTBOX_DIR / "discord_message.txt"
OUTBOX_META_FILE = OUTBOX_DIR / "relay_meta.json"
TAIPEI_TZ = datetime.timezone(datetime.timedelta(hours=8))

MAX_LEN = 1900  # Discord 單則訊息上限 2000 字元，留安全緩衝
MAX_RETRIES = 2


def _read_env_file_key(env_path: Path, key: str) -> str | None:
    if not env_path.exists():
        return None
    for raw in env_path.read_text(encoding="utf-8-sig", errors="replace").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        if k.strip() == key:
            val = v.strip().strip('"').strip("'")
            if val:
                return val
    return None


def load_webhook(cli_value: str | None = None) -> str | None:
    if cli_value:
        return cli_value.strip()
    env_val = os.environ.get("DISCORD_WEBHOOK_URL", "").strip()
    if env_val:
        return env_val
    dotenv_val = _read_env_file_key(ENV_FILE, "DISCORD_WEBHOOK_URL")
    if dotenv_val:
        return dotenv_val
    if LEGACY_WEBHOOK_FILE.exists():
        legacy = LEGACY_WEBHOOK_FILE.read_text(encoding="utf-8").strip()
        if legacy:
            return legacy
    return None


def split_message(text: str, limit: int = MAX_LEN) -> list[str]:
    """將長訊息切成多段，優先在換行處切分。"""
    text = text.strip()
    if not text:
        return []
    if len(text) <= limit:
        return [text]

    chunks: list[str] = []
    cur = ""
    for line in text.split("\n"):
        while len(line) > limit:
            if cur:
                chunks.append(cur)
                cur = ""
            chunks.append(line[:limit])
            line = line[limit:]
        candidate = f"{cur}\n{line}" if cur else line
        if len(candidate) > limit:
            chunks.append(cur)
            cur = line
        else:
            cur = candidate
    if cur:
        chunks.append(cur)
    return chunks


def post_chunk_curl(webhook_url: str, payload_bytes: bytes) -> int:
    """使用系統 curl 送出，完整相容雲端沙盒的 HTTPS_PROXY / ALL_PROXY 遠端 DNS 解析。"""
    curl_bin = shutil.which("curl")
    if not curl_bin:
        raise RuntimeError("系統未安裝 curl")
    proc = subprocess.run(
        [
            curl_bin,
            "-sS",
            "-X",
            "POST",
            "-H",
            "Content-Type: application/json",
            "-H",
            "User-Agent: Antigravity-Daily-Assistant/2.0",
            "--max-time",
            "20",
            "--data-binary",
            "@-",
            "-w",
            "\n%{http_code}",
            webhook_url,
        ],
        input=payload_bytes,
        capture_output=True,
        check=False,
    )
    if proc.returncode != 0:
        err_msg = proc.stderr.decode("utf-8", errors="replace").strip()
        raise RuntimeError(f"curl exit {proc.returncode}: {err_msg}")
    out_lines = proc.stdout.decode("utf-8", errors="replace").strip().splitlines()
    if not out_lines or not out_lines[-1].isdigit():
        raise RuntimeError("curl 未回傳有效的 HTTP 狀態碼")
    return int(out_lines[-1])


def post_chunk(webhook_url: str, content: str) -> int:
    payload = json.dumps({"content": content}, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(
        webhook_url,
        data=payload,
        headers={
            "Content-Type": "application/json",
            "User-Agent": "Antigravity-Daily-Assistant/2.0",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            return resp.status
    except urllib.error.HTTPError:
        raise
    except Exception as urllib_err:
        # 雲端容器若透過代理或特殊 DNS 環境導致 urllib 失敗，自動嘗試 curl 備援
        if shutil.which("curl"):
            try:
                return post_chunk_curl(webhook_url, payload)
            except Exception as curl_err:
                raise RuntimeError(f"{urllib_err}；curl 備援亦失敗：{curl_err}") from urllib_err
        raise


def send(text: str, webhook_url: str | None = None, dry_run: bool = False) -> bool:
    chunks = split_message(text)
    if not chunks:
        print("略過發送：訊息內容為空。", file=sys.stderr)
        return False

    if dry_run:
        print(f"[DRY-RUN] 預計分成 {len(chunks)} 則訊息發送到 Discord：")
        for i, chunk in enumerate(chunks, start=1):
            print(f"--- Chunk {i}/{len(chunks)} ({len(chunk)} chars) ---")
            print(chunk)
        return True

    url = load_webhook(webhook_url)
    if not url:
        print("錯誤：找不到 DISCORD_WEBHOOK_URL。", file=sys.stderr)
        print(
            "請在雲端設定環境變數 DISCORD_WEBHOOK_URL，或於本機建立 .env（參考 .env.example）。",
            file=sys.stderr,
        )
        return False

    ok = True
    for i, chunk in enumerate(chunks, start=1):
        sent = False
        for attempt in range(MAX_RETRIES + 1):
            try:
                status = post_chunk(url, chunk)
                if status in (200, 204):
                    sent = True
                    break
                print(f"第 {i} 段發送失敗：HTTP {status}", file=sys.stderr)
            except urllib.error.HTTPError as e:
                if e.code == 429 and attempt < MAX_RETRIES:
                    retry_after = 2.0
                    try:
                        body = json.loads(e.read().decode("utf-8", errors="replace"))
                        retry_after = float(body.get("retry_after", 2.0))
                    except Exception:
                        pass
                    time.sleep(min(retry_after, 10.0))
                    continue
                print(f"第 {i} 段發送失敗：HTTP {e.code} {e.reason}", file=sys.stderr)
                break
            except Exception as e:
                if attempt < MAX_RETRIES:
                    time.sleep(1.5)
                    continue
                print(f"第 {i} 段發送失敗：{e}", file=sys.stderr)
                break
        if not sent:
            ok = False
        elif i < len(chunks):
            time.sleep(0.5)

    if ok:
        print(f"已成功發送到 Discord（共 {len(chunks)} 則訊息）。")
    return ok


def trigger_gh_workflow_relay(text: str, workflow: str = "discord_relay.yml") -> bool:
    """透過已授權的 gh CLI 直接觸發 GitHub Actions workflow_dispatch 推播（免 git push、不留 commit）。"""
    gh_bin = shutil.which("gh")
    if not gh_bin:
        return False
    proc = subprocess.run(
        [gh_bin, "workflow", "run", workflow, "-f", f"test_message={text}"],
        cwd=str(ROOT_DIR),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )
    if proc.returncode == 0:
        print(f"已透過 GitHub Actions（gh workflow run {workflow}）成功排隊推播至 Discord。")
        return True
    err = proc.stderr.strip()
    if err:
        print(f"gh workflow run 備援失敗：{err}", file=sys.stderr)
    return False


def queue_github_relay(text: str, source_label: str = "cli", push: bool = True) -> bool:
    """優先以 gh workflow run 觸發 GitHub Actions 代推 Discord；若無 gh 則退回 outbox/ git push。"""
    cleaned = text.strip()
    if not cleaned:
        print("略過中繼：訊息內容為空。", file=sys.stderr)
        return False

    if push and trigger_gh_workflow_relay(cleaned):
        return True

    OUTBOX_DIR.mkdir(parents=True, exist_ok=True)
    OUTBOX_MSG_FILE.write_text(cleaned + "\n", encoding="utf-8")

    now_str = datetime.datetime.now(TAIPEI_TZ).isoformat(timespec="seconds")
    meta = {
        "queued_at": now_str,
        "source": source_label,
        "length": len(cleaned),
    }
    OUTBOX_META_FILE.write_text(
        json.dumps(meta, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )

    if not push:
        print(f"已寫入中繼佇列：{OUTBOX_MSG_FILE}（未執行 git push）。")
        return True

    def _run_git(git_args: list[str]) -> subprocess.CompletedProcess:
        return subprocess.run(
            ["git", *git_args],
            cwd=str(ROOT_DIR),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=False,
        )

    if not _run_git(["config", "user.name"]).stdout.strip():
        _run_git(["config", "user.name", "Antigravity Relay Bot"])
    if not _run_git(["config", "user.email"]).stdout.strip():
        _run_git(["config", "user.email", "antigravity-relay@users.noreply.github.com"])

    add_res = _run_git(["add", "outbox/discord_message.txt", "outbox/relay_meta.json"])
    if add_res.returncode != 0:
        print(f"GitHub Relay git add 失敗：{add_res.stderr.strip()}", file=sys.stderr)
        return False

    commit_msg = f"chore(relay): queue Discord notification ({now_str})"
    commit_res = _run_git(["commit", "-m", commit_msg])
    if commit_res.returncode != 0:
        print(f"GitHub Relay git commit 失敗：{commit_res.stderr.strip()}", file=sys.stderr)
        return False

    push_res = _run_git(["push", "origin", "HEAD:main"])
    if push_res.returncode != 0:
        _run_git(["pull", "--rebase", "origin", "main"])
        push_res = _run_git(["push", "origin", "HEAD:main"])
        if push_res.returncode != 0:
            print(f"GitHub Relay git push 失敗：{push_res.stderr.strip()}", file=sys.stderr)
            return False

    print("已改透過 GitHub Actions 中繼排隊推播（outbox/discord_message.txt 已推送至 main）。")
    return True


def main(argv: list[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        try:
            sys.stdout.reconfigure(encoding="utf-8")
        except Exception:
            pass

    parser = argparse.ArgumentParser(description="透過 Discord Webhook 推播訊息（支援 GitHub Actions 中繼）")
    parser.add_argument("--webhook", help="覆寫 Webhook URL")
    parser.add_argument("--file", help="從指定文字檔（UTF-8）讀取訊息")
    parser.add_argument("--dry-run", action="store_true", help="只預覽分段結果，不實際送出")
    parser.add_argument(
        "--fallback-relay",
        action="store_true",
        help="若直連 Discord 失敗（如雲端沙盒擋 DNS），自動改由 GitHub Actions 中繼推播",
    )
    parser.add_argument(
        "--relay-only",
        action="store_true",
        help="直接改用 GitHub Actions 中繼推播（寫入 outbox/ 並 push）",
    )
    parser.add_argument("message", nargs="*", help="直接傳入訊息文字（未指定時讀取 stdin）")
    args = parser.parse_args(argv)

    if args.file:
        text = Path(args.file).read_text(encoding="utf-8")
        source_label = Path(args.file).name
    elif args.message:
        text = " ".join(args.message)
        source_label = "cli-arg"
    elif not sys.stdin.isatty():
        text = sys.stdin.read()
        source_label = "stdin"
    else:
        parser.print_help()
        return 1

    if args.dry_run:
        return 0 if send(text, webhook_url=args.webhook, dry_run=True) else 1

    if args.relay_only:
        return 0 if queue_github_relay(text, source_label=source_label) else 1

    if send(text, webhook_url=args.webhook, dry_run=False):
        return 0

    if args.fallback_relay:
        print("直連 Discord 失敗，自動切換至 GitHub Actions Relay 中繼推播...", file=sys.stderr)
        return 0 if queue_github_relay(text, source_label=source_label) else 1

    return 1


if __name__ == "__main__":
    raise SystemExit(main())
