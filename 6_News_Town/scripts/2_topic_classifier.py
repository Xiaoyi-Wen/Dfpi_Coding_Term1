"""
话题分类器：学会 Ollama 的分类方式，以后给新新闻分话题不用再开 Ollama

数据：
    题目：每篇新闻变成的一串数字（向量），比较两种算法：
        CLIP      标题 + 摘要 → 768 个数字（最多读 77 个词元），项目 3 已算好：3_News_Kitchen/data/embeddings.npy
        bge-small 标题 + 摘要 + 正文 → 384 个数字（最多读 512 个词元），专门理解文字意思的小模型（BAAI/bge-small-en-v1.5）
                  第一次运行时算好存进 raw/cache/bge_small.npy（不上传）
    答案：当时 Ollama（qwen3-coder:30b）标的主话题 / 第二话题，5_News_Dance/source/topics.json
做法：
    1. 检查：重新用 CLIP 算几篇的向量，和存好的比，确认"新新闻变成向量的方式"和旧的一样
    2. 两种向量 × 下面每个方法，都做 5 折交叉验证：分成 5 份，每次用 4 份教、1 份考，轮 5 次，每篇都被考一次（按话题比例分）
    3. 同场考试的方法：
         CLIP 直接比较   新闻向量和 19 个话题说明的向量比，最像的那个（不训练，作对照 / 备用）
         最近中心        每个话题所有新闻向量的平均 = 这个话题的"中心"，离哪个中心最近归哪个
         k 近邻          最像的 5 篇旧新闻多数是什么话题
         逻辑回归        每个话题一套权重，768 个数字加权求和 = 得分，换算成概率取最高；
                         C 越大，越贴合训练数据（试 1 / 10 / 100）；"平衡权重"让小话题判错代价更大
    4. 打分：主话题一致率；宽松一致率（猜中主话题或第二话题都算对）；各话题平均一致率（小话题和大话题同等重要）
    5. 最好的方法如果宽松一致率 ≥ 70%，用全部新闻重新训练，存成 data/topic_classifier.joblib（暂定版）
       用宽松标准的原因：261 篇新闻 Ollama 本来就标了两个话题，猜成另一个也说得通；
       而且话题只用在剧院（音高、灯光），剧院最终版可能不再用它，所以先存一个暂定版、不再优化

运行：
    cd 6_News_Town
    python scripts/2_topic_classifier.py
结果：
    samples/topic_compare.csv        各方法的分数
    samples/topic_per_topic.csv      最好的方法在每个话题上的一致率
    samples/topic_confusion.png      混淆图：哪些话题容易互相认错
    data/topic_classifier.joblib     训练好的分类器（达标才存）
"""

import csv, json, sys
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent.parent            # 6_News_Town/
REPO = HERE.parent
KITCHEN = REPO / "3_News_Kitchen"
OUT, DATA = HERE / "samples", HERE / "data"
CACHE = HERE / "raw" / "cache"
for d in (OUT, DATA, CACHE):
    d.mkdir(parents=True, exist_ok=True)
BGE = "BAAI/bge-small-en-v1.5"
sys.path.insert(0, str(KITCHEN))
import classify_topics as CT                              # 19 个话题的说明（当时给 Ollama 看的同一份）
import poster as P                                        # 项目 3 的 CLIP 文本编码（和 embeddings.npy 同一个模型、同一种算法）

PASS = 0.70                                               # 宽松一致率的通过线
SEED = 0


def load():
    ids = [str(i) for i in json.load(open(KITCHEN / "data" / "kitchen.json"))["ids"]]
    E = np.load(KITCHEN / "data" / "embeddings.npy")
    topics = json.load(open(REPO / "5_News_Dance" / "source" / "topics.json"))
    keep = [k for k, i in enumerate(ids) if i in topics and topics[i]["main"] != "Other"]   # "Other" 只有 1 篇，不学
    X = E[keep]
    y = np.array([topics[ids[k]]["main"] for k in keep])
    second = np.array([topics[ids[k]].get("second") or "" for k in keep])
    return [ids[k] for k in keep], X, y, second


def check_same_embedding(ids, X, n=5):
    """新新闻必须和旧新闻用完全相同的方式变成向量，否则分类器认不出来"""
    arts = {str(json.loads(l)["id"]): json.loads(l) for l in open(KITCHEN / "data" / "articles.jsonl")}
    texts = [arts[i]["title"] + ". " + arts[i].get("excerpt", "") for i in ids[:n]]   # 和 main.py 的 embed() 一样
    V = P.clip_text(texts)
    sims = (V * X[:n]).sum(1)
    print(f"[1] 重新算 {n} 篇的向量，和存好的相似度：{np.round(sims, 4).tolist()}（都接近 1 才说明方式一致）")
    return float(sims.min())


def bge_text(a):
    return a["title"] + ". " + a.get("excerpt", "") + "\n" + a.get("body", "")


def bge_model():
    from transformers import AutoModel, AutoTokenizer
    return AutoTokenizer.from_pretrained(BGE), AutoModel.from_pretrained(BGE).eval()


def bge_embed(texts, tok, model):
    """bge 的用法：取第一个位置（[CLS]）的输出，再缩放到长度 1"""
    import torch
    out = []
    with torch.inference_mode():
        for i in range(0, len(texts), 16):
            x = tok(texts[i:i + 16], padding=True, truncation=True, max_length=512, return_tensors="pt")
            out.append(torch.nn.functional.normalize(model(**x).last_hidden_state[:, 0], dim=-1).numpy())
    return np.vstack(out)


def bge_vectors(ids):
    f = CACHE / "bge_small.npy"
    if f.exists() and len(np.load(f)) == len(ids):
        return np.load(f)
    arts = {str(json.loads(l)["id"]): json.loads(l) for l in open(KITCHEN / "data" / "articles.jsonl")}
    tok, model = bge_model()
    V = bge_embed([bge_text(arts[i]) for i in ids], tok, model)
    np.save(f, V)
    return V


def zero_shot_scores(X):
    names = [t for t in CT.TOPICS if t != "Other"]
    T = P.clip_text([f"AI news about {CT.TOPICS[t][1]}" for t in names])
    return names, X @ T.T


def methods():
    from sklearn.linear_model import LogisticRegression
    from sklearn.neighbors import KNeighborsClassifier, NearestCentroid
    m = {
        "最近中心": NearestCentroid(metric="euclidean"),            # 向量长度都是 1，欧氏距离和余弦一样排序
        "k 近邻（k=5）": KNeighborsClassifier(n_neighbors=5, metric="cosine", weights="distance"),
    }
    for C in (1, 10, 100):
        m[f"逻辑回归（C={C}）"] = LogisticRegression(C=C, class_weight="balanced", max_iter=5000)
    return m


def scores(y, pred, second):
    from sklearn.metrics import balanced_accuracy_score
    main = float(np.mean(pred == y))
    loose = float(np.mean((pred == y) | (pred == second)))
    return main, loose, float(balanced_accuracy_score(y, pred))


def confusion_png(y, pred, labels, title, file):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from sklearn.metrics import confusion_matrix
    plt.rcParams["font.sans-serif"] = ["PingFang SC", "Heiti SC", "Arial Unicode MS"]
    cm = confusion_matrix(y, pred, labels=labels)
    share = cm / np.maximum(cm.sum(1, keepdims=True), 1)
    fig, ax = plt.subplots(figsize=(9, 8))
    ax.imshow(share, cmap="Blues", vmin=0, vmax=1)
    for i in range(len(labels)):
        for j in range(len(labels)):
            if cm[i, j]:
                ax.text(j, i, cm[i, j], ha="center", va="center", fontsize=7,
                        color="white" if share[i, j] > 0.5 else "black")
    counts = cm.sum(1)
    ax.set_xticks(range(len(labels)), labels, rotation=60, ha="right", fontsize=8)
    ax.set_yticks(range(len(labels)), [f"{l}（{n}）" for l, n in zip(labels, counts)], fontsize=8)
    ax.set_xlabel("分类器判成")
    ax.set_ylabel("Ollama 标的主话题（篇数）")
    ax.set_title(title + "\n每格数字 = 篇数；对角线越深越好，对角线外的格子 = 认错成别的话题", fontsize=10)
    fig.tight_layout()
    fig.savefig(file, dpi=140)


def main():
    from sklearn.model_selection import StratifiedKFold, cross_val_predict
    import joblib

    ids, X, y, second = load()
    print(f"[0] {len(y)} 篇，{len(set(y))} 个话题")
    same = check_same_embedding(ids, X)
    vectors = {"CLIP": X, "bge-small": bge_vectors(ids)}
    print(f"[1] bge-small 向量：{vectors['bge-small'].shape}")

    cv = StratifiedKFold(n_splits=5, shuffle=True, random_state=SEED)
    rows, preds = [], {}

    names, S = zero_shot_scores(X)
    preds[("CLIP", "直接比较话题说明（不训练）")] = np.array(names)[S.argmax(1)]
    for vec, V in vectors.items():
        for name, model in methods().items():
            preds[(vec, name)] = cross_val_predict(model, V, y, cv=cv)
            print(f"[2] 已考完：{vec} + {name}")

    for (vec, name), p in preds.items():
        main_acc, loose, bal = scores(y, p, second)
        rows.append(dict(向量=vec, 方法=name, 主话题一致率=round(main_acc, 3), 宽松一致率=round(loose, 3),
                         各话题平均一致率=round(bal, 3)))
    rows.sort(key=lambda r: -r["主话题一致率"])
    with open(OUT / "topic_compare.csv", "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader(); w.writerows(rows)
    print("\n[3] 5 折交叉验证结果（和 Ollama 标注比）")
    for r in rows:
        print(f"    {r['向量']:9s} {r['方法']:16s} 主话题 {r['主话题一致率']:.1%}   宽松 {r['宽松一致率']:.1%}   各话题平均 {r['各话题平均一致率']:.1%}")

    best_vec, best = rows[0]["向量"], rows[0]["方法"]
    p = preds[(best_vec, best)]
    labels = [t for t in CT.TOPICS if t != "Other"]
    labels.sort(key=lambda t: -np.sum(y == t))
    with open(OUT / "topic_per_topic.csv", "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["话题", "篇数", "判对", "一致率", "最常被认成"])
        for t in labels:
            m = y == t
            if not m.any():
                continue
            wrong = [q for q in p[m] if q != t]
            top_wrong = max(set(wrong), key=wrong.count) if wrong else ""
            w.writerow([t, int(m.sum()), int((p[m] == t).sum()), round(float(np.mean(p[m] == t)), 3), top_wrong])
    confusion_png(y, p, labels, f"话题分类器 · {best_vec} + {best} · 5 折交叉验证", OUT / "topic_confusion.png")

    if best not in methods():
        print(f"\n[4] 最好的是不用训练的直接比较，不存分类器")
    elif rows[0]["宽松一致率"] >= PASS and (best_vec != "CLIP" or same > 0.99):
        model = methods()[best].fit(vectors[best_vec], y)
        how = ({"vectors": "CLIP", "encoder": P.CLIP_NAME, "text": "title + '. ' + excerpt"} if best_vec == "CLIP" else
               {"vectors": "bge-small", "encoder": BGE, "text": "title + '. ' + excerpt + '\\n' + body", "max_tokens": 512})
        joblib.dump({"model": model, "method": best, **how,
                     "cv_main_acc": rows[0]["主话题一致率"], "cv_loose_acc": rows[0]["宽松一致率"],
                     "labels_from": "Ollama qwen3-coder:30b（5_News_Dance/source/topics.json）"}, DATA / "topic_classifier.joblib")
        print(f"\n[4] {best_vec} + {best} 宽松一致率 {rows[0]['宽松一致率']:.1%} 达标（≥ {PASS:.0%}），已用全部 {len(y)} 篇重新训练，存到 data/topic_classifier.joblib")
    else:
        print(f"\n[4] 最好的 {best_vec} + {best} 宽松一致率没达到 {PASS:.0%}（或向量方式对不上），不存分类器")
    print("已保存 samples/topic_compare.csv、samples/topic_per_topic.csv、samples/topic_confusion.png")


if __name__ == "__main__":
    main()
