#!/usr/bin/env python3
"""Merge a scraped batch JSON file into data/bloggers.json and data/posts.json."""

from __future__ import annotations

import base64
import json
import re
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

if __package__:
    from .build import RETENTION_DAYS
else:
    from build import RETENTION_DAYS

ROOT = Path(__file__).resolve().parent.parent
BLOGGERS_PATH = ROOT / "data" / "bloggers.json"
POSTS_PATH = ROOT / "data" / "posts.json"
CST = timezone(timedelta(hours=8))
NOW = datetime.now(CST)


def normalize_xhs_url(url: str) -> str:
    if not url:
        return url
    m = re.match(
        r"^https?://www\.xiaohongshu\.com/user/profile/[^/]+/([a-f0-9]+)(\?.*)?$",
        url.strip(),
    )
    if m:
        note_id, query = m.group(1), m.group(2) or ""
        query = re.sub(r"xsec_source=pc_user\b", "xsec_source=app_share", query)
        return f"https://www.xiaohongshu.com/explore/{note_id}{query}"
    return re.sub(r"xsec_source=pc_user\b", "xsec_source=app_share", url)


MONTH_MAP = {
    "jan": 1, "january": 1,
    "feb": 2, "february": 2,
    "mar": 3, "march": 3,
    "apr": 4, "april": 4,
    "may": 5,
    "jun": 6, "june": 6,
    "jul": 7, "july": 7,
    "aug": 8, "august": 8,
    "sep": 9, "sept": 9, "september": 9,
    "oct": 10, "october": 10,
    "nov": 11, "november": 11,
    "dec": 12, "december": 12,
}


def _year_for_month_day(mo: int, d: int, now: datetime) -> int:
    try:
        candidate = datetime(now.year, mo, d, 12, 0, tzinfo=CST)
    except ValueError:
        return now.year
    if candidate > now + timedelta(days=1):
        return now.year - 1
    return now.year


def normalize_time(raw: str, warn_context: str = "") -> str:
    if not raw:
        return ""
    s = raw.strip()
    if not s or s.lower() in ("null", "none", "n/a", "unknown"):
        return ""

    # Strip common Chinese prefixes like "编辑于 " / "发布于 "
    s = re.sub(r"^(?:编辑于|发布于|发表于)\s*", "", s).strip()
    # Strip trailing IP location / edited suffix (e.g. "04-17 北京", "12-28 上海 已编辑")
    s = re.sub(r"\s+已编辑$", "", s).strip()

    # Already ISO-ish
    if re.match(r"^\d{4}-\d{2}-\d{2}T", s):
        return s
    # "2026-12-26 19:24" or "2026-12-26 19:24:30" or "2026/12/26 19:24"
    m = re.match(r"^(\d{4})[-/](\d{1,2})[-/](\d{1,2})\s+(\d{1,2}):(\d{2})(?::(\d{2}))?", s)
    if m:
        y, mo, d, h, mi = map(int, m.groups()[:5])
        sec = int(m.group(6) or 0)
        return datetime(y, mo, d, h, mi, sec, tzinfo=CST).isoformat()
    # "26-12-28 09:12" (Weibo 2-digit year)
    m = re.match(r"^(\d{2})-(\d{1,2})-(\d{1,2})\s+(\d{1,2}):(\d{2})(?::(\d{2}))?", s)
    if m:
        y, mo, d, h, mi = map(int, m.groups()[:5])
        sec = int(m.group(6) or 0)
        return datetime(2000 + y, mo, d, h, mi, sec, tzinfo=CST).isoformat()
    # "2026-12-26" or "2026/12/26"
    m = re.match(r"^(\d{4})[-/](\d{1,2})[-/](\d{1,2})(?:\s|$)", s)
    if m:
        y, mo, d = map(int, m.groups())
        return datetime(y, mo, d, 12, 0, tzinfo=CST).isoformat()
    # "26-12-28" (Weibo 2-digit year date only)
    m = re.match(r"^(\d{2})-(\d{1,2})-(\d{1,2})(?:\s|$)", s)
    if m:
        y, mo, d = map(int, m.groups())
        return datetime(2000 + y, mo, d, 12, 0, tzinfo=CST).isoformat()
    # "4:05 · 2026年12月18日"
    m = re.match(r"^(\d{1,2}):(\d{2})\s*[·•]\s*(\d{4})年(\d{1,2})月(\d{1,2})日", s)
    if m:
        h, mi, y, mo, d = map(int, m.groups())
        return datetime(y, mo, d, h, mi, tzinfo=CST).isoformat()
    # "2026年12月22日 14:30" or "2026年12月22日"
    m = re.match(r"^(\d{4})年(\d{1,2})月(\d{1,2})日(?:\s+(\d{1,2}):(\d{2}))?", s)
    if m:
        y, mo, d = map(int, m.groups()[:3])
        h = int(m.group(4) or 12)
        mi = int(m.group(5) or 0)
        return datetime(y, mo, d, h, mi, tzinfo=CST).isoformat()
    # "12月25日 14:30" or "12月25日"
    m = re.match(r"^(\d{1,2})月(\d{1,2})日(?:\s+(\d{1,2}):(\d{2}))?", s)
    if m:
        mo, d = map(int, m.groups()[:2])
        h = int(m.group(3) or 12)
        mi = int(m.group(4) or 0)
        y = _year_for_month_day(mo, d, NOW)
        return datetime(y, mo, d, h, mi, tzinfo=CST).isoformat()
    # "12-18 09:12" or "12-18"
    m = re.match(r"^(\d{1,2})-(\d{1,2})(?:\s+(\d{1,2}):(\d{2}))?(?:\s|$)", s)
    if m:
        mo, d = map(int, m.groups()[:2])
        h = int(m.group(3) or 12)
        mi = int(m.group(4) or 0)
        y = _year_for_month_day(mo, d, NOW)
        return datetime(y, mo, d, h, mi, tzinfo=CST).isoformat()
    # "今天 09:15" / "昨天 18:20" / "前天 10:00"
    m = re.match(r"^(今天|昨天|前天)(?:\s+(\d{1,2}):(\d{2}))?", s)
    if m:
        offset = {"今天": 0, "昨天": 1, "前天": 2}[m.group(1)]
        target = NOW - timedelta(days=offset)
        h = int(m.group(2) or target.hour)
        mi = int(m.group(3) or target.minute)
        return datetime(target.year, target.month, target.day, h, mi, tzinfo=CST).isoformat()
    # "刚刚" / "N秒前"
    if s.startswith("刚刚") or re.match(r"^\d+\s*(?:秒|s)(?:前)?$", s, re.I):
        return NOW.replace(microsecond=0).isoformat()
    # "4小时" / "4小时前" / "4h"
    m = re.match(r"^(\d+)\s*(?:小时|h(?:ours?|rs?)?)(?:前|\s+ago)?", s, re.I)
    if m:
        return (NOW - timedelta(hours=int(m.group(1)))).replace(microsecond=0).isoformat()
    # "15分钟" / "15m"
    m = re.match(r"^(\d+)\s*(?:分钟|min(?:utes?|s?)?|m)(?:前|\s+ago)?$", s, re.I)
    if m:
        return (NOW - timedelta(minutes=int(m.group(1)))).replace(microsecond=0).isoformat()
    # "2天" / "2d"
    m = re.match(r"^(\d+)\s*(?:天|d(?:ays?)?)(?:前|\s+ago)?", s, re.I)
    if m:
        return (NOW - timedelta(days=int(m.group(1)))).replace(microsecond=0).isoformat()
    # English month names: "December 28, 2026" / "Dec 28"
    m = re.match(r"^([A-Za-z]+)\s+(\d{1,2})(?:,\s*(\d{4}))?", s)
    if m and m.group(1).lower() in MONTH_MAP:
        mo = MONTH_MAP[m.group(1).lower()]
        d = int(m.group(2))
        y = int(m.group(3)) if m.group(3) else _year_for_month_day(mo, d, NOW)
        return datetime(y, mo, d, 12, 0, tzinfo=CST).isoformat()

    ctx = f" ({warn_context})" if warn_context else ""
    print(f"[WARN] Unrecognized created_at{ctx}: {raw!r} — leaving empty instead of scraping time.", file=sys.stderr)
    return ""


def clean_ig_caption(text: str) -> str:
    if not text:
        return ""
    s = text.strip()
    m = re.match(
        r'^(?:Instagram\s*用户\s*.+?|\d[\d.,KkMm]*\s*likes?,\s*\d[\d.,KkMm]*\s*comments?\s*-\s*.+?)\s*[:：]\s*"([\s\S]*)"\.?\s*$',
        s,
    )
    if m:
        return m.group(1).strip()
    return s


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

            created_iso = normalize_time(str(raw_post.get("created_at") or ""), warn_context=pid)
            if not created_iso and existing and existing.get("created_at"):
                created_iso = existing["created_at"]
            if not created_iso and re.fullmatch(r"ig-[A-Za-z0-9_-]{11}", pid):
                # Instagram media IDs encode milliseconds since their custom epoch.
                media_id = int.from_bytes(base64.urlsafe_b64decode("A" + pid[3:]), "big")
                timestamp_ms = (media_id >> 23) + 1314220021721
                created_iso = datetime.fromtimestamp(timestamp_ms / 1000, CST).isoformat()
            try:
                created_dt = datetime.fromisoformat(created_iso.replace("Z", "+00:00"))
            except ValueError:
                print(f"[WARN] Skipping {pid} without publish time", file=sys.stderr)
                continue
            if created_dt.tzinfo is None:
                created_dt = created_dt.replace(tzinfo=CST)
            if created_dt < NOW - timedelta(days=RETENTION_DAYS):
                continue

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
                "text": clean_ig_caption(raw_post.get("text") or "") if platform == "instagram" else (raw_post.get("text") or ""),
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
            if raw_post.get("text_zh"):
                norm_post["text_zh"] = str(raw_post["text_zh"]).strip()
            if raw_post.get("quoted") and isinstance(raw_post["quoted"], dict):
                q = dict(raw_post["quoted"])
                existing_q_map = {}
                if existing and isinstance(existing.get("quoted"), dict):
                    for qm in existing["quoted"].get("images") or []:
                        if isinstance(qm, dict) and qm.get("url") and qm.get("local"):
                            existing_q_map[qm["url"]] = qm["local"]
                q_imgs_norm = []
                for q_img in q.get("images") or []:
                    if isinstance(q_img, str):
                        q_url = q_img
                        q_entry: dict[str, Any] = {"type": "image", "url": q_url}
                    elif isinstance(q_img, dict):
                        q_url = q_img.get("url") or ""
                        q_entry = dict(q_img)
                    else:
                        continue
                    if not q_url or q_url.startswith("blob:"):
                        continue
                    if q_url in existing_q_map and not q_entry.get("local"):
                        q_entry["local"] = existing_q_map[q_url]
                    q_imgs_norm.append(q_entry)
                q["images"] = q_imgs_norm
                if q.get("created_at"):
                    q_iso = normalize_time(str(q["created_at"]), warn_context=f"{pid}.quoted")
                    if q_iso:
                        q["created_at"] = q_iso
                q_text = (q.get("text") or "").strip()
                if q_text.endswith(("...", "…", "展开")):
                    print(f"[WARN] Post {pid} quoted.text may be truncated: {q_text[-30:]!r}", file=sys.stderr)
                norm_post["quoted"] = q
            if raw_post.get("link_card"):
                norm_post["link_card"] = raw_post["link_card"]
            if raw_post.get("link_cards"):
                norm_post["link_cards"] = raw_post["link_cards"]

            if platform == "instagram" and not media:
                print(f"[WARN] Instagram post {pid} has no media (check carousel Next button or og:image cover).", file=sys.stderr)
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
