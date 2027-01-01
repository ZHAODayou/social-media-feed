#!/usr/bin/env python3
"""Build static aggregator data bundle (site/data.js) and RSS 2.0 feed (site/feed.xml)."""

from __future__ import annotations

import html
import json
from datetime import datetime, timedelta, timezone
from email.utils import format_datetime
from pathlib import Path
from typing import Any
from urllib.parse import urljoin
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data"
SITE_DIR = ROOT / "site"

PLATFORM_LABELS = {
    "weibo": "微博",
    "xiaohongshu": "小红书",
    "instagram": "Instagram",
    "x": "X",
}


def parse_iso_dt(value: str) -> datetime | None:
    if not value:
        return None
    try:
        dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt
    except ValueError:
        return None


def load_json(path: Path, default: Any) -> Any:
    if not path.exists():
        return default
    return json.loads(path.read_text(encoding="utf-8"))


def build_rss_html(post: dict[str, Any], base_url: str) -> str:
    parts: list[str] = []
    title = (post.get("title") or "").strip()
    text = (post.get("text") or "").strip()
    text_zh = (post.get("text_zh") or "").strip()
    if title:
        parts.append(f"<h3>{html.escape(title)}</h3>")
    if text_zh and text_zh != text:
        body_zh = html.escape(text_zh).replace("\n", "<br>")
        parts.append(f"<p>{body_zh}</p>")
    if text:
        body = html.escape(text).replace("\n", "<br>")
        if text_zh and text_zh != text:
            parts.append(f'<p style="color:#666;font-size:0.92em;">{body}</p>')
        else:
            parts.append(f"<p>{body}</p>")

    media = post.get("media") or []
    for item in media:
        if isinstance(item, str):
            src = item
            alt = ""
            mtype = "image"
        else:
            src = item.get("local") or item.get("url") or ""
            alt = item.get("alt") or ""
            mtype = item.get("type") or "image"
        if not src:
            continue
        if not src.startswith(("http://", "https://")) and base_url and "<YOUR_" not in base_url:
            src = urljoin(base_url.rstrip("/") + "/", src.lstrip("./"))
        if mtype == "video":
            parts.append(f'<p><a href="{html.escape(src)}">查看视频</a></p>')
        else:
            parts.append(
                f'<p><img src="{html.escape(src)}" alt="{html.escape(alt)}" style="max-width:100%;border-radius:8px;" /></p>'
            )

    quoted = post.get("quoted")
    if isinstance(quoted, dict) and (quoted.get("text") or quoted.get("text_zh")):
        q_name = html.escape(quoted.get("author_name") or "")
        q_handle = html.escape(quoted.get("author_handle") or "")
        q_zh = (quoted.get("text_zh") or "").strip()
        q_orig = (quoted.get("text") or "").strip()
        q_body = html.escape(q_zh or q_orig).replace("\n", "<br>")
        q_imgs_html = []
        for q_item in quoted.get("images") or []:
            q_src = q_item if isinstance(q_item, str) else (q_item.get("local") or q_item.get("url") or "")
            if not q_src:
                continue
            if not q_src.startswith(("http://", "https://")) and base_url and "<YOUR_" not in base_url:
                q_src = urljoin(base_url.rstrip("/") + "/", q_src.lstrip("./"))
            q_imgs_html.append(
                f'<p><img src="{html.escape(q_src)}" alt="" style="max-width:100%;border-radius:8px;" /></p>'
            )
        parts.append(
            f'<blockquote style="border-left:3px solid #ccc;padding-left:10px;color:#555;">'
            f"<strong>{q_name}</strong> {q_handle}<br>{q_body}{''.join(q_imgs_html)}</blockquote>"
        )

    card = post.get("link_card") or {}
    if post.get("platform") == "x" and card:
        href = card.get("url") or post.get("url") or ""
        if href.startswith(("https://", "http://")):
            parts.append(f'<p><a href="{html.escape(href)}">{html.escape(card.get("title") or href)}</a></p>')
        if card.get("summary"):
            parts.append(f'<p>{html.escape(card["summary"])}</p>')
    origin = post.get("url") or ""
    if origin:
        platform = PLATFORM_LABELS.get(post.get("platform", ""), post.get("platform", ""))
        parts.append(
            f'<p><a href="{html.escape(origin)}">查看{html.escape(platform)}原帖 →</a></p>'
        )
    return "\n".join(parts)


def generate_rss(site_cfg: dict[str, Any], posts: list[dict[str, Any]]) -> str:
    base_url = (site_cfg.get("base_url") or "").rstrip("/")
    link_url = base_url if base_url and "<YOUR_" not in base_url else "https://example.com"

    ET.register_namespace("content", "http://purl.org/rss/1.0/modules/content/")
    ET.register_namespace("atom", "http://www.w3.org/2005/Atom")

    rss = ET.Element("rss", {"version": "2.0"})
    channel = ET.SubElement(rss, "channel")

    ET.SubElement(channel, "title").text = site_cfg.get("title", "多平台博主订阅聚合")
    ET.SubElement(channel, "link").text = link_url
    ET.SubElement(channel, "description").text = site_cfg.get(
        "description", "聚合微博、小红书、Instagram、X 关注博主的最新帖子。"
    )
    ET.SubElement(channel, "language").text = "zh-CN"
    ET.SubElement(channel, "lastBuildDate").text = format_datetime(datetime.now(timezone.utc))

    if base_url and "<YOUR_" not in base_url:
        ET.SubElement(
            channel,
            "{http://www.w3.org/2005/Atom}link",
            {
                "href": f"{base_url}/feed.xml",
                "rel": "self",
                "type": "application/rss+xml",
            },
        )

    for post in posts:
        item = ET.SubElement(channel, "item")
        platform = PLATFORM_LABELS.get(post.get("platform", ""), post.get("platform", ""))
        author_name = (post.get("author") or {}).get("name") or "未知博主"
        raw_title = (post.get("title") or "").strip()
        if post.get("platform") == "x" and not post.get("text"):
            raw_title = raw_title or (post.get("link_card") or {}).get("title", "")
        if not raw_title:
            first_line = ((post.get("text") or "").strip().splitlines() or ["新帖子"])[0]
            raw_title = first_line[:60] + ("…" if len(first_line) > 60 else "")

        ET.SubElement(item, "title").text = f"[{platform}] {author_name}: {raw_title}"
        post_url = post.get("url") or link_url
        ET.SubElement(item, "link").text = post_url

        guid = ET.SubElement(item, "guid", {"isPermaLink": "false"})
        guid.text = str(post.get("id") or post_url)

        ET.SubElement(item, "author").text = f"{author_name} ({platform})"
        ET.SubElement(item, "category").text = platform
        pub_dt = parse_iso_dt(post.get("created_at", ""))
        if pub_dt is not None:
            ET.SubElement(item, "pubDate").text = format_datetime(pub_dt)

        content_html = build_rss_html(post, base_url)
        ET.SubElement(item, "description").text = content_html
        ET.SubElement(item, "{http://purl.org/rss/1.0/modules/content/}encoded").text = content_html

    ET.indent(rss, space="  ")
    return '<?xml version="1.0" encoding="UTF-8"?>\n' + ET.tostring(rss, encoding="unicode") + "\n"


RETENTION_DAYS = 30


def update_seen_ids(pruned: list[dict[str, Any]], max_per_blogger: int = 20) -> None:
    if not pruned:
        return
    seen_path = DATA_DIR / "seen_ids.json"
    seen: dict[str, list[str]] = load_json(seen_path, {})
    for p in pruned:
        bid = (p.get("author") or {}).get("id")
        pid = p.get("id")
        if not bid or not pid:
            continue
        lst = seen.setdefault(bid, [])
        if pid not in lst:
            lst.insert(0, pid)
        seen[bid] = lst[:max_per_blogger]
    seen_path.write_text(json.dumps(seen, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def prune_old_posts_and_media(
    posts: list[dict[str, Any]], bloggers: list[dict[str, Any]], retention_days: int = RETENTION_DAYS
) -> tuple[list[dict[str, Any]], int, int]:
    cutoff = datetime.now(timezone.utc) - timedelta(days=retention_days)
    kept: list[dict[str, Any]] = []
    pruned: list[dict[str, Any]] = []
    for p in posts:
        dt = parse_iso_dt(p.get("created_at", ""))
        if dt is None or dt >= cutoff:
            kept.append(p)
        else:
            pruned.append(p)
    pruned_posts = len(pruned)
    update_seen_ids(pruned)

    # Collect still-referenced local media paths (relative to SITE_DIR)
    referenced: set[Path] = set()
    for b in bloggers:
        for key in ("avatar", "avatar_local"):
            val = b.get(key) or ""
            if val.startswith("assets/media/"):
                referenced.add((SITE_DIR / val).resolve())
    for p in kept:
        thumb = (p.get("link_card") or {}).get("thumbnail_local") or ""
        if thumb.startswith("assets/media/"):
            referenced.add((SITE_DIR / thumb).resolve())
        a = p.get("author") or {}
        for key in ("avatar", "avatar_local"):
            val = a.get(key) or ""
            if val.startswith("assets/media/"):
                referenced.add((SITE_DIR / val).resolve())
        for item in p.get("media") or []:
            if isinstance(item, dict):
                val = item.get("local") or ""
                if val.startswith("assets/media/"):
                    referenced.add((SITE_DIR / val).resolve())
        quoted = p.get("quoted")
        if isinstance(quoted, dict):
            for item in quoted.get("images") or []:
                if isinstance(item, dict):
                    val = item.get("local") or ""
                    if val.startswith("assets/media/"):
                        referenced.add((SITE_DIR / val).resolve())

    pruned_media = 0
    media_root = SITE_DIR / "assets" / "media"
    if media_root.exists():
        for img_dir in media_root.glob("*/images"):
            if not img_dir.is_dir():
                continue
            for f in img_dir.iterdir():
                if f.is_file() and f.resolve() not in referenced:
                    f.unlink()
                    pruned_media += 1

    return kept, pruned_posts, pruned_media


def main() -> None:
    SITE_DIR.mkdir(parents=True, exist_ok=True)
    bloggers_cfg = load_json(DATA_DIR / "bloggers.json", {"site": {}, "bloggers": []})
    posts = load_json(DATA_DIR / "posts.json", [])

    posts, pruned_posts, pruned_media = prune_old_posts_and_media(
        posts, bloggers_cfg.get("bloggers", [])
    )
    if pruned_posts > 0:
        (DATA_DIR / "posts.json").write_text(
            json.dumps(posts, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        print(f"Pruned {pruned_posts} posts older than {RETENTION_DAYS} days (removed {pruned_media} orphaned media files)")

    # Sort newest first; posts without original publish time sort to the bottom
    epoch_min = datetime.min.replace(tzinfo=timezone.utc)
    posts_sorted = sorted(
        posts,
        key=lambda p: parse_iso_dt(p.get("created_at", "")) or epoch_min,
        reverse=True,
    )

    payload = {
        "generated_at": datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds"),
        "site": bloggers_cfg.get("site", {}),
        "bloggers": bloggers_cfg.get("bloggers", []),
        "posts": posts_sorted,
    }

    data_js_path = SITE_DIR / "data.js"
    data_js_content = (
        "// Auto-generated by scripts/build.py — do not edit manually.\n"
        f"window.__FEED_DATA__ = {json.dumps(payload, ensure_ascii=False, indent=2)};\n"
    )
    data_js_path.write_text(data_js_content, encoding="utf-8")

    feed_xml_path = SITE_DIR / "feed.xml"
    feed_xml_path.write_text(
        generate_rss(bloggers_cfg.get("site", {}), posts_sorted),
        encoding="utf-8",
    )

    print(f"Built {data_js_path.relative_to(ROOT)} ({len(posts_sorted)} posts)")
    print(f"Built {feed_xml_path.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
