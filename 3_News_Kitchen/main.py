"""
新闻食堂 · 数据处理（新闻 → 食材）
================================================
输入：data/articles.jsonl（collect_news.py 抓的 TechCrunch AI 新闻，含正文）

  1. 过滤 TechCrunch 自己的活动宣传稿
  2. spaCy 命名实体识别（en_core_web_trf，基于 RoBERTa 的 transformer 版，spaCy 英文最准的模型）：把正文的词分成三类
       实体词（代码里叫 lean）：人名、公司、地点、产品、金额、百分比、数字、日期……
       模糊与强化词（代码里叫 fat）：推测（could / reportedly…）、强化（groundbreaking…）、模糊数量（some / many…）
       粘合剂：语法词（the / of / and…），不进肉饼
  3. CLIP 文本编码器（clip-vit-large-patch14，OpenAI 发布的最大 CLIP）：每篇新闻（标题 + 摘要）→ 一个向量，
     用来判断“是不是在讲同一件事”；CLIP 加载失败时会打印完整原因，再临时用 TF-IDF + SVD 代替
  4. 校准：打印最相似的新闻对，帮你决定融合阈值
  5. 导出：data/kitchen.json、data/embeddings.npy（后端用），web/data.js（网页货架用）

运行（dfpi 环境，第一次先装模型，约 2 GB）：
  pip install -U spacy spacy-transformers transformers torch
  python -m spacy download en_core_web_trf
  python main.py          # 第一次会自动下载 CLIP large（约 1.7 GB）到 ~/.cache/huggingface
"""

import json, re, traceback
from collections import Counter
from pathlib import Path

import numpy as np
import spacy

HERE = Path(__file__).resolve().parent
DATA = HERE / "data"
WEB = HERE / "web"
CHECKPOINTS = HERE.parent / "2_Data_Analysis" / "workshop2_data" / "checkpoints"
CLIP_NAME = "clip-vit-large-patch14"        # 最大的 OpenAI CLIP（base-patch32 是最小的那个）
SPACY_MODELS = ["en_core_web_trf", "en_core_web_lg", "en_core_web_sm"]   # 从准到快，按顺序尝试


def clip_source(name=CLIP_NAME):
    """本地 checkpoints 里有就用本地的，没有就从 Hugging Face 下载（只下一次，之后走缓存）"""
    local = CHECKPOINTS / name
    return str(local) if (local / "config.json").exists() else f"openai/{name}"


def device():
    import torch
    return "mps" if torch.backends.mps.is_available() else "cpu"     # Mac 的 GPU

# ---------- 宣传稿过滤：标题里的活动广告用语 ----------
# TechCrunch 自己的大会（Disrupt）相关稿件全是活动宣传 / 议程预告，不算新闻；
# 注意 “Disrupt 12 years ago” 这种正经报道不会被误删，因为只匹配 “TechCrunch Disrupt / Disrupt 2026”
PROMO = re.compile(r"(TechCrunch Disrupt|Disrupt 20\d\d|Startup Battlefield|StrictlyVC)|"
                   r"\b(days? (left|till|until|away|to)|hours? (left|to)|save (up to )?\$|\d+% off|pass(es)?\b|tickets?\b|last chance|"
                   r"register|early.?bird|discount|lineup|join us|apply (now|to)|nominat|speaker|agenda|side events?|"
                   r"exhibit|last day|final day)", re.I)

# ---------- 三类词的定义 ----------
LEAN_ENTS = {"PERSON", "ORG", "GPE", "LOC", "PRODUCT", "MONEY", "PERCENT", "CARDINAL", "DATE",
             "QUANTITY", "EVENT", "LAW", "NORP", "FAC"}
HEDGE = {"could", "might", "may", "would", "reportedly", "potentially", "possibly", "likely", "perhaps",
         "rumored", "rumoured", "expected", "expects", "plans", "planning", "aims", "aiming", "seeks", "seeking",
         "hopes", "hoping", "believes", "believe", "appears", "seems", "suggests", "speculation", "allegedly",
         "reported", "claims", "claimed"}
HYPE = {"revolutionary", "groundbreaking", "powerful", "cutting-edge", "game-changing", "transformative",
        "unprecedented", "massive", "huge", "breakthrough", "next-generation", "seamless", "seamlessly",
        "innovative", "leading", "smarter", "incredible", "amazing", "exciting", "disruptive", "frontier",
        "supercharge", "unlock", "unlocks", "reimagine", "revolutionize", "world-class", "state-of-the-art",
        "best-in-class", "bold", "ambitious", "magic", "magical", "agentic"}
VAGUE = {"some", "many", "various", "several", "numerous", "countless", "lots", "plenty", "certain"}
FAT = HEDGE | HYPE | VAGUE
N_LEAN, N_FAT = 30, 15               # 每篇最多存多少个实体词 / 模糊与强化词（够肉饼用）


def load():
    rows = [json.loads(l) for l in open(DATA / "articles.jsonl", encoding="utf-8")]
    keep = [r for r in rows if not PROMO.search(r["title"])]
    print(f"[1] 读入 {len(rows)} 篇，过滤宣传稿 {len(rows) - len(keep)} 篇，剩 {len(keep)} 篇")
    return keep


def analyse_words(rows):
    for name in SPACY_MODELS:
        try:
            nlp = spacy.load(name, disable=["lemmatizer"]); break
        except OSError:
            print(f"[2] 没装 {name}，试下一个（装：python -m spacy download {name}）")
    print(f"[2] spaCy 模型：{name}" + ("（transformer 版，几分钟）" if name.endswith("trf") else ""))
    texts = [r["title"] + ". " + r["body"] for r in rows]
    for r, doc in zip(rows, nlp.pipe(texts, batch_size=4 if name.endswith("trf") else 16)):
        toks = [t for t in doc if not (t.is_punct or t.is_space)]
        # 实体里也会夹着 the、’s 这种词（如 “the White House”），把停用词和撇号开头的去掉
        lean = [t for t in toks if t.ent_type_ in LEAN_ENTS and len(t.text) > 1
                and not t.is_stop and not t.text.startswith(("’", "'"))]
        fat = [t for t in toks if t.lower_ in FAT]
        n = max(1, len(toks))
        r["lean_per100"] = round(len(lean) / n * 100, 2)
        r["fat_per100"] = round(len(fat) / n * 100, 2)
        r["lean_share"] = round(len(lean) / max(1, len(lean) + len(fat)), 3)
        r["lean_words"] = Counter(t.text for t in lean).most_common(N_LEAN)
        r["fat_words"] = Counter(t.lower_ for t in fat).most_common(N_FAT)
        r["n_lean"], r["n_fat"] = len(lean), len(fat)
    q = np.percentile([r["lean_share"] for r in rows], [0, 25, 50, 75, 100]).round(2)
    print(f"[2] spaCy：实体占比 最低/25%/中位/75%/最高 = {list(q)}")
    return name


def embed(rows):
    texts = [r["title"] + ". " + r.get("excerpt", "") for r in rows]
    try:
        import torch
        from transformers import CLIPModel, CLIPTokenizer
        src, dev = clip_source(), device()
        print(f"[3] 加载 CLIP：{src}（{dev}）")
        model = CLIPModel.from_pretrained(src).eval().to(dev)
        tok = CLIPTokenizer.from_pretrained(src)
        vecs = []
        with torch.inference_mode():
            for i in range(0, len(texts), 32):
                t = tok(texts[i:i + 32], padding=True, truncation=True, max_length=77, return_tensors="pt").to(dev)
                v = model.get_text_features(**t)
                vecs.append(torch.nn.functional.normalize(v, dim=-1).cpu().numpy())
        E, method = np.vstack(vecs), f"clip {CLIP_NAME} text encoder"
    except Exception:
        print("[3] ✗ CLIP 没加载成功，完整原因如下（这样搜索和融合都不准，请先解决）：")
        traceback.print_exc()
        print("[3] 临时用 TF-IDF + SVD 代替")
        from sklearn.decomposition import TruncatedSVD
        from sklearn.feature_extraction.text import TfidfVectorizer
        X = TfidfVectorizer(stop_words="english", min_df=2, ngram_range=(1, 2)).fit_transform(
            [r["title"] + " " + r["body"] for r in rows])
        E = TruncatedSVD(256, random_state=0).fit_transform(X)
        E, method = E / np.linalg.norm(E, axis=1, keepdims=True), "tfidf-svd256 (fallback)"
    print(f"[3] 向量：{E.shape}，方法：{method}")
    return E.astype(np.float32), method


def calibrate(rows, E):
    """打印最相似的新闻对 + 相似度分布，帮助决定“多像才算同一件事”"""
    S = E @ E.T
    iu = np.triu_indices(len(rows), 1)
    sims = S[iu]
    pct = np.percentile(sims, [50, 90, 99, 99.9]).round(3)
    lines = [f"相似度分布：中位 {pct[0]}，前 10% {pct[1]}，前 1% {pct[2]}，前 0.1% {pct[3]}", ""]
    for k in np.argsort(-sims)[:30]:
        i, j = iu[0][k], iu[1][k]
        lines.append(f"{sims[k]:.3f}  {rows[i]['date']}  {rows[i]['title'][:70]}")
        lines.append(f"       {rows[j]['date']}  {rows[j]['title'][:70]}")
    (DATA / "similar_pairs.txt").write_text("\n".join(lines), encoding="utf-8")
    print("[4] 最相似的 8 对（完整 30 对见 data/similar_pairs.txt）：")
    print("   ", lines[0])
    for line in lines[2:18]:
        print("   ", line)


def export(rows, E, method, spacy_name):
    np.save(DATA / "embeddings.npy", E)
    keep = ("id", "date", "title", "link", "tags", "words", "image_file", "lean_per100", "fat_per100",
            "lean_share", "lean_words", "fat_words", "n_lean", "n_fat")
    kitchen = {"embedding_method": method, "clip_model": CLIP_NAME if method.startswith("clip") else None,
               "spacy_model": spacy_name, "ids": [r["id"] for r in rows],
               "articles": [{k: r[k] for k in keep} for r in rows]}
    (DATA / "kitchen.json").write_text(json.dumps(kitchen, ensure_ascii=False), encoding="utf-8")
    # 网页货架只需要一小部分：标题、很短的摘要、标签、实体占比、几个代表词
    shelf = [{
        "id": r["id"], "date": r["date"], "title": r["title"], "link": r["link"],
        "excerpt": " ".join(r.get("excerpt", "").split()[:28]),
        "tags": [t for t in r["tags"].split("; ") if t][:4],
        "image": f"/data/images/{r['image_file']}" if r["image_file"] else None,
        "minutes": max(1, round(r["words"] / 230)),                       # 按每分钟 230 词估算阅读时间
        "lean_share": r["lean_share"], "lean_per100": r["lean_per100"], "fat_per100": r["fat_per100"],
        "lean_top": [w for w, _ in r["lean_words"][:5]], "fat_top": [w for w, _ in r["fat_words"][:3]],
    } for r in rows]
    tags = Counter(t for s in shelf for t in s["tags"]).most_common(14)
    (WEB / "data.js").write_text("window.KITCHEN = " + json.dumps(
        {"items": shelf, "tags": tags, "embedding_method": method}, ensure_ascii=False) + ";", encoding="utf-8")
    print(f"[5] 导出 data/kitchen.json、data/embeddings.npy、web/data.js（{len(shelf)} 篇）")


if __name__ == "__main__":
    rows = load()
    spacy_name = analyse_words(rows)
    E, method = embed(rows)
    calibrate(rows, E)
    export(rows, E, method, spacy_name)
