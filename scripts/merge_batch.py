#!/usr/bin/env python3
"""Merge a scraped batch JSON file into data/bloggers.json and data/posts.json."""

from __future__ import annotations

import json
import re
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
BLOGGERS_PATH = ROOT / "data" / "bloggers.json"
POSTS_PATH = ROOT / "data" / "posts.json"
CST = timezone(timedelta(hours=8))
NOW = datetime.now(CST)
RETENTION_DAYS = 30


def normalize_xhs_url(url: str) -> str:
    if not url:
        return url
    m = re.match(
        r"^https?://www\.xiaohongshu\.com/user/profile/[^/]+/([a-f0-9]+)(\?.*)?$",
        url.strip(),
    )
    if m:
        note_id, query = m.group(1), m.group(2) or ""
        return f"https://www.xiaohongshu.com/explore/{note_id}{query}"
    return url


def normalize_time(raw: str) -> str:
    if not raw:
        return NOW.isoformat()
    s = raw.strip()
    # Already ISO-ish
    if re.match(r"^\d{4}-\d{2}-\d{2}T", s):
        return s
    # "2026-12-26"
    m = re.match(r"^(\d{4})-(\d{2})-(\d{2})$", s)
    if m:
        y, mo, d = map(int, m.groups())
        return datetime(y, mo, d, 12, 0, tzinfo=CST).isoformat()
    # "2026-12-26 19:24"
    m = re.match(r"^(\d{4})-(\d{2})-(\d{2})\s+(\d{1,2}):(\d{2})$", s)
    if m:
        y, mo, d, h, mi = map(int, m.groups())
        return datetime(y, mo, d, h, mi, tzinfo=CST).isoformat()
    # "4:05 · 2026年12月18日"
    m = re.match(r"^(\d{1,2}):(\d{2})\s*[·•]\s*(\d{4})年(\d{1,2})月(\d{1,2})日", s)
    if m:
        h, mi, y, mo, d = map(int, m.groups())
        return datetime(y, mo, d, h, mi, tzinfo=CST).isoformat()
    # "2026年12月22日"
    m = re.match(r"^(\d{4})年(\d{1,2})月(\d{1,2})日", s)
    if m:
        y, mo, d = map(int, m.groups())
        return datetime(y, mo, d, 12, 0, tzinfo=CST).isoformat()
    # "12月25日"
    m = re.match(r"^(\d{1,2})月(\d{1,2})日$", s)
    if m:
        mo, d = map(int, m.groups())
        return datetime(NOW.year, mo, d, 12, 0, tzinfo=CST).isoformat()
    # "12-18"
    m = re.match(r"^(\d{1,2})-(\d{1,2})$", s)
    if m:
        mo, d = map(int, m.groups())
        return datetime(NOW.year, mo, d, 12, 0, tzinfo=CST).isoformat()
    # "4小时" / "4小时前"
    m = re.match(r"^(\d+)\s*(?:小时|h)", s)
    if m:
        return (NOW - timedelta(hours=int(m.group(1)))).isoformat()
    # "15分钟" / "15m"
    m = re.match(r"^(\d+)\s*(?:分钟|m)", s)
    if m:
        return (NOW - timedelta(minutes=int(m.group(1)))).isoformat()
    # "2天" / "2d"
    m = re.match(r"^(\d+)\s*(?:天|d)", s)
    if m:
        return (NOW - timedelta(days=int(m.group(1)))).isoformat()
    return NOW.isoformat()


def merge_batch(batch_path: Path) -> None:
    batch: list[dict[str, Any]] = json.loads(batch_path.read_text(encoding="utf-8"))
    bloggers_cfg = json.loads(BLOGGERS_PATH.read_text(encoding="utf-8"))
    posts: list[dict[str, Any]] = json.loads(POSTS_PATH.read_text(encoding="utf-8"))

    blogger_index = {b["id"]: b for b in bloggers_cfg.get("bloggers", [])}
    post_index = {p["id"]: p for p in posts if not p.get("is_demo")}

    added = 0
    updated = 0

    for acc in batch:
        bid = acc["blogger_id"]
        platform = acc["platform"]
        display_name = acc.get("display_name") or bid
        handle = acc.get("handle") or ""
        if platform in ("x", "instagram") and handle and not handle.startswith("@"):
            handle = "@" + handle
        avatar_url = acc.get("avatar_url") or ""
        verified = bool(acc.get("verified", False))
        profile_url = acc.get("profile_url") or ""

        if bid in blogger_index:
            b = blogger_index[bid]
            b["name"] = display_name
            if handle:
                b["handle"] = handle
            if avatar_url:
                b["avatar"] = avatar_url
                b["avatar_url"] = avatar_url
            b["verified"] = verified
            if profile_url:
                b["profile_url"] = profile_url
        else:
            b = {
                "id": bid,
                "platform": platform,
                "name": display_name,
                "handle": handle,
                "profile_url": profile_url,
                "avatar": avatar_url,
                "avatar_url": avatar_url,
                "verified": verified,
                "enabled": True,
            }
            bloggers_cfg.setdefault("bloggers", []).append(b)
            blogger_index[bid] = b

        for raw_post in acc.get("posts") or []:
            pid = raw_post.get("id") or raw_post.get("url")
            if not pid:
                continue
            existing = post_index.get(pid)
            existing_media_map = {}
            if existing:
                for em in existing.get("media") or []:
                    if isinstance(em, dict) and em.get("url") and em.get("local"):
                        existing_media_map[em["url"]] = em["local"]

            media = []
            for img_url in raw_post.get("image_urls") or []:
                if not img_url or img_url.startswith("blob:"):
                    continue
                entry: dict[str, Any] = {"type": "image", "url": img_url, "alt": raw_post.get("title") or ""}
                if img_url in existing_media_map:
                    entry["local"] = existing_media_map[img_url]
                media.append(entry)

            created_iso = normalize_time(str(raw_post.get("created_at") or ""))
            try:
                created_dt = datetime.fromisoformat(created_iso.replace("Z", "+00:00"))
                if created_dt.tzinfo is None:
                    created_dt = created_dt.replace(tzinfo=CST)
                if created_dt < NOW - timedelta(days=RETENTION_DAYS):
                    continue
            except ValueError:
                pass

            norm_post: dict[str, Any] = {
                "id": pid,
                "platform": platform,
                "author": {
                    "id": bid,
                    "name": display_name,
                    "handle": handle,
                    "avatar": (existing or {}).get("author", {}).get("avatar_local") or avatar_url,
                    "avatar_url": avatar_url,
                    "profile_url": profile_url,
                    "verified": verified,
                },
                "created_at": created_iso,
                "source": raw_post.get("source") or "",
                "location": raw_post.get("location") or "",
                "title": raw_post.get("title") or "",
                "text": raw_post.get("text") or "",
                "tags": raw_post.get("tags") or [],
                "media": media,
                "url": normalize_xhs_url(raw_post.get("url") or profile_url) if platform == "xiaohongshu" else (raw_post.get("url") or profile_url),
                "metrics": {
                    "likes": int(raw_post.get("likes") or 0),
                    "comments": int(raw_post.get("comments") or 0),
                    "reposts": int(raw_post.get("reposts") or 0),
                    "bookmarks": int(raw_post.get("bookmarks") or 0),
                },
            }
            if existing and existing.get("author", {}).get("avatar_local"):
                norm_post["author"]["avatar_local"] = existing["author"]["avatar_local"]
            if raw_post.get("quoted"):
                norm_post["quoted"] = raw_post["quoted"]
            if raw_post.get("link_card"):
                norm_post["link_card"] = raw_post["link_card"]
            if raw_post.get("link_cards"):
                norm_post["link_cards"] = raw_post["link_cards"]

            if pid in post_index:
                updated += 1
            else:
                added += 1
            post_index[pid] = norm_post

    BLOGGERS_PATH.write_text(
        json.dumps(bloggers_cfg, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    POSTS_PATH.write_text(
        json.dumps(list(post_index.values()), ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    print(f"Merged {batch_path.name}: {added} added, {updated} updated, total {len(post_index)} posts.")


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("Usage: python scripts/merge_batch.py <batch.json>", file=sys.stderr)
        sys.exit(1)
    merge_batch(Path(sys.argv[1]))
