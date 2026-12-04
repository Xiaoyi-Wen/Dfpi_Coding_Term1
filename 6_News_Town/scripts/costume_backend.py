"""
服装店 · 后端模块（给 server.py 调用；格式按「后端」会话的约定，样板见 dummy_backend.py）

  start(ids)       → key。读这袋新闻的卡片 → 每篇按"模糊/强化词密度排名"配一件衣服（衣服库 79 件按膨胀度排，取同样位置）
                     → 读衣服库缓存，按新闻配色 + 笔迹印花上色（每件约 0.2 秒）。同一袋新闻（不管顺序）总是同一个 key。
  blender_job(key) → None（已经做好）
                     或 {"script": costume_relief_blender.py, "args": ["--glb", 结果文件夹]}
                     由 server.py 排队、经 MCP 交给开着的 Blender 执行。这里不启动 Blender。
  status(key)      → {"state": "new" / "done" / "error", "progress", "files", "garments": [...]}

结果都在 raw/costume/<key>/：
  bag.json        这袋新闻的编号（start 写）
  garments.json   每篇新闻配到哪件衣服 + 给 Blender 的文件路径（start 写，网页不等 Blender 就能列出来）
  story.json      吊牌背面：每篇新闻的日期、字数、原文链接、原文分段、模糊/强化词（start 写；原文有版权，只在本机）
  front_<k>.png、back_<k>.png、grid_<k>.npz   第 k 件衣服的正 / 背面贴图和高度网格（start 写）
  arm_<k>.png     第 k 件衣服照片里人台手臂的位置（只有认出手臂的才有；网页试衣间读）
  progress.json   Blender 运行中的进度；error.json 出错说明（Blender 脚本写）
  shop.png        橱窗渲染图
  costume.glb     给网页的模型（最后写出，有它就算做好了）

要先跑过 scripts/5_costume_library.py（衣服库缓存）。

命令行小测试（在 6_News_Town 里）：
    python scripts/costume_backend.py 3194696 3194381 3194462
"""

import hashlib, importlib.util, json, sys
from pathlib import Path

HERE = Path(__file__).resolve().parent              # 6_News_Town/scripts
ROOT = HERE.parent                                  # 6_News_Town/
OUT = ROOT / "raw" / "costume"
SCRIPT = HERE / "costume_relief_blender.py"
FILES = ["costume.glb", "shop.png", "garments.json", "story.json"]
EARLY = ["garments.json", "story.json"]             # 还没做好时就能给网页的文件（人台、说明牌、吊牌）
ARTICLES = [(ROOT / "raw" / "today" / "articles.jsonl", ROOT / "raw" / "today" / "images"),   # 今日报纸
            (ROOT.parent / "3_News_Kitchen" / "data" / "articles.jsonl", None)]               # 历史新闻
_LIB = None


def _library():
    """衣服库缓存（5_costume_library.py）：paint() 和 index.json。第一次调用时才载入"""
    global _LIB
    if _LIB is None:
        argv = sys.argv[:]                          # 它载入的 3 号脚本会清空 sys.argv，先存起来
        spec = importlib.util.spec_from_file_location("costume_library", HERE / "5_costume_library.py")
        _LIB = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(_LIB)
        sys.argv[:] = argv
    return _LIB


def key_of(ids):
    """同一袋新闻（不管顺序）→ 同一个 key：排好序的编号算 md5，取前 10 位"""
    return hashlib.md5(",".join(sorted(map(str, ids))).encode()).hexdigest()[:10]


def cards(ids):
    """读新闻卡片（新闻分析流水线 news_cards.py，raw/cards/<id>.json）；
    还没做过卡片的，从今日报纸 / 历史新闻的原文现场做一张（第一次要载入 spaCy，约 5 秒）"""
    sys.path.insert(0, str(HERE))
    import news_cards as NC
    found = {i: NC.load_card(i) for i in ids}
    missing = {i for i, c in found.items() if c is None}
    for path, images in ARTICLES:
        if not missing or not path.exists():
            continue
        for line in open(path, encoding="utf-8"):
            a = json.loads(line)
            i = str(a["id"])
            if i in missing:
                found[i] = NC.make_card(a, image_dir=images or NC.HISTORY_IMAGES)
                missing.discard(i)
    if missing:
        raise KeyError(f"找不到这些新闻的卡片或原文：{sorted(missing)}")
    return [found[i] for i in ids]


def start(ids):
    ids = sorted(map(str, ids))                     # 排好序：同一袋不管顺序，衣服的排列也一样
    if not 1 <= len(ids) <= 8:
        raise ValueError(f"一袋要 1–8 篇新闻，现在是 {len(ids)} 篇")
    key = key_of(ids)
    d = OUT / key
    if all((d / f).exists() for f in ("costume.glb", *EARLY)):   # 做过了
        return key
    if (d / "costume.glb").exists() and (d / "garments.json").exists():   # 12-04 以前做好的袋：只补吊牌
        _write(d / "story.json", [story(c) for c in cards(ids)])
        return key
    L = _library()
    lib = json.loads((L.LIB / "index.json").read_text(encoding="utf-8"))   # 79 件，按膨胀度从小到大
    d.mkdir(parents=True, exist_ok=True)
    (d / "bag.json").write_text(json.dumps({"ids": ids}), encoding="utf-8")
    items = []
    for k, c in enumerate(cards(ids)):
        rank = float(c["ranks"]["hedge_density"])
        g = lib[int(round(rank * (len(lib) - 1)))]   # 排名对排名：新闻排第几（0–1），就取膨胀度排同样位置的衣服
        f, b, grid = d / f"front_{k}.png", d / f"back_{k}.png", d / f"grid_{k}.npz"
        arm = d / f"arm_{k}.png"
        L.paint(g["id"], c["palette"], c["handwriting"], f, b, grid, arm)
        items.append(dict(news_id=str(c["id"]), title=c["title"], hedge_density=float(c["hedge_density"]),
                          hedge_rank=rank, colors=c["palette"], garment_id=g["id"], garment_name=g["name"],
                          garment_date=g["date"], bulge=g["bulge"],
                          met_url=f"https://www.metmuseum.org/art/collection/search/{g['id']}",
                          grid=str(grid.relative_to(ROOT)), texture=str(f.relative_to(ROOT)),
                          texture_back=str(b.relative_to(ROOT)),
                          arm=str(arm.relative_to(ROOT)) if arm.exists() else None))
    _write(d / "garments.json", items)
    _write(d / "story.json", [story(c) for c in cards(ids)])
    return key


def story(c, per=3):
    """吊牌背面的内容：新闻原文（卡片里分好的句子，每 3 句一段）+ 这篇的模糊/强化词（网页上标出来）"""
    sents = c.get("sentences") or [c.get("excerpt", "")]
    return dict(news_id=str(c["id"]), title=c["title"], date=c.get("date", ""), words=c.get("words", 0),
                link=c.get("link", ""), hedge_words=sorted({w for w, _ in c.get("hedge_words", [])}),
                paragraphs=[" ".join(sents[i:i + per]) for i in range(0, len(sents), per)])


def _write(path, obj):
    tmp = path.with_suffix(".tmp")                  # 先写临时文件再改名：网页不会读到写了一半的文件
    tmp.write_text(json.dumps(obj, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(path)


def blender_job(key):
    d = OUT / key
    if (d / "costume.glb").exists() or not (d / "garments.json").exists():
        return None
    return {"script": str(SCRIPT), "args": ["--glb", str(d)]}


def _garments(d):
    """网页上要显示的：每篇新闻配到了哪件衣服（不含文件路径）"""
    keep = ("news_id", "title", "hedge_density", "hedge_rank", "colors", "garment_id", "garment_name",
            "garment_date", "bulge", "met_url")
    return [{k: it[k] for k in keep} for it in json.loads((d / "garments.json").read_text(encoding="utf-8"))]


def status(key):
    d = OUT / key
    if not (d / "bag.json").exists():
        return {"state": "error", "progress": 0, "files": [], "error": "没有这个 key"}
    early = [f for f in EARLY if (d / f).exists()]
    extra = {"garments": _garments(d)} if early else {}
    if (d / "costume.glb").exists():
        return {"state": "done", "progress": 1, "files": [f for f in FILES if (d / f).exists()], **extra}
    if (d / "error.json").exists():
        err = json.loads((d / "error.json").read_text(encoding="utf-8")).get("error", "")
        return {"state": "error", "progress": 0, "files": early, "error": err, **extra}
    return {"state": "new", "progress": 0, "files": early, **extra}


if __name__ == "__main__":
    import time
    t = time.time()
    k = start(sys.argv[1:])
    print(f"key: {k}（start 用时 {time.time() - t:.1f} 秒）")
    print("blender_job:", blender_job(k))
    s = status(k)
    print("status:", {x: s[x] for x in s if x != "garments"})
    for g in s.get("garments", []):
        print(f"  排名 {g['hedge_rank']:.0%} → 膨胀度 {g['bulge']:.2f} {g['garment_name']}（{g['garment_date']}）  {g['title'][:50]}")
