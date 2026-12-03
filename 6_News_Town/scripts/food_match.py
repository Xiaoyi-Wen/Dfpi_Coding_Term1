"""
餐厅 · 新闻 → 食物（按营养成分配对）
================================================
每篇新闻配一种 NutritionVerse-3D 里"营养最像"的真实食物：

  新闻（新闻卡片的字段）              食物（NutritionVerse-3D 营养表）
  实体占比 entity_share          ←→   蛋白质提供的热量占比（蛋白质 g × 4 ÷ 总热量）
  模糊/强化词密度 hedge_density  ←→   每克热量（kcal / g）
  文章字数 words                 ←→   选这种食物的哪一块（见下）

1. 选哪种食物：前两项都先换成排名（0–1）再比，取距离最近的一种。
2. 选哪一块：数据集里同一种食物常有好几个独立扫描的模型（比如 9 只鸡翅，22–34 g）。
   把它们按重量从小到大排，字数在历史新闻里排第几，就取同样位置的那块：字数多 → 大块，字数少 → 小块。
3. 同一袋里允许配到同一种食物，靠大小区分；如果连那一块也一样，就换重量最接近、还没用过的一块；
   只有 1 个模型的食物（龙虾、千层面等）只能重复用同一个。
新闻的排名固定以全部历史新闻为参照，所以今天新抓的新闻也能用同一把尺子
（只要给出 entity_share / hedge_density / words 三个数）。

新闻的数值只在 load_news() 一个地方读取：现在读项目 3 的 kitchen.json
（lean_share = 实体占比，fat_per100 = 模糊/强化词密度）；
以后"新闻分析流水线"产出 data/cards/<id>.json 后，只改 load_news() 这一处。
这里不重新分析新闻（不跑 spaCy），也不自己定排名参照。

运行（在 6_News_Town 文件夹里）：
    python scripts/food_match.py                    # 用一袋示例新闻（8 篇）看配对结果
    python scripts/food_match.py 3184148 3184108    # 指定新闻 id
在别的代码里：
    from food_match import FoodMatcher, load_news
    news = load_news()                                   # {id: {id, title, entity_share, hedge_density, words}}
    FoodMatcher().match_bag([news[i] for i in ids])

数据：raw/nutritionverse-3d-dataset/（自己从 Kaggle 下载，CC BY-NC-SA 4.0，不上传）
"""

import csv, json, re, sys
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent.parent                 # 6_News_Town/
FOOD_DIR = HERE / "raw" / "nutritionverse-3d-dataset"
KITCHEN = HERE.parent / "3_News_Kitchen" / "data" / "kitchen.json"

# 原数据的错误：整只鸡的营养数值和燕麦棒完全相同（每克 4.8 kcal、蛋白质只占 8%），排除
EXCLUDE = {"near-whole-chicken"}


def load_news():
    """读全部历史新闻的数值 → {id: {"id", "title", "entity_share", "hedge_density", "words"}}。
    餐厅只在这里读新闻；以后换成读新闻卡片（data/cards/<id>.json）时只改这个函数。"""
    news = {}
    for a in json.load(open(KITCHEN, encoding="utf-8"))["articles"]:
        news[str(a["id"])] = {
            "id": str(a["id"]), "title": a["title"],
            "entity_share": float(a["lean_share"]),          # 项目 3 的字段名 lean_share
            "hedge_density": float(a["fat_per100"]),         # 项目 3 的字段名 fat_per100
            "words": int(a["words"]),
        }
    return news


def food_type(raw_type):
    """同一种食物的不同块合并成一种：'costco-california-sushi-roll-3' → 'california-sushi-roll'"""
    return re.sub(r"-\d+$", "", raw_type).replace("costco-", "")


def rank(values, v):
    """v 在 values 里排第几，0 = 最小，1 = 最大（并列取中间）"""
    values = np.asarray(values, float)
    return float((values < v).mean() + 0.5 * (values == v).mean())


class FoodMatcher:
    def __init__(self):
        self.foods = self._load_foods()
        self.names = sorted(self.foods)
        ps = [self.foods[n]["protein_share"] for n in self.names]
        ed = [self.foods[n]["kcal_per_g"] for n in self.names]
        self.food_xy = np.array([[rank(ps, a), rank(ed, b)] for a, b in zip(ps, ed)])
        ref = list(load_news().values())                                       # 新闻排名的参照：全部历史新闻
        self.ref_entity = [a["entity_share"] for a in ref]
        self.ref_hedge = [a["hedge_density"] for a in ref]
        self.ref_words = [a["words"] for a in ref]

    @staticmethod
    def _load_foods():
        foods = {}
        for r in csv.DictReader(open(FOOD_DIR / "individual-model-metadata.csv", encoding="utf-8")):
            t = food_type(r["food_item_type"])
            if t in EXCLUDE:
                continue
            folder = FOOD_DIR / r["file_name"]
            obj = next(folder.glob("*.obj"), None)          # 有的叫 textured.obj，有的叫 poly.obj
            if obj is None:
                continue
            f = foods.setdefault(t, {"kcal": 0.0, "g": 0.0, "protein_g": 0.0, "models": []})
            g = float(r["food_weight_g"])
            f["kcal"] += float(r["calories (kCal)"]); f["g"] += g; f["protein_g"] += float(r["protein (g)"])
            f["models"].append({"folder": r["file_name"], "obj": obj.name, "weight_g": g})
        for f in foods.values():
            f["protein_share"] = f["protein_g"] * 4 / f["kcal"]
            f["kcal_per_g"] = f["kcal"] / f["g"]
            f["models"].sort(key=lambda m: m["weight_g"])
        return foods

    def article_xy(self, a):
        return np.array([rank(self.ref_entity, a["entity_share"]), rank(self.ref_hedge, a["hedge_density"])])

    def match_bag(self, articles):
        """一袋新闻 → 每篇一种食物的一块（同种食物可以重复，同一块尽量不重复）"""
        used_models, out = set(), []
        for a in articles:
            q = self.article_xy(a)
            i = int(np.argmin(((self.food_xy - q) ** 2).sum(1)))
            name = self.names[i]; f = self.foods[name]
            models = f["models"]                                                   # 已按重量从小到大排好
            w = rank(self.ref_words, a["words"])                              # 字数排名 → 选第几重的那块
            k = min(int(w * len(models)), len(models) - 1)
            free = [j for j in range(len(models)) if models[j]["folder"] not in used_models]
            swapped = bool(free) and k not in free
            if swapped:                                                            # 这块已被同袋别的新闻用了
                k = min(free, key=lambda j: abs(models[j]["weight_g"] - models[k]["weight_g"]))
            model = models[k]
            used_models.add(model["folder"])
            out.append({
                "id": str(a.get("id", "")), "title": a.get("title", ""),
                "article_rank": {"entity_share": round(q[0], 3), "hedge_booster_density": round(q[1], 3), "words": round(w, 3)},
                "food": name, "piece": f"{k + 1}/{len(models)}", "piece_swapped": swapped,
                "food_rank": {"protein_share": round(self.food_xy[i][0], 3), "kcal_per_g": round(self.food_xy[i][1], 3)},
                "protein_share": round(f["protein_share"], 3), "kcal_per_g": round(f["kcal_per_g"], 2),
                "model": model["folder"] + "/" + model["obj"], "weight_g": model["weight_g"],
            })
        return out


def example_bag():
    """示例：按实体占比从低到高均匀取 5 篇，再随机加 3 篇（和最初的小样本同一袋）"""
    import random
    news = load_news()
    ids5 = set(map(str, json.load(open(HERE.parent / "5_News_Dance" / "source" / "ids.json"))["ids"]))
    arts = [a for i, a in news.items() if i in ids5]
    s = sorted(arts, key=lambda a: a["entity_share"])
    random.seed(7)
    return [s[0], s[len(s) // 4], s[len(s) // 2], s[3 * len(s) // 4], s[-1]] + random.sample(arts, 3)


if __name__ == "__main__":
    m = FoodMatcher()
    print(f"食物 {len(m.names)} 种（{sum(len(f['models']) for f in m.foods.values())} 个模型）；新闻参照 {len(m.ref_entity)} 篇\n")
    if len(sys.argv) > 1:
        news = load_news()
        bag = [news[i] for i in sys.argv[1:]]
    else:
        bag = example_bag()
    for r in m.match_bag(bag):
        ar, fr = r["article_rank"], r["food_rank"]
        print(f"{r['title'][:72]}")
        print(f"   新闻排名：实体占比 {ar['entity_share']:.0%}  模糊/强化词密度 {ar['hedge_booster_density']:.0%}  字数 {ar['words']:.0%}")
        print(f"   → {r['food']}   食物排名：蛋白质 {fr['protein_share']:.0%}  热量 {fr['kcal_per_g']:.0%}")
        print(f"     第 {r['piece']} 块（从小到大）{'（原定那块已被同袋用了，换了最接近的）' if r['piece_swapped'] else ''}"
              f"   模型 {r['model']}（{r['weight_g']:g} g）\n")
