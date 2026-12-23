#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Google Drive 私人資料層同步工具（零第三方依賴，透過官方 gdrive CLI）

讓程式碼留在 GitHub（公開或模板），而個人敏感資料（todos.md、meds.md、
aligner.json、payroll.json、schedules/*.ics）與每月執行紀錄檔（logs/YYYY-MM.md）
僅保存在使用者私人的 Google Drive 資料夾（預設：DailyTools_Private）。

常用指令：
  python scripts/gdrive_sync.py pull                              # 從 Google Drive 下載到 .private_data/
  python scripts/gdrive_sync.py pull --local-dir /tmp/priv        # 指定暫存目錄（雲端排程建議）
  python scripts/gdrive_sync.py push                              # 將 .private_data/ 全部同步回 Google Drive
  python scripts/gdrive_sync.py push --only logs/2026-12.md       # 僅更新指定檔案（如本次執行紀錄）
  python scripts/gdrive_sync.py status                            # 檢視 Google Drive 私人資料夾內容
"""

import argparse
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
DEFAULT_LOCAL_DIR = ROOT_DIR / ".private_data"
DEFAULT_FOLDER_NAME = "DailyTools_Private"
FOLDER_MIME = "application/vnd.google-apps.folder"
MANAGED_SUBDIRS = ("schedules", "logs")
ALLOWED_TOP_EXTS = {".md", ".json", ".txt", ".ics"}


def _gdrive_bin() -> str:
    found = shutil.which("gdrive")
    if not found:
        raise FileNotFoundError("找不到 gdrive CLI，請先安裝並登入 Antigravity 官方 Google Drive 外掛。")
    return found


def _run_gdrive(args: list[str], expect_json: bool = False, max_retries: int = 3):
    cmd = [_gdrive_bin(), *args]
    if expect_json and "--json" not in cmd:
        cmd.append("--json")

    retry_delays = (2.0, 5.0, 10.0)
    for attempt in range(max_retries + 1):
        proc = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=False,
        )
        if proc.returncode == 0:
            out = proc.stdout.strip()
            if expect_json:
                return json.loads(out) if out else []
            return out

        err = (proc.stderr or proc.stdout or "").strip()
        is_rate_limit = any(
            kw in err for kw in ("rateLimitExceeded", "RATE_LIMIT_EXCEEDED", "429", "Too Many Requests")
        )
        if is_rate_limit and attempt < max_retries:
            wait_sec = retry_delays[min(attempt, len(retry_delays) - 1)]
            print(f"⚠️ Google Drive API 暫時限流，{wait_sec:g} 秒後自動重試...", file=sys.stderr)
            time.sleep(wait_sec)
            continue
        raise RuntimeError(f"gdrive {' '.join(args)} 失敗（exit {proc.returncode}）：{err}")


def find_folder(name: str, parent_id: str | None = None) -> dict | None:
    if parent_id:
        items = _run_gdrive(["readonly", "ls", parent_id], expect_json=True)
    else:
        items = _run_gdrive(["readonly", "search", "--name-exact", name], expect_json=True)

    for item in items:
        if item.get("name") == name and item.get("mimeType") == FOLDER_MIME:
            return item
    return None


def ensure_folder(name: str, parent_id: str | None = None) -> str:
    existing = find_folder(name, parent_id=parent_id)
    if existing:
        return existing["id"]

    cmd = ["mutate", "mkdir", name]
    if parent_id:
        cmd.extend(["--parent", parent_id])
    raw_out = _run_gdrive(cmd, expect_json=False)
    try:
        parsed = json.loads(raw_out) if raw_out else None
        if isinstance(parsed, dict) and parsed.get("id"):
            return parsed["id"]
    except json.JSONDecodeError:
        pass

    refetched = find_folder(name, parent_id=parent_id)
    if not refetched:
        raise RuntimeError(f"建立資料夾 {name} 後無法取得其 ID。")
    return refetched["id"]


def list_folder_items(folder_id: str) -> list[dict]:
    return _run_gdrive(["readonly", "ls", folder_id], expect_json=True)


def pull_from_drive(
    folder_name: str,
    local_dir: Path,
    fallback_demo: bool = False,
) -> bool:
    try:
        root_folder = find_folder(folder_name)
    except FileNotFoundError as e:
        if fallback_demo:
            print(f"⚠️ {e} 改用專案內範例資料 data/。", file=sys.stderr)
            shutil.copytree(ROOT_DIR / "data", local_dir, dirs_exist_ok=True)
            return True
        raise

    if not root_folder:
        msg = f"在 Google Drive 找不到私人資料夾「{folder_name}」。"
        if fallback_demo:
            print(f"⚠️ {msg} 改用專案內範例資料 data/。", file=sys.stderr)
            shutil.copytree(ROOT_DIR / "data", local_dir, dirs_exist_ok=True)
            return True
        print(f"錯誤：{msg} 請先執行 push 建立並上傳初始資料。", file=sys.stderr)
        return False

    local_dir.mkdir(parents=True, exist_ok=True)
    downloaded = 0

    root_items = list_folder_items(root_folder["id"])
    subdirs: dict[str, str] = {}

    for item in root_items:
        name = item.get("name", "")
        mime = item.get("mimeType", "")
        if mime == FOLDER_MIME:
            if name in MANAGED_SUBDIRS:
                subdirs[name] = item["id"]
            continue
        if Path(name).suffix.lower() not in ALLOWED_TOP_EXTS:
            continue
        out_path = local_dir / name
        _run_gdrive(["readonly", "download", item["id"], "--out", str(out_path)])
        downloaded += 1

    for sub_name, sub_id in subdirs.items():
        sub_local = local_dir / sub_name
        sub_local.mkdir(parents=True, exist_ok=True)
        for item in list_folder_items(sub_id):
            if item.get("mimeType") == FOLDER_MIME:
                continue
            fname = item.get("name", "")
            if not fname:
                continue
            out_path = sub_local / fname
            _run_gdrive(["readonly", "download", item["id"], "--out", str(out_path)])
            downloaded += 1

    print(f"已從 Google Drive「{folder_name}」下載 {downloaded} 個檔案至 {local_dir}。")
    return True


def _collect_local_targets(local_dir: Path, only_paths: list[str] | None = None) -> list[tuple[str, Path]]:
    targets: list[tuple[str, Path]] = []
    if only_paths:
        for rel in only_paths:
            norm = rel.replace("\\", "/").lstrip("./")
            full = local_dir / norm
            if not full.exists() or not full.is_file():
                raise FileNotFoundError(f"找不到要上傳的檔案：{full}")
            targets.append((norm, full))
        return targets

    for entry in sorted(local_dir.iterdir()):
        if entry.is_file() and entry.suffix.lower() in ALLOWED_TOP_EXTS:
            targets.append((entry.name, entry))
    for sub in MANAGED_SUBDIRS:
        sub_dir = local_dir / sub
        if sub_dir.exists() and sub_dir.is_dir():
            for entry in sorted(sub_dir.iterdir()):
                if entry.is_file():
                    targets.append((f"{sub}/{entry.name}", entry))
    return targets


def push_to_drive(
    folder_name: str,
    local_dir: Path,
    only_paths: list[str] | None = None,
) -> bool:
    if not local_dir.exists():
        print(f"錯誤：找不到本機私人資料目錄 {local_dir}", file=sys.stderr)
        return False

    targets = _collect_local_targets(local_dir, only_paths)
    if not targets:
        print(f"略過上傳：{local_dir} 內沒有可同步的檔案。")
        return True

    root_id = ensure_folder(folder_name)
    folder_ids: dict[str, str] = {"": root_id}
    folder_cache: dict[str, dict[str, str]] = {}

    def _get_existing_map(folder_key: str) -> dict[str, str]:
        if folder_key not in folder_ids:
            folder_ids[folder_key] = ensure_folder(folder_key, parent_id=root_id)
        if folder_key not in folder_cache:
            items = list_folder_items(folder_ids[folder_key])
            folder_cache[folder_key] = {
                it["name"]: it["id"]
                for it in items
                if it.get("mimeType") != FOLDER_MIME and it.get("name")
            }
        return folder_cache[folder_key]

    updated = 0
    uploaded = 0
    for rel_str, full_path in targets:
        if "/" in rel_str:
            sub_key, fname = rel_str.split("/", 1)
        else:
            sub_key, fname = "", rel_str

        existing_map = _get_existing_map(sub_key)
        if fname in existing_map:
            _run_gdrive(["mutate", "update", existing_map[fname], str(full_path)])
            updated += 1
        else:
            _run_gdrive(["mutate", "upload", str(full_path), "--parent", folder_ids[sub_key]])
            uploaded += 1
        time.sleep(0.3)

    print(
        f"已同步至私人 Google Drive「{folder_name}」"
        f"（新增 {uploaded} 檔、覆寫更新 {updated} 檔）。"
    )
    return True


def show_status(folder_name: str) -> int:
    folder = find_folder(folder_name)
    if not folder:
        print(f"Google Drive 尚未建立資料夾「{folder_name}」。")
        return 1

    print(f"📁 Google Drive 私人資料夾：{folder_name} (ID: {folder['id']})")
    items = list_folder_items(folder["id"])
    for it in sorted(items, key=lambda x: (x.get("mimeType") != FOLDER_MIME, x.get("name", ""))):
        if it.get("mimeType") == FOLDER_MIME:
            sub_items = list_folder_items(it["id"])
            print(f"  📂 {it['name']}/ ({len(sub_items)} 項)")
            for sub in sorted(sub_items, key=lambda x: x.get("name", "")):
                print(f"     - {sub.get('name')}")
        else:
            print(f"  📄 {it.get('name')}")
    return 0


def main(argv: list[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        try:
            sys.stdout.reconfigure(encoding="utf-8")
        except Exception:
            pass

    default_folder = os.environ.get("GDRIVE_DATA_FOLDER", "").strip() or DEFAULT_FOLDER_NAME
    default_local = os.environ.get("DAILY_DATA_DIR", "").strip() or str(DEFAULT_LOCAL_DIR)

    common = argparse.ArgumentParser(add_help=False)
    common.add_argument(
        "--folder",
        default=argparse.SUPPRESS,
        help=f"Google Drive 資料夾名稱（預設 {DEFAULT_FOLDER_NAME}）",
    )
    common.add_argument(
        "--local-dir",
        default=argparse.SUPPRESS,
        help="本機暫存目錄（預設 .private_data/）",
    )

    parser = argparse.ArgumentParser(
        description="同步私人個人資料與紀錄檔至 Google Drive",
        parents=[common],
    )
    parser.set_defaults(folder=default_folder, local_dir=default_local)

    sub = parser.add_subparsers(dest="command", required=True)

    p_pull = sub.add_parser("pull", parents=[common], help="從 Google Drive 下載私人資料到本機暫存目錄")
    p_pull.add_argument(
        "--fallback-demo",
        action="store_true",
        help="若尚未建立雲端資料夾或無 gdrive CLI，自動退回使用 data/ 範例資料",
    )

    p_push = sub.add_parser("push", parents=[common], help="將本機暫存目錄的資料或紀錄檔同步回 Google Drive")
    p_push.add_argument(
        "--only",
        action="append",
        help="僅上傳指定相對路徑（可重複指定，例如 --only logs/2026-12.md）",
    )

    sub.add_parser("status", parents=[common], help="檢視 Google Drive 私人資料夾內的檔案清單")

    args = parser.parse_args(argv)
    local_dir = Path(args.local_dir).expanduser().resolve()

    if args.command == "pull":
        return 0 if pull_from_drive(args.folder, local_dir, fallback_demo=args.fallback_demo) else 1
    if args.command == "push":
        return 0 if push_to_drive(args.folder, local_dir, only_paths=args.only) else 1
    if args.command == "status":
        return show_status(args.folder)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
