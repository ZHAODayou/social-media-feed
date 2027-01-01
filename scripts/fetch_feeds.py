#!/usr/bin/env python3
"""Incremental Playwright scraper for Weibo, Xiaohongshu, Instagram, and X.

Uses a persistent Chromium profile so login sessions survive across runs and
background scheduled automations can run without an open Antigravity Hub window.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, unquote, urlparse

from playwright.sync_api import BrowserContext, Page, TimeoutError as PlaywrightTimeout, sync_playwright

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data"
BLOGGERS_PATH = DATA_DIR / "bloggers.json"
POSTS_PATH = DATA_DIR / "posts.json"
SEEN_PATH = DATA_DIR / "seen_ids.json"
DEFAULT_PROFILE_DIR = Path.home() / ".social_media_playwright_profile"
MAX_POSTS_PER_CREATOR = 15


def load_known_ids() -> tuple[list[dict[str, Any]], dict[str, set[str]]]:
    bloggers = json.loads(BLOGGERS_PATH.read_text(encoding="utf-8")).get("bloggers", [])
    posts = json.loads(POSTS_PATH.read_text(encoding="utf-8")) if POSTS_PATH.exists() else []
    seen = json.loads(SEEN_PATH.read_text(encoding="utf-8")) if SEEN_PATH.exists() else {}

    known: dict[str, set[str]] = {}
    for p in posts:
        aid = (p.get("author") or {}).get("id")
        pid = p.get("id")
        if aid and pid:
            known.setdefault(aid, set()).add(pid)
    for aid, pids in seen.items():
        for pid in pids:
            known.setdefault(aid, set()).add(pid)
    return bloggers, known


def is_login_or_captcha(url: str, title: str = "", body_hint: str = "") -> bool:
    u = url.lower()
    t = (title or "").lower()
    if any(k in u for k in ("passport.weibo.com", "/accounts/login", "/i/flow/login", "/login")):
        return True
    if any(k in t for k in ("captcha", "verify", "安全验证", "人机验证")):
        return True
    return False


def xhs_metadata(note: dict[str, Any], date_label: str) -> tuple[str, str]:
    # The visible date can be an edit time. Prefer the original publication timestamp.
    location = (note.get("ipLocation") or "").strip()
    label = date_label.strip()
    match = re.fullmatch(
        r"((?:编辑于\s*|发布于\s*)?(?:刚刚|\d+\s*(?:秒|分钟|小时|天)前|"
        r"(?:今天|昨天|前天|(?:\d{4}-)?\d{1,2}-\d{1,2})(?:\s+\d{1,2}:\d{2})?))"
        r"\s+([^\s\d:]+)", label
    )
    if match:
        label, region = match.groups()
        if not location and region != "已编辑":
            location = region
    stamp = note.get("time")
    if str(stamp).isdigit() and len(str(stamp)) in (10, 13):
        seconds = int(stamp) // (1000 if len(str(stamp)) == 13 else 1)
        label = datetime.fromtimestamp(seconds, timezone(timedelta(hours=8))).isoformat()
    elif label.startswith("编辑于"):
        label = ""
    return label, location


def scrape_weibo_creator(page: Page, blogger: dict[str, Any], known: set[str]) -> tuple[list[dict[str, Any]], str | None]:
    profile_url = blogger["profile_url"]
    uid_match = re.search(r"/u/(\d+)", profile_url)
    uid = uid_match.group(1) if uid_match else ""

    page.goto(profile_url, wait_until="domcontentloaded", timeout=30000)
    page.wait_for_timeout(2500)
    if is_login_or_captcha(page.url, page.title()):
        return [], f"Blocked/login required at {page.url}"

    # Find top post links matching /<uid>/<mid> (scroll if needed to load >2 posts)
    candidates: list[tuple[str, str]] = []
    seen_mids: set[str] = set()
    hit_known = False

    for _scroll in range(4):
        cards = page.locator("article, div[class*='Feed_body'], div[class*='wbpro-scroller-item']")
        card_count = cards.count()
        for i in range(min(card_count, 30)):
            card = cards.nth(i)
            card_text = (card.text_content() or "")
            if "置顶" in card_text[:60]:
                continue
            links = card.locator(f"a[href*='/{uid}/']" if uid else "a[href*='weibo.com/']")
            for j in range(links.count()):
                href = links.nth(j).get_attribute("href") or ""
                m = re.search(r"(?:weibo\.com)?/(\d+)/([A-Za-z0-9]{6,})(?:\?|$)", href)
                if not m:
                    continue
                post_uid, mid = m.group(1), m.group(2)
                if mid in seen_mids:
                    continue
                seen_mids.add(mid)
                pid = f"weibo-{mid}"
                if pid in known:
                    hit_known = True
                    break
                full_url = f"https://weibo.com/{post_uid}/{mid}"
                candidates.append((pid, full_url))
                break
            if hit_known or len(candidates) >= MAX_POSTS_PER_CREATOR:
                break
        if hit_known or len(candidates) >= MAX_POSTS_PER_CREATOR:
            break
        page.mouse.wheel(0, 2200)
        page.wait_for_timeout(1200)

    # Fallback: scan all links on page if card selector missed
    if not candidates and not seen_mids:
        all_links = page.locator(f"a[href*='/{uid}/']" if uid else "a[href*='weibo.com/']")
        for j in range(min(all_links.count(), 80)):
            href = all_links.nth(j).get_attribute("href") or ""
            m = re.search(r"(?:weibo\.com)?/(\d+)/([A-Za-z0-9]{6,})(?:\?|$)", href)
            if not m:
                continue
            post_uid, mid = m.group(1), m.group(2)
            if mid in seen_mids:
                continue
            seen_mids.add(mid)
            pid = f"weibo-{mid}"
            if pid in known:
                break
            full_url = f"https://weibo.com/{post_uid}/{mid}"
            candidates.append((pid, full_url))
            if len(candidates) >= MAX_POSTS_PER_CREATOR:
                break

    new_posts: list[dict[str, Any]] = []
    for pid, post_url in candidates:
        if pid in known:
            continue
        page.goto(post_url, wait_until="domcontentloaded", timeout=30000)
        page.wait_for_timeout(2000)
        if is_login_or_captcha(page.url, page.title()):
            return new_posts, f"Blocked/login required at {page.url}"

        # Expand truncated text if button exists
        expand_btns = page.locator("span:has-text('展开'), a:has-text('展开')")
        for k in range(min(expand_btns.count(), 3)):
            try:
                if expand_btns.nth(k).is_visible():
                    expand_btns.nth(k).click(timeout=1500)
                    page.wait_for_timeout(500)
            except Exception:
                pass

        # Timestamp from permalink or head-info time link
        created_at = ""
        time_el = page.locator("a[class*='head-info_time'], a[href*='/" + pid.replace("weibo-", "") + "']").first
        if time_el.count() > 0:
            created_at = (time_el.get_attribute("title") or time_el.text_content() or "").strip()

        # Capture the outer post's region before following any repost links.
        region = page.locator('[title^="发布于"][class*="_ip_"]').first
        location = (region.get_attribute("title") or "").removeprefix("发布于").strip() if region.count() else ""

        # Main text (strictly scoped to text element, never the outer container with video player)
        text = ""
        text_el = page.locator("div[class*='wbpro-feed-ogText'], div[class*='detail_wbtext']").first
        if text_el.count() > 0:
            text = (text_el.inner_text() or "").strip()

        # Images & video poster (strictly scoped to wbpro-feed-content, excluding retweet/sidebar/avatars/icons)
        image_urls: list[str] = []
        feed_content = page.locator("div[class*='wbpro-feed-content']").first
        imgs = (feed_content if feed_content.count() > 0 else page).locator("img[src*='sinaimg.cn']")
        for k in range(imgs.count()):
            img_el = imgs.nth(k)
            try:
                if img_el.locator("xpath=ancestor::div[contains(@class, 'retweet')]").count() > 0:
                    continue
            except Exception:
                pass
            src = img_el.get_attribute("src") or ""
            if not src or any(x in src for x in ("face", "emoticon", "timeline_card_small", "crop.", "/50/", "/180/")):
                continue
            if "orj360" in src or "mw690" in src or "mw2000" in src or "wx" in src:
                if src not in image_urls:
                    image_urls.append(src)

        # External link card (sinaurl?u=...)
        link_card = None
        ext_links = page.locator("a[href*='sinaurl?u='], a[href*='t.cn/']")
        for k in range(ext_links.count()):
            href = ext_links.nth(k).get_attribute("href") or ""
            if "sinaurl?u=" in href:
                qs = parse_qs(urlparse(href).query)
                target = unquote((qs.get("u") or [""])[0])
                if target:
                    link_card = {
                        "title": (ext_links.nth(k).text_content() or target).strip(),
                        "summary": "",
                        "url": target,
                        "domain": urlparse(target).netloc,
                    }
                    break

        # Repost / quoted post extraction
        quoted = None
        rt_box = page.locator("div[class*='retweet']").first
        if rt_box.count() > 0:
            rt_expand = rt_box.locator("span:has-text('展开'), a:has-text('展开')")
            for k in range(min(rt_expand.count(), 2)):
                try:
                    if rt_expand.nth(k).is_visible():
                        rt_expand.nth(k).click(timeout=1500)
                        page.wait_for_timeout(500)
                except Exception:
                    pass

            q_author_name = ""
            q_author_url = ""
            re_text_el = rt_box.locator("div[class*='wbpro-feed-reText']").first
            if re_text_el.count() > 0:
                a_el = re_text_el.locator("a").first
                if a_el.count() > 0:
                    raw_aname = (a_el.text_content() or "").strip()
                    if raw_aname.startswith("@"):
                        q_author_name = raw_aname.lstrip("@").strip()
                        ahref = a_el.get_attribute("href") or ""
                        if ahref:
                            q_author_url = ahref if ahref.startswith("http") else f"https:{ahref}" if ahref.startswith("//") else f"https://weibo.com{ahref}"
                q_text = (re_text_el.inner_text() or "").strip()
                if q_author_name and q_text.startswith(f"@{q_author_name}"):
                    q_text = q_text[len(f"@{q_author_name}"):].strip()
            else:
                q_text = ""

            q_url = ""
            q_created = ""
            bar_links = rt_box.locator("div[class*='_retweetBar_'] a, div[class*='retweetBar'] a, a[href]")
            for k in range(bar_links.count()):
                bh = bar_links.nth(k).get_attribute("href") or ""
                bm = re.search(r"(?:weibo\.com)?/(\d+)/([A-Za-z0-9]{6,})(?:\?|$)", bh)
                if bm:
                    q_url = f"https://weibo.com/{bm.group(1)}/{bm.group(2)}"
                    q_created = (bar_links.nth(k).get_attribute("title") or bar_links.nth(k).text_content() or "").strip()
                    break

            q_images: list[str] = []
            q_imgs = rt_box.locator("img[src*='sinaimg.cn']")
            for k in range(q_imgs.count()):
                q_src = q_imgs.nth(k).get_attribute("src") or ""
                if not q_src or any(x in q_src for x in ("face", "emoticon", "timeline_card_small", "crop.", "/50/", "/180/")):
                    continue
                if "orj360" in q_src or "mw690" in q_src or "mw2000" in q_src or "wx" in q_src:
                    if q_src not in q_images:
                        q_images.append(q_src)

            # If truncated or missing media, fetch the quoted original post directly
            if q_url and (q_text.endswith(("...", "…", "展开")) or not q_images):
                try:
                    page.goto(q_url, wait_until="domcontentloaded", timeout=30000)
                    page.wait_for_timeout(1800)
                    q_og = page.locator("div[class*='wbpro-feed-ogText'], div[class*='detail_wbtext']").first
                    if q_og.count() > 0:
                        full_qt = (q_og.inner_text() or "").strip()
                        if len(full_qt) >= len(q_text.rstrip(".…展开 ")):
                            q_text = full_qt
                    q_fc = page.locator("div[class*='wbpro-feed-content']").first
                    if q_fc.count() > 0 and not q_images:
                        orig_imgs = q_fc.locator("img[src*='sinaimg.cn']")
                        for k in range(orig_imgs.count()):
                            q_src = orig_imgs.nth(k).get_attribute("src") or ""
                            if not q_src or any(x in q_src for x in ("face", "emoticon", "timeline_card_small", "crop.", "/50/", "/180/")):
                                continue
                            if "orj360" in q_src or "mw690" in q_src or "mw2000" in q_src or "wx" in q_src:
                                if q_src not in q_images:
                                    q_images.append(q_src)
                except Exception:
                    pass

            if q_text or q_images or q_url:
                quoted = {
                    "author_name": q_author_name,
                    "author_url": q_author_url,
                    "url": q_url,
                    "created_at": q_created,
                    "text": q_text,
                    "images": q_images,
                }

        post_obj: dict[str, Any] = {
            "id": pid,
            "url": post_url,
            "created_at": created_at,
            "location": location,
            "text": text,
            "image_urls": image_urls,
        }
        if quoted:
            post_obj["quoted"] = quoted
        if link_card:
            post_obj["link_card"] = link_card
        new_posts.append(post_obj)

    return new_posts, None


def scrape_xhs_creator(page: Page, blogger: dict[str, Any], known: set[str]) -> tuple[list[dict[str, Any]], str | None]:
    profile_url = blogger["profile_url"]
    page.goto(profile_url, wait_until="domcontentloaded", timeout=30000)
    page.wait_for_timeout(2000)
    if is_login_or_captcha(page.url, page.title()):
        return [], f"Blocked/login required at {page.url}"

    candidates: list[tuple[str, str]] = []
    seen_notes: set[str] = set()
    hit_known = False

    for _scroll in range(4):
        links = page.locator("a[href*='/user/profile/']")
        for i in range(links.count()):
            el = links.nth(i)
            href = el.get_attribute("href") or ""
            m = re.search(r"/user/profile/[^/]+/([a-f0-9]+)(\?.*)?$", href)
            if not m:
                continue
            note_id = m.group(1)
            if note_id in seen_notes:
                continue
            # Check if parent card is pinned
            try:
                parent_text = el.locator("xpath=ancestor::section[1]").text_content() or ""
                if "置顶" in parent_text[:40]:
                    continue
            except Exception:
                pass
            seen_notes.add(note_id)
            pid = f"xhs-{note_id}"
            if pid in known:
                hit_known = True
                break
            query = m.group(2) or ""
            query = re.sub(r"xsec_source=pc_user\b", "xsec_source=app_share", query)
            detail_url = f"https://www.xiaohongshu.com/explore/{note_id}{query}"
            candidates.append((pid, detail_url))
            if len(candidates) >= MAX_POSTS_PER_CREATOR:
                break
        if hit_known or len(candidates) >= MAX_POSTS_PER_CREATOR:
            break
        page.mouse.wheel(0, 2200)
        page.wait_for_timeout(1200)

    new_posts: list[dict[str, Any]] = []
    for pid, detail_url in candidates:
        if pid in known:
            continue
        page.goto(detail_url, wait_until="domcontentloaded", timeout=30000)
        page.wait_for_timeout(2000)
        if is_login_or_captcha(page.url, page.title()):
            return new_posts, f"Blocked/login required at {page.url}"

        title = ""
        if page.locator("#detail-title").count() > 0:
            title = (page.locator("#detail-title").first.text_content() or "").strip()
        desc = ""
        note_id = pid.replace("xhs-", "", 1)
        try:
            note = page.evaluate(
                """(nid) => {
                    const st = window.__INITIAL_STATE__;
                    const map = st?.note?.noteDetailMap;
                    if (!map) return {};
                    const entry = map[nid] || Object.values(map).find(v => v?.note?.noteId === nid);
                    const n = entry?.note;
                    if (!n || n.noteId !== nid) return {};
                    return {desc: n.desc, time: n.time, ipLocation: n.ipLocation};
                }""",
                note_id,
            )
            desc = (note.get("desc") or "").strip()
        except Exception:
            note = {}
        if not desc and page.locator("#detail-desc").count() > 0:
            desc = (page.locator("#detail-desc").first.inner_text() or "").strip()

        created_at = ""
        date_el = page.locator(".bottom-container .date, .date").first
        if date_el.count() > 0:
            created_at = (date_el.text_content() or "").strip()
        created_at, location = xhs_metadata(note, created_at)

        image_urls: list[str] = []
        note_id = pid.replace("xhs-", "", 1)
        try:
            state_imgs = page.evaluate(
                """(nid) => {
                    const st = window.__INITIAL_STATE__;
                    const map = st?.note?.noteDetailMap;
                    if (!map) return [];
                    const entry = map[nid] || Object.values(map).find(v => v?.note?.noteId === nid);
                    const list = entry?.note?.imageList || [];
                    const out = [];
                    for (const im of list) {
                        const dft = (im.infoList || []).find(x => x.imageScene === 'WB_DFT')?.url;
                        const u = im.urlDefault || dft || im.url || im.urlPre || '';
                        if (u) out.push(u.replace(/^http:\\/\\//, 'https://'));
                    }
                    return out;
                }""",
                note_id,
            )
            for u in state_imgs or []:
                if u.startswith("http") and "picasso-static.xiaohongshu.com" not in u and u not in image_urls:
                    image_urls.append(u)
        except Exception:
            pass

        if not image_urls:
            imgs = page.locator(".swiper-slide img, .media-container img, .note-slider-img")
            for k in range(imgs.count()):
                src = imgs.nth(k).get_attribute("src") or ""
                if src.startswith("//"):
                    src = "https:" + src
                if src and src.startswith("http") and "picasso-static.xiaohongshu.com" not in src and src not in image_urls:
                    image_urls.append(src)
        if not image_urls:
            vid = page.locator("video[poster]").first
            if vid.count() > 0:
                poster = vid.get_attribute("poster") or ""
                if poster.startswith("//"):
                    poster = "https:" + poster
                if poster.startswith("http") and "picasso-static.xiaohongshu.com" not in poster:
                    image_urls.append(poster)
        if not image_urls:
            og_img = page.locator("meta[property='og:image']").first
            if og_img.count() > 0:
                c = og_img.get_attribute("content") or ""
                if c.startswith("//"):
                    c = "https:" + c
                if c.startswith("http") and "picasso-static.xiaohongshu.com" not in c and "fe-platform" not in c:
                    image_urls.append(c)

        new_posts.append({
            "id": pid,
            "url": detail_url,
            "created_at": created_at,
            "location": location,
            "title": title,
            "text": desc,
            "image_urls": image_urls,
        })

    return new_posts, None


def scrape_ig_creator(page: Page, blogger: dict[str, Any], known: set[str]) -> tuple[list[dict[str, Any]], str | None]:
    profile_url = blogger["profile_url"]
    page.goto(profile_url, wait_until="domcontentloaded", timeout=30000)
    page.wait_for_timeout(2000)
    if is_login_or_captcha(page.url, page.title()):
        return [], f"Blocked/login required at {page.url}"

    candidates: list[str] = []
    seen_codes: set[str] = set()
    hit_known = False

    for _scroll in range(4):
        links = page.locator("main a[href*='/p/'], main a[href*='/reel/']")
        for i in range(min(links.count(), 40)):
            el = links.nth(i)
            href = el.get_attribute("href") or ""
            m = re.search(r"/(?:p|reel)/([A-Za-z0-9_-]+)/", href)
            if not m:
                continue
            # Skip pinned posts (pinned icon inside link)
            if el.locator("svg[aria-label*='Pinned'], svg[aria-label*='置顶']").count() > 0:
                continue
            code = m.group(1)
            if code in seen_codes:
                continue
            seen_codes.add(code)
            if f"ig-{code}" in known:
                hit_known = True
                break
            candidates.append(code)
            if len(candidates) >= MAX_POSTS_PER_CREATOR:
                break
        if hit_known or len(candidates) >= MAX_POSTS_PER_CREATOR:
            break
        page.mouse.wheel(0, 2200)
        page.wait_for_timeout(1200)

    new_posts: list[dict[str, Any]] = []
    for code in candidates:
        pid = f"ig-{code}"
        if pid in known:
            continue
        post_url = f"https://www.instagram.com/p/{code}/"
        page.goto(post_url, wait_until="domcontentloaded", timeout=30000)
        page.wait_for_timeout(2000)
        if is_login_or_captcha(page.url, page.title()):
            return new_posts, f"Blocked/login required at {page.url}"

        created_at = ""
        time_el = page.locator("time[datetime]").first
        if time_el.count() > 0:
            created_at = (time_el.get_attribute("datetime") or "").strip()

        text = ""
        og_title = page.locator("meta[property='og:title']").first
        og_desc = page.locator("meta[property='og:description']").first
        if og_title.count() > 0:
            text = (og_title.get_attribute("content") or "").strip()
        elif og_desc.count() > 0:
            text = (og_desc.get_attribute("content") or "").strip()

        avatar_url = ""
        av_el = page.locator("main header img[src*='scontent']").first
        if av_el.count() > 0:
            avatar_url = av_el.get_attribute("src") or ""

        def pick_best_img_url(img_el: Any) -> str:
            srcset = (img_el.get_attribute("srcset") or "").strip()
            if srcset:
                best_url = ""
                best_w = -1
                for part in srcset.split(","):
                    tokens = part.strip().split()
                    if not tokens:
                        continue
                    u = tokens[0]
                    w = 0
                    if len(tokens) > 1 and tokens[1].endswith("w"):
                        try:
                            w = int(tokens[1][:-1])
                        except ValueError:
                            w = 0
                    if w >= best_w:
                        best_w = w
                        best_url = u
                if best_url:
                    return best_url
            return (img_el.get_attribute("src") or "").strip()

        image_urls: list[str] = []
        for _ in range(12):
            imgs = page.locator("main ul li img[src*='scontent'], article ul li img[src*='scontent']")
            for k in range(imgs.count()):
                src = pick_best_img_url(imgs.nth(k))
                if src and src not in image_urls:
                    image_urls.append(src)
            next_btn = page.locator("button[aria-label='Next'], button[aria-label='下一步']").first
            if next_btn.count() > 0 and next_btn.is_visible():
                try:
                    next_btn.click(timeout=1500)
                    page.wait_for_timeout(600)
                except Exception:
                    break
            else:
                break

        # Single-image posts are not wrapped in <ul><li>; grab main post image before og:image fallback
        if not image_urls:
            single_imgs = page.locator("main img[src*='scontent'], article img[src*='scontent']")
            for k in range(single_imgs.count()):
                el = single_imgs.nth(k)
                src = pick_best_img_url(el)
                if not src or "t51.2885-19" in src or "s150x150" in src:
                    continue
                alt = (el.get_attribute("alt") or "").lower()
                if "头像" in alt or "profile picture" in alt:
                    continue
                try:
                    if el.locator("xpath=ancestor::a[contains(@href, '/p/') or contains(@href, '/reel/')]").count() > 0:
                        continue
                    box = el.bounding_box() or {}
                    if box.get("width", 0) < 250:
                        continue
                except Exception:
                    pass
                if src not in image_urls:
                    image_urls.append(src)

        if not image_urls:
            og_img = page.locator("meta[property='og:image']").first
            if og_img.count() > 0:
                c = og_img.get_attribute("content") or ""
                if c:
                    image_urls.append(c)

        post_obj: dict[str, Any] = {
            "id": pid,
            "url": post_url,
            "created_at": created_at,
            "text": text,
            "image_urls": image_urls,
        }
        if avatar_url:
            post_obj["avatar_url"] = avatar_url
        new_posts.append(post_obj)

    return new_posts, None


X_LANG_CODE_TO_ZH: dict[str, str] = {
    "en": "英语",
    "ja": "日语",
    "ko": "韩语",
    "fr": "法语",
    "de": "德语",
    "es": "西班牙语",
    "it": "意大利语",
    "pt": "葡萄牙语",
    "ru": "俄语",
    "ar": "阿拉伯语",
    "nl": "荷兰语",
    "pl": "波兰语",
    "tr": "土耳其语",
    "vi": "越南语",
    "th": "泰语",
    "id": "印尼语",
}


def clean_x_text(text: str) -> str:
    if not text:
        return ""
    s = text.replace("\r\n", "\n")
    # Collapse spurious single newlines inserted around @mentions by X's DOM
    s = re.sub(r"(?<!\n)[ \t]*\n(@[A-Za-z0-9_]+)[ \t]*\n(?!\n)[ \t]*", r" \1 ", s)
    s = re.sub(r"(^|\n{2,})(@[A-Za-z0-9_]+)[ \t]*\n(?!\n)[ \t]*", r"\1\2 ", s)
    s = re.sub(r"\n{3,}", "\n\n", s)
    # Rejoin URLs split across lines by X's span-wrapped link rendering
    s = re.sub(r"(https?://)\s*\n\s*", r"\1", s)
    prev = None
    while prev != s:
        prev = s
        s = re.sub(
            r"(https?://[^\s\n]+)\n([^\s\n]*[-._~:/?#\[\]@!$&'()*+,;=%…][^\s\n]*)(?=\s|\n|$)",
            r"\1\2",
            s,
        )
    s = re.sub(r"[ \t]{2,}", " ", s)
    return s.strip()


def align_x_zh_url_newlines(orig: str, zh: str) -> str:
    if not orig or not zh:
        return zh

    def repl(m: re.Match[str]) -> str:
        url = m.group(1)
        stem = re.sub(r"^https?://(?:www\.)?", "", url).rstrip("….")[:24]
        if stem and re.search(r"\n{2,}https?://(?:www\.)?" + re.escape(stem), orig):
            return m.group(0)
        return "\n" + url

    return re.sub(r"\n{2,}(https?://[^\s\n]+)", repl, zh)


def extract_x_tweet_text(text_el: Any) -> str:
    try:
        raw = text_el.evaluate(
            """el => {
              const walk = (node) => {
                if (node.nodeType === 3) return node.nodeValue || '';
                if (node.nodeType !== 1) return '';
                const tag = node.tagName;
                if (tag === 'BR') return '\\n';
                if (tag === 'IMG') return node.getAttribute('alt') || '';
                if (tag === 'A') return node.textContent || '';
                let out = '';
                for (const child of node.childNodes) {
                  out += walk(child);
                }
                return out;
              };
              return walk(el);
            }"""
        )
        if isinstance(raw, str) and raw.strip():
            return clean_x_text(raw)
    except Exception:
        pass
    return clean_x_text(text_el.inner_text() or "")


def extract_x_source_lang(btn_locator: Any, text_el: Any) -> str:
    try:
        parent_text = (btn_locator.locator("xpath=..").inner_text() or "").strip()
        m = re.search(r"翻译自\s*([^\s显示翻译原文]+)", parent_text)
        if m:
            return m.group(1).strip()
    except Exception:
        pass
    try:
        lang_attr = (text_el.get_attribute("lang") or "").strip().lower()
        if lang_attr and lang_attr in X_LANG_CODE_TO_ZH:
            return X_LANG_CODE_TO_ZH[lang_attr]
    except Exception:
        pass
    return ""


def extract_x_card(tw: Any) -> dict[str, str] | None:
    card = tw.locator('[data-testid="card.wrapper"]').first
    if not card.count():
        return None
    info = card.evaluate("""el => ({
        text: el.innerText,
        url: el.querySelector('a[href]')?.href || '',
        thumbnail: el.querySelector('img[src*="pbs.twimg.com/card_img/"]')?.src || ''
    })""")
    lines = [line.strip() for line in info["text"].splitlines() if line.strip()]
    domain = lines.pop(0) if lines and re.fullmatch(r"[\w.-]+\.\w+", lines[0]) else ""
    return {
        "title": lines[0] if lines else domain or "查看原帖中的链接",
        "summary": " ".join(lines[1:]),
        "domain": domain,
        "url": info["url"] if info["url"].startswith(("https://", "http://")) else "",
        "thumbnail": info["thumbnail"],
    }


def scrape_x_creator(page: Page, blogger: dict[str, Any], known: set[str]) -> tuple[list[dict[str, Any]], str | None]:
    profile_url = blogger["profile_url"]
    page.goto(profile_url, wait_until="domcontentloaded", timeout=30000)
    page.wait_for_timeout(2500)
    if is_login_or_captcha(page.url, page.title()):
        return [], f"Blocked/login required at {page.url}"

    new_posts: list[dict[str, Any]] = []
    seen_tids: set[str] = set()
    hit_known = False

    for _scroll in range(5):
        tweets = page.locator("article[data-testid='tweet']")
        for i in range(min(tweets.count(), 30)):
            tw = tweets.nth(i)
            ctx = tw.locator("[data-testid='socialContext']").first
            if ctx.count() > 0:
                ctx_text = (ctx.text_content() or "").lower()
                if "pinned" in ctx_text or "置顶" in ctx_text:
                    continue

            status_link = tw.locator("a[href*='/status/']").first
            if status_link.count() == 0:
                continue
            href = status_link.get_attribute("href") or ""
            m = re.search(r"/([^/]+)/status/(\d+)", href)
            if not m:
                continue
            tid = m.group(2)
            if tid in seen_tids:
                continue
            seen_tids.add(tid)
            pid = f"x-{tid}"
            if pid in known:
                hit_known = True
                break

            post_url = f"https://x.com/{m.group(1)}/status/{tid}"
            created_at = ""
            time_el = tw.locator("time[datetime]").first
            if time_el.count() > 0:
                created_at = (time_el.get_attribute("datetime") or "").strip()

            text = ""
            text_zh = ""
            source_lang = ""
            text_el = tw.locator("[data-testid='tweetText']").first
            if text_el.count() > 0:
                text = extract_x_tweet_text(text_el)

                show_orig_btn = tw.locator("button:has-text('显示原文'), span[role='button']:has-text('显示原文')").first
                show_trans_btn = tw.locator(
                    "button:has-text('显示翻译'), span[role='button']:has-text('显示翻译'), "
                    "button:has-text('翻译帖子'), span[role='button']:has-text('翻译帖子')"
                ).first
                try:
                    if show_orig_btn.count() > 0 and show_orig_btn.is_visible():
                        text_zh = text
                        source_lang = extract_x_source_lang(show_orig_btn, text_el)
                        show_orig_btn.click(timeout=1500)
                        page.wait_for_timeout(700)
                        orig_el = tw.locator("[data-testid='tweetText']").first
                        orig_t = extract_x_tweet_text(orig_el)
                        if not source_lang:
                            source_lang = extract_x_source_lang(show_orig_btn, orig_el)
                        if orig_t and orig_t != text_zh:
                            text = orig_t
                        else:
                            text_zh = ""
                    elif show_trans_btn.count() > 0 and show_trans_btn.is_visible():
                        source_lang = extract_x_source_lang(show_trans_btn, text_el)
                        show_trans_btn.click(timeout=1500)
                        page.wait_for_timeout(800)
                        trans_el = tw.locator("[data-testid='tweetText']").first
                        trans_t = extract_x_tweet_text(trans_el)
                        if not source_lang:
                            source_lang = extract_x_source_lang(show_trans_btn, trans_el)
                        if trans_t and trans_t != text:
                            text_zh = trans_t
                except Exception:
                    pass

            image_urls: list[str] = []
            imgs = tw.locator("img[src*='pbs.twimg.com/media/']")
            for k in range(imgs.count()):
                im = imgs.nth(k)
                try:
                    if im.locator("xpath=ancestor::div[@role='link' and @tabindex='0']").count() > 0:
                        continue
                except Exception:
                    pass
                src = im.get_attribute("src") or ""
                if src:
                    src = re.sub(r"([?&]name=)[^&]+", r"\1large", src)
                if src and src not in image_urls:
                    image_urls.append(src)
            vids = tw.locator("video[poster]")
            for k in range(vids.count()):
                vd = vids.nth(k)
                try:
                    if vd.locator("xpath=ancestor::div[@role='link' and @tabindex='0']").count() > 0:
                        continue
                except Exception:
                    pass
                poster = vd.get_attribute("poster") or ""
                if poster and poster not in image_urls:
                    image_urls.append(poster)

            post_obj: dict[str, Any] = {
                "id": pid,
                "url": post_url,
                "created_at": created_at,
                "text": text,
                "image_urls": image_urls,
            }
            card = extract_x_card(tw)
            if card:
                post_obj["link_card"] = card
            if text_zh:
                post_obj["text_zh"] = align_x_zh_url_newlines(text, text_zh)
            if source_lang:
                post_obj["source_lang"] = source_lang
            new_posts.append(post_obj)
            if len(new_posts) >= MAX_POSTS_PER_CREATOR:
                break
        if hit_known or len(new_posts) >= MAX_POSTS_PER_CREATOR:
            break
        page.mouse.wheel(0, 2200)
        page.wait_for_timeout(1200)

    return new_posts, None


def launch_context(playwright: Any, profile_dir: Path, headless: bool) -> BrowserContext:
    args = ["--disable-blink-features=AutomationControlled"]
    kwargs: dict[str, Any] = {
        "headless": headless,
        "ignore_default_args": ["--enable-automation"],
        "args": args,
    }
    if headless:
        kwargs["viewport"] = {"width": 1280, "height": 860}
    else:
        args.append("--start-maximized")
        kwargs["no_viewport"] = True
    try:
        return playwright.chromium.launch_persistent_context(
            str(profile_dir), channel="chrome", **kwargs
        )
    except Exception:
        return playwright.chromium.launch_persistent_context(
            str(profile_dir), **kwargs
        )


def run_login(profile_dir: Path) -> None:
    profile_dir.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as p:
        ctx = launch_context(p, profile_dir, headless=False)
        urls = [
            "https://weibo.com/",
            "https://www.xiaohongshu.com/",
            "https://www.instagram.com/",
            "https://x.com/",
        ]
        for idx, u in enumerate(urls):
            pg = ctx.pages[0] if idx == 0 and ctx.pages else ctx.new_page()
            try:
                pg.goto(u, wait_until="domcontentloaded", timeout=20000)
            except Exception:
                pass
        print("Browser opened. Please log in to any platforms you need, then close the browser window.")
        try:
            ctx.pages[0].wait_for_event("close", timeout=0)
        except Exception:
            pass
        ctx.close()


def run_fetch(profile_dir: Path, output_path: Path, headless: bool) -> int:
    profile_dir.mkdir(parents=True, exist_ok=True)
    bloggers, known = load_known_ids()
    enabled_bloggers = [b for b in bloggers if b.get("enabled", True)]

    batch: list[dict[str, Any]] = []
    counts = {"weibo": 0, "xiaohongshu": 0, "instagram": 0, "x": 0}
    warnings: list[str] = []

    with sync_playwright() as p:
        ctx: BrowserContext = launch_context(p, profile_dir, headless=headless)
        page = ctx.pages[0] if ctx.pages else ctx.new_page()

        for b in enabled_bloggers:
            bid = b["id"]
            platform = b["platform"]
            b_known = known.get(bid, set())
            try:
                if platform == "weibo":
                    posts, err = scrape_weibo_creator(page, b, b_known)
                elif platform == "xiaohongshu":
                    posts, err = scrape_xhs_creator(page, b, b_known)
                elif platform == "instagram":
                    posts, err = scrape_ig_creator(page, b, b_known)
                elif platform == "x":
                    posts, err = scrape_x_creator(page, b, b_known)
                else:
                    continue
            except PlaywrightTimeout:
                warnings.append(f"{bid}: timeout")
                continue
            except Exception as exc:
                warnings.append(f"{bid}: {exc}")
                continue

            if err:
                warnings.append(f"{bid}: {err}")
            if posts:
                counts[platform] = counts.get(platform, 0) + len(posts)
                avatar_url = b.get("avatar_url") or b.get("avatar") or ""
                for post in posts:
                    if not avatar_url and post.get("avatar_url"):
                        avatar_url = post.pop("avatar_url")
                    else:
                        post.pop("avatar_url", None)
                batch.append({
                    "blogger_id": bid,
                    "platform": platform,
                    "display_name": b.get("name") or bid,
                    "handle": b.get("handle") or "",
                    "profile_url": b.get("profile_url") or "",
                    "avatar_url": avatar_url,
                    "verified": bool(b.get("verified", False)),
                    "posts": posts,
                })

        ctx.close()

    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(json.dumps(batch, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    total = sum(counts.values())
    print(f"微博 {counts['weibo']} / 小红书 {counts['xiaohongshu']} / Instagram {counts['instagram']} / X {counts['x']} (total {total})")
    if warnings:
        print("Warnings:", file=sys.stderr)
        for w in warnings:
            print(f"  - {w}", file=sys.stderr)
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Incremental Playwright feed scraper.")
    parser.add_argument("--login", action="store_true", help="Open headed browser to log in and save cookies.")
    parser.add_argument("--headed", action="store_true", help="Run fetch with visible browser window.")
    parser.add_argument("--profile-dir", type=Path, default=DEFAULT_PROFILE_DIR)
    parser.add_argument("--output", type=Path, default=ROOT / "tmp" / "latest_batch.json")
    args = parser.parse_args()

    if args.login:
        run_login(args.profile_dir)
        return 0
    return run_fetch(args.profile_dir, args.output, headless=not args.headed)


if __name__ == "__main__":
    raise SystemExit(main())
