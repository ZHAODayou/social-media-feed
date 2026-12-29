#!/usr/bin/env python3
"""Mirror remote post images and avatars into site/assets/media/ to avoid hotlink/expiry issues."""

from __future__ import annotations

import hashlib
import json
import mimetypes
import sys
from pathlib import Path
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import urlparse
from urllib.request import Request, urlopen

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
            if not data:
                return None
            ext = guess_extension(url, resp.headers.get("Content-Type"))
            out_path = target_dir / f"{digest}{ext}"
            out_path.write_bytes(data)
            return out_path.relative_to(ROOT / "site").as_posix()
    except (HTTPError, URLError, TimeoutError, OSError) as exc:
        print(f"  [WARN] Failed to download {url}: {exc}", file=sys.stderr)
        return None


def mirror_posts() -> None:
    if not POSTS_PATH.exists():
        print("No data/posts.json found.")
        return

    posts: list[dict[str, Any]] = json.loads(POSTS_PATH.read_text(encoding="utf-8"))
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
