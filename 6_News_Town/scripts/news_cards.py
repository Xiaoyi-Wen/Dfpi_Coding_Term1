"""
新闻分析流水线（各店共用）：排名参照表 + 新闻卡片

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

import json
from functools import lru_cache
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent.parent            # 6_News_Town/
REPO = HERE.parent
KITCHEN = REPO / "3_News_Kitchen" / "data" / "kitchen.json"
REFERENCE = HERE / "data" / "rank_reference.json"

FIELDS = {"entity_share": "lean_share", "hedge_density": "fat_per100", "words": "words"}   # 卡片名字 ← kitchen.json 名字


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
