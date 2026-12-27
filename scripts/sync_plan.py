import json
from pathlib import Path

bloggers = json.loads(Path("data/bloggers.json").read_text(encoding="utf-8"))["bloggers"]
posts = json.loads(Path("data/posts.json").read_text(encoding="utf-8"))

known = {}
for p in posts:
    aid = p.get("author", {}).get("id")
    if aid:
        known.setdefault(aid, []).append(p["id"])

for b in bloggers:
    bid = b["id"]
    ids = known.get(bid, [])[:5]
    print(f"{b['platform']}\t{bid}\t{b['name']}\t{b['profile_url']}\tknown={','.join(ids)}")
