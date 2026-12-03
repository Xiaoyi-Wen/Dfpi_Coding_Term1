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
  progress.json Blender 运行中的进度（摆盘脚本写）
  dish.png      渲染图
  matches.json  每篇新闻配到哪种食物、哪一块、多少克
  dish.glb      给网页的模型（最后写出，有它就算做好了）
  error.json    出错说明（摆盘脚本写）

命令行小测试（在 6_News_Town 里）：
    python scripts/restaurant_backend.py 3194696 3194381 3194462 3194377
"""

import hashlib, json, sys
from pathlib import Path

HERE = Path(__file__).resolve().parent              # 6_News_Town/scripts
OUT = HERE.parent / "raw" / "restaurant"
SCRIPT = HERE / "food_plate_blender.py"
FILES = ["dish.glb", "dish.png", "matches.json"]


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
    if (d / "dish.glb").exists():                   # 做过了
        return key
    sys.path.insert(0, str(HERE))
    from food_match import load_news
    load_news(ids)                                  # 没有卡片的新闻在这里现场做一张（存进 raw/cards/）
    d.mkdir(parents=True, exist_ok=True)
    (d / "bag.json").write_text(json.dumps({"ids": ids}), encoding="utf-8")
    return key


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
    if (d / "error.json").exists():
        err = json.loads((d / "error.json").read_text(encoding="utf-8")).get("error", "")
        return {"state": "error", "progress": 0, "files": [], "error": err}
    return {"state": "new", "progress": 0, "files": []}


if __name__ == "__main__":
    k = start(sys.argv[1:])
    print("key:", k)
    print("blender_job:", blender_job(k))
    print("status:", status(k))
