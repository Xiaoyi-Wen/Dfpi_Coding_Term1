"""
7 · 给网页准备全部数据（可以多次运行，每次接着上次的进度算）

做的事：
  1. 舞姿库（只用有 SMPL 动作的 411 段）：第一次建好后存进 raw/cache/，之后直接读
  2. 432 篇新闻（不含主话题 Other 的 1 篇）逐篇用方法 A 匹配，每篇存前 40 个候选 → raw/cache/match_top40.json
     每次最多算约 120 秒，没算完就退出，提示再运行一次
  3. 全部算完后：每篇选「最像的」+「一个不同舞蹈的备选」两个片段
     （网页里如果挑的几个人撞了同一段舞蹈，就换成备选），导出：
       web/data/articles.json   每篇：标题、日期、话题、音名、正文、笔迹、服装颜色、两个片段的信息
       web/data/motions.bin     所有片段的动作：每段 45 帧（30 帧/秒，一小节 1.5 秒）× (24 个关节角度×3 + 位置 3)，16 位整数
       web/data/model.json      SMPL 人体网格（顶点、三角面、骨骼权重、关节、服装分区）
       web/data/score.json      每天每个话题的篇数（总览里的节奏格子）
运行：python3 scripts/7_build_web_data.py   （看到「请再运行一次」就再运行）
"""
import importlib.util, json, sys, time
from pathlib import Path
import numpy as np

T0 = time.time()
BUDGET = 120
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.argv = [sys.argv[0]]
def _load(name, file):
    spec = importlib.util.spec_from_file_location(name, HERE / file)
    m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m); return m
B = _load("body", "4b_match_body.py")
S = _load("stage", "6_stage_prep.py")
T = B.T

ROOT = HERE.parent
CACHE = ROOT / "raw" / "cache"; CACHE.mkdir(parents=True, exist_ok=True)
OUT = ROOT / "web" / "data"; OUT.mkdir(parents=True, exist_ok=True)
TOPK = 40
FRAMES_OUT = 45          # 一小节 1.5 秒 × 30 帧/秒
POSE_SCALE = 10000       # 关节角度（弧度）× 10000 存成 16 位整数
TRANS_SCALE = 1000       # 位置（米）× 1000（= 毫米）


def library():
    f = CACHE / "lib_411.npz"
    if f.exists():
        d = np.load(f, allow_pickle=False)
        names = d["names"].tolist()
        lib = [(names[i], int(fr), int(a), None) for i, fr, a in zip(d["name_idx"], d["frames"], d["angles"])]
        return lib, d["pts"]
    seqs = B.load_sequences()
    va, vs = T.vertical_axis(seqs)
    lib, pts, _ = T.build_library(seqs, va, vs)
    names = sorted({m[0] for m in lib}); ni = {n: i for i, n in enumerate(names)}
    np.savez(f, names=np.array(names), name_idx=np.array([ni[m[0]] for m in lib]),
             frames=np.array([m[1] for m in lib]), angles=np.array([m[2] for m in lib]), pts=pts)
    print("舞姿库已建好并存入缓存", flush=True)
    return lib, pts


def joints_lowest(name, frames):
    """只算 24 个关节的位置（不算 6890 个顶点，快很多），返回这几帧里最低关节的高度（米）"""
    M = B._mot[name]; m = B.MODEL; sc = float(M["smpl_scaling"][0])
    low = 1e9
    for k in frames:
        R = m.rodrigues(M["smpl_poses"][k].reshape(24, 3))
        G = np.zeros((24, 3)); Rg = np.zeros((24, 3, 3))
        for i in range(24):
            p = m.parents[i]
            if p < 0:
                Rg[i] = R[i]; G[i] = m.J[i]
            else:
                Rg[i] = Rg[p] @ R[i]; G[i] = G[p] + Rg[p] @ (m.J[i] - m.J[p])
        low = min(low, float((G[:, 1] + M["smpl_trans"][k][1] / sc).min()))
    return low - 0.06     # 关节在身体里面，最低的皮肤表面大约再低 6 厘米


def main():
    arts = {a["id"]: a for a in T.load_articles()}
    topics = json.load(open(ROOT / "source" / "topics.json"))
    ids = [i for i in arts if topics.get(str(i), {}).get("main") not in (None, "Other")]
    lib, lib_pts = library()

    cf = CACHE / "match_top40.json"
    cache = json.load(open(cf)) if cf.exists() else {}
    todo = [i for i in ids if str(i) not in cache]
    for n, aid in enumerate(todo):
        if time.time() - T0 > BUDGET:
            json.dump(cache, open(cf, "w"))
            print(f"已匹配 {len(cache)}/{len(ids)} 篇，时间用完，请再运行一次", flush=True); sys.exit(2)
        g = T.normalize(T.sample_polyline(T.glyph(arts[aid]["body"]), T.N_POINTS)).astype(np.float32)
        sc = T.chamfer_all(g, lib_pts)
        top = np.argsort(sc)[:TOPK * 3]
        cache[str(aid)] = [[int(j), round(float(sc[j]), 4)] for j in top[:TOPK * 3]][:TOPK * 3]
    json.dump(cache, open(cf, "w"))
    print(f"匹配完成：{len(cache)} 篇", flush=True)

    seqs = B.load_sequences()
    va, vs = T.vertical_axis(seqs)
    score = json.load(open(ROOT / "data" / "score.json"))
    voice = {v["topic"]: v for v in score["voices"]}
    clips_meta, blob = {}, []
    out_articles = []
    for aid in sorted(ids, key=lambda i: (arts[i]["date"], i)):
        a = arts[aid]; picks, keys = [], set()
        for j, s in cache[str(aid)]:
            name, f, ai, _ = lib[j]
            k = S.dance_key(name)
            if k in keys: continue
            keys.add(k); picks.append((name, f, ai, s))
            if len(picks) == 2: break
        clips = []
        for name, f, ai, s in picks:
            ck = f"{name}:{f}"
            if ck not in clips_meta:
                st, _ = T.loop_clip(seqs[name], f, va, vs)
                B.body(name, f)
                M = B._mot[name]; scl = float(M["smpl_scaling"][0])
                fr = np.round(np.linspace(st, st + 89, FRAMES_OUT)).astype(int)
                P = M["smpl_poses"][fr]; Tr = M["smpl_trans"][fr] / scl
                Tr = Tr - np.array([Tr[:, 0].mean(), 0, Tr[:, 2].mean()])      # 水平位置去掉平均值，只留舞者在原地的小幅移动
                rec = np.concatenate([np.clip(np.round(P * POSE_SCALE), -32767, 32767),
                                      np.clip(np.round(Tr * TRANS_SCALE), -32767, 32767)], 1).astype(np.int16)
                clips_meta[ck] = {"index": len(blob), "start": int(st), "floor": round(joints_lowest(name, fr[::3]), 4)}
                blob.append(rec)
            m = clips_meta[ck]
            clips.append({"seq": name, "genre": T.GENRES.get(name[1:3], ""), "key": "|".join(S.dance_key(name)) if isinstance(S.dance_key(name), tuple) else name,
                          "frame": int(f), "start": m["start"], "angle": int(ai * 360 // T.ANGLES),
                          "score": round(float(s), 3), "floor": m["floor"], "clip": m["index"]})
        g = T.glyph(a["body"]); g = g - g.mean(0); g = g / (np.abs(g).max() + 1e-9)
        tp = topics[str(aid)]["main"]
        out_articles.append({"id": aid, "title": a["title"], "date": a["date"], "link": a.get("link", ""),
                             "topic": tp, "second": topics[str(aid)].get("second", ""),
                             "note": voice[tp]["note"], "freq": voice[tp]["freq_hz"],
                             "excerpt": a.get("excerpt", ""), "body": a["body"],
                             "glyph": np.round(g, 3).tolist(),
                             "colors": S.palette(S.IMG_DIR / (a.get("image_file") or "")), "clips": clips})
        if time.time() - T0 > 170:
            print("（导出阶段比较慢，但没有存进度：如果被中断，请再运行一次）", flush=True)
    np.concatenate(blob).tofile(OUT / "motions.bin")
    json.dump({"frames": FRAMES_OUT, "fps": 30, "pose_scale": POSE_SCALE, "trans_scale": TRANS_SCALE,
               "bar_seconds": T.BAR_SECONDS, "articles": out_articles}, open(OUT / "articles.json", "w"),
              ensure_ascii=False, separators=(",", ":"))
    json.dump(S.model_export(), open(OUT / "model.json", "w"), separators=(",", ":"))
    json.dump({"days": score["days"], "voices": [{k: v[k] for k in ("topic", "note", "freq_hz", "midi", "per_day", "total")} for v in score["voices"]]},
              open(OUT / "score.json", "w"), separators=(",", ":"))
    print(f"已导出 web/data/：{len(out_articles)} 篇、{len(blob)} 个动作片段", flush=True)


if __name__ == "__main__":
    main()
