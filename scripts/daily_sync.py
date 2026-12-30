#!/usr/bin/env python3
"""Zero-token end-to-end daily social media sync orchestrator.

Runs directly from the scheduled sidecar without spawning an LLM conversation:
1. Fetch new posts incrementally via Playwright (persistent Chrome profile).
2. If 0 new posts, exit cleanly without touching git.
3. Merge batch -> mirror media -> rebuild site/feed -> syntax check -> git commit & push.
"""

from __future__ import annotations

import json
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TMP_DIR = ROOT / "tmp"
BATCH_PATH = TMP_DIR / "latest_batch.json"
LOG_PATH = TMP_DIR / "daily_sync.log"
CST = timezone(timedelta(hours=8))


def log(msg: str) -> None:
    ts = datetime.now(CST).strftime("%Y-%m-%d %H:%M:%S")
    line = f"[{ts}] {msg}"
    print(line, flush=True)
    TMP_DIR.mkdir(parents=True, exist_ok=True)
    with LOG_PATH.open("a", encoding="utf-8") as f:
        f.write(line + "\n")


def run_step(cmd: list[str]) -> subprocess.CompletedProcess[str]:
    log(f"Running: {' '.join(cmd)}")
    proc = subprocess.run(
        cmd,
        cwd=str(ROOT),
        text=True,
        encoding="utf-8",
        errors="replace",
        capture_output=True,
    )
    if proc.stdout.strip():
        for line in proc.stdout.strip().splitlines():
            log(f"  {line}")
    if proc.stderr.strip():
        for line in proc.stderr.strip().splitlines():
            log(f"  [stderr] {line}")
    if proc.returncode != 0:
        raise RuntimeError(f"Command failed ({proc.returncode}): {' '.join(cmd)}")
    return proc


def main() -> int:
    py = sys.executable
    log("=== Starting zero-token daily sync ===")

    run_step([py, "scripts/fetch_feeds.py", "--output", str(BATCH_PATH)])

    if not BATCH_PATH.exists():
        log("Batch file missing; exiting.")
        return 1

    batch = json.loads(BATCH_PATH.read_text(encoding="utf-8"))
    new_count = sum(len(acc.get("posts") or []) for acc in batch)
    if new_count == 0:
        log("No new posts found; skipping merge, build, and git push.")
        return 0

    run_step([py, "scripts/merge_batch.py", str(BATCH_PATH)])
    run_step([py, "scripts/mirror_media.py"])
    run_step([py, "scripts/build.py"])
    run_step(["node", "--check", "site/app.js"])

    status = run_step(["git", "status", "--porcelain"])
    if not status.stdout.strip():
        log("Working tree clean after build; nothing to commit.")
        return 0

    today = datetime.now(CST).strftime("%Y-%m-%d")
    run_step(["git", "add", "data/", "site/"])
    run_step(["git", "commit", "-m", f"Daily social media sync ({today})"])
    run_step(["git", "push", "origin", "main"])
    log("=== Daily sync completed and pushed ===")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        log(f"ERROR: {exc}")
        raise SystemExit(1)
