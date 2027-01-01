#!/usr/bin/env python3
"""Zero-token end-to-end daily social media sync orchestrator.

Runs directly from the scheduled sidecar without spawning an LLM conversation:
1. Fetch new posts incrementally via Playwright (persistent Chrome profile).
2. Always check for expired posts, even when the batch is empty.
3. Merge batch -> mirror media -> rebuild site/feed -> syntax check -> git commit & push.
"""

from __future__ import annotations

import argparse
import json
import os
import random
import subprocess
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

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
    env = os.environ.copy()
    env["PYTHONUTF8"] = "1"
    env["PYTHONIOENCODING"] = "utf-8"
    proc = subprocess.run(
        cmd,
        cwd=str(ROOT),
        env=env,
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
    parser = argparse.ArgumentParser(description="Zero-token daily social media sync orchestrator.")
    parser.add_argument("--no-delay", action="store_true", help="Skip the random ±10m (0-1200s) startup delay.")
    parser.add_argument("--max-delay", type=int, default=1200, help="Max random startup delay in seconds (default: 1200).")
    args = parser.parse_args()

    if not args.no_delay and args.max_delay > 0:
        delay = random.randint(0, args.max_delay)
        run_at = (datetime.now(CST) + timedelta(seconds=delay)).strftime("%H:%M:%S")
        log(f"Scheduled wakeup: sleeping {delay}s (~{delay / 60:.1f}m), will start at {run_at}")
        time.sleep(delay)

    py = sys.executable
    log("=== Starting zero-token daily sync ===")

    run_step([py, "scripts/fetch_feeds.py", "--output", str(BATCH_PATH)])

    if not BATCH_PATH.exists():
        log("Batch file missing; exiting.")
        return 1

    batch = json.loads(BATCH_PATH.read_text(encoding="utf-8"))
    new_count = sum(len(acc.get("posts") or []) for acc in batch)
    if new_count:
        run_step([py, "scripts/merge_batch.py", str(BATCH_PATH)])
        run_step([py, "scripts/mirror_media.py"])
    BATCH_PATH.unlink()
    build = [py, "scripts/build.py"]
    if not new_count:
        build.append("--prune-only")
    run_step(build)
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
