(() => {
  const data = window.__FEED_DATA__ || { site: {}, bloggers: [], posts: [] };
  const loadInitialFilter = () => {
    const validPlatforms = new Set(["all", "weibo", "xiaohongshu", "instagram", "x"]);
    const params = new URLSearchParams(window.location.hash.replace(/^#/, ""));
    const p = params.get("platform") || localStorage.getItem("feed-platform") || "all";
    const platform = validPlatforms.has(p) ? p : "all";

    const rawAuthors =
      params.get("authors") ??
      params.get("author") ??
      localStorage.getItem("feed-authors") ??
      "";
    const validIds = new Set(
      (data.bloggers || [])
        .filter((b) => platform === "all" || b.platform === platform)
        .map((b) => b.id)
    );
    const authorIds = new Set(
      rawAuthors
        .split(",")
        .map((x) => x.trim())
        .filter((id) => id && id !== "all" && validIds.has(id))
    );
    return { platform, authorIds };
  };

  const initialFilter = loadInitialFilter();
  const state = {
    platform: initialFilter.platform,
    authorIds: initialFilter.authorIds,
    bloggerFilter: "",
    query: "",
    layout: localStorage.getItem("feed-layout") || "timeline",
    theme:
      localStorage.getItem("feed-theme") ||
      (window.matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light"),
  };

  const persistFilterState = () => {
    localStorage.setItem("feed-platform", state.platform);
    const authorsStr = Array.from(state.authorIds).join(",");
    localStorage.setItem("feed-authors", authorsStr);
    const params = new URLSearchParams();
    if (state.platform !== "all") params.set("platform", state.platform);
    if (authorsStr) params.set("authors", authorsStr);
    const nextHash = params.toString() ? `#${params.toString()}` : "";
    if (window.location.hash !== nextHash) {
      history.replaceState(null, "", nextHash || window.location.pathname + window.location.search);
    }
  };

  const isNewPost = (post) => {
    if (!post?.created_at) return false;
    const t = new Date(post.created_at).getTime();
    if (Number.isNaN(t)) return false;
    const diff = Date.now() - t;
    return diff >= 0 && diff <= 24 * 3600 * 1000;
  };

  const renderNewBadge = (post, extraClass = "") =>
    isNewPost(post) ? `<span class="new-badge ${extraClass}">NEW</span>` : "";

  const PLATFORM_NAMES = {
    weibo: "微博",
    xiaohongshu: "小红书",
    instagram: "Instagram",
    x: "X",
  };

  const escapeHtml = (str = "") =>
    String(str)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");

    const LANG_NAME_MAP = {
      en: "英语",
      ja: "日语",
      ko: "韩语",
      fr: "法语",
      de: "德语",
      es: "西班牙语",
      it: "意大利语",
      pt: "葡萄牙语",
      ru: "俄语",
      ar: "阿拉伯语",
      nl: "荷兰语",
      pl: "波兰语",
      tr: "土耳其语",
      vi: "越南语",
      th: "泰语",
      id: "印尼语",
    };

    const getSourceLangLabel = (lang) => {
      const raw = String(lang || "").trim();
      if (!raw) return "外文";
      return LANG_NAME_MAP[raw.toLowerCase()] || raw;
    };

    const formatRichText = (text = "", opts = {}) => {
      const src = String(text || "");
      const xLinks = Boolean(opts.xLinks);
      const fullUrls = Array.isArray(opts.fullUrls) ? opts.fullUrls : [];
      const tokenRe = /(https?:\/\/[^\s<>"'()]+)|(#[^#\s<>]{1,32}#|#[^\s#<>,.!?;:]+)|(@[A-Za-z0-9_\u4e00-\u9fa5-]{1,30})/g;
      let out = "";
      let lastIdx = 0;
      for (const match of src.matchAll(tokenRe)) {
        const idx = match.index ?? 0;
        const raw = match[0];
        out += escapeHtml(src.slice(lastIdx, idx));
        if (match[1]) {
          let url = raw;
          let trail = "";
          const trailMatch = url.match(/[.,;:!?）)」』]+$/);
          if (trailMatch && !url.endsWith("...")) {
            trail = trailMatch[0];
            url = url.slice(0, -trail.length);
          }
          let href = url;
          if ((href.endsWith("…") || href.endsWith("...")) && fullUrls.length) {
            const stem = href.replace(/(?:…|\.\.\.)$/, "").replace(/^(https?:\/\/)(?:www\.)?/i, "");
            const found = fullUrls.find((u) => u.replace(/^(https?:\/\/)(?:www\.)?/i, "").startsWith(stem));
            if (found) href = found;
          }
          let display = url;
          if (xLinks) {
            display = url.replace(/^https?:\/\/(?:www\.)?/i, "").replace(/…$/, "");
            if (display.length > 28) {
              display = display.slice(0, 26) + "...";
            } else if (url.endsWith("…") || url.endsWith("...")) {
              display = display.replace(/\.{3}$/, "") + "...";
            }
          }
          out += `<a class="rich-link" href="${escapeHtml(href)}" target="_blank" rel="noopener noreferrer">${escapeHtml(display)}</a>${escapeHtml(trail)}`;
        } else if (match[2]) {
          const prev = idx > 0 ? src[idx - 1] : "";
          if (prev && /[\w&]/.test(prev)) {
            out += escapeHtml(raw);
          } else {
            out += `<span class="tag-highlight">${escapeHtml(raw)}</span>`;
          }
        } else if (match[3]) {
          out += `<span class="tag-highlight">${escapeHtml(raw)}</span>`;
        }
        lastIdx = idx + raw.length;
      }
      out += escapeHtml(src.slice(lastIdx));
      return out;
    };

  const formatCount = (n) => {
    const num = Number(n || 0);
    if (!num) return "0";
    if (num >= 10000) return (num / 10000).toFixed(1).replace(/\.0$/, "") + "万";
    if (num >= 1000) return (num / 1000).toFixed(1).replace(/\.0$/, "") + "k";
    return String(num);
  };

  const formatTime = (iso) => {
    if (!iso) return "";
    const d = new Date(iso);
    if (Number.isNaN(d.getTime())) return iso;
    const diffMs = Date.now() - d.getTime();
    const diffMin = Math.floor(diffMs / 60000);
    if (diffMin >= 0 && diffMin < 60) return `${Math.max(1, diffMin)} 分钟前`;
    const diffHr = Math.floor(diffMin / 60);
    if (diffHr >= 0 && diffHr < 24) return `${diffHr} 小时前`;
    const pad = (x) => String(x).padStart(2, "0");
    return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())} ${pad(d.getHours())}:${pad(d.getMinutes())}`;
  };

  const getMediaSrc = (item) => {
    if (!item) return "";
    if (typeof item === "string") return item;
    return item.local || item.url || "";
  };

  const normalizePostUrl = (post) => {
    const raw = post?.url || "#";
    if (post?.platform === "xiaohongshu") {
      const m = raw.match(
        /^https?:\/\/www\.xiaohongshu\.com\/user\/profile\/[^/]+\/([a-f0-9]+)(\?.*)?$/
      );
      if (m) return `https://www.xiaohongshu.com/explore/${m[1]}${m[2] || ""}`;
    }
    return raw;
  };

  const renderAvatar = (author, platformClass) => {
    const src = author?.avatar_local || author?.avatar || "";
    const name = author?.name || "?";
    if (src) {
      return `<img class="avatar" src="${escapeHtml(src)}" alt="${escapeHtml(name)}" loading="lazy" />`;
    }
    return `<span class="avatar avatar-${escapeHtml(platformClass)}">${escapeHtml(name.slice(0, 1).toUpperCase())}</span>`;
  };

  const renderWeiboCard = (post) => {
    const a = post.author || {};
    const m = post.metrics || {};
    const imgs = (post.media || []).filter((x) => (x.type || "image") === "image");
    const gridHtml = imgs.length
      ? `<div class="weibo-grid count-${Math.min(imgs.length, 9)}" data-gallery="outer">
          ${imgs
            .slice(0, 9)
            .map((it, i) => {
              const src = escapeHtml(getMediaSrc(it));
              return `<img src="${src}" alt="${escapeHtml(it.alt || "")}" loading="lazy" data-lightbox="${src}" data-idx="${i}" />`;
            })
            .join("")}
        </div>`
      : "";

    const linkCards = Array.isArray(post.link_cards)
      ? post.link_cards
      : post.link_card
        ? [post.link_card]
        : [];
    const linkCardsHtml = linkCards
      .filter((lc) => lc && (lc.url || lc.title))
      .map((lc) => {
        const href = escapeHtml(lc.url || post.url || "#");
        const title = escapeHtml(lc.title || lc.domain || lc.url || "查看链接");
        const summary = lc.summary ? `<div class="weibo-link-summary">${escapeHtml(lc.summary)}</div>` : "";
        let domain = lc.domain || "";
        if (!domain && lc.url) {
          try {
            domain = new URL(lc.url).hostname.replace(/^www\./, "");
          } catch (_) {
            domain = "";
          }
        }
        const thumbSrc = lc.thumbnail_local || lc.thumbnail || "";
        const thumbHtml = thumbSrc
          ? `<img class="weibo-link-thumb" src="${escapeHtml(thumbSrc)}" alt="${title}" loading="lazy" />`
          : `<div class="weibo-link-icon" aria-hidden="true"><svg viewBox="0 0 24 24" width="22" height="22" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M10 13a5 5 0 0 0 7.54.54l3-3a5 5 0 0 0-7.07-7.07l-1.72 1.71"/><path d="M14 11a5 5 0 0 0-7.54-.54l-3 3a5 5 0 0 0 7.07 7.07l1.71-1.71"/></svg></div>`;
        return `<a class="weibo-link-card" href="${href}" target="_blank" rel="noopener noreferrer">
          ${thumbHtml}
          <div class="weibo-link-info">
            <div class="weibo-link-title">${title}</div>
            ${summary}
            ${domain ? `<div class="weibo-link-domain">${escapeHtml(domain)} ↗</div>` : ""}
          </div>
        </a>`;
      })
      .join("");

    const quoteHtml =
      post.quoted && post.quoted.text
        ? (() => {
            const q = post.quoted;
            const qAuthor = q.author_name
              ? q.author_url
                ? `<a class="weibo-quote-author" href="${escapeHtml(q.author_url)}" target="_blank" rel="noopener noreferrer">@${escapeHtml(q.author_name)}</a>`
                : `<span class="weibo-quote-author">@${escapeHtml(q.author_name)}</span>`
              : "";
            const qTime = q.created_at ? `<span class="weibo-quote-time">${escapeHtml(formatTime(q.created_at))}</span>` : "";
            const qLink = q.url
              ? `<a class="weibo-quote-link" href="${escapeHtml(q.url)}" target="_blank" rel="noopener noreferrer">原微博 ↗</a>`
              : "";
            const qImgs = Array.isArray(q.images) ? q.images : [];
            const qMediaHtml = qImgs.length
              ? `<div class="weibo-grid count-${Math.min(qImgs.length, 9)}" data-gallery="quoted" style="margin-top:8px;margin-bottom:4px;">
                  ${qImgs
                    .slice(0, 9)
                    .map((it, i) => {
                      const src = escapeHtml(getMediaSrc(it));
                      return `<img src="${src}" alt="" loading="lazy" data-lightbox="${src}" data-idx="${i}" />`;
                    })
                    .join("")}
                </div>`
              : "";
            return `<div class="weibo-quote">
              ${qAuthor || qLink ? `<div class="weibo-quote-header">${qAuthor}${qLink}</div>` : ""}
              <div class="weibo-quote-text">${formatRichText(q.text)}</div>
              ${qMediaHtml}
              ${qTime ? `<div class="weibo-quote-meta">${qTime}</div>` : ""}
            </div>`;
          })()
        : "";

    return `
      <article class="card card-weibo" data-id="${escapeHtml(post.id)}">
        <div class="weibo-header">
          <div class="weibo-author">
            ${renderAvatar(a, "weibo")}
            <div>
              <div class="weibo-name">
                <a class="author-link" href="${escapeHtml(a.profile_url || post.url || "#")}" target="_blank" rel="noopener noreferrer">${escapeHtml(a.name || "微博用户")}</a>
                ${a.verified ? '<span class="weibo-v" title="认证">V</span>' : ""}
              </div>
              <div class="weibo-meta">${[formatTime(post.created_at), post.source ? `来自 ${post.source}` : ""].filter(Boolean).map(escapeHtml).join(" · ")}</div>
            </div>
          </div>
          <div style="display:flex;align-items:center;gap:6px;">
            ${renderNewBadge(post)}
            <a class="platform-badge badge-weibo" href="${escapeHtml(post.url || "#")}" target="_blank" rel="noopener noreferrer">微博 ↗</a>
          </div>
        </div>
        <div class="weibo-body">${formatRichText(post.text || "")}</div>
        ${quoteHtml}
        ${linkCardsHtml}
        ${gridHtml}
        <div class="weibo-footer">
          <span>↗ 转发 ${formatCount(m.reposts)}</span>
          <span>💬 评论 ${formatCount(m.comments)}</span>
          <span>👍 赞 ${formatCount(m.likes)}</span>
        </div>
      </article>
    `;
  };

  const renderXhsCard = (post) => {
    const a = post.author || {};
    const m = post.metrics || {};
    const imgs = (post.media || []).filter((x) => (x.type || "image") === "image");
    const coverHtml = imgs.length
      ? `<div class="xhs-cover">
          ${renderNewBadge(post, "xhs-new-badge")}
          <img src="${escapeHtml(getMediaSrc(imgs[0]))}" alt="${escapeHtml(post.title || "")}" loading="lazy" />
          ${imgs.length > 1 ? `<span class="xhs-multi-badge">${imgs.length} 图</span>` : ""}
        </div>`
      : `<div class="xhs-cover xhs-cover-empty">
          ${renderNewBadge(post, "xhs-new-badge")}
          <h3>${escapeHtml(post.title || "小红书笔记")}</h3>
          <p>${escapeHtml(post.text || "")}</p>
        </div>`;

    const titleText = (post.title || "").trim();
    const bodyText = (post.text || "").trim();
    const showExcerpt = bodyText && bodyText !== titleText;

    return `
      <article class="card card-xiaohongshu" data-xhs-id="${escapeHtml(post.id)}">
        ${coverHtml}
        <div class="xhs-info">
          <h3 class="xhs-title">${escapeHtml(titleText || bodyText)}</h3>
          ${showExcerpt && imgs.length ? `<p class="xhs-excerpt">${escapeHtml(bodyText)}</p>` : ""}
          <div class="xhs-bottom">
            <span class="xhs-author">
              ${renderAvatar(a, "xhs")}
              <a class="author-link" href="${escapeHtml(a.profile_url || post.url || "#")}" target="_blank" rel="noopener noreferrer" data-author-link="1">${escapeHtml(a.name || "小红书用户")}</a>
            </span>
            <span class="xhs-likes">♥ ${formatCount(m.likes)}</span>
          </div>
        </div>
      </article>
    `;
  };

  const renderIgCard = (post) => {
    const a = post.author || {};
    const m = post.metrics || {};
    const imgs = (post.media || []).filter((x) => (x.type || "image") === "image");
    const mediaHtml = imgs.length
      ? `<div class="ig-media" data-carousel-idx="0" data-media-count="${imgs.length}">
          <img src="${escapeHtml(getMediaSrc(imgs[0]))}" alt="${escapeHtml(imgs[0].alt || "")}" loading="lazy" data-lightbox="${escapeHtml(getMediaSrc(imgs[0]))}" />
          ${
            imgs.length > 1
              ? `<button class="carousel-btn prev" type="button" data-dir="-1" aria-label="上一张">‹</button>
                 <button class="carousel-btn next" type="button" data-dir="1" aria-label="下一张">›</button>
                 <div class="carousel-dots">${imgs.map((_, i) => `<span class="${i === 0 ? "active" : ""}"></span>`).join("")}</div>`
              : ""
          }
        </div>`
      : `<div class="ig-media-empty">${formatRichText(post.text || "")}</div>`;

    return `
      <article class="card card-instagram" data-id="${escapeHtml(post.id)}">
        <div class="ig-header">
          <div class="ig-author">
            <span class="ig-ring">${renderAvatar(a, "ig")}</span>
            <div>
              <a class="ig-username author-link" href="${escapeHtml(a.profile_url || post.url || "#")}" target="_blank" rel="noopener noreferrer">${escapeHtml(a.name || a.handle || "instagram")}</a>
              <div class="ig-location">${escapeHtml(post.location || formatTime(post.created_at))}</div>
            </div>
          </div>
          <div style="display:flex;align-items:center;gap:6px;">
            ${renderNewBadge(post)}
            <a class="platform-badge badge-instagram" href="${escapeHtml(post.url || "#")}" target="_blank" rel="noopener noreferrer">Instagram ↗</a>
          </div>
        </div>
        ${mediaHtml}
        <div class="ig-actions">
          <div class="ig-actions-left">
            <svg viewBox="0 0 24 24" width="22" height="22" fill="none" stroke="currentColor" stroke-width="1.8"><path d="M20.84 4.61a5.5 5.5 0 0 0-7.78 0L12 5.67l-1.06-1.06a5.5 5.5 0 0 0-7.78 7.78l1.06 1.06L12 21.23l7.78-7.78 1.06-1.06a5.5 5.5 0 0 0 0-7.78z"></path></svg>
            <svg viewBox="0 0 24 24" width="22" height="22" fill="none" stroke="currentColor" stroke-width="1.8"><path d="M21 15a2 2 0 0 1-2 2H7l-4 4V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2z"></path></svg>
            <svg viewBox="0 0 24 24" width="22" height="22" fill="none" stroke="currentColor" stroke-width="1.8"><path d="M22 2 11 13"></path><path d="m22 2-7 20-4-9-9-4 20-7z"></path></svg>
          </div>
          <svg viewBox="0 0 24 24" width="22" height="22" fill="none" stroke="currentColor" stroke-width="1.8"><path d="m19 21-7-5-7 5V5a2 2 0 0 1 2-2h10a2 2 0 0 1 2 2z"></path></svg>
        </div>
        <div class="ig-body">
          <p class="ig-likes">${formatCount(m.likes)} 次赞</p>
          ${imgs.length ? `<p class="ig-caption"><strong>${escapeHtml(a.name || "")}</strong> ${formatRichText(post.text || "")}</p>` : ""}
          <div class="ig-time">${[formatTime(post.created_at), `评论 ${formatCount(m.comments)}`].filter(Boolean).map(escapeHtml).join(" · ")}</div>
        </div>
      </article>
    `;
  };

  const renderXCard = (post) => {
    const a = post.author || {};
    const m = post.metrics || {};
    const imgs = (post.media || []).filter((x) => (x.type || "image") === "image");
    const renderXMediaGrid = (list, galleryName, extraClass = "") => {
      if (!list.length) return "";
      const visible = list.slice(0, 4);
      const extraCount = list.length - 4;
      return `<div class="x-media-grid ${extraClass} count-${Math.min(list.length, 4)}" data-gallery="${galleryName}">
        ${visible
          .map((it, i) => {
            const src = escapeHtml(getMediaSrc(it));
            const imgTag = `<img src="${src}" alt="${escapeHtml(it.alt || "")}" loading="lazy" data-lightbox="${src}" data-idx="${i}" />`;
            if (i === 3 && extraCount > 0) {
              return `<div class="x-media-tile">${imgTag}<span class="x-media-more">+${extraCount}</span></div>`;
            }
            return imgTag;
          })
          .join("")}
      </div>`;
    };

    const gridHtml = renderXMediaGrid(imgs, "outer");

    const renderXTextBlock = (origText, zhText, sourceLang) => {
      const fullUrls = String(origText || "").match(/https?:\/\/[^\s<>"'()]+/g) || [];
      if (zhText && zhText !== origText) {
        const langLabel = getSourceLangLabel(sourceLang);
        return `<div class="x-trans-wrap">
          <div class="x-text">${formatRichText(zhText, { xLinks: true, fullUrls })}</div>
          <button type="button" class="x-trans-toggle" aria-expanded="false">
            <span aria-hidden="true">🌐</span>
            <span>翻译自 ${escapeHtml(langLabel)}</span>
            <span class="x-trans-action">显示原文</span>
          </button>
          <div class="x-text-orig" hidden>${formatRichText(origText || "", { xLinks: true })}</div>
        </div>`;
      }
      return `<div class="x-text">${formatRichText(origText || "", { xLinks: true })}</div>`;
    };

    const qImgs = post.quoted && Array.isArray(post.quoted.images)
      ? post.quoted.images.filter((x) => typeof x === "string" || (x.type || "image") === "image")
      : [];
    const qGridHtml = renderXMediaGrid(qImgs, "quoted", "x-quote-media");

    const quoteUrl = post.quoted?.url || "";
    const quoteLink = /^https:\/\/(?:www\.)?(?:x|twitter)\.com\/(?:\w+|i\/web)\/status\/\d+(?:[/?#]|$)/i.test(quoteUrl)
      ? `<a class="platform-badge badge-x" href="${escapeHtml(quoteUrl)}" target="_blank" rel="noopener noreferrer" aria-label="在 X 查看引用原帖" title="在 X 查看引用原帖">X ↗</a>`
      : "";
    const quoteHtml =
      post.quoted && (post.quoted.text || post.quoted.text_zh || qImgs.length || quoteLink)
        ? `<div class="x-quote">
            <div class="x-quote-header">
              <span><strong>${escapeHtml(post.quoted.author_name || "")}</strong> <span class="x-handle">${escapeHtml(post.quoted.author_handle || "")}</span></span>
              ${quoteLink}
            </div>
            ${renderXTextBlock(post.quoted.text || "", post.quoted.text_zh || "", post.quoted.source_lang || post.source_lang || "")}
            ${qGridHtml}
          </div>`
        : "";

    return `
      <article class="card card-x" data-id="${escapeHtml(post.id)}">
        <div class="x-layout">
          ${renderAvatar(a, "x")}
          <div class="x-content">
            <div class="x-header">
              <div class="x-author-line">
                <span class="x-identity">
                  <a class="x-name author-link" href="${escapeHtml(a.profile_url || post.url || "#")}" title="${escapeHtml(a.name || "X User")}" target="_blank" rel="noopener noreferrer">${escapeHtml(a.name || "X User")}</a>
                  ${
                    a.verified
                      ? '<span class="x-verified" title="已认证"><svg viewBox="0 0 24 24" width="15" height="15" fill="currentColor"><path d="M22.5 12.5c0-1.58-.875-2.95-2.148-3.6.154-.435.238-.905.238-1.4 0-2.21-1.71-3.998-3.818-3.998-.47 0-.92.084-1.336.25C14.818 2.415 13.51 1.5 12 1.5s-2.816.917-3.437 2.25c-.415-.165-.866-.25-1.336-.25-2.11 0-3.818 1.79-3.818 4 0 .494.083.964.237 1.4-1.272.65-2.147 2.018-2.147 3.6 0 1.495.782 2.798 1.942 3.486-.02.17-.032.34-.032.514 0 2.21 1.708 4 3.818 4 .47 0 .92-.086 1.335-.25.62 1.334 1.926 2.25 3.437 2.25 1.512 0 2.818-.916 3.437-2.25.415.163.865.248 1.336.248 2.11 0 3.818-1.79 3.818-4 0-.174-.012-.344-.033-.513 1.158-.687 1.943-1.99 1.943-3.484zm-6.616-3.334l-4.334 6.5c-.145.217-.382.334-.625.334-.143 0-.288-.04-.416-.126l-.115-.094-2.415-2.415c-.293-.293-.293-.768 0-1.06s.768-.294 1.06 0l1.77 1.767 3.825-5.74c.23-.345.696-.436 1.04-.207.346.23.44.696.21 1.04z"></path></svg></span>'
                      : ""
                  }
                </span>
                <span class="x-meta">
                  <span class="x-handle" title="${escapeHtml(a.handle || "")}">${escapeHtml(a.handle || "")}</span>
                  ${formatTime(post.created_at) ? `<span class="x-time">· ${escapeHtml(formatTime(post.created_at))}</span>` : ""}
                </span>
              </div>
              <div style="display:flex;align-items:center;gap:6px;">
                ${renderNewBadge(post)}
                <a class="platform-badge badge-x" href="${escapeHtml(post.url || "#")}" target="_blank" rel="noopener noreferrer">X ↗</a>
              </div>
            </div>
            ${renderXTextBlock(post.text || "", post.text_zh || "", post.source_lang || "")}
            ${quoteHtml}
            ${gridHtml}
            <div class="x-footer">
              <span>💬 ${formatCount(m.comments)}</span>
              <span>↻ ${formatCount(m.reposts)}</span>
              <span>♡ ${formatCount(m.likes)}</span>
              <span>🔖 ${formatCount(m.bookmarks)}</span>
            </div>
          </div>
        </div>
      </article>
    `;
  };

  const renderCard = (post) => {
    switch (post.platform) {
      case "weibo":
        return renderWeiboCard(post);
      case "xiaohongshu":
        return renderXhsCard(post);
      case "instagram":
        return renderIgCard(post);
      case "x":
      default:
        return renderXCard(post);
    }
  };

  const applyTheme = () => {
    document.documentElement.setAttribute("data-theme", state.theme);
    localStorage.setItem("feed-theme", state.theme);
  };

  const PLATFORM_DOT_CLASS = {
    weibo: "dot-weibo",
    xiaohongshu: "dot-xhs",
    instagram: "dot-ig",
    x: "dot-x",
  };

  const getVisibleBloggers = () =>
    (data.bloggers || []).filter(
      (b) => state.platform === "all" || b.platform === state.platform
    );

  const updateBloggerDropdownLabel = () => {
    const btn = document.getElementById("blogger-dropdown-btn");
    const labelEl = document.getElementById("blogger-dropdown-label");
    if (!btn || !labelEl) return;
    const count = state.authorIds.size;
    if (count === 0) {
      labelEl.textContent = "博主：全部";
      btn.classList.remove("has-selection");
    } else if (count === 1) {
      const onlyId = Array.from(state.authorIds)[0];
      const b = (data.bloggers || []).find((x) => x.id === onlyId);
      labelEl.textContent = `博主：${b ? b.name : "已选 1 位"}`;
      btn.classList.add("has-selection");
    } else {
      labelEl.textContent = `博主：已选 ${count} 位`;
      btn.classList.add("has-selection");
    }
  };

  const renderBloggers = () => {
    const listEl = document.getElementById("blogger-dropdown-list");
    if (!listEl) return;
    const bloggers = getVisibleBloggers();
    const fq = state.bloggerFilter.trim().toLowerCase();
    const matched = fq
      ? bloggers.filter((b) => (b.name || "").toLowerCase().includes(fq) || (b.handle || "").toLowerCase().includes(fq))
      : bloggers;

    updateBloggerDropdownLabel();

    if (!matched.length) {
      listEl.innerHTML = `<div style="padding:12px;text-align:center;font-size:12px;color:var(--text-muted);">无匹配博主</div>`;
      return;
    }
    listEl.innerHTML = matched
      .map((b) => {
        const checked = state.authorIds.has(b.id) ? "checked" : "";
        const dotCls = PLATFORM_DOT_CLASS[b.platform] || "dot-x";
        const platLabel = PLATFORM_NAMES[b.platform] || b.platform;
        return `<label class="blogger-option">
          <input type="checkbox" value="${escapeHtml(b.id)}" ${checked} />
          <span class="dot ${dotCls}"></span>
          <span class="blogger-option-name">${escapeHtml(b.name)}</span>
          <span class="blogger-option-plat">${escapeHtml(platLabel)}</span>
        </label>`;
      })
      .join("");
  };

  const getMasonryColumnCount = () => {
    if (window.innerWidth <= 600) return 1;
    if (window.innerWidth <= 900) return 2;
    return 3;
  };

  let lastMasonryCols = getMasonryColumnCount();

  const renderFeed = () => {
    const feedEl = document.getElementById("feed");
    const emptyEl = document.getElementById("empty-state");
    feedEl.className = state.layout === "masonry" ? "feed-masonry" : "feed-timeline";

    const parseTs = (iso) => {
      if (!iso) return -Infinity;
      const t = new Date(iso).getTime();
      return Number.isNaN(t) ? -Infinity : t;
    };

    const q = state.query.trim().toLowerCase();
    const filtered = (data.posts || [])
      .filter((p) => {
        if (state.platform !== "all" && p.platform !== state.platform) return false;
        if (state.authorIds.size > 0 && !state.authorIds.has(p.author?.id)) return false;
        if (q) {
          const hay = [
            p.title,
            p.text,
            p.text_zh,
            p.quoted?.text,
            p.quoted?.text_zh,
            p.author?.name,
            p.author?.handle,
            ...(p.tags || []),
          ]
            .join(" ")
            .toLowerCase();
          if (!hay.includes(q)) return false;
        }
        return true;
      })
      .sort((a, b) => parseTs(b.created_at) - parseTs(a.created_at));

    if (!filtered.length) {
      feedEl.innerHTML = "";
      emptyEl.hidden = false;
      return;
    }
    emptyEl.hidden = true;

    if (state.layout === "masonry") {
      const cols = getMasonryColumnCount();
      lastMasonryCols = cols;
      if (cols <= 1) {
        feedEl.innerHTML = `<div class="masonry-col">${filtered.map(renderCard).join("")}</div>`;
      } else {
        feedEl.innerHTML = Array.from({ length: cols }, () => '<div class="masonry-col"></div>').join("");
        const colEls = Array.from(feedEl.children);
        const tmp = document.createElement("div");
        filtered.forEach((post, idx) => {
          tmp.innerHTML = renderCard(post);
          const cardEl = tmp.firstElementChild;
          if (!cardEl) return;
          let targetIdx = idx;
          if (idx >= cols) {
            targetIdx = 0;
            let minH = colEls[0].offsetHeight;
            for (let c = 1; c < cols; c++) {
              const h = colEls[c].offsetHeight;
              if (h < minH) {
                minH = h;
                targetIdx = c;
              }
            }
          }
          colEls[targetIdx].appendChild(cardEl);
        });
      }
    } else {
      feedEl.innerHTML = filtered.map(renderCard).join("");
    }
  };

  let xhsCarouselState = null;

  const setXhsSlide = (newIdx) => {
    if (!xhsCarouselState || !xhsCarouselState.imgs.length) return;
    const total = xhsCarouselState.imgs.length;
    const idx = ((newIdx % total) + total) % total;
    xhsCarouselState.idx = idx;
    const src = getMediaSrc(xhsCarouselState.imgs[idx]);
    const mainImg = document.getElementById("xhs-carousel-img");
    if (mainImg) mainImg.src = src;
    const counter = document.getElementById("xhs-carousel-counter");
    if (counter) counter.textContent = `${idx + 1} / ${total}`;
    document.querySelectorAll(".xhs-thumb").forEach((el, i) => {
      el.classList.toggle("active", i === idx);
    });
  };

  const openXhsModal = (post) => {
    const modal = document.getElementById("xhs-modal");
    const content = document.getElementById("xhs-dialog-content");
    const a = post.author || {};
    const m = post.metrics || {};
    const imgs = (post.media || []).filter((x) => (x.type || "image") === "image");
    xhsCarouselState = { imgs, idx: 0 };

    const mediaSide = imgs.length
      ? `<div class="xhs-dialog-media">
          <div class="xhs-carousel-stage">
            <img id="xhs-carousel-img" src="${escapeHtml(getMediaSrc(imgs[0]))}" alt="${escapeHtml(post.title || "")}" style="cursor:zoom-in;" />
            ${
              imgs.length > 1
                ? `<button type="button" class="carousel-btn prev" id="xhs-prev" aria-label="上一张">‹</button>
                   <button type="button" class="carousel-btn next" id="xhs-next" aria-label="下一张">›</button>
                   <span class="xhs-carousel-counter" id="xhs-carousel-counter">1 / ${imgs.length}</span>`
                : ""
            }
          </div>
          ${
            imgs.length > 1
              ? `<div class="xhs-thumbs">
                  ${imgs
                    .map(
                      (img, i) =>
                        `<button type="button" class="xhs-thumb ${i === 0 ? "active" : ""}" data-xhs-idx="${i}" aria-label="第 ${i + 1} 张">
                          <img src="${escapeHtml(getMediaSrc(img))}" alt="" loading="lazy" />
                        </button>`
                    )
                    .join("")}
                </div>`
              : ""
          }
        </div>`
      : `<div class="xhs-dialog-media"><div class="media-placeholder">暂无配图</div></div>`;

    const tagsHtml = (post.tags || [])
      .map((t) => `<span>${escapeHtml(String(t).startsWith("#") ? t : `#${t}`)}</span>`)
      .join("");

    content.innerHTML = `
      ${mediaSide}
      <div class="xhs-dialog-body">
        <div style="display:flex;align-items:center;justify-content:space-between;gap:8px;">
          <div style="display:flex;align-items:center;gap:8px;">
            ${renderAvatar(a, "xhs")}
            <div>
              <a class="author-link" style="font-weight:700;font-size:14px;" href="${escapeHtml(a.profile_url || post.url || "#")}" target="_blank" rel="noopener noreferrer">${escapeHtml(a.name || "")}</a>
              <div style="font-size:12px;color:var(--text-muted);">${escapeHtml(formatTime(post.created_at))}${post.location ? ` · ${escapeHtml(post.location)}` : ""}</div>
            </div>
          </div>
          <a class="platform-badge badge-xhs" href="${escapeHtml(normalizePostUrl(post))}" target="_blank" rel="noopener noreferrer">原帖 ↗</a>
        </div>
        <h2>${escapeHtml(post.title || "小红书笔记")}</h2>
        <div class="xhs-dialog-text">${formatRichText(post.text || "")}</div>
        ${tagsHtml ? `<div class="xhs-dialog-tags">${tagsHtml}</div>` : ""}
        <div style="margin-top:auto;padding-top:12px;border-top:1px solid var(--border);display:flex;gap:18px;font-size:13px;color:var(--text-muted);">
          <span>♥ 赞 ${formatCount(m.likes)}</span>
          <span>★ 收藏 ${formatCount(m.bookmarks)}</span>
          <span>💬 评论 ${formatCount(m.comments)}</span>
        </div>
      </div>
    `;
    modal.hidden = false;

    const prevBtn = document.getElementById("xhs-prev");
    const nextBtn = document.getElementById("xhs-next");
    if (prevBtn) prevBtn.addEventListener("click", () => setXhsSlide(xhsCarouselState.idx - 1));
    if (nextBtn) nextBtn.addEventListener("click", () => setXhsSlide(xhsCarouselState.idx + 1));
    content.querySelectorAll(".xhs-thumb").forEach((btn) => {
      btn.addEventListener("click", () => setXhsSlide(Number(btn.dataset.xhsIdx)));
    });
    const mainImg = document.getElementById("xhs-carousel-img");
    if (mainImg) {
      mainImg.addEventListener("click", () => {
        const list = (xhsCarouselState.imgs || []).map((it) => getMediaSrc(it)).filter(Boolean);
        openLightbox(list.length ? list : [mainImg.src], xhsCarouselState.idx || 0);
      });
    }
  };

  // Init metadata
  if (data.site?.title) {
    document.title = data.site.title;
    document.getElementById("site-title").textContent = data.site.title;
  }
  const updatedText = data.generated_at
    ? `最后更新：${formatTime(data.generated_at)} · 共 ${(data.posts || []).length} 条帖子`
    : `共 ${(data.posts || []).length} 条帖子`;
  document.getElementById("site-updated").textContent = updatedText;

  const hasDemo = (data.posts || []).some((p) => p.is_demo);
  document.getElementById("demo-banner").hidden = !hasDemo;

  // Bind controls
  document.querySelectorAll("#platform-tabs .tab").forEach((el) => {
    el.classList.toggle("active", el.dataset.platform === state.platform);
  });

  document.getElementById("platform-tabs").addEventListener("click", (e) => {
    const btn = e.target.closest("button[data-platform]");
    if (!btn) return;
    state.platform = btn.dataset.platform;
    state.authorIds.clear();
    document.querySelectorAll("#platform-tabs .tab").forEach((el) => {
      el.classList.toggle("active", el === btn);
    });
    persistFilterState();
    sessionStorage.setItem("feed-scroll-y", "0");
    renderBloggers();
    renderFeed();
  });

  const bloggerDropdownEl = document.getElementById("blogger-dropdown");
  const bloggerBtnEl = document.getElementById("blogger-dropdown-btn");
  const bloggerMenuEl = document.getElementById("blogger-dropdown-menu");
  const bloggerFilterInputEl = document.getElementById("blogger-filter-input");

  const closeBloggerDropdown = () => {
    if (!bloggerMenuEl || bloggerMenuEl.hidden) return;
    bloggerMenuEl.hidden = true;
    bloggerBtnEl?.setAttribute("aria-expanded", "false");
  };

  bloggerBtnEl?.addEventListener("click", (e) => {
    e.stopPropagation();
    const opening = bloggerMenuEl.hidden;
    bloggerMenuEl.hidden = !opening;
    bloggerBtnEl.setAttribute("aria-expanded", opening ? "true" : "false");
    if (opening) {
      if (window.innerWidth <= 600) {
        const rect = bloggerBtnEl.getBoundingClientRect();
        const top = Math.round(rect.bottom + 6);
        const avail = Math.max(180, window.innerHeight - top - 16);
        bloggerMenuEl.style.top = `${top}px`;
        bloggerMenuEl.style.maxHeight = `${avail}px`;
      } else {
        bloggerMenuEl.style.top = "";
        bloggerMenuEl.style.maxHeight = "";
        if (!window.matchMedia("(pointer: coarse)").matches) {
          bloggerFilterInputEl?.focus();
        }
      }
    }
  });

  bloggerMenuEl?.addEventListener("click", (e) => {
    e.stopPropagation();
  });

  bloggerFilterInputEl?.addEventListener("input", (e) => {
    state.bloggerFilter = e.target.value;
    renderBloggers();
  });

  document.getElementById("blogger-dropdown-list")?.addEventListener("change", (e) => {
    const cb = e.target.closest("input[type='checkbox']");
    if (!cb) return;
    if (cb.checked) {
      state.authorIds.add(cb.value);
    } else {
      state.authorIds.delete(cb.value);
    }
    updateBloggerDropdownLabel();
    persistFilterState();
    sessionStorage.setItem("feed-scroll-y", "0");
    renderFeed();
  });

  document.getElementById("blogger-select-all")?.addEventListener("click", () => {
    const bloggers = getVisibleBloggers();
    const fq = state.bloggerFilter.trim().toLowerCase();
    const targets = fq
      ? bloggers.filter((b) => (b.name || "").toLowerCase().includes(fq) || (b.handle || "").toLowerCase().includes(fq))
      : bloggers;
    targets.forEach((b) => state.authorIds.add(b.id));
    persistFilterState();
    sessionStorage.setItem("feed-scroll-y", "0");
    renderBloggers();
    renderFeed();
  });

  document.getElementById("blogger-clear-all")?.addEventListener("click", () => {
    state.authorIds.clear();
    persistFilterState();
    sessionStorage.setItem("feed-scroll-y", "0");
    renderBloggers();
    renderFeed();
  });

  document.addEventListener("click", (e) => {
    if (bloggerDropdownEl && !bloggerDropdownEl.contains(e.target)) {
      closeBloggerDropdown();
    }
  });

  window.addEventListener("resize", () => {
    if (state.layout === "masonry") {
      const nextCols = getMasonryColumnCount();
      if (nextCols !== lastMasonryCols) {
        renderFeed();
      }
    }
  });

  document.getElementById("search-input").addEventListener("input", (e) => {
    state.query = e.target.value;
    renderFeed();
  });

  document.getElementById("layout-toggle").addEventListener("click", () => {
    state.layout = state.layout === "timeline" ? "masonry" : "timeline";
    localStorage.setItem("feed-layout", state.layout);
    renderFeed();
  });

  document.getElementById("theme-toggle").addEventListener("click", () => {
    state.theme = state.theme === "dark" ? "light" : "dark";
    applyTheme();
  });

  // Delegated clicks inside feed
  document.getElementById("feed").addEventListener("click", (e) => {
    // Toggle original text for translated X posts
    const transBtn = e.target.closest(".x-trans-toggle");
    if (transBtn) {
      e.stopPropagation();
      const wrap = transBtn.closest(".x-trans-wrap");
      const origEl = wrap?.querySelector(".x-text-orig");
      const actionEl = transBtn.querySelector(".x-trans-action");
      if (origEl) {
        const willShow = origEl.hidden;
        origEl.hidden = !willShow;
        transBtn.setAttribute("aria-expanded", willShow ? "true" : "false");
        if (actionEl) actionEl.textContent = willShow ? "隐藏原文" : "显示原文";
      }
      return;
    }

    // Carousel button (IG)
    const cBtn = e.target.closest(".carousel-btn");
    if (cBtn) {
      e.stopPropagation();
      const mediaBox = cBtn.closest(".ig-media");
      const article = cBtn.closest("article[data-id]");
      const post = (data.posts || []).find((p) => p.id === article?.dataset.id);
      if (!post) return;
      const imgs = (post.media || []).filter((x) => (x.type || "image") === "image");
      let idx = Number(mediaBox.dataset.carouselIdx || 0);
      idx = (idx + Number(cBtn.dataset.dir) + imgs.length) % imgs.length;
      mediaBox.dataset.carouselIdx = String(idx);
      const imgEl = mediaBox.querySelector("img");
      const src = getMediaSrc(imgs[idx]);
      imgEl.src = src;
      imgEl.dataset.lightbox = src;
      mediaBox.querySelectorAll(".carousel-dots span").forEach((dot, i) => {
        dot.classList.toggle("active", i === idx);
      });
      return;
    }

    // Lightbox image
    const lbImg = e.target.closest("img[data-lightbox]");
    if (lbImg) {
      e.stopPropagation();
      const card = lbImg.closest("[data-id]");
      const galleryEl = lbImg.closest("[data-gallery]");
      const igBox = lbImg.closest(".ig-media");
      let list = [];
      let startIdx = Number(lbImg.dataset.idx || 0);
      if (card) {
        const post = (data.posts || []).find((p) => p.id === card.dataset.id);
        if (post) {
          if (galleryEl?.dataset.gallery === "quoted" && Array.isArray(post.quoted?.images)) {
            list = post.quoted.images
              .filter((x) => typeof x === "string" || (x.type || "image") === "image")
              .map((x) => getMediaSrc(x))
              .filter(Boolean);
          } else {
            list = (post.media || [])
              .filter((x) => (x.type || "image") === "image")
              .map((x) => getMediaSrc(x))
              .filter(Boolean);
            if (igBox) {
              startIdx = Number(igBox.dataset.carouselIdx || 0);
            }
          }
        }
      }
      if (!list.length) {
        list = [lbImg.dataset.lightbox];
        startIdx = 0;
      }
      openLightbox(list, startIdx);
      return;
    }

    // Author link should navigate directly without opening modal
    if (e.target.closest("a[data-author-link]")) {
      return;
    }

    // Xiaohongshu card detail modal
    const xhsCard = e.target.closest("article[data-xhs-id]");
    if (xhsCard) {
      const post = (data.posts || []).find((p) => p.id === xhsCard.dataset.xhsId);
      if (post) openXhsModal(post);
    }
  });

  // Lightbox gallery state & swipe navigation
  const lightboxEl = document.getElementById("lightbox");
  const lightboxImgEl = document.getElementById("lightbox-img");
  const lightboxPrevEl = document.getElementById("lightbox-prev");
  const lightboxNextEl = document.getElementById("lightbox-next");
  const lightboxCounterEl = document.getElementById("lightbox-counter");
  const lightboxStageEl = document.getElementById("lightbox-stage");
  const lightboxState = { list: [], idx: 0 };

  const renderLightboxSlide = () => {
    const { list, idx } = lightboxState;
    if (!list.length) return;
    lightboxImgEl.src = list[idx];
    const multi = list.length > 1;
    lightboxPrevEl.hidden = !multi;
    lightboxNextEl.hidden = !multi;
    lightboxCounterEl.hidden = !multi;
    if (multi) {
      lightboxCounterEl.textContent = `${idx + 1} / ${list.length}`;
    }
  };

  const openLightbox = (list, startIdx = 0) => {
    if (!list || !list.length) return;
    lightboxState.list = list;
    lightboxState.idx = ((startIdx % list.length) + list.length) % list.length;
    renderLightboxSlide();
    lightboxEl.hidden = false;
  };

  const stepLightbox = (delta) => {
    if (lightboxState.list.length <= 1) return;
    const len = lightboxState.list.length;
    lightboxState.idx = (lightboxState.idx + delta + len) % len;
    renderLightboxSlide();
  };

  // Close modals
  const closeLightbox = () => {
    lightboxEl.hidden = true;
    lightboxImgEl.style.transform = "";
  };
  const closeXhsModal = () => {
    document.getElementById("xhs-modal").hidden = true;
  };

  lightboxPrevEl.addEventListener("click", (e) => {
    e.stopPropagation();
    stepLightbox(-1);
  });
  lightboxNextEl.addEventListener("click", (e) => {
    e.stopPropagation();
    stepLightbox(1);
  });
  document.getElementById("lightbox-close").addEventListener("click", closeLightbox);
  lightboxEl.addEventListener("click", (e) => {
    if (e.target === lightboxEl || e.target === lightboxStageEl) closeLightbox();
  });

  // Touch swipe in lightbox
  let lbTouchStartX = 0;
  let lbTouchStartY = 0;
  let lbTouchDx = 0;
  let lbSwiping = false;

  lightboxStageEl.addEventListener(
    "touchstart",
    (e) => {
      if (e.touches.length !== 1 || lightboxState.list.length <= 1) return;
      lbTouchStartX = e.touches[0].clientX;
      lbTouchStartY = e.touches[0].clientY;
      lbTouchDx = 0;
      lbSwiping = true;
      lightboxImgEl.style.transition = "none";
    },
    { passive: true }
  );

  lightboxStageEl.addEventListener(
    "touchmove",
    (e) => {
      if (!lbSwiping || e.touches.length !== 1) return;
      const dx = e.touches[0].clientX - lbTouchStartX;
      const dy = e.touches[0].clientY - lbTouchStartY;
      if (Math.abs(dx) > Math.abs(dy)) {
        lbTouchDx = dx;
        lightboxImgEl.style.transform = `translateX(${dx * 0.35}px)`;
      }
    },
    { passive: true }
  );

  const finishLightboxTouch = () => {
    if (!lbSwiping) return;
    lbSwiping = false;
    lightboxImgEl.style.transition = "";
    lightboxImgEl.style.transform = "";
    if (Math.abs(lbTouchDx) > 45) {
      stepLightbox(lbTouchDx < 0 ? 1 : -1);
    }
    lbTouchDx = 0;
  };
  lightboxStageEl.addEventListener("touchend", finishLightboxTouch, { passive: true });
  lightboxStageEl.addEventListener("touchcancel", finishLightboxTouch, { passive: true });

  document.getElementById("xhs-modal-close").addEventListener("click", closeXhsModal);
  document.getElementById("xhs-modal").addEventListener("click", (e) => {
    if (e.target.id === "xhs-modal") closeXhsModal();
  });
  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape") {
      closeLightbox();
      closeXhsModal();
      closeBloggerDropdown();
    } else if (!lightboxEl.hidden) {
      if (e.key === "ArrowLeft") stepLightbox(-1);
      else if (e.key === "ArrowRight") stepLightbox(1);
    } else if (!document.getElementById("xhs-modal").hidden) {
      if (e.key === "ArrowLeft") setXhsSlide(xhsCarouselState.idx - 1);
      else if (e.key === "ArrowRight") setXhsSlide(xhsCarouselState.idx + 1);
    }
  });

  // Progressive scroll-driven hide/reveal for topbar + back-to-top button
  const topbarEl = document.querySelector(".topbar");
  const searchInputEl = document.getElementById("search-input");
  const backToTopBtn = document.createElement("button");
  backToTopBtn.type = "button";
  backToTopBtn.className = "back-to-top";
  backToTopBtn.title = "回到顶部";
  backToTopBtn.setAttribute("aria-label", "回到顶部");
  backToTopBtn.innerHTML =
    '<svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="2.2"><path d="m18 15-6-6-6 6"/></svg>';
  document.body.appendChild(backToTopBtn);
  backToTopBtn.addEventListener("click", () => {
    window.scrollTo({ top: 0, behavior: "smooth" });
  });

  if (topbarEl) {
    let lastScrollY = Math.max(0, window.scrollY || 0);
    let hiddenOffset = 0;
    let ticking = false;

    const updateTopbarOnScroll = () => {
      ticking = false;
      const currentY = Math.max(0, window.scrollY || 0);
      const delta = currentY - lastScrollY;
      lastScrollY = currentY;

      const maxHide = topbarEl.offsetHeight || 120;
      const isSearching = document.activeElement === searchInputEl;

      if (currentY <= 8 || isSearching) {
        hiddenOffset = 0;
      } else if (delta > 0) {
        // Scrolling down: progressively hide
        hiddenOffset = Math.min(maxHide, hiddenOffset + delta);
      } else if (delta < 0) {
        // Scrolling up (direction reversed): progressively reveal
        hiddenOffset = Math.max(0, hiddenOffset + delta);
      }

      const ratio = maxHide > 0 ? hiddenOffset / maxHide : 0;
      topbarEl.style.transform = `translate3d(0, -${hiddenOffset.toFixed(1)}px, 0)`;
      topbarEl.style.opacity = String(Math.max(0, 1 - ratio * 0.85).toFixed(3));
      topbarEl.style.pointerEvents = ratio > 0.95 ? "none" : "";
      topbarEl.classList.toggle("is-floating", currentY > 24 && hiddenOffset < maxHide);

      backToTopBtn.classList.toggle("visible", currentY > 420);
      sessionStorage.setItem("feed-scroll-y", String(Math.round(currentY)));
    };

    window.addEventListener(
      "scroll",
      () => {
        if (!ticking) {
          ticking = true;
          requestAnimationFrame(updateTopbarOnScroll);
        }
      },
      { passive: true }
    );

    searchInputEl?.addEventListener("focus", () => {
      hiddenOffset = 0;
      topbarEl.style.transform = "translate3d(0, 0, 0)";
      topbarEl.style.opacity = "1";
      topbarEl.style.pointerEvents = "";
    });
  }

  applyTheme();
  persistFilterState();
  renderBloggers();
  renderFeed();

  const savedScrollY = Number(sessionStorage.getItem("feed-scroll-y") || 0);
  if (savedScrollY > 0) {
    requestAnimationFrame(() => window.scrollTo(0, savedScrollY));
  }
})();
