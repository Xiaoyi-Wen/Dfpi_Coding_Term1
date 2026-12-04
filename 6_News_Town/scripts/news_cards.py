"""
新闻分析流水线（各店共用）：排名参照表 + 新闻卡片

新闻卡片 = 一篇新闻分析一次的全部结果，各店只读卡片，不各自重新分析。make_card(article) 做一张，
存到 raw/cards/<id>.json（里面有句子原文，有版权，不上传）。卡片里有：
    id、date、title、link、excerpt、image_file、words            新闻本身
    entity_share、hedge_density、entity_words、hedge_words       spaCy en_core_web_trf + 项目 3 的词表（和 kitchen.json 同一套规则）
    ranks {entity_share, hedge_density, words}                   在 433 篇历史新闻里的排名（0–1）
    sentences、handwriting                                       spaCy en_core_web_sm 分句（和项目 5 同一套）→ E4 笔迹折线
    palette                                                      配图里最鲜艳的 4 种颜色（项目 5 的服装取色）
    topic {main, second, p}                                      话题分类器（暂定版，只有剧院可能用）

为什么要排名：新闻的数值（比如每 100 词几个模糊/强化词）和物品的数值（衣服的膨胀度、食物的每克热量）
单位完全不同，没法直接比。把两边都换成"排在第几"（0 = 最低，1 = 最高），就能一一对上：
这篇新闻比多少比例的历史新闻高，就配比同样比例的物品高的那一个。

排名参照：固定用项目 3 分析过的 433 篇历史新闻（3_News_Kitchen/data/kitchen.json），
今天的新闻也拿这把"尺子"量，所以同一篇新闻永远排在同一个位置，和袋子里还有哪几篇无关。

三个数值（卡片里的名字 ← kitchen.json 里的名字）：
    entity_share   ← lean_share   实体词占比：实体词 ÷（实体词 + 模糊/强化词）
    hedge_density  ← fat_per100   模糊/强化词密度：每 100 词里有几个
    words          ← words        正文词数

用法（在别的脚本里）：
    import news_cards as NC
    NC.rank("hedge_density", 2.0)      # → 0.86：比 86% 的历史新闻高

运行（重新生成参照表并自检）：
    cd 6_News_Town
    python scripts/news_cards.py
结果：data/rank_reference.json（只有数字，可以上传）
"""

import importlib.util, json, math, re
from collections import Counter
from functools import lru_cache
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent.parent            # 6_News_Town/
REPO = HERE.parent
KITCHEN = REPO / "3_News_Kitchen" / "data" / "kitchen.json"
REFERENCE = HERE / "data" / "rank_reference.json"

FIELDS = {"entity_share": "lean_share", "hedge_density": "fat_per100", "words": "words"}   # 卡片名字 ← kitchen.json 名字
CARDS = HERE / "raw" / "cards"
HISTORY_IMAGES = REPO / "3_News_Kitchen" / "data" / "images"
CLASSIFIER = HERE / "data" / "topic_classifier.joblib"


# ---------- 排名参照表 ----------
def build_reference():
    arts = json.load(open(KITCHEN))["articles"]
    ref = {
        "about": "6_News_Town 排名参照：433 篇历史新闻（3_News_Kitchen/data/kitchen.json）每个数值从小到大排好",
        "source": "3_News_Kitchen/data/kitchen.json",
        "n": len(arts),
        "formula": "rank = (比它小的篇数 + 0.5 × 和它相等的篇数) ÷ 总篇数",
        "fields": {card: sorted(float(a[k]) for a in arts) for card, k in FIELDS.items()},
    }
    REFERENCE.parent.mkdir(exist_ok=True)
    json.dump(ref, open(REFERENCE, "w"), ensure_ascii=False, indent=1)
    reference.cache_clear()
    return ref


@lru_cache(maxsize=1)
def reference():
    if not REFERENCE.exists():
        build_reference()
    ref = json.load(open(REFERENCE))
    return {k: np.array(v) for k, v in ref["fields"].items()}


def rank(field, value):
    """value 在 433 篇历史新闻里排第几：0 = 最低，1 = 最高；和别的新闻一样大时取中间位置"""
    ref = reference()[field]
    value = float(value)
    return float((np.sum(ref < value) + 0.5 * np.sum(ref == value)) / len(ref))


def ranks(values):
    """一次算好卡片需要的三个排名：{"entity_share": ..., "hedge_density": ..., "words": ...}"""
    return {f: round(rank(f, values[f]), 4) for f in FIELDS}


# ---------- 模型和现成代码（第一次用到时才加载，之后一直复用）----------
@lru_cache(maxsize=1)
def kitchen_rules():
    """项目 3 的 main.py：实体类型表 LEAN_ENTS、模糊/强化词表 FAT 等。按文件导入，不运行它的 main()"""
    spec = importlib.util.spec_from_file_location("kitchen_main", REPO / "3_News_Kitchen" / "main.py")
    m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
    return m


@lru_cache(maxsize=2)
def spacy_model(name):
    import spacy
    return spacy.load(name, disable=["lemmatizer"])


@lru_cache(maxsize=1)
def topic_model():
    import joblib
    from transformers import AutoModel, AutoTokenizer
    clf = joblib.load(CLASSIFIER)
    return clf, AutoTokenizer.from_pretrained(clf["encoder"]), AutoModel.from_pretrained(clf["encoder"]).eval()


# ---------- 卡片的每一部分 ----------
def entity_hedge(article):
    """实体词 / 模糊与强化词：和 3_News_Kitchen/main.py 的 analyse_words() 一样的规则（代码里 lean = 实体词，fat = 模糊与强化词）"""
    K = kitchen_rules()
    doc = spacy_model("en_core_web_trf")(article["title"] + ". " + article["body"])
    toks = [t for t in doc if not (t.is_punct or t.is_space)]
    ent = [t for t in toks if t.ent_type_ in K.LEAN_ENTS and len(t.text) > 1
           and not t.is_stop and not t.text.startswith(("’", "'"))]
    hedge = [t for t in toks if t.lower_ in K.FAT]
    n = max(1, len(toks))
    return dict(entity_share=round(len(ent) / max(1, len(ent) + len(hedge)), 3),
                hedge_density=round(len(hedge) / n * 100, 2),
                entity_words=Counter(t.text for t in ent).most_common(K.N_LEAN),
                hedge_words=Counter(t.lower_ for t in hedge).most_common(K.N_FAT))


def split_sentences(body):
    """和项目 5 的 source/sentences_spacy.json 一样：spaCy en_core_web_sm 给正文分句"""
    return [s.text.strip() for s in spacy_model("en_core_web_sm")(body).sents if s.text.strip()]


QUOTE = re.compile(r"[“”\"]")


def handwriting(sents):
    """E4 句子笔迹（抄自 5_News_Dance/scripts/4_match_test.py 的 glyph()，规则不变）：
    从朝上出发，一句一段；带引号的句子右转 70°，其他左转 20°；每段长 = 词数 × 0.07"""
    x, y, ang = 0.0, 0.0, math.pi / 2
    pts = [(x, y)]
    for s in sents:
        ang += math.radians(-70 if QUOTE.search(s) else 20)
        step = len(s.split()) * 0.07
        x += math.cos(ang) * step; y += math.sin(ang) * step
        pts.append((x, y))
    return [[round(a, 4), round(b, 4)] for a, b in pts]


def palette(path, k=4, n_clusters=6, min_share=0.05, seed=0):
    """配图里最鲜艳的 k 种颜色（抄自 5_News_Dance/scripts/6_stage_prep.py 的 palette()，规则不变；
    那个文件一导入就会读一堆数据、建文件夹，所以不直接导入）"""
    from PIL import Image
    if not path or not Path(path).is_file():
        return ["#bbbbbb"] * k
    px = np.asarray(Image.open(path).convert("RGB").resize((64, 64))).reshape(-1, 3).astype(float)
    rng = np.random.default_rng(seed)
    c = px[rng.choice(len(px), n_clusters, replace=False)]
    for _ in range(25):
        lab = np.argmin(((px[:, None] - c[None]) ** 2).sum(-1), 1)
        c = np.array([px[lab == i].mean(0) if (lab == i).any() else c[i] for i in range(n_clusters)])
    share = np.bincount(lab, minlength=n_clusters) / len(px)
    mx, mn = c.max(1) / 255, c.min(1) / 255
    vivid = np.where(mx > 0, (mx - mn) / np.maximum(mx, 1e-9), 0) * mx
    big = [i for i in np.argsort(-vivid) if share[i] >= min_share]
    rest = [i for i in np.argsort(-share) if i not in big]
    return ["#%02x%02x%02x" % tuple(int(v) for v in c[i]) for i in (big + rest)[:k]]


def topic(article):
    """话题分类器（暂定版）：bge-small 把"标题. 摘要\n正文"变成 384 个数字 → 逻辑回归给 19 个话题打分"""
    import torch
    clf, tok, enc = topic_model()
    text = article["title"] + ". " + article.get("excerpt", "") + "\n" + article.get("body", "")
    with torch.inference_mode():
        x = tok([text], truncation=True, max_length=clf.get("max_tokens", 512), return_tensors="pt")
        v = torch.nn.functional.normalize(enc(**x).last_hidden_state[:, 0], dim=-1).numpy()
    p = clf["model"].predict_proba(v)[0]
    top = np.argsort(-p)[:2]
    return dict(main=str(clf["model"].classes_[top[0]]), second=str(clf["model"].classes_[top[1]]),
                p=round(float(p[top[0]]), 3))


# ---------- 一篇新闻 → 一张卡片 ----------
def make_card(article, image_dir=HISTORY_IMAGES, save=True):
    """article：和 3_News_Kitchen/data/articles.jsonl 一行相同的格式（id、date、title、link、excerpt、body、image_file、words）"""
    body = article["body"]
    sents = split_sentences(body)
    eh = entity_hedge(article)
    words = int(article.get("words") or len(body.split()))
    card = dict(id=str(article["id"]), date=article["date"], title=article["title"], link=article.get("link", ""),
                excerpt=article.get("excerpt", ""), image_file=article.get("image_file", ""), words=words,
                entity_share=eh["entity_share"], hedge_density=eh["hedge_density"],
                ranks=ranks(dict(entity_share=eh["entity_share"], hedge_density=eh["hedge_density"], words=words)),
                entity_words=eh["entity_words"], hedge_words=eh["hedge_words"],
                sentences=sents, handwriting=handwriting(sents),
                palette=palette(Path(image_dir) / article["image_file"] if article.get("image_file") else None),
                topic=topic(article))
    if save:
        CARDS.mkdir(parents=True, exist_ok=True)
        json.dump(card, open(CARDS / f"{card['id']}.json", "w"), ensure_ascii=False, indent=1)
    return card


def load_card(news_id):
    """各店读卡片用这个；没做过就返回 None"""
    f = CARDS / f"{news_id}.json"
    return json.load(open(f)) if f.exists() else None


# ---------- 数字汇总表（可以上传）----------
INDEX_CSV = HERE / "data" / "cards_index.csv"
TODAY_INDEX = HERE / "raw" / "today" / "index.json"
INDEX_COLUMNS = ["id", "date", "title", "stack", "words", "entity_share", "hedge_density",
                 "rank_entity_share", "rank_hedge_density", "rank_words", "n_sentences",
                 "topic_main", "topic_second", "topic_p"]


def write_index(path=INDEX_CSV, ids=None):
    """把已做好的卡片汇总成一张表，每篇一行，只放标题和数字（没有句子原文，所以可以上传）。
    stack：这篇在今日报纸的哪一摞（today / earlier），不在今日报纸里的留空。
    ids 不给就收 raw/cards/ 里全部卡片；按日期从新到旧排。"""
    import csv
    stack = {}
    if TODAY_INDEX.exists():
        for name, members in json.load(open(TODAY_INDEX))["stacks"].items():
            stack.update({i: name for i in members})
    ids = [str(i) for i in ids] if ids is not None else [f.stem for f in CARDS.glob("*.json")]
    rows = []
    for i in ids:
        c = load_card(i)
        if c is None:
            continue
        t = c.get("topic") or {}
        rows.append(dict(id=c["id"], date=c["date"], title=c["title"], stack=stack.get(c["id"], ""),
                         words=c["words"], entity_share=c["entity_share"], hedge_density=c["hedge_density"],
                         rank_entity_share=c["ranks"]["entity_share"], rank_hedge_density=c["ranks"]["hedge_density"],
                         rank_words=c["ranks"]["words"], n_sentences=len(c["sentences"]),
                         topic_main=t.get("main", ""), topic_second=t.get("second", ""), topic_p=t.get("p", "")))
    rows.sort(key=lambda r: (r["date"], r["id"]), reverse=True)
    path = Path(path); path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    with open(tmp, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=INDEX_COLUMNS); w.writeheader(); w.writerows(rows)
    tmp.replace(path)                                    # 写完再换上，别人不会读到写了一半的表
    return len(rows)


# ---------- 自检 ----------
def _self_check():
    ref = build_reference()
    print(f"[1] 参照表：{ref['n']} 篇历史新闻 → {REFERENCE.relative_to(HERE)}")
    for f, v in ref["fields"].items():
        q = np.percentile(v, [0, 25, 50, 75, 100])
        print(f"    {f:14s} 最低 {q[0]:.3g}  25% {q[1]:.3g}  中位 {q[2]:.3g}  75% {q[3]:.3g}  最高 {q[4]:.3g}")

    # 和两家店现在各自的算法比：餐厅 food_match.rank()、服装店 3_costume_3d_test.py 第 63 行，公式相同
    arts = json.load(open(KITCHEN))["articles"]
    worst = 0.0
    for f, k in FIELDS.items():
        raw = np.array([float(a[k]) for a in arts])
        for a in arts:
            v = float(a[k])
            shop = float((raw < v).mean() + 0.5 * (raw == v).mean())
            worst = max(worst, abs(shop - rank(f, v)))
    print(f"[2] 和两家店现有算法比：{len(arts)} 篇 × 3 个数值，最大差 {worst:.2e}（0 = 完全一致）")

    print("[3] 举例：")
    for f, v in [("hedge_density", 2.0), ("hedge_density", 0.0), ("entity_share", 0.9), ("words", 800)]:
        print(f"    {f} = {v:<5} → 排名 {rank(f, v):.2f}")


if __name__ == "__main__":
    _self_check()
