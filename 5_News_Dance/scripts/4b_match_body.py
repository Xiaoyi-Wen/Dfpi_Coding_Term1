"""
4b · 只在有 SMPL 动作数据（raw/aistpp/motions）的 411 段舞蹈里做匹配，并用完整人体展示

和 4_match_test.py 的区别：
  - 舞姿库只用 motions 文件夹里有的舞蹈（这样匹配到的每一段都能渲染成人体）
  - 只用方法 A（沿线取点、逐点比距离）
  - 展示用 SMPL 人体网格，不用火柴人

输出（match_tests/body/）：
  match_overview_body.png   8 篇新闻 × 前 3 个匹配（人体 + 灰色笔迹叠在后面）
  matches_body.json         匹配结果
  dance_<id>.gif            每篇新闻：匹配到的舞姿附近一小节的循环
运行：python3 scripts/4b_match_body.py
"""
import importlib.util, json, math, pickle, sys
from pathlib import Path
import numpy as np
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib import animation
from matplotlib.collections import PolyCollection

HERE = Path(__file__).resolve().parent
def _load(name, file):
    spec = importlib.util.spec_from_file_location(name, HERE / file)
    m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m); return m
T = _load("match_test", "4_match_test.py")          # 复用笔迹、取点、比较等函数
from smpl_np import SMPL

ROOT = HERE.parent
MOT_DIR = ROOT / "raw" / "aistpp" / "motions"
OUT = ROOT / "match_tests" / "body"
OUT.mkdir(parents=True, exist_ok=True)
MODEL = SMPL(ROOT / "raw" / "smpl" / "smpl_neutral_small.npz")


def load_sequences():
    have = {p.stem for p in MOT_DIR.glob("*.pkl")}
    seqs = {}
    for f in sorted(T.KP_DIR.glob("*.pkl")):
        if f.stem not in have:
            continue
        d = pickle.load(open(f, "rb"))
        kp = d.get("keypoints3d_optim", d.get("keypoints3d"))
        if kp is not None and np.isfinite(kp).all():
            seqs[f.stem] = kp
    return seqs


_mot = {}
def body(name, frame):
    if name not in _mot:
        _mot[name] = pickle.load(open(MOT_DIR / f"{name}.pkl", "rb"))
    M = _mot[name]
    v, _ = MODEL(M["smpl_poses"][frame], M["smpl_trans"][frame], float(M["smpl_scaling"][0]))
    return v


def draw_body(ax, v, angle, color=(0.86, 0.86, 0.9)):
    """把人体绕竖直轴转到和匹配时相同的角度，从正面画出来（和 project() 的方向一致）"""
    c, s = math.cos(angle), math.sin(angle)
    x = v[:, 0] * c - v[:, 2] * s
    z = v[:, 0] * s + v[:, 2] * c
    P = np.stack([x, v[:, 1], z], 1)
    tri = P[MODEL.f]
    n = np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0])
    n /= np.linalg.norm(n, axis=1, keepdims=True) + 1e-9
    vis = n[:, 2] > 0                                   # 只画朝向镜头的面
    L = np.array([0.4, 0.6, 1.0]); L /= np.linalg.norm(L)
    sh = np.clip(n[vis] @ L, 0, 1) * 0.75 + 0.25        # 面越朝向光源越亮
    order = np.argsort(tri[vis][:, :, 2].mean(1))       # 远的先画，近的盖在上面
    cols = np.array(color)[None] * sh[order, None]
    ax.add_collection(PolyCollection(tri[vis][order][:, :, :2], facecolors=cols, edgecolors=cols, linewidths=0.2))
    return x, v[:, 1]


def glyph_in_body_space(g, name, f, ai, v_axis, v_sign):
    """把（已归一化的）笔迹放大、平移到这个舞姿的位置，方便叠在人体后面对照"""
    p = T.sample_skeleton(T.frame_2d_raw(name, f, ai, v_axis, v_sign))
    cen = p.mean(0); r = np.sqrt(((p - cen) ** 2).sum(1).mean())
    return g * r + cen


def main():
    arts = T.load_articles()
    glyphs = {a["id"]: T.normalize(T.sample_polyline(T.glyph(a["body"]), T.N_POINTS)).astype(np.float32) for a in arts}
    ids = list(glyphs)
    F = {i: T.features(glyphs[i]) for i in ids}
    chosen = [min(ids, key=lambda i: F[i][3])]          # 和上一轮相同的 8 篇新闻
    while len(chosen) < T.N_ARTICLES:
        chosen.append(max(ids, key=lambda i: min(np.linalg.norm(F[i] - F[c]) for c in chosen)))
    art_by_id = {a["id"]: a for a in arts}

    seqs = load_sequences()
    v_axis, v_sign = T.vertical_axis(seqs)
    T.frame_2d_raw = lambda n, f, ai, va, vs: T.project(seqs[n][f], ai * 2 * math.pi / T.ANGLES, va, vs)
    lib, lib_pts, _ = T.build_library(seqs, v_axis, v_sign)
    n_free = sum("_sFM_" in s for s in seqs)
    print(f"舞姿库：{len(seqs)} 段舞蹈（自由舞 {n_free} 段），{len(lib)} 个形状", flush=True)

    results = []
    fig, axes = plt.subplots(T.N_ARTICLES, 4, figsize=(10, 2.8 * T.N_ARTICLES))
    for r, aid in enumerate(chosen):
        g = glyphs[aid]
        sa = T.chamfer_all(g, lib_pts)
        top = T.top_unique(sa, lib)
        ax = axes[r, 0]
        ax.plot(g[:, 0], g[:, 1], color="black", lw=1.4)
        ax.set_title(art_by_id[aid]["title"][:40] + "…", fontsize=7)
        for c, idx in enumerate(top):
            name, f, ai, _ = lib[idx]
            ax = axes[r, c + 1]
            gg = glyph_in_body_space(g, name, f, ai, v_axis, v_sign)
            ax.plot(gg[:, 0], gg[:, 1], color="#e07a5f", lw=1.2, alpha=0.8, zorder=0)
            x, y = draw_body(ax, body(name, f), ai * 2 * math.pi / T.ANGLES)
            cx, cy = (x.min() + x.max()) / 2, (y.min() + y.max()) / 2
            half = max(np.ptp(x), np.ptp(y)) * 0.6
            ax.set_xlim(cx - half, cx + half); ax.set_ylim(cy - half, cy + half)
            ax.set_title(f"A{c + 1} · {T.GENRES.get(name[1:3], '')} · {sa[idx]:.2f}", fontsize=7)
        best = lib[top[0]]
        clip = T.loop_clip(seqs[best[0]], best[1], v_axis, v_sign)
        results.append({"article_id": aid, "title": art_by_id[aid]["title"], "date": art_by_id[aid]["date"],
                        "A": [{"seq": lib[i][0], "frame": lib[i][1], "angle_deg": lib[i][2] * 360 // T.ANGLES,
                               "score": round(float(sa[i]), 3)} for i in top],
                        "loop": {"seq": best[0], "start": clip[0], "end": clip[1], "angle_deg": best[2] * 360 // T.ANGLES}})
        make_gif(best, clip, aid, art_by_id[aid]["title"])
        print(f"  {r + 1}/{T.N_ARTICLES} 完成", flush=True)
    for ax in axes.flat:
        ax.set_aspect("equal"); ax.axis("off")
    fig.suptitle("News handwriting (orange, behind) vs AIST++ body — method A, only the 411 sequences with SMPL motion",
                 fontsize=9, x=0.01, ha="left")
    fig.savefig(OUT / "match_overview_body.png", dpi=140, bbox_inches="tight", facecolor="white")
    json.dump(results, open(OUT / "matches_body.json", "w"), indent=1, ensure_ascii=False)
    print("已保存 match_tests/body/")


def make_gif(best, clip, aid, title):
    name, f, ai, _ = best
    ang = ai * 2 * math.pi / T.ANGLES
    frames = list(range(clip[0], clip[1], 2))            # 60 帧/秒里每 2 帧取 1 帧 → 30 帧/秒
    verts = [body(name, k) for k in frames]
    allx = np.concatenate([v[:, 0] * math.cos(ang) - v[:, 2] * math.sin(ang) for v in verts])
    ally = np.concatenate([v[:, 1] for v in verts])
    cx, half = (allx.min() + allx.max()) / 2, max(np.ptp(allx), np.ptp(ally)) * 0.58
    cy = (ally.min() + ally.max()) / 2
    fig, ax = plt.subplots(figsize=(3.4, 3.8))
    def draw(k):
        ax.clear(); ax.set_aspect("equal"); ax.axis("off")
        draw_body(ax, verts[k], ang)
        ax.set_xlim(cx - half, cx + half); ax.set_ylim(cy - half, cy + half)
        ax.set_title(f"{title[:36]}…\n{T.GENRES.get(name[1:3], '')}", fontsize=7)
    anim = animation.FuncAnimation(fig, draw, frames=len(frames), interval=33)
    anim.save(OUT / f"dance_{aid}.gif", writer=animation.PillowWriter(fps=30))
    plt.close(fig)


if __name__ == "__main__":
    main()
