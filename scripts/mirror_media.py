#!/usr/bin/env python3
"""Mirror remote post images and avatars into site/assets/media/ to avoid hotlink/expiry issues."""

from __future__ import annotations

import hashlib
import json
import mimetypes
import re
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import urlparse
from urllib.request import Request, urlopen

CST = timezone(timedelta(hours=8))

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data"
POSTS_PATH = DATA_DIR / "posts.json"
MEDIA_ROOT = ROOT / "site" / "assets" / "media"

REFERER_MAP = {
    "weibo": "https://weibo.com/",
    "xiaohongshu": "https://www.xiaohongshu.com/",
    "instagram": "https://www.instagram.com/",
    "x": "https://x.com/",
}

USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/131.0.0.0 Safari/537.36"
)


def guess_extension(url: str, content_type: str | None) -> str:
    if content_type:
        ct = content_type.split(";")[0].strip().lower()
        ext_map = {
            "image/jpeg": ".jpg",
            "image/jpg": ".jpg",
            "image/png": ".png",
            "image/webp": ".webp",
            "image/gif": ".gif",
            "image/avif": ".avif",
        }
        if ct in ext_map:
            return ext_map[ct]
        guessed = mimetypes.guess_extension(ct)
        if guessed:
            return guessed

    path = urlparse(url).path.lower()
    for ext in (".jpg", ".jpeg", ".png", ".webp", ".gif", ".avif"):
        if path.endswith(ext):
            return ".jpg" if ext == ".jpeg" else ext
    return ".jpg"


def download_image(url: str, platform: str, subdir: str) -> str | None:
    target_dir = MEDIA_ROOT / platform / subdir
    target_dir.mkdir(parents=True, exist_ok=True)
    digest = hashlib.sha256(url.encode("utf-8")).hexdigest()[:16]

    # Reuse if already downloaded with any common extension
    for existing in target_dir.glob(f"{digest}.*"):
        if existing.stat().st_size > 0:
            return existing.relative_to(ROOT / "site").as_posix()

    headers = {
        "User-Agent": USER_AGENT,
        "Accept": "image/avif,image/webp,image/apng,image/*,*/*;q=0.8",
    }
    referer = REFERER_MAP.get(platform)
    if referer:
        headers["Referer"] = referer

    req = Request(url, headers=headers)
    try:
        with urlopen(req, timeout=20) as resp:
            data = resp.read()
            if platform == "weibo" and subdir == "images" and not data.startswith(
                (b"\xff\xd8", b"GIF8", b"\x89PNG", b"RIFF")
            ):
                return None
            if not data:
                return None
            ext = guess_extension(url, resp.headers.get("Content-Type"))
            out_path = target_dir / f"{digest}{ext}"
            out_path.write_bytes(data)
            return out_path.relative_to(ROOT / "site").as_posix()
    except (HTTPError, URLError, TimeoutError, OSError) as exc:
        print(f"  [WARN] Failed to download {url}: {exc}", file=sys.stderr)
        return None


def enrich_x_posts(posts: list[dict[str, Any]]) -> int:
    """Backfill missing media, quoted tweet, or created_at for recent X posts via api.fxtwitter.com."""
    cutoff = datetime.now(timezone.utc) - timedelta(days=3)
    enriched = 0
    for post in posts:
        if post.get("platform") != "x":
            continue
        url = post.get("url") or ""
        m = re.match(r"^https?://(?:x|twitter)\.com/([^/]+)/status/(\d+)", url)
        if not m:
            continue
        has_media = bool(post.get("media"))
        has_time = bool(post.get("created_at"))
        has_quoted = bool(post.get("quoted"))
        has_lang = (not post.get("text_zh") or bool(post.get("source_lang"))) and (
            not isinstance(post.get("quoted"), dict)
            or not post["quoted"].get("text_zh")
            or bool(post["quoted"].get("source_lang"))
        )
        card = post.get("link_card") or {}
        if has_media and has_time and has_quoted and has_lang and not (card and not card.get("url")):
            continue

        # Only query recent posts (<= 3 days) or posts missing created_at
        is_recent = not has_time
        if has_time:
            try:
                dt = datetime.fromisoformat(str(post["created_at"]).replace("Z", "+00:00"))
                if dt.tzinfo is None:
                    dt = dt.replace(tzinfo=CST)
                is_recent = dt >= cutoff
            except ValueError:
                is_recent = True
        if not is_recent:
            continue

        user, status_id = m.group(1), m.group(2)
        api_url = f"https://api.fxtwitter.com/{user}/status/{status_id}"
        req = Request(api_url, headers={"User-Agent": USER_AGENT, "Accept": "application/json"})
        try:
            with urlopen(req, timeout=10) as resp:
                data = json.loads(resp.read().decode("utf-8"))
        except (HTTPError, URLError, TimeoutError, OSError, json.JSONDecodeError) as exc:
            print(f"  [WARN] fxtwitter lookup failed for {post.get('id')}: {exc}", file=sys.stderr)
            continue

        tweet = data.get("tweet")
        if not isinstance(tweet, dict):
            continue

        changed = False
        body = (tweet.get("text") or "").strip()
        if card and not card.get("url"):
            urls = re.findall(r"https?://[^\s]+", body)
            if len(urls) == 1:
                card["url"] = urls[0]
                changed = True
        if body and not (post.get("text") or card or has_media or has_quoted):
            post["text"] = body
            changed = True
        if not has_time and tweet.get("created_timestamp"):
            post["created_at"] = datetime.fromtimestamp(
                int(tweet["created_timestamp"]), tz=CST
            ).isoformat()
            changed = True

        if not has_media:
            media_obj = tweet.get("media") or {}
            new_media: list[dict[str, Any]] = []
            for photo in media_obj.get("photos") or []:
                if isinstance(photo, dict) and photo.get("url"):
                    new_media.append({
                        "type": "image",
                        "url": photo["url"],
                        "alt": photo.get("altText") or post.get("title") or "",
                    })
            for video in media_obj.get("videos") or []:
                if isinstance(video, dict) and video.get("thumbnail_url"):
                    new_media.append({
                        "type": "image",
                        "url": video["thumbnail_url"],
                        "alt": "视频封面",
                    })
            if new_media:
                post["media"] = new_media
                changed = True

        if post.get("text_zh") and not post.get("source_lang") and tweet.get("lang"):
            post["source_lang"] = str(tweet["lang"]).strip().lower()
            changed = True

        if isinstance(post.get("quoted"), dict) and post["quoted"].get("text_zh") and not post["quoted"].get("source_lang"):
            qt_obj = tweet.get("quote") or {}
            if isinstance(qt_obj, dict) and qt_obj.get("lang"):
                post["quoted"]["source_lang"] = str(qt_obj["lang"]).strip().lower()
                changed = True

        if not has_quoted and isinstance(tweet.get("quote"), dict):
            qt = tweet["quote"]
            q_author = qt.get("author") or {}
            q_entry: dict[str, Any] = {
                "author_name": q_author.get("name") or "",
                "author_handle": f"@{q_author['screen_name']}" if q_author.get("screen_name") else "",
                "url": qt.get("url") or "",
                "text": qt.get("text") or "",
            }
            if qt.get("lang"):
                q_entry["source_lang"] = str(qt["lang"]).strip().lower()
            if qt.get("created_timestamp"):
                q_entry["created_at"] = datetime.fromtimestamp(
                    int(qt["created_timestamp"]), tz=CST
                ).isoformat()
            q_imgs = []
            q_media = qt.get("media") or {}
            for photo in q_media.get("photos") or []:
                if isinstance(photo, dict) and photo.get("url"):
                    q_imgs.append({"type": "image", "url": photo["url"]})
            for video in q_media.get("videos") or []:
                if isinstance(video, dict) and video.get("thumbnail_url"):
                    q_imgs.append({"type": "image", "url": video["thumbnail_url"]})
            if q_imgs:
                q_entry["images"] = q_imgs
            if q_entry["text"] or q_imgs or q_entry["url"]:
                post["quoted"] = q_entry
                changed = True
                # If outer tweet has no own media in fxtwitter, remove any leaked quoted images from post["media"]
                if not (tweet.get("media") or {}).get("photos") and not (tweet.get("media") or {}).get("videos") and post.get("media"):
                    q_bases = {qi["url"].split("?")[0] for qi in q_imgs if qi.get("url")}
                    cleaned = [
                        m_item for m_item in post["media"]
                        if (m_item.get("url") if isinstance(m_item, dict) else m_item).split("?")[0] not in q_bases
                    ]
                    if len(cleaned) != len(post["media"]):
                        post["media"] = cleaned

        if changed:
            enriched += 1

    return enriched


def jpeg_size(path: Path) -> tuple[int, int]:
    """Read the JPEG frame header without decoding the image."""
    with path.open("rb") as stream:
        if stream.read(2) != b"\xff\xd8":
            return 0, 0
        while stream.read(1) == b"\xff":
            marker = stream.read(1)
            while marker == b"\xff":
                marker = stream.read(1)
            size = int.from_bytes(stream.read(2), "big")
            if size < 2 or marker in (b"\xda", b"\xd9"):
                break
            if marker in (b"\xc0", b"\xc1", b"\xc2"):
                frame = stream.read(5)
                if len(frame) == 5:
                    return int.from_bytes(frame[3:5], "big"), int.from_bytes(frame[1:3], "big")
                break
            stream.seek(size - 2, 1)
    return 0, 0


def upgrade_weibo_image(item: dict[str, Any]) -> bool:
    """Keep a small grid preview and prefer a larger landscape JPEG when available."""
    url = item.get("url") or ""
    if not re.match(r"^https?://wx\d+\.sinaimg\.cn/", url, re.I):
        return False
    preferred = re.sub(r"/(?:orj360|orj480|thumb150|bmiddle)/", "/mw690/", url, count=1)
    if "/mw690/" not in preferred:
        return False
    site = ROOT / "site"
    local = item.get("local")
    downloaded = False
    if preferred != url or not local or not (site / local).is_file():
        local = download_image(preferred, "weibo", "images")
        if not local:
            return False
        item.update(url=preferred, local=local)
        downloaded = True

    width, height = jpeg_size(site / local)
    # A smaller source already fits in mw690 without downscaling.
    if width < 690 or not width > height > 0:
        return downloaded
    high_url = preferred.replace("/mw690/", "/mw2000/", 1)
    high = download_image(high_url, "weibo", "images")
    if high:
        w, h = jpeg_size(site / high)
        if w > width and h >= height and abs(w * height - h * width) <= w * height * 0.02:
            item.update(url=high_url, local=high, preview_local=local)
            return True
    return downloaded


def mirror_posts() -> None:
    if not POSTS_PATH.exists():
        print("No data/posts.json found.")
        return

    posts: list[dict[str, Any]] = json.loads(POSTS_PATH.read_text(encoding="utf-8"))
    x_enriched = enrich_x_posts(posts)
    if x_enriched:
        print(f"Enriched {x_enriched} X post(s) via fxtwitter.")
    downloaded = 0
    failed = 0
    skipped = 0

    for post in posts:
        platform = post.get("platform", "other")

        # Mirror author avatar
        author = post.get("author") or {}
        avatar_url = author.get("avatar_url") or author.get("avatar") or ""
        if avatar_url.startswith(("http://", "https://")):
            local_existing = author.get("avatar_local") or ""
            if local_existing and (ROOT / "site" / local_existing).exists():
                skipped += 1
            else:
                local_path = download_image(avatar_url, platform, "avatars")
                if local_path:
                    author["avatar_url"] = avatar_url
                    author["avatar_local"] = local_path
                    author["avatar"] = local_path
                    downloaded += 1
                else:
                    failed += 1

        card = post.get("link_card") or {}
        thumb = card.get("thumbnail") or ""
        if platform == "x" and thumb.startswith("https://pbs.twimg.com/card_img/") and not card.get("thumbnail_local"):
            local = download_image(thumb, platform, "images")
            if local:
                card["thumbnail_local"] = local

        # Mirror post media
        media_list = post.get("media") or []
        for idx, item in enumerate(media_list):
            if isinstance(item, str):
                item = {"type": "image", "url": item}
                media_list[idx] = item
            if item.get("type", "image") != "image":
                continue
            remote_url = item.get("url") or ""
            if not remote_url.startswith(("http://", "https://")):
                continue
            if platform == "weibo" and upgrade_weibo_image(item):
                downloaded += 1
                continue
            local_existing = item.get("local") or ""
            if local_existing and (ROOT / "site" / local_existing).exists():
                skipped += 1
                continue
            local_path = download_image(remote_url, platform, "images")
            if local_path:
                item["local"] = local_path
                downloaded += 1
            else:
                failed += 1

        # Mirror quoted post images (e.g. Weibo repost original images / video cover)
        quoted = post.get("quoted")
        if isinstance(quoted, dict):
            q_imgs = quoted.get("images") or []
            for idx, q_item in enumerate(q_imgs):
                if isinstance(q_item, str):
                    q_item = {"type": "image", "url": q_item}
                    q_imgs[idx] = q_item
                if not isinstance(q_item, dict):
                    continue
                remote_url = q_item.get("url") or ""
                if not remote_url.startswith(("http://", "https://")):
                    continue
                if platform == "weibo" and upgrade_weibo_image(q_item):
                    downloaded += 1
                    continue
                local_existing = q_item.get("local") or ""
                if local_existing and (ROOT / "site" / local_existing).exists():
                    skipped += 1
                    continue
                local_path = download_image(remote_url, platform, "images")
                if local_path:
                    q_item["local"] = local_path
                    downloaded += 1
                else:
                    failed += 1

    POSTS_PATH.write_text(
        json.dumps(posts, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    print(f"Mirror complete: {downloaded} downloaded, {skipped} skipped, {failed} failed.")


if __name__ == "__main__":
    mirror_posts()
