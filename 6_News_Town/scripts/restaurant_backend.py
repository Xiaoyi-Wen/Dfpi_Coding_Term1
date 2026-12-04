"""
餐厅 · 后端模块（给 server.py 调用；格式按「后端」会话的约定，样板见 dummy_backend.py）

  start(ids)       → key。先把这袋新闻的卡片做好（Blender 的 Python 里没有 spaCy），
                     同一袋新闻（不管顺序）总是同一个 key。
  blender_job(key) → None（这袋菜已经做好）
                     或 {"script": food_plate_blender.py, "args": ["--glb", 结果文件夹, id, ...]}
                     由 server.py 排队、经 MCP 交给开着的 Blender 执行。这里不启动 Blender。
  status(key)      → {"state": "new" / "done" / "error", "progress", "files", ...}

结果都在 raw/restaurant/<key>/：
  bag.json      这袋新闻的编号（start 写）
  matches.json  每篇新闻配到哪种食物、哪一块、多少克（start 先写一份，玻璃柜马上能摆；Blender 做完会再写一份，内容相同）
  menu.json     菜单书：每篇新闻的标题、日期、原文段落 + 配到的食物（start 写；原文有版权，只在本机）
  progress.json Blender 运行中的进度（摆盘脚本写）
  dish.png      渲染图
  dish.glb      给网页的模型（最后写出，有它就算做好了）
  error.json    出错说明（摆盘脚本写）

命令行小测试（在 6_News_Town 里）：
    python scripts/restaurant_backend.py 3194696 3194381 3194462 3194377
"""

import hashlib, json, re, sys
from pathlib import Path

HERE = Path(__file__).resolve().parent              # 6_News_Town/scripts
OUT = HERE.parent / "raw" / "restaurant"
SCRIPT = HERE / "food_plate_blender.py"
FILES = ["dish.glb", "dish.png", "matches.json", "menu.json"]
EARLY = ["matches.json", "menu.json"]               # 还没做好时就能给网页的文件（玻璃柜、菜单书）
ARTICLES = [HERE.parent / "raw" / "today" / "articles.jsonl",                 # 今日报纸的原文
            HERE.parent.parent / "3_News_Kitchen" / "data" / "articles.jsonl"]  # 历史新闻的原文


def key_of(ids):
    """同一袋新闻（不管顺序）→ 同一个 key：排好序的编号算 md5，取前 10 位"""
    return hashlib.md5(",".join(sorted(map(str, ids))).encode()).hexdigest()[:10]


def _ids(key):
    return json.loads((OUT / key / "bag.json").read_text(encoding="utf-8"))["ids"]


def start(ids):
    ids = sorted(map(str, ids))                     # 排好序：同一袋不管顺序，配出来的食物也一样
    if not 1 <= len(ids) <= 8:
        raise ValueError(f"一袋要 1–8 篇新闻，现在是 {len(ids)} 篇")
    key = key_of(ids)
    d = OUT / key
    if all((d / f).exists() for f in ("dish.glb", *EARLY)):      # 做过了
        return key
    sys.path.insert(0, str(HERE))
    from food_match import FoodMatcher, load_news
    cards = load_news(ids)                          # 没有卡片的新闻在这里现场做一张（存进 raw/cards/）
    d.mkdir(parents=True, exist_ok=True)
    (d / "bag.json").write_text(json.dumps({"ids": ids}), encoding="utf-8")
    if not (d / "dish.glb").exists():
        (d / "error.json").unlink(missing_ok=True)  # 上次失败的袋再交：清掉旧的出错说明，重新排队
    matches =FoodMatcher().match_bag(cards)        # 和 Blender 摆盘用同一个函数，结果相同
    _write(d / "matches.json", matches)
    _write(d / "menu.json", menu(matches))
    return key


def _write(path, obj):
    tmp = path.with_suffix(".tmp")                  # 先写临时文件再改名：网页不会读到写了一半的文件
    tmp.write_text(json.dumps(obj, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(path)


def paragraphs(body):
    """原文 → 段落。抓下来的正文没有换行，按句子大约每 3 句分一段，方便在书页上排版。"""
    body = (body or "").strip()
    if "\n" in body:
        return [p.strip() for p in body.split("\n") if p.strip()]
    sents = re.split(r"(?<=[.!?”\"])\s+(?=[A-Z“\"‘'(])", body)
    out, cur = [], []
    for x in sents:
        cur.append(x)
        if len(cur) >= 3 or sum(len(c) for c in cur) > 420:
            out.append(" ".join(cur)); cur = []
    if cur:
        out.append(" ".join(cur))
    return out


def menu(matches):
    """菜单书的内容：每篇一道菜（食物 + 重量），后面跟新闻原文"""
    want = {m["id"] for m in matches}
    found = {}
    for path in ARTICLES:
        if not path.exists():
            continue
        for line in open(path, encoding="utf-8"):
            a = json.loads(line)
            if str(a["id"]) in want and str(a["id"]) not in found:
                found[str(a["id"])] = a
    return [{"id": m["id"], "title": m["title"], "food": m["food"], "weight_g": m["weight_g"],
             "date": found.get(m["id"], {}).get("date", ""), "words": found.get(m["id"], {}).get("words", 0),
             "paragraphs": paragraphs(found.get(m["id"], {}).get("body", "")) or [found.get(m["id"], {}).get("excerpt", "")]}
            for m in matches]


def blender_job(key):
    d = OUT / key
    if (d / "dish.glb").exists() or not (d / "bag.json").exists():
        return None
    return {"script": str(SCRIPT), "args": ["--glb", str(d), *_ids(key)]}


def status(key):
    d = OUT / key
    if not (d / "bag.json").exists():
        return {"state": "error", "progress": 0, "files": [], "error": "没有这个 key"}
    if (d / "dish.glb").exists():
        out = {"state": "done", "progress": 1, "files": [f for f in FILES if (d / f).exists()]}
        if (d / "matches.json").exists():           # 网页上要显示每篇配到了什么
            out["matches"] = [{k: m[k] for k in ("id", "title", "food", "weight_g")}
                              for m in json.loads((d / "matches.json").read_text(encoding="utf-8"))]
        return out
    early = [f for f in EARLY if (d / f).exists()]  # 玻璃柜和菜单书不用等 Blender
    if (d / "error.json").exists():
        err = json.loads((d / "error.json").read_text(encoding="utf-8")).get("error", "")
        return {"state": "error", "progress": 0, "files": early, "error": err}
    return {"state": "new", "progress": 0, "files": early}


if __name__ == "__main__":
    k = start(sys.argv[1:])
    print("key:", k)
    print("blender_job:", blender_job(k))
    print("status:", status(k))
