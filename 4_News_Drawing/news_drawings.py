"""
新闻文本 → 画图：四个实验

出发点是 Workshop 3 课件里的三个「书 → 画」练习（A1 词频场、A2 搜索词笔画、A3 段落对全书）。
老师在 Workshop 4 的邮件里要求用自己的脚本，所以这里没有照搬，而是按新闻数据的特点改写：
新闻和书最大的不同是「有时间」和「是一篇一篇的」，所以每个实验都加进了其中一个维度。

  E1 每周词频场      （改自 A1）每周一张画布；同一个词在每一周的位置都固定，比较几张画布就能看出哪些词在长大、哪些消失了
  E2 词的生命线      （改自 A2）每个搜索词是一条横向的线，从左到右是日期；那天被提得越多，线越粗、抖得越厉害
  E3 单篇新闻的指纹  （改自 A3）把一篇新闻放到全部新闻里比较：竖线长度 = 这个词在全部新闻里有多常见，
                                 向右歪 = 这篇新闻特别强调它，粗细 = 在这篇里重复了几次
  E4 句子的笔迹      （新）每篇新闻画成一根折线：每个句子是一段，句子越长这一段越长；
                                 普通句子向左转一点；带引语的句子（别人说的话）向右急转；带数字的句子画一个小刻度

运行：
    cd 4_News_Drawing
    python news_drawings.py            # 四个都画
    python news_drawings.py E2 E4      # 只画其中几个
结果在 drawings/ 文件夹：每个实验一张 PNG，外加一张 CSV（记录每一笔是由哪些数据决定的，方便追溯）。

需要的库：matplotlib、numpy、pandas（Workshop 3 已经装过）。
"""

import hashlib, json, math, random, re, sys
from collections import Counter, defaultdict
from datetime import date, timedelta
from pathlib import Path

import matplotlib
matplotlib.use("Agg")                      # 只存图，不弹窗口
import matplotlib.pyplot as plt
from matplotlib.collections import LineCollection
import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
NEWS_DIR = HERE.parent / "3_News_Kitchen" / "data"   # 沿用第三周采集的新闻
OUT = HERE / "drawings"
OUT.mkdir(exist_ok=True)

# ---------------------------------------------------------------------------
# 可以自己改的设置（STUDENT CHOICE）
# ---------------------------------------------------------------------------
E2_SEARCH_TERMS = ["openai", "anthropic", "safety", "funding", "agents", "chips", "lawsuit", "jobs"]
E3_ARTICLE_IDS = []          # 想画哪几篇就填它们的 id；留空 = 按时间均匀取 6 篇
E4_COLUMNS = 24              # E4 每行放几篇

# 停用词：老师课件里的那一组，加上新闻里特别常见、但没有内容的词
STOPWORDS = {
    "the", "and", "or", "of", "to", "a", "in", "for", "on", "with", "is", "as",
    "by", "an", "at", "that", "this", "it", "from", "are", "be", "was", "were",
    "not", "but", "which", "have", "has", "had", "can", "also", "its", "their",
    "them", "they", "we", "you", "i", "our", "his", "her", "than", "then",
    "when", "there", "so", "no", "one", "all", "if", "what", "how", "these",
    "those", "more", "about", "into", "up", "out", "over", "under", "such",
    # ↓ 新闻专用补充
    "said", "says", "say", "told", "according", "company", "companies", "like", "just",
    "will", "would", "could", "should", "may", "might", "new", "year", "years", "now",
    "who", "been", "being", "does", "did", "get", "got", "make", "makes", "made",
    "many", "much", "some", "other", "even", "still", "after", "before", "while",
    "where", "because", "through", "only", "most", "way", "time", "first", "two",
    "it's", "that's", "don't", "can't", "he", "she", "him", "your", "my", "me",
    "any", "each", "both", "well", "here", "there's", "they're", "we're", "you're",
    "per", "via", "want", "going", "lot", "use", "used", "using", "people", "week",
    "techcrunch", "think", "own", "really", "something", "thing", "things",
}

# ---------------------------------------------------------------------------
# 读数据和分词
# ---------------------------------------------------------------------------
def load_articles():
    rows = [json.loads(line) for line in open(NEWS_DIR / "articles.jsonl", encoding="utf-8")]
    kitchen = NEWS_DIR / "kitchen.json"
    if kitchen.exists():                   # 和第三周一样，只用过滤后的 433 篇
        keep = set(json.load(open(kitchen, encoding="utf-8"))["ids"])
        rows = [r for r in rows if r["id"] in keep]
    rows.sort(key=lambda r: (r["date"], r["id"]))
    return rows


def tokenize(text):
    text = text.lower().replace("’", "'").replace("‘", "'")   # 弯引号统一成直引号，否则 it's 会被拆成 it 和 s
    return re.findall(r"[a-z]+(?:'[a-z]+)?", text)


def content_words(text):
    return [w for w in tokenize(text) if w not in STOPWORDS and len(w) > 2]


def week_start(day_str):
    d = date.fromisoformat(day_str)
    return d - timedelta(days=d.weekday())                               # 这一周的周一


def stable_position(word, spread):
    """同一个词永远得到同一个位置：用词本身算哈希，而不是用随机数"""
    h = hashlib.md5(word.encode()).digest()
    x = int.from_bytes(h[:4], "big") / 2**32 * 2 - 1
    y = int.from_bytes(h[4:8], "big") / 2**32 * 2 - 1
    return x * spread, y * spread


# ---------------------------------------------------------------------------
# E1 每周词频场（改自 A1）
# ---------------------------------------------------------------------------
def e1_weekly_fields(articles):
    by_week = defaultdict(Counter)
    for a in articles:
        by_week[week_start(a["date"])].update(content_words(a["body"]))
    weeks = sorted(by_week)
    cols = 4
    rows_n = math.ceil(len(weeks) / cols)
    fig, axes = plt.subplots(rows_n, cols, figsize=(cols * 6, rows_n * 6.4))
    axes = np.array(axes).reshape(-1)
    table = []
    for ax, wk in zip(axes, weeks):
        ranked = by_week[wk].most_common(600)          # 每周只画前 600 个词
        rng = random.Random(wk.toordinal())
        for rank, (word, freq) in enumerate(ranked, 1):
            x, y = stable_position(word, 100)
            # 和 A1 一样用「形状」区分频率等级，但等级按本周排名划分（每周文章数不同，用绝对次数不公平）
            if rank <= 10:
                kind, grey = "curve", 0.05
                px, py, ang = [x], [y], rng.uniform(0, math.tau)
                for _ in range(40):
                    ang += rng.uniform(-0.35, 0.35)
                    nx, ny = px[-1] + math.cos(ang) * 1.6, py[-1] + math.sin(ang) * 1.6
                    if abs(nx) > 108 or abs(ny) > 108:          # 碰到画框就掉头，曲线不跑出去
                        ang += math.pi
                        nx, ny = px[-1] + math.cos(ang) * 1.6, py[-1] + math.sin(ang) * 1.6
                    px.append(nx); py.append(ny)
                ax.plot(px, py, color=str(grey), lw=2.4)
                ax.text(px[-1], py[-1], word, fontsize=8, ha="center", va="center",
                        bbox=dict(fc="white", ec="none", pad=0.6))
            elif rank <= 50:
                kind, grey = "line", 0.25
                ang = rng.uniform(0, math.tau)
                length = 6 + freq / ranked[0][1] * 30
                ax.plot([x, x + math.cos(ang) * length], [y, y + math.sin(ang) * length], color=str(grey), lw=1.4)
            elif rank <= 200:
                kind, grey = "square", 0.5
                s = 2.6
                ax.add_patch(plt.Rectangle((x - s / 2, y - s / 2), s, s, color=str(grey)))
            else:
                kind, grey = "circle", 0.72
                ax.add_patch(plt.Circle((x, y), 0.9, color=str(grey)))
            table.append({"week": wk.isoformat(), "word": word, "frequency": freq, "rank": rank,
                          "mark": kind, "x": round(x, 2), "y": round(y, 2)})
        n_articles = sum(1 for a in articles if week_start(a["date"]) == wk)
        ax.set_title(f"week of {wk:%d %b}  ·  {n_articles} articles", fontsize=11, loc="left")
        ax.set_xlim(-120, 120); ax.set_ylim(-120, 120); ax.set_aspect("equal"); ax.axis("off")
    for ax in axes[len(weeks):]:
        ax.axis("off")
    fig.suptitle("E1  Weekly word fields — every word keeps the same position each week", fontsize=14, x=0.01, ha="left")
    save(fig, table, "E1_weekly_word_fields")


# ---------------------------------------------------------------------------
# E2 词的生命线（改自 A2）
# ---------------------------------------------------------------------------
def e2_word_lifelines(articles):
    days = sorted({a["date"] for a in articles})
    day_index = {d: i for i, d in enumerate(days)}
    words_per_day = Counter()
    counts = {t: np.zeros(len(days)) for t in E2_SEARCH_TERMS}
    for a in articles:
        toks = tokenize(a["body"])
        words_per_day[a["date"]] += len(toks)
        joined = " ".join(toks)
        for t in E2_SEARCH_TERMS:
            counts[t][day_index[a["date"]]] += len(re.findall(rf"\b{re.escape(t)}\b", joined))
    # 换算成「每 1 万词出现几次」，避免文章多的日子天然占优
    totals = np.array([words_per_day[d] for d in days], dtype=float)
    rates = {t: counts[t] / np.maximum(totals, 1) * 10000 for t in E2_SEARCH_TERMS}
    peak = max(r.max() for r in rates.values()) or 1

    fig, ax = plt.subplots(figsize=(20, 1.6 * len(E2_SEARCH_TERMS) + 1))
    rng = random.Random(22)
    table = []
    for row, t in enumerate(E2_SEARCH_TERMS):
        base_y = -row * 10
        r = rates[t] / peak                                        # 0–1
        steps = 6                                                   # 每天细分成 6 小段，让抖动看得见
        xs, ys, widths = [], [], []
        for i in range(len(days)):
            for s in range(steps):
                xs.append(i + s / steps)
                ys.append(base_y + rng.uniform(-1, 1) * r[i] * 4)   # 越热越抖
                widths.append(0.3 + r[i] * 9)                       # 越热越粗
            table.append({"word": t, "date": days[i], "count": int(counts[t][i]),
                          "per_10k_words": round(float(rates[t][i]), 2)})
        pts = np.array([xs, ys]).T.reshape(-1, 1, 2)
        segs = np.concatenate([pts[:-1], pts[1:]], axis=1)
        ax.add_collection(LineCollection(segs, linewidths=widths[:-1], colors="black", capstyle="round"))
        ax.text(-1.2, base_y, f"{t}  ·  {int(counts[t].sum())}", ha="right", va="center", fontsize=11)
    ticks = [i for i, d in enumerate(days) if date.fromisoformat(d).weekday() == 0]
    ax.set_xticks(ticks, [date.fromisoformat(days[i]).strftime("%d %b") for i in ticks], fontsize=9)
    ax.set_yticks([])
    ax.set_xlim(-0.5, len(days)); ax.set_ylim(-10 * len(E2_SEARCH_TERMS) + 4, 6)
    for side in ("top", "right", "left"):
        ax.spines[side].set_visible(False)
    ax.set_title("E2  Word lifelines — thickness and tremor = how often the word appears that day (per 10,000 words)",
                 loc="left", fontsize=13)
    save(fig, table, "E2_word_lifelines")


# ---------------------------------------------------------------------------
# E3 单篇新闻的指纹（改自 A3）
# ---------------------------------------------------------------------------
def e3_article_fingerprints(articles):
    corpus = Counter(w for a in articles for w in content_words(a["body"]))
    corpus_total = sum(corpus.values())
    max_corpus = max(corpus.values())
    if E3_ARTICLE_IDS:
        chosen = [a for a in articles if a["id"] in set(E3_ARTICLE_IDS)]
    else:
        chosen = [articles[int(i * (len(articles) - 1) / 5)] for i in range(6)]

    fig, axes = plt.subplots(len(chosen), 1, figsize=(20, 3.6 * len(chosen)))
    axes = np.atleast_1d(axes)
    table = []
    for ax, art in zip(axes, chosen):
        toks = content_words(art["body"])
        local = Counter(toks)
        for pos, w in enumerate(toks):
            corpus_rate = (corpus[w] + 0.5) / corpus_total
            local_rate = local[w] / len(toks)
            emphasis = local_rate / corpus_rate                       # 这篇对这个词的强调程度，相对全部新闻
            length = 0.4 + 6 * math.sqrt(corpus[w] / max_corpus)       # 竖线长度 = 在全部新闻里多常见
            lean = min(math.log10(emphasis + 1), 3) * 1.4              # 越被这篇特别强调，越往右歪
            width = 0.5 + 1.6 * math.sqrt(local[w] - 1)                # 在这篇里重复几次（开平方，避免一个词重复十几次时变成黑块）
            xs = [pos, pos + lean * 0.35, pos + lean]
            ys = [0, length * 0.55, length]
            ax.plot(xs, ys, color="black", lw=width, alpha=0.7, solid_capstyle="round")
            if lean > 2.6 and local[w] > 1 and pos == toks.index(w):   # 只标出这篇最「独特」的词，每个词标一次
                ax.text(xs[-1], ys[-1] + 0.2, w, rotation=90, fontsize=7, ha="center", va="bottom")
            table.append({"article_id": art["id"], "position": pos, "word": w, "count_in_article": local[w],
                          "count_in_all_news": corpus[w], "relative_emphasis": round(emphasis, 2)})
        ax.axhline(0, color="black", lw=0.6)
        ax.set_title(f"{art['date']}  ·  {art['title']}", loc="left", fontsize=10)
        ax.set_xlim(-2, max(len(toks), 1) + 6); ax.set_ylim(-0.3, 8.5); ax.axis("off")
    fig.suptitle("E3  Article fingerprints — each word measured against all 433 articles", fontsize=14, x=0.01, ha="left")
    save(fig, table, "E3_article_fingerprints")


# ---------------------------------------------------------------------------
# E4 句子的笔迹（新）
# ---------------------------------------------------------------------------
SENTENCE_SPLIT = re.compile(r"(?<=[.!?])\s+(?=[A-Z“\"])")
QUOTE = re.compile(r"[“”\"]")
NUMBER = re.compile(r"\d")

def e4_sentence_handwriting(articles):
    n = len(articles)
    rows_n = math.ceil(n / E4_COLUMNS)
    fig, ax = plt.subplots(figsize=(E4_COLUMNS * 1.05, rows_n * 1.15))
    table = []
    for k, art in enumerate(articles):
        cx, cy = (k % E4_COLUMNS) * 10, -(k // E4_COLUMNS) * 11
        sentences = [s for s in SENTENCE_SPLIT.split(art["body"]) if s.strip()]
        x, y, ang = 0.0, 0.0, math.pi / 2                            # 从下往上开始写
        path = [(x, y)]
        ticks = []
        n_quote = n_number = 0
        for s in sentences:
            words = len(s.split())
            has_quote = bool(QUOTE.search(s))
            has_number = bool(NUMBER.search(s))
            ang += math.radians(-70 if has_quote else 20)            # 引语：向右急转；普通句：向左转一点
            step = words * 0.07                                       # 句子越长，这一段越长
            x += math.cos(ang) * step; y += math.sin(ang) * step
            path.append((x, y))
            if has_number:                                            # 带数字的句子：在段尾加一个垂直小刻度
                nx, ny = -math.sin(ang) * 0.35, math.cos(ang) * 0.35
                ticks.append(((x - nx, y - ny), (x + nx, y + ny)))
            n_quote += has_quote; n_number += has_number
        p = np.array(path)
        p -= p.mean(axis=0)                                           # 每个笔迹放在自己格子的中心
        scale = 4.2 / max(np.abs(p).max(), 1e-6)
        p *= scale
        ax.plot(p[:, 0] + cx, p[:, 1] + cy, color="black", lw=0.7)
        mean = np.array(path).mean(axis=0)
        for (a0, a1) in ticks:
            ax.plot([(a0[0] - mean[0]) * scale + cx, (a1[0] - mean[0]) * scale + cx],
                    [(a0[1] - mean[1]) * scale + cy, (a1[1] - mean[1]) * scale + cy], color="black", lw=0.7)
        table.append({"article_id": art["id"], "date": art["date"], "title": art["title"],
                      "sentences": len(sentences), "quote_sentences": n_quote, "number_sentences": n_number,
                      "grid_column": k % E4_COLUMNS, "grid_row": k // E4_COLUMNS})
    ax.set_aspect("equal"); ax.axis("off")
    ax.set_title("E4  Sentence handwriting — one line per article, read in date order (left→right, top→bottom)\n"
                 "segment length = sentence length · left turn = ordinary sentence · sharp right turn = quotation · tick = number",
                 loc="left", fontsize=13)
    save(fig, table, "E4_sentence_handwriting")


# ---------------------------------------------------------------------------
def save(fig, table, name):
    png = OUT / f"{name}.png"
    fig.savefig(png, dpi=200, bbox_inches="tight", facecolor="white")
    plt.close(fig)
    pd.DataFrame(table).to_csv(OUT / f"{name}.csv", index=False)
    print(f"已保存 drawings/{png.name}（{len(table)} 行数据）")


if __name__ == "__main__":
    wanted = [a.upper() for a in sys.argv[1:]] or ["E1", "E2", "E3", "E4"]
    arts = load_articles()
    print(f"读入 {len(arts)} 篇新闻，{arts[0]['date']} → {arts[-1]['date']}")
    steps = {"E1": e1_weekly_fields, "E2": e2_word_lifelines, "E3": e3_article_fingerprints, "E4": e4_sentence_handwriting}
    for key in wanted:
        steps[key](arts)
