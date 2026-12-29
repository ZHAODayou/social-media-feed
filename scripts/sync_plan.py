import json
from pathlib import Path

bloggers = json.loads(Path("data/bloggers.json").read_text(encoding="utf-8"))["bloggers"]
posts = json.loads(Path("data/posts.json").read_text(encoding="utf-8"))
seen_path = Path("data/seen_ids.json")
seen = json.loads(seen_path.read_text(encoding="utf-8")) if seen_path.exists() else {}

known = {}
for p in posts:
    aid = p.get("author", {}).get("id")
    if aid and p["id"] not in known.get(aid, []):
        known.setdefault(aid, []).append(p["id"])

for aid, pids in seen.items():
    for pid in pids:
        if pid not in known.get(aid, []):
            known.setdefault(aid, []).append(pid)

for b in bloggers:
    bid = b["id"]
    ids = known.get(bid, [])[:8]
    print(f"{b['platform']}\t{bid}\t{b['name']}\t{b['profile_url']}\tknown={','.join(ids)}")
