"""
6 · 舞台测试：准备数据
挑几篇新闻 → 匹配舞姿（同一场演出里不重复）→ 导出网页舞台需要的全部数据 + 一张节目单

舞台上每个元素来自哪里（都是已有的数据，只有服装颜色是新加的一条）：
  音乐    话题 → 音高、这场演出里这个话题有几篇 → 一小节敲几下（和每天的音乐同一条规则）
  出场    按发布日期先后，一个个上台
  走位    舞者沿着自己那篇新闻的 E4 笔迹在地面上移动
  追光    每位舞者头顶的灯跟着自己话题的敲击闪
  服装    颜色取自这篇新闻配图的主要颜色（新加的映射）
  节目单  演员表 = 新闻标题、日期、话题、舞种、笔迹

输出（web/stage_test/）：stage_data.json、programme.png
运行：python3 scripts/6_stage_prep.py                 （默认每个话题挑 1 篇匹配得最好的）
     python3 scripts/6_stage_prep.py 3184023 3165515 …  （自己指定新闻 id）
"""
import importlib.util, json, math, sys, time
from pathlib import Path
import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
ARG_IDS = [int(a) for a in sys.argv[1:] if a.isdigit()]
sys.argv = [sys.argv[0]]
def _load(name, file):
    spec = importlib.util.spec_from_file_location(name, HERE / file)
    m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m); return m
B = _load("body", "4b_match_body.py")
T = B.T

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from PIL import Image

ROOT = HERE.parent
OUT = ROOT / "web" / "stage_test"
OUT.mkdir(parents=True, exist_ok=True)
IMG_DIR = ROOT.parent / "3_News_Kitchen" / "data" / "images"
DEFAULT_TOPICS = ["Agents", "Funding", "Safety", "Creators", "Chips", "Policy"]
CLIP_FRAMES = int(T.BAR_SECONDS * 60)       # 一小节 1.5 秒 = 90 帧（60 帧/秒）

score = json.load(open(ROOT / "data" / "score.json"))
voice = {v["topic"]: v for v in score["voices"]}
topics = json.load(open(ROOT / "source" / "topics.json"))


def dance_key(name):
    """同一场演出里不能重复的单位：自由舞按整段；基础动作按「舞种 + 舞者 + 动作编号」（同一人做同一个基础动作看起来一样）"""
    g, s, _, d, m, _ = name.split("_")
    return name if s == "sFM" else (g, s, d, m)


def palette(path, k=4, n_clusters=6, min_share=0.05, seed=0):
    """配图里最鲜艳的 k 个颜色。先聚成 6 类颜色（k-means），只考虑占画面 5% 以上的颜色，
    按鲜艳程度（饱和度 × 亮度）从高到低排；不够 k 个时用面积大的补上。第 1 个给上身（面积最大的布料）。"""
    if not path.is_file():
        return ["#bbbbbb"] * k
    px = np.asarray(Image.open(path).convert("RGB").resize((64, 64))).reshape(-1, 3).astype(float)
    rng = np.random.default_rng(seed)
    c = px[rng.choice(len(px), n_clusters, replace=False)]
    for _ in range(25):
        lab = np.argmin(((px[:, None] - c[None]) ** 2).sum(-1), 1)
        c = np.array([px[lab == i].mean(0) if (lab == i).any() else c[i] for i in range(n_clusters)])
    share = np.bincount(lab, minlength=n_clusters) / len(px)
    mx, mn = c.max(1) / 255, c.min(1) / 255
    vivid = np.where(mx > 0, (mx - mn) / np.maximum(mx, 1e-9), 0) * mx          # 饱和度 × 亮度（HSV 的 S × V）
    big = [i for i in np.argsort(-vivid) if share[i] >= min_share]
    rest = [i for i in np.argsort(-share) if i not in big]
    order = (big + rest)[:k]
    return ["#%02x%02x%02x" % tuple(int(v) for v in c[i]) for i in order]


def model_export():
    m = B.MODEL
    W = m.W
    idx = np.argsort(-W, axis=1)[:, :4]                          # 每个顶点只保留影响最大的 4 个关节（网页里的骨骼动画最多支持 4 个）
    w = np.take_along_axis(W, idx, 1); w /= w.sum(1, keepdims=True)
    part = np.array([0, 3, 3, 1, 3, 3, 1, 3, 3, 1, 3, 3, 1, 2, 2, 1, 2, 2, 2, 2, 2, 2, 2, 2])
    # 服装分区：每个关节属于哪块布料 → 0 躯干下 / 1 躯干上与头 / 2 手臂 / 3 腿
    part_of_vertex = part[np.argmax(W, 1)]
    return {"vertices": np.round(m.vt, 4).ravel().tolist(), "faces": m.f.ravel().tolist(),
            "skinIndex": idx.ravel().tolist(), "skinWeight": np.round(w, 3).ravel().tolist(),
            "joints": np.round(m.J, 4).ravel().tolist(), "parents": m.parents.tolist(),
            "part": part_of_vertex.tolist()}


def main():
    arts = {a["id"]: a for a in T.load_articles()}
    seqs = B.load_sequences()
    v_axis, v_sign = T.vertical_axis(seqs)
    lib, lib_pts, _ = T.build_library(seqs, v_axis, v_sign)
    glyph_pts = {i: T.normalize(T.sample_polyline(T.glyph(a["body"]), T.N_POINTS)).astype(np.float32) for i, a in arts.items()}

    if ARG_IDS:
        chosen = ARG_IDS
    else:                                                         # 每个话题挑匹配分数最好的一篇
        # 每篇新闻的最好分数存进缓存；电脑上每次调用最多跑约 3 分钟，没算完就退出，再运行一次接着算
        cache_f = OUT / "best_scores.json"
        cache = json.load(open(cache_f)) if cache_f.exists() else {}
        t0 = time.time()
        for tp in DEFAULT_TOPICS:
            for i in [i for i in arts if topics.get(str(i), {}).get("main") == tp]:
                if str(i) in cache:
                    continue
                if time.time() - t0 > 110:
                    json.dump(cache, open(cache_f, "w"))
                    print(f"已算 {len(cache)} 篇，时间用完，请再运行一次", flush=True); sys.exit(2)
                cache[str(i)] = float(T.chamfer_all(glyph_pts[i], lib_pts).min())
        json.dump(cache, open(cache_f, "w"))
        chosen = [min([i for i in arts if topics.get(str(i), {}).get("main") == tp], key=lambda i: cache[str(i)])
                  for tp in DEFAULT_TOPICS]
    chosen.sort(key=lambda i: (arts[i]["date"], i))               # 出场顺序 = 发布日期

    used, dancers = set(), []
    for aid in chosen:
        a = arts[aid]
        sc = T.chamfer_all(glyph_pts[aid], lib_pts)
        for j in np.argsort(sc):                                  # 从最像的开始，跳过这场里已经用过的舞蹈
            name, f, ai, _ = lib[int(j)]
            if dance_key(name) not in used:
                used.add(dance_key(name)); break
        st, _ = T.loop_clip(seqs[name], f, v_axis, v_sign)
        B.body(name, f)                                           # 读入动作数据
        M = B._mot[name]
        scale = float(M["smpl_scaling"][0])
        poses = M["smpl_poses"][st:st + CLIP_FRAMES]
        trans = M["smpl_trans"][st:st + CLIP_FRAMES] / scale
        floor = min(float(B.body(name, k)[:, 1].min()) for k in range(st, st + CLIP_FRAMES, 6)) / scale   # 这段动作里最低的点（米），用来让脚踩在地面上
        g = T.glyph(a["body"]); g = g - g.mean(0); g = g / (np.abs(g).max() + 1e-9)
        tp = topics[str(aid)]["main"]
        dancers.append({
            "id": aid, "title": a["title"], "date": a["date"], "link": a.get("link", ""),
            "topic": tp, "note": voice[tp]["note"], "freq": voice[tp]["freq_hz"],
            "genre": T.GENRES.get(name[1:3], ""), "seq": name, "frame": int(f), "loop_start": int(st),
            "angle_deg": ai * 360 // T.ANGLES, "floor": round(floor, 4), "score": round(float(sc[int(j)]), 3),
            "glyph": np.round(g, 3).tolist(),
            "colors": palette(IMG_DIR / (a.get("image_file") or "")),
            "poses": np.round(poses, 4).ravel().tolist(), "trans": np.round(trans, 4).ravel().tolist()})
        print(f"  {a['date']}  {tp:<14} {T.GENRES.get(name[1:3], ''):<14} {sc[int(j)]:.2f}  {a['title'][:50]}", flush=True)

    data = {"bar_seconds": T.BAR_SECONDS, "steps": 16, "fps": 60, "frames": CLIP_FRAMES,
            "model": model_export(), "dancers": dancers}
    json.dump(data, open(OUT / "stage_data.json", "w"), separators=(",", ":"))
    programme(dancers)
    print(f"已保存 web/stage_test/stage_data.json（{(OUT / 'stage_data.json').stat().st_size // 1024} KB）和 programme.png")


def programme(dancers):
    n = len(dancers)
    fig = plt.figure(figsize=(8.3, 2.2 + 1.35 * n), facecolor="#f4f1ea")
    fig.text(0.07, 1 - 0.55 / (2.2 + 1.35 * n), "NEWS BALL", fontsize=30, weight="bold", family="serif")
    fig.text(0.07, 1 - 1.05 / (2.2 + 1.35 * n), "Tonight's programme  ·  cast in order of appearance (publication date)",
             fontsize=9, family="serif", style="italic")
    H = 2.2 + 1.35 * n
    for i, d in enumerate(dancers):
        top = 1 - (1.6 + 1.35 * i) / H
        ax = fig.add_axes([0.07, top - 1.1 / H, 0.13, 1.0 / H])
        g = np.array(d["glyph"]); ax.plot(g[:, 0], g[:, 1], color="black", lw=1.3)
        ax.set_aspect("equal"); ax.axis("off")
        fig.text(0.24, top - 0.25 / H, f"{i + 1:02d}", fontsize=16, weight="bold", family="serif")
        fig.text(0.31, top - 0.22 / H, d["title"][:70], fontsize=9.5, family="serif", weight="bold")
        fig.text(0.31, top - 0.52 / H, f"{d['date']}   ·   {d['topic']} ({d['note']})   ·   danced as {d['genre']}",
                 fontsize=8.5, family="serif")
        for k, c in enumerate(d["colors"]):
            fig.patches.append(plt.Rectangle((0.31 + k * 0.035, top - 0.95 / H), 0.03, 0.25 / H,
                                             transform=fig.transFigure, color=c))
        fig.text(0.31 + 4 * 0.035 + 0.01, top - 0.88 / H, "costume colours from the article's image", fontsize=7, family="serif", color="0.4")
    fig.savefig(OUT / "programme.png", dpi=160, facecolor=fig.get_facecolor())


if __name__ == "__main__":
    main()
