"""
任务 4 测试：新闻笔迹（E4）↔ AIST++ 舞姿

步骤
  1. 读 AIST++ 的 3D 关键点（raw/aistpp/keypoints3d/*.pkl），每 0.5 秒取一帧，组成舞姿库
  2. 每个舞姿绕身体的竖直方向转 8 个角度，各投影成一个正面看到的 2D 火柴人
     （不做平面内旋转：人永远是站着的）
  3. 选 8 篇笔迹形状差别大的新闻，用两种方法各找最像的 3 个舞姿
       方法 A「线条贴合」：把笔迹和火柴人都沿线条均匀取点，比较两组点彼此有多贴近
                            （每个点到对方最近点的平均距离，越小越像；不需要规定骨架的走线顺序）
       方法 C「整体特征」：两边都算同样的 4 个数——宽高比、上半部分占比、左右对称程度、紧凑程度——找最接近的
  4. 对每篇新闻，方法 A 的第一名：以匹配到的那一帧为中心，从原舞蹈里截一段一小节长（BAR_SECONDS）的动作，
     选一段首尾姿势最接近的，循环时不跳；存成火柴人 GIF
输出（music_tests 同级的 match_tests/ 文件夹）
  match_overview.png   每行一篇新闻：笔迹 | 方法 A 前 3 名 | 方法 C 前 3 名
  dance_<id>.gif       每篇新闻的循环舞蹈片段（匹配到的舞姿出现在小节开头）
  matches.json         所有匹配结果（舞姿来自哪段舞蹈、第几帧、哪个角度、分数）

运行（需要先把 keypoints3d.zip 解压到 raw/aistpp/keypoints3d/）：
    cd 5_News_Dance
    python scripts/4_match_test.py
    python scripts/4_match_test.py --demo     # 没有 AIST++ 数据时，用随机生成的假骨架检查流程
"""

import json, math, pickle, random, re, sys
from pathlib import Path

import numpy as np
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib import animation

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "source"
KP_DIR = ROOT / "raw" / "aistpp" / "keypoints3d"
OUT = ROOT / "match_tests"
OUT.mkdir(exist_ok=True)
DEMO = "--demo" in sys.argv

FPS = 60                    # AIST++ 的帧率
SAMPLE_EVERY = 0.5          # 舞姿库每隔几秒取一帧
ANGLES = 8                  # 每个舞姿从几个角度看（每 45° 一个）
N_POINTS = 56               # 笔迹和火柴人各取多少个点来比较（火柴人：14 根骨头 × 每根 4 个点）
N_ARTICLES = 8
BAR_SECONDS = 1.5           # 循环片段长度 = 音乐的一小节

# COCO 17 个关键点的骨头连线（哪两个点之间画线）
BONES = [(5, 7), (7, 9), (6, 8), (8, 10),           # 两条手臂
         (5, 6), (11, 12), (5, 11), (6, 12),        # 肩、髋、躯干
         (11, 13), (13, 15), (12, 14), (14, 16),    # 两条腿
         (0, 5), (0, 6)]                            # 头（用鼻子代表）连到双肩
GENRES = {"BR": "Break", "PO": "Pop", "LO": "Lock", "WA": "Waack", "MH": "Middle Hip-hop",
          "LH": "LA Hip-hop", "HO": "House", "KR": "Krump", "JS": "Street Jazz", "JB": "Ballet Jazz"}


# =========================================================================
# 1. 新闻笔迹（沿用 4_News_Drawing 里 E4 的现行规则；任务 1 改进分类后再替换）
# =========================================================================
SENTENCE_SPLIT = re.compile(r"(?<=[.!?])\s+(?=[A-Z“\"])")
QUOTE = re.compile(r"[“”\"]")

# 2026-11-22 起改用 spaCy 分句（source/sentences_spacy.json，按正文对应到文章）；找不到时退回上面的正则分句。
# 原因：正则在「引号结尾的句子」后面切不开（." He said… 会被并成一句）；测试过，换成 spaCy 后笔迹多样性没有下降。
_SPACY = {}
if (SRC / "sentences_spacy.json").exists():
    _sp = json.load(open(SRC / "sentences_spacy.json", encoding="utf-8"))["sentences"]
    for _l in open(SRC / "articles.jsonl", encoding="utf-8"):
        _a = json.loads(_l)
        if str(_a["id"]) in _sp:
            _SPACY[_a["body"]] = _sp[str(_a["id"])]


def sentences(body):
    return _SPACY.get(body) or [s for s in SENTENCE_SPLIT.split(body) if s.strip()]


def glyph(body):
    x, y, ang = 0.0, 0.0, math.pi / 2
    pts = [(x, y)]
    for s in sentences(body):
        ang += math.radians(-70 if QUOTE.search(s) else 20)
        step = len(s.split()) * 0.07
        x += math.cos(ang) * step; y += math.sin(ang) * step
        pts.append((x, y))
    return np.array(pts)


def load_articles():
    ids = set(json.load(open(SRC / "ids.json"))["ids"])
    rows = [json.loads(l) for l in open(SRC / "articles.jsonl", encoding="utf-8")]
    rows = [r for r in rows if r["id"] in ids]
    rows.sort(key=lambda r: (r["date"], r["id"]))
    return rows


# =========================================================================
# 2. 形状的统一处理：沿线条均匀取点 → 居中 → 缩放
# =========================================================================
def sample_polyline(pts, n):
    seg = np.linalg.norm(np.diff(pts, axis=0), axis=1)
    cum = np.concatenate([[0], np.cumsum(seg)])
    if cum[-1] == 0:
        return np.repeat(pts[:1], n, axis=0)
    t = np.linspace(0, cum[-1], n)
    return np.stack([np.interp(t, cum, pts[:, 0]), np.interp(t, cum, pts[:, 1])], axis=1)


def sample_skeleton(p2d, n=None):
    """沿 14 根骨头各取 4 个点（0、1/4、2/4、3/4 处），共 56 个点。p2d 可以是一个舞姿 (17,2) 或一批 (M,17,2)"""
    a = p2d[..., [i for i, _ in BONES], :]
    b = p2d[..., [j for _, j in BONES], :]
    t = np.array([0, 0.25, 0.5, 0.75])[:, None]
    pts = a[..., None, :, :] + (b - a)[..., None, :, :] * t[..., None]     # (..., 4, 14, 2)
    return pts.reshape(*p2d.shape[:-2], -1, 2)


def normalize(pts):
    """居中 + 缩放到统一大小；一个形状 (n,2) 或一批 (M,n,2) 都可以"""
    pts = pts - pts.mean(axis=-2, keepdims=True)
    r = np.sqrt((pts ** 2).sum(-1).mean(-1))[..., None, None]
    return pts / np.maximum(r, 1e-9)


def features(pts, chunk=3000):
    """方法 C 的 4 个数（输入已 normalize）；一个形状 (n,2) 或一批 (M,n,2)"""
    single = pts.ndim == 2
    P = pts[None] if single else pts
    w = np.ptp(P[..., 0], axis=1) + 1e-9
    h = np.ptp(P[..., 1], axis=1) + 1e-9
    aspect = np.log(h / w)                                       # >0 高瘦，<0 矮宽
    upper = (P[..., 1] > 0).mean(1)                              # 有多少点在上半部分
    sym = np.empty(len(P))
    for i in range(0, len(P), chunk):                            # 左右镜像后差多少（越小越对称）
        Q = P[i:i + chunk]
        M = Q * np.array([-1, 1])
        d = np.sqrt(((M[:, :, None] - Q[:, None]) ** 2).sum(-1))
        sym[i:i + chunk] = d.min(2).mean(1)
    compact = np.sqrt((P ** 2).sum(-1)).max(1)                   # 最远的点离中心多远（越小越团在一起）
    F = np.stack([aspect, upper, sym, compact], axis=1)
    return F[0] if single else F


# =========================================================================
# 3. 舞姿库
# =========================================================================
def load_sequences():
    if DEMO:
        rng = np.random.default_rng(0)
        base = np.array([[0, 170, 0], [-3, 173, 0], [3, 173, 0], [-6, 171, 0], [6, 171, 0],
                         [-18, 150, 0], [18, 150, 0], [-25, 120, 0], [25, 120, 0], [-28, 95, 0], [28, 95, 0],
                         [-10, 100, 0], [10, 100, 0], [-11, 55, 0], [11, 55, 0], [-12, 10, 0], [12, 10, 0]], float)
        seqs = {}
        for s in range(12):
            g = list(GENRES)[s % 10]
            n = 600
            walk = np.cumsum(rng.normal(0, 1.2, (n, 17, 3)), axis=0)
            walk -= walk.mean(0)
            seqs[f"g{g}_sFM_cAll_d0{s % 9}_m{g}0_ch0{s}"] = base[None] + walk * [1, 0.6, 1]
        return seqs
    files = sorted(KP_DIR.glob("*.pkl"))
    if not files:
        sys.exit(f"没有找到 {KP_DIR}/*.pkl。请先下载 keypoints3d.zip 并解压到这里（或用 --demo 测试流程）。")
    seqs = {}
    for f in files:
        d = pickle.load(open(f, "rb"))
        kp = d.get("keypoints3d_optim", d.get("keypoints3d"))   # 用经过骨长约束优化的版本，更干净
        if kp is not None and np.isfinite(kp).all():
            seqs[f.stem] = kp
    return seqs


def vertical_axis(seqs):
    """自动判断哪一个坐标轴是「上下」：头和脚踝之间差得最多的那个轴；并判断朝上是正还是负"""
    k = next(iter(seqs.values()))
    diff = k[:, 0, :] - k[:, [15, 16], :].mean(1)                 # 鼻子 − 脚踝
    axis = int(np.abs(diff).mean(0).argmax())
    sign = 1 if diff[:, axis].mean() > 0 else -1
    return axis, sign


def project(p3d, angle, v_axis, v_sign):
    """绕竖直轴转 angle 度，再从正面看：得到 (横向, 竖向) 的 2D 坐标"""
    h = [i for i in range(3) if i != v_axis]
    a, b = p3d[:, h[0]], p3d[:, h[1]]
    c, s = math.cos(angle), math.sin(angle)
    return np.stack([a * c - b * s, p3d[:, v_axis] * v_sign], axis=1)


def build_library(seqs, v_axis, v_sign):
    meta, shapes = [], []
    step = int(SAMPLE_EVERY * FPS)
    for name, kp in seqs.items():
        frames = np.arange(0, len(kp), step)
        for ai in range(ANGLES):
            p2d = np.stack([project(kp[f], ai * 2 * math.pi / ANGLES, v_axis, v_sign) for f in frames])
            shapes.append(normalize(sample_skeleton(p2d)).astype(np.float32))
            meta += [(name, int(f), ai) for f in frames]
    pts = np.concatenate(shapes)
    lib = [(m[0], m[1], m[2], None) for m in meta]
    return lib, pts, features(pts)


# =========================================================================
# 4. 匹配
# =========================================================================
def chamfer_all(q, lib_pts, chunk=2000):
    """q (n,2) 和库里每个形状 (M,n,2) 的双向平均最近距离"""
    out = np.empty(len(lib_pts))
    for i in range(0, len(lib_pts), chunk):
        L = lib_pts[i:i + chunk]
        d = np.sqrt(((L[:, :, None, :] - q[None, None, :, :]) ** 2).sum(-1))   # (m, n_lib, n_q)
        out[i:i + chunk] = d.min(2).mean(1) + d.min(1).mean(1)
    return out


def top_unique(scores, lib, k=3):
    """前 k 名，但同一段舞蹈只取一次，避免 3 个结果都来自同一段的相邻帧"""
    picked, seen = [], set()
    for idx in np.argsort(scores):
        if lib[idx][0] in seen:
            continue
        seen.add(lib[idx][0]); picked.append(int(idx))
        if len(picked) == k:
            break
    return picked


def loop_clip(kp, f, v_axis, v_sign):
    """以第 f 帧附近为起点，找一段一小节长、首尾姿势最接近的片段；返回 (起始帧, 结束帧)"""
    L = min(int(BAR_SECONDS * FPS), len(kp) - 1)
    lo = max(0, min(f - L // 4, len(kp) - 1 - L))              # 片段必须完整落在这段舞蹈里
    hi = max(lo + 1, min(f + 1, len(kp) - L))
    best, best_d = (lo, lo + L), 1e18
    for start in range(lo, hi):
        a, b = kp[start], kp[start + L]
        d = np.linalg.norm((a - a.mean(0)) - (b - b.mean(0)))
        if d < best_d:
            best, best_d = (start, start + L), d
    return best


# =========================================================================
# 5. 画图
# =========================================================================
def draw_skeleton(ax, p2d, color="black", lw=2):
    for i, j in BONES:
        ax.plot(p2d[[i, j], 0], p2d[[i, j], 1], color=color, lw=lw, solid_capstyle="round")
    ax.plot(*p2d[0], "o", color=color, ms=lw * 2.5)


def frame_2d(seqs, name, f, ai, v_axis, v_sign):
    return project(seqs[name][f], ai * 2 * math.pi / ANGLES, v_axis, v_sign)


def main():
    arts = load_articles()
    glyphs = {a["id"]: normalize(sample_polyline(glyph(a["body"]), N_POINTS)).astype(np.float32) for a in arts}
    # 选 8 篇笔迹差别最大的：在特征空间里依次挑离已选最远的
    ids = list(glyphs)
    F = {i: features(glyphs[i]) for i in ids}
    chosen = [min(ids, key=lambda i: F[i][3])]
    while len(chosen) < N_ARTICLES:
        chosen.append(max(ids, key=lambda i: min(np.linalg.norm(F[i] - F[c]) for c in chosen)))
    art_by_id = {a["id"]: a for a in arts}

    seqs = load_sequences()
    v_axis, v_sign = vertical_axis(seqs)
    lib, lib_pts, lib_feats = build_library(seqs, v_axis, v_sign)
    mu, sd = lib_feats.mean(0), lib_feats.std(0) + 1e-9
    print(f"舞姿库：{len(seqs)} 段舞蹈，{len(lib)} 个形状（含 {ANGLES} 个角度）；竖直轴 = 第 {v_axis} 轴")

    results = []
    fig, axes = plt.subplots(N_ARTICLES, 7, figsize=(17, 2.6 * N_ARTICLES))
    for r, aid in enumerate(chosen):
        g = glyphs[aid]
        sa = chamfer_all(g, lib_pts)
        sc = np.linalg.norm((lib_feats - mu) / sd - (features(g) - mu) / sd, axis=1)
        top_a, top_c = top_unique(sa, lib), top_unique(sc, lib)
        ax = axes[r, 0]
        ax.plot(g[:, 0], g[:, 1], color="black", lw=1.4)
        ax.set_title(art_by_id[aid]["title"][:38] + "…", fontsize=7.5)
        for c, (idx, method, score) in enumerate([(i, "A", sa[i]) for i in top_a] + [(i, "C", sc[i]) for i in top_c]):
            name, f, ai, _ = lib[idx]
            ax = axes[r, c + 1]
            p = normalize(frame_2d(seqs, name, f, ai, v_axis, v_sign))
            ax.plot(g[:, 0], g[:, 1], color="0.82", lw=1)            # 浅灰：笔迹叠在下面，方便对照
            draw_skeleton(ax, p, color="#c0392b" if method == "A" else "#2c5aa0", lw=1.8)
            genre = GENRES.get(name[1:3], name[1:3])
            ax.set_title(f"{method}{c % 3 + 1} · {genre} · {score:.2f}", fontsize=7.5)
        best = lib[top_a[0]]
        clip = loop_clip(seqs[best[0]], best[1], v_axis, v_sign)
        results.append({"article_id": aid, "title": art_by_id[aid]["title"], "date": art_by_id[aid]["date"],
                        "A": [{"seq": lib[i][0], "frame": lib[i][1], "angle_deg": lib[i][2] * 360 // ANGLES,
                               "score": round(float(sa[i]), 3)} for i in top_a],
                        "C": [{"seq": lib[i][0], "frame": lib[i][1], "angle_deg": lib[i][2] * 360 // ANGLES,
                               "score": round(float(sc[i]), 3)} for i in top_c],
                        "loop": {"seq": best[0], "start": clip[0], "end": clip[1], "angle_deg": best[2] * 360 // ANGLES}})
        make_gif(seqs, best, clip, g, aid, art_by_id[aid]["title"], v_axis, v_sign)
    for ax in axes.flat:
        ax.set_aspect("equal"); ax.axis("off")
    fig.suptitle("News handwriting (grey) vs AIST++ poses — red = method A (line fit), blue = method C (overall features); "
                 "number = difference (smaller = more similar)", fontsize=11, x=0.01, ha="left")
    fig.savefig(OUT / "match_overview.png", dpi=150, bbox_inches="tight", facecolor="white")
    json.dump(results, open(OUT / "matches.json", "w"), indent=1, ensure_ascii=False)
    print("已保存 match_tests/match_overview.png、matches.json 和每篇新闻的 dance_<id>.gif")


def make_gif(seqs, best, clip, g, aid, title, v_axis, v_sign):
    name, f, ai, _ = best
    kp = seqs[name]
    frames = list(range(clip[0], clip[1], 3))                   # 60 帧/秒里每 3 帧取 1 帧 → 20 帧/秒
    allp = [frame_2d(seqs, name, k, ai, v_axis, v_sign) for k in frames]
    cen = np.mean([p.mean(0) for p in allp], axis=0)
    span = max(np.ptp(np.concatenate(allp), axis=0)) * 0.6
    fig, ax = plt.subplots(figsize=(3.2, 3.6))
    def draw(k):
        ax.clear(); ax.set_aspect("equal"); ax.axis("off")
        ax.set_xlim(cen[0] - span, cen[0] + span); ax.set_ylim(cen[1] - span, cen[1] + span)
        is_match = abs(frames[k] - f) < 3
        draw_skeleton(ax, allp[k], color="#c0392b" if is_match else "black", lw=2.2)
        ax.set_title(f"{title[:34]}…\n{GENRES.get(name[1:3], '')}" + ("  ← matched pose" if is_match else ""), fontsize=7)
    anim = animation.FuncAnimation(fig, draw, frames=len(frames), interval=50)
    anim.save(OUT / f"dance_{aid}.gif", writer=animation.PillowWriter(fps=20))
    plt.close(fig)


if __name__ == "__main__":
    main()
