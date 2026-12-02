"""
配方：把「一批新闻」变成「一个汉堡的配方」

输入：data/articles.jsonl（新闻）、data/kitchen.json（过滤后的 id 和每篇的实体词）、data/topics.json（Ollama 分的话题）
输出：一个配方（dict），交给 blender_burger.py 的 cook()

单独运行本文件：生成 7 个完整周的配方，存到 data/recipes/week_YYYY-MM-DD.json
    cd 3_News_Kitchen
    python recipes.py
server.py 会 import 本文件，调用 make_recipe()。只用 Python 自带的库。
"""

import collections, datetime, json, re
from pathlib import Path

HERE = Path(__file__).resolve().parent
DATA = HERE / "data"

GROUP = {
    "Funding": "money", "IPO": "money", "Deals": "money", "Revenue": "money",
    "Models": "products", "Launches": "products", "Agents": "products", "Coding": "products",
    "Devices": "products", "Consumer apps": "products",
    "Chips": "infrastructure", "Data centers": "infrastructure",
    "Safety": "risk", "Policy": "risk", "Security": "risk", "China": "risk",
    "Jobs": "people", "Exec moves": "people", "Creators": "people",
}
ORDER = ["money", "products", "infrastructure", "risk", "people"]     # 从下往上叠的顺序，固定不变
MIN_ARTICLES = 3        # 一个话题在这批新闻里至少几篇，才成为一层食材
MAX_LAYERS = 12

# 关键词里不要的词（日期、媒体名、太泛的词）
STOP = set("""TechCrunch AI U.S. New San Francisco York Monday Tuesday Wednesday Thursday Friday Saturday Sunday
January February March April May June July August September October November December Earlier Disrupt Credits Image
Getty Images Series CEO The Inc Labs Capital Ventures Partners Bloomberg Times Journal Wall Street Silicon Valley
American Americans United States Intelligence Fund Management Investment Global""".split())


def week_start(date_str):
    d = datetime.date.fromisoformat(date_str)
    return d - datetime.timedelta(days=d.weekday())            # 这一天所在周的周一


def load():
    """读入全部数据，返回 文章列表（每篇加上 topics 和 lean_words）"""
    kitchen = json.loads((DATA / "kitchen.json").read_text(encoding="utf-8"))
    keep = {str(i) for i in kitchen["ids"]}
    extra = kitchen["articles"]
    extra = {str(a["id"]): a for a in (extra.values() if isinstance(extra, dict) else extra)}
    topics = json.loads((DATA / "topics.json").read_text(encoding="utf-8"))
    rows = []
    for line in (DATA / "articles.jsonl").read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        a = json.loads(line); i = str(a["id"])
        if i not in keep:
            continue
        lab = topics.get(i, {"main": "Other", "second": ""})
        a["topics"] = [t for t in (lab["main"], lab["second"]) if t in GROUP]
        lw = extra.get(i, {}).get("lean_words", [])
        if isinstance(lw, str):
            try:
                lw = json.loads(lw.replace("'", '"'))
            except json.JSONDecodeError:
                lw = []
        a["lean_words"] = lw
        rows.append(a)
    return rows


def baseline(rows):
    """每个话题在全部新闻里的占比（宽度的参照）"""
    c = collections.Counter(t for a in rows for t in a["topics"])
    return {t: c[t] / len(rows) for t in GROUP}


def keywords(articles, n=6):
    """这些文章里出现在最多篇里的具体词（公司、人名、产品名）"""
    c = collections.Counter()
    for a in articles:
        for w, _ in a["lean_words"]:
            if re.fullmatch(r"[A-Z][A-Za-z\-]{2,}", w) and w not in STOP:
                c[w] += 1
    return [w for w, k in c.most_common(n) if k >= 2]


def make_recipe(selected, base, label, min_articles=MIN_ARTICLES):
    """
    selected  选中的一批新闻（某一周、某个搜索结果…）
    base      baseline() 的结果
    返回的配方里，每一层：
        count = 这批新闻里这个话题的篇数               → 厚度
        ratio = 这批新闻里的占比 ÷ 全部新闻里的占比     → 宽度
        ids   = 这个话题下的新闻 id（菜单页用）
    """
    n = max(1, len(selected))
    by_topic = collections.defaultdict(list)
    for a in selected:
        for t in a["topics"]:
            by_topic[t].append(a)
    layers = []
    for t, arts in by_topic.items():
        if len(arts) < min_articles:
            continue
        layers.append({
            "topic": t, "group": GROUP[t], "count": len(arts),
            "ratio": round(len(arts) / n / max(base[t], 1e-9), 2),
            "keywords": keywords(arts), "ids": [a["id"] for a in arts],
        })
    layers.sort(key=lambda L: -L["count"]); layers = layers[:MAX_LAYERS]
    layers.sort(key=lambda L: (ORDER.index(L["group"]), -L["count"]))
    return {"label": label, "n_articles": len(selected), "layers": layers}


def full_weeks(rows, min_count=20):
    """按周分组，只保留篇数足够的完整周；返回 [(周一日期, 文章列表), ...]"""
    weeks = collections.defaultdict(list)
    for a in rows:
        weeks[week_start(a["date"])].append(a)
    return [(w, arts) for w, arts in sorted(weeks.items()) if len(arts) >= min_count]


if __name__ == "__main__":
    rows = load(); base = baseline(rows)
    out = DATA / "recipes"; out.mkdir(exist_ok=True)
    for w, arts in full_weeks(rows):
        rec = make_recipe(arts, base, f"Week of {w:%d %b %Y}"); rec["start"] = str(w)
        (out / f"week_{w}.json").write_text(json.dumps(rec, ensure_ascii=False, indent=1), encoding="utf-8")
        print(f"{rec['label']}  {rec['n_articles']} 篇  " + "  ".join(f"{L['topic']} {L['count']}(×{L['ratio']})" for L in rec["layers"]))
    print("配方已保存到", out)
