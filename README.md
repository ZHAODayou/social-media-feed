# 多平台博主订阅聚合（GitHub Pages + RSS）

聚合 **微博 / 小红书 / Instagram / X** 关注博主的最新帖子，保留各自原平台的卡片排版风格，本地转存图片防盗链/防失效，并自动生成 `feed.xml`（RSS 2.0）发布到 GitHub Pages。

每次同步都按发布时间滚动保留最近 14 天的帖子，并删除不再引用的媒体。无法确定发布时间的帖子不收录。

## 目录结构

```text
.
├── data/
│   ├── bloggers.json          # 站点配置与关注博主列表
│   └── posts.json             # 抓取并去重后的帖子数据
├── scripts/
│   ├── mirror_media.py        # 下载并转存图片/头像到 site/assets/media/
│   └── build.py               # 生成 site/data.js 与 site/feed.xml
├── site/
│   ├── index.html             # 聚合页面入口
│   ├── styles.css             # 微博 / 小红书 / Instagram / X 仿原生样式
│   ├── app.js                 # 筛选、搜索、瀑布流、灯箱与笔记详情弹窗
│   ├── data.js                # 自动生成的数据包
│   ├── feed.xml               # 自动生成的 RSS 2.0 订阅源
│   └── assets/media/          # 本地转存的图片和头像
└── .github/workflows/
    └── deploy-pages.yml       # 自动部署 site/ 到 GitHub Pages
```

## 常用命令

1. **转存远程图片到本地**（避免防盗链和链接过期）：
   ```powershell
   python scripts/mirror_media.py
   ```
2. **重新生成聚合数据与 RSS (`site/feed.xml`)**：
   ```powershell
   python scripts/build.py
   ```
3. **本地预览**：直接用浏览器打开 `site/index.html` 即可（使用 `site/data.js`，无跨域问题）。

## 启用 GitHub Pages

1. 将本仓库推送到 GitHub 的 `main` 分支；
2. 在仓库 **Settings → Pages → Build and deployment** 中，将 **Source** 设为 **GitHub Actions**；
3. 将 `data/bloggers.json` 里的 `site.base_url` 替换为你的实际地址：
   `https://<你的用户名>.github.io/<仓库名>`
4. 运行一次 `python scripts/build.py` 并提交推送，即可在以下地址访问：
   - 聚合网页：`https://<你的用户名>.github.io/<仓库名>/`
   - RSS 订阅：`https://<你的用户名>.github.io/<仓库名>/feed.xml`
