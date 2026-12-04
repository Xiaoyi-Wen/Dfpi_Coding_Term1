"""
剧院后端（新闻小镇尽头的 News Ball）：袋子里的 2–8 篇新闻 → 每篇一个舞者 → 一起跳一场 21 秒的演出

规则沿用项目 5（5_News_Dance）：新闻「怎么写的」→ 舞者，新闻「说了什么」→ 音乐。
  舞者  卡片里的 E4 笔迹 → 在 411 段 AIST++ 舞蹈（74,728 个 2D 姿势）里找最像的姿势（chamfer 距离，和项目 5 同一算法）
        → 以这个姿势为起点截 1 小节（1.5 秒）的循环动作；同一场里撞了同一段舞蹈就用备选
  亮相  进剧院时舞者排成一排、静止，摆的就是「和笔迹最像的那一帧」；开演后从这一帧接着跳
  音乐  话题 → 音高（项目 5 的 19 个话题、五声音阶）；同一话题有 k 篇，一小节就敲 k 下（16 格里均匀分布）
        历史新闻用项目 5 原来的 Ollama 话题，今日新闻用卡片里的话题分类器（暂定版）
  动线  每人从亮相的位置出发，沿自己的 E4 笔迹在台上走（项目 5 的走位规则：笔迹等比缩放；
        可以转 90°/180°/270° 或镜像，按出场顺序挑和别人挨得最少、又不出台的一种）
  结构  合跳 13 小节（边跳边沿笔迹走完）+ 谢幕 1 小节（停在终点、回到亮相姿势）= 14 小节 = 21 秒（用户 12-04 要求加长，原来 15 秒）
  服装  卡片 palette（配图最鲜艳的 4 种颜色）

按 server.py 的约定提供三个函数（见 docs/handoff/backend.md、dummy_backend.py）：
  start(ids) → key        读卡片、匹配舞姿、写 show.json（网页亮相用）和 show.wav；同一袋（不管顺序）同一个 key
  blender_job(key)        show.mp4 还没渲染 → {"script": theatre_blender.py, "args": [结果文件夹]}；做好了 → None
  status(key)             {"state": "new" / "done" / "error", "progress", "files"}
结果放 raw/theatre/<key>/；每篇新闻的匹配结果缓存在 raw/theatre/match/<id>.json（同一篇第二次不用再算）。

需要本机的 raw 数据（不进仓库）：5_News_Dance/raw/cache/lib_411.npz、raw/aistpp/keypoints3d、raw/aistpp/motions、raw/smpl。
单独运行（小样本 / 预先把今日新闻都匹配好）：
  python scripts/theatre_backend.py 3194696 3194381 …    做一袋，打印结果
  python scripts/theatre_backend.py --today               把今日报纸的新闻全部先匹配一遍（之后进剧院几乎不用等）
"""
import hashlib, importlib.util, json, pickle, sys, time
from functools import lru_cache
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent                  # 6_News_Town/scripts
TOWN = HERE.parent
REPO = TOWN.parent
P5 = REPO / "5_News_Dance"
OUT = TOWN / "raw" / "theatre"
MATCH = OUT / "match"
TODAY = TOWN / "raw" / "today"
HISTORY = REPO / "3_News_Kitchen" / "data" / "articles.jsonl"

BAR = 1.5                # 一小节 1.5 秒（项目 5）
STEPS = 16               # 一小节 16 格
DANCE_BARS = 13          # 合跳 13 小节（12-04 从 9 小节加长）
BOW_BARS = 1             # 谢幕 1 小节：回到亮相姿势
SHOW_VERSION = 2         # 演出规则改了（时长、舞台）就加 1：缓存的 key 跟着变，旧的演出不会再被拿来用
FRAMES = 45              # 每小节动作 45 帧（30 帧/秒）
SPACING = 1.6            # 亮相时一排舞者的间距（米）
PATH_W, PATH_D = 6.0, 2.8  # 每条笔迹等比缩放到不超过 6 m 宽 × 2.8 m 深（项目 5 是 11 × 5.5 m；原来 3.2 × 2.4 m 太小，正面看像在原地跳）
SIZES = (1.0, 0.8, 0.6)  # 每个方向还可以缩到 80% / 60%
X_BONUS = 0.5            # 挑动线方向时，横向每多走 1 米减 0.5 分（越横着走越看得出动线）
DEPTH = (-1.6, 2.8)      # 台面上能走的前后范围（y：负数 = 往台前，正数 = 往台里；亮相那一排在 y = 0）
MIN_GAP = 1.6            # 两位舞者近于 1.6 米就算「撞在一起」（1 米时手臂张开还会在画面里重叠，12-04 改）
TOPK = 120

sys.path.insert(0, str(HERE))
sys.path.insert(0, str(P5 / "scripts"))
import news_cards as NC


def _load(name, file):
    spec = importlib.util.spec_from_file_location(name, P5 / "scripts" / file)
    m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m); return m


@lru_cache(None)
def T():
    """项目 5 的笔迹 / 取点 / 截片段函数（4_match_test.py）。导入时它会建 match_tests/ 文件夹、读项目 5 的分句，几乎不花时间"""
    argv = sys.argv; sys.argv = sys.argv[:1]
    try: return _load("p5_match", "4_match_test.py")
    finally: sys.argv = argv


@lru_cache(None)
def library():
    d = np.load(P5 / "raw" / "cache" / "lib_411.npz", allow_pickle=False)
    names = d["names"].tolist()
    lib = [(names[i], int(f), int(a)) for i, f, a in zip(d["name_idx"], d["frames"], d["angles"])]
    return lib, d["pts"].astype(np.float32)


@lru_cache(None)
def smpl():
    from smpl_np import SMPL
    return SMPL(P5 / "raw" / "smpl" / "smpl_neutral_small.npz")


@lru_cache(None)
def voices():
    s = json.load(open(P5 / "web" / "data" / "score.json"))
    return {v["topic"]: v for v in s["voices"]}


@lru_cache(None)
def p5_topics():
    return json.load(open(P5 / "source" / "topics.json"))


def dance_key(name):
    """同一场里不能重复的单位（项目 5 6_stage_prep.py）：自由舞按整段；基础动作按「舞种 + 舞者 + 动作编号」"""
    g, s, _, d, m, _ = name.split("_")
    return name if s == "sFM" else f"{g}|{s}|{d}|{m}"


def key_of(ids):
    # 同一袋新闻（不管顺序）同一个 key；带上 SHOW_VERSION，规则一改旧的缓存就自动作废（v2：21 秒 + VJ 屏 + 不闪）
    tag = "" if SHOW_VERSION == 1 else f"v{SHOW_VERSION}:"
    return hashlib.md5((tag + ",".join(sorted(map(str, ids)))).encode()).hexdigest()[:10]


# ---------------------------------------------------------------- 卡片
def _find_article(nid):
    for f in (TODAY / "articles.jsonl", HISTORY):
        if f.exists():
            for line in open(f, encoding="utf-8"):
                a = json.loads(line)
                if str(a["id"]) == str(nid):
                    return a, (TODAY / "images" if f.parent == TODAY else NC.HISTORY_IMAGES)
    return None, None


def card_of(nid):
    c = NC.load_card(nid)
    if c is None:
        a, img = _find_article(nid)
        if a is None:
            raise ValueError(f"找不到新闻 {nid}（今日报纸和历史新闻里都没有）")
        c = NC.make_card(a, image_dir=img)
    return c


# ---------------------------------------------------------------- 匹配（项目 5 的方法 A：chamfer 距离）
def chamfer_all(q, L, chunk=8192):
    """q (56,2) 和库里每个形状 (M,56,2) 的双向平均最近距离。
    和项目 5 4_match_test.chamfer_all 结果相同（12-04 核对前 120 名完全一致），用 |a|²+|b|²−2ab 的写法快约 3.5 倍"""
    q = q.astype(np.float32); qq = (q ** 2).sum(1); out = np.empty(len(L))
    for i in range(0, len(L), chunk):
        X = L[i:i + chunk]; xx = (X ** 2).sum(2)
        d2 = np.maximum(xx[:, :, None] + qq[None, None, :] - 2 * np.einsum("mik,jk->mij", X, q, optimize=True), 0)
        out[i:i + chunk] = np.sqrt(d2.min(2)).mean(1) + np.sqrt(d2.min(1)).mean(1)
    return out


def match(card):
    """前 TOPK 名（缓存）：[[库里第几个, 分数], ...]"""
    f = MATCH / f"{card['id']}.json"
    if f.exists():
        return json.load(open(f))
    t = T()
    lib, pts = library()
    g = t.normalize(t.sample_polyline(np.array(card["handwriting"], float), t.N_POINTS))
    sc = chamfer_all(g, pts)
    top = [[int(j), round(float(sc[j]), 4)] for j in np.argsort(sc)[:TOPK]]
    MATCH.mkdir(parents=True, exist_ok=True)
    json.dump(top, open(f, "w"))
    return top


# ---------------------------------------------------------------- 一小节动作
def clip(name, frame):
    """以匹配到的那一帧为起点附近，截一段首尾最接近的 1.5 秒（项目 5 loop_clip），重采样成 45 帧。
    返回 (动作 45×75：24 个关节角度 ×3 + 位置 3, 亮相那一帧在片段里的位置, 片段起点, 地板高度)"""
    t = T()
    kp = pickle.load(open(P5 / "raw" / "aistpp" / "keypoints3d" / f"{name}.pkl", "rb"))
    kp = kp.get("keypoints3d_optim", kp.get("keypoints3d"))
    va, vs = t.vertical_axis({name: kp})
    st, _ = t.loop_clip(kp, frame, va, vs)
    M = pickle.load(open(P5 / "raw" / "aistpp" / "motions" / f"{name}.pkl", "rb"))
    scl = float(M["smpl_scaling"][0])
    fr = np.round(np.linspace(st, st + 89, FRAMES)).astype(int)
    P = M["smpl_poses"][fr]; Tr = M["smpl_trans"][fr] / scl
    Tr = Tr - np.array([Tr[:, 0].mean(), 0, Tr[:, 2].mean()])          # 水平位置去掉平均值：在自己的位置上跳
    m = smpl()
    low = min(float(m(P[k], Tr[k])[0][:, 1].min()) for k in range(0, FRAMES, 3))   # 最低的皮肤（y 朝上）
    pose_index = int(np.argmin(np.abs(fr - frame)))
    return np.concatenate([P, Tr], 1), pose_index, int(st), low


def spread(k):
    return sorted({int(i * STEPS / k) for i in range(min(k, STEPS))}) if k > 0 else []


def vivid(h):
    import colorsys
    r, g, b = [int(h.lstrip("#")[i:i + 2], 16) / 255 for i in (0, 2, 4)]
    hh, l, s = colorsys.rgb_to_hls(r, g, b)
    return [round(v, 4) for v in colorsys.hls_to_rgb(hh, min(max(l, .5), .62), max(s, .75))]


# ---------------------------------------------------------------- 一场演出
def plan(ids):
    t0 = time.time()
    lib, _ = library()
    cards = [card_of(i) for i in ids]
    cards.sort(key=lambda c: (c["date"], c["id"]))                      # 从左到右按发布时间
    n = len(cards); used = set(); dancers = []
    for i, c in enumerate(cards):
        top = match(c)
        j, score = next(((j, s) for j, s in top if dance_key(lib[j][0]) not in used), top[0])
        name, frame, ai = lib[j]; used.add(dance_key(name))
        mot, pose_index, st, floor = clip(name, frame)
        old = p5_topics().get(str(c["id"]), {}).get("main")
        if old and old in voices():
            topic, source, p = old, "Ollama (project 5)", None
        else:
            topic, source, p = c["topic"]["main"], "classifier", c["topic"].get("p")
        v = voices()[topic]
        g = np.array(c["handwriting"], float); g = g - g.mean(0); g = g / (np.abs(g).max() + 1e-9)
        pal = (list(c["palette"]) + ["#bbbbbb"] * 4)[:4]
        dancers.append({
            "id": c["id"], "title": c["title"], "date": c["date"], "words": c["words"],
            "sentences": len(c["sentences"]),
            "topic": topic, "topic_source": source, "topic_p": p, "note": v["note"], "freq": v["freq_hz"],
            "palette": pal, "light": vivid(pal[0]), "glyph": np.round(g, 3).tolist(),
            "seq": name, "genre": T().GENRES.get(name[1:3], ""), "match_frame": frame, "clip_start": st,
            "angle": int(ai * 360 // T().ANGLES), "score": score, "pose_index": pose_index,
            "floor": round(floor, 4), "x": round((i - (n - 1) / 2) * SPACING, 3),
            # 舞者简历用（等 Blender 渲染时网页显示）：新闻原文逐句、原文链接、两个数值。show.json 在 raw/ 里，不上传
            "text": list(c["sentences"]), "link": c.get("link", ""),
            "entity_share": c.get("entity_share"), "hedge_density": c.get("hedge_density"),
            "motion": np.round(mot, 4).tolist()})
    width = stage_width(n)
    walk_paths(dancers, width)
    # 音乐：每个话题有 k 篇 → 一小节敲 k 下；谢幕那一小节只在第 1 拍一起敲一下
    cnt = {}
    for d in dancers: cnt[d["topic"]] = cnt.get(d["topic"], 0) + 1
    patterns = [{tp: spread(k) for tp, k in cnt.items()} for _ in range(DANCE_BARS)] + [{tp: [0] for tp in cnt}] * BOW_BARS
    topics_on = sorted(cnt, key=lambda tp: voices()[tp]["freq_hz"])
    return {"bar_seconds": BAR, "steps": STEPS, "stage_width": width, "depth": list(DEPTH), "dance_bars": DANCE_BARS, "bow_bars": BOW_BARS,
            "total_bars": DANCE_BARS + BOW_BARS, "motion_fps": FRAMES / BAR, "frames_per_bar": FRAMES,
            "dancers": dancers, "patterns": patterns, "topics_on": topics_on, "counts": cnt,
            "freq": {tp: voices()[tp]["freq_hz"] for tp in cnt}, "note": {tp: voices()[tp]["note"] for tp in cnt},
            "plan_seconds": round(time.time() - t0, 2)}


def stage_width(n):
    """台口内宽：舞者两边各留 3 米（Blender 舞台和网页台口都用这个数）"""
    return max(10.0, (n - 1) * SPACING + 6.0)


def ease(u):
    return u * u * (3 - 2 * u)


def along(path, u):
    """沿折线走到总长的 u（0–1）处；u 可以是数组"""
    p = np.asarray(path); seg = np.linalg.norm(np.diff(p, axis=0), axis=1); cum = np.concatenate([[0], np.cumsum(seg)])
    L = cum[-1] * np.clip(u, 0, 1); k = np.clip(np.searchsorted(cum, L), 1, len(p) - 1)
    s = (L - cum[k - 1]) / np.maximum(cum[k] - cum[k - 1], 1e-6)
    return p[k - 1] + (p[k] - p[k - 1]) * np.clip(s, 0, 1)[:, None]


def walk_paths(dancers, width):
    """动线：每人从亮相的位置 (x, 0) 出发，沿自己的笔迹走。笔迹可以转 0/90/180/270° 或左右镜像（形状不变），
    笔迹可以缩到 80% / 60%；按从左到右的顺序，给每人挑「和已经排好的人挨得最少 + 不走出台面 + 横向走得多」的一种。写进 d["path"]（台面坐标 [x, y]）
    d["x_travel"] = 横向一共走了多少米"""
    xmax = width / 2 - 0.9
    ts = np.linspace(0, 1, 160); u = ease(ts)
    placed = []
    for d in dancers:
        g = np.array(d["glyph"], float); g = g - g[0]                 # 从笔迹的起点出发
        best = None
        for rot in range(4):
            c, s_ = [(1, 0), (0, 1), (-1, 0), (0, -1)][rot]
            for mir in (1, -1):
                q = np.stack([g[:, 0] * mir, g[:, 1]], 1) @ np.array([[c, s_], [-s_, c]])
                ext = np.ptp(q, 0); k0 = min(PATH_W / max(ext[0], 1e-6), PATH_D / max(ext[1], 1e-6))
                for sz in SIZES:                                       # 大的走出台面或挨着别人时，可以缩小一点
                    path = q * k0 * sz + np.array([d["x"], 0.0])
                    xy = along(path, u)
                    out = np.clip(np.abs(xy[:, 0]) - xmax, 0, None).sum() + np.clip(DEPTH[0] - xy[:, 1], 0, None).sum() \
                        + np.clip(xy[:, 1] - DEPTH[1], 0, None).sum()
                    near = sum(np.clip(MIN_GAP - np.linalg.norm(xy - o, axis=1), 0, None).sum() for o in placed)
                    xt = float(np.abs(np.diff(xy[:, 0])).sum())
                    score = 3 * near + 3 * out - X_BONUS * xt
                    if best is None or score < best[0]:
                        best = (score, path, xy, f"rotated {rot * 90}°" + (", mirrored" if mir < 0 else "")
                                + (f", {round(sz * 100)}%" if sz < 1 else ""), xt)
        placed.append(best[2])
        d["path"] = np.round(best[1], 3).tolist(); d["walk"] = best[3]; d["path_score"] = round(float(best[0]), 3)
        d["x_travel"] = round(best[4], 2)


def audio(P, path):
    """和项目 5 同一种音色（punch：锯齿波，起音从 3 倍音高滑落），借用 show_plan.audio"""
    import show_plan
    show_plan.audio(P, path)


# ---------------------------------------------------------------- server.py 调用的三个函数
def start(ids):
    ids = [str(i) for i in ids]
    key = key_of(ids)
    d = OUT / key
    if (d / "show.json").exists() and (d / "show.wav").exists():
        return key
    d.mkdir(parents=True, exist_ok=True)
    P = plan(ids)
    json.dump(P, open(d / "show.json", "w"), ensure_ascii=False, separators=(",", ":"))
    audio(P, d / "show.wav")
    (d / "bag.json").write_text(json.dumps({"ids": ids}), encoding="utf-8")
    return key


def blender_job(key):
    d = OUT / key
    if (d / "show.mp4").exists():
        return None
    return {"script": HERE / "theatre_blender.py", "args": [str(d)]}


def status(key):
    d = OUT / key
    if not (d / "show.json").exists():
        return {"state": "error", "progress": 0, "files": [], "error": "没有这场演出（先调 start）"}
    if (d / "error.json").exists() and not (d / "show.mp4").exists():
        e = json.load(open(d / "error.json"))
        return {"state": "error", "progress": 0, "files": ["show.json", "show.wav"], "error": e.get("error", "")}
    files = ["show.json", "show.wav"] + [f for f in ("lineup.png", "layout.json") if (d / f).exists()]
    if (d / "show.mp4").exists():
        return {"state": "done", "progress": 1, "files": files + ["show.mp4"]}
    return {"state": "new", "progress": 0, "files": files}       # Blender 先出亮相图 lineup.png + layout.json，网页一有就摆出来


def prewarm_today():
    """把今日报纸的新闻全部先匹配一遍（每篇约 0.7 秒），进剧院时就不用等"""
    idx = json.load(open(TODAY / "index.json"))
    ids = list(dict.fromkeys(idx["stacks"]["today"] + idx["stacks"].get("earlier", [])))
    t0 = time.time()
    for i in ids: match(card_of(i))
    return len(ids), round(time.time() - t0, 1)


if __name__ == "__main__":
    args = sys.argv[1:]
    if args == ["--today"]:
        n, s = prewarm_today(); print(f"今日报纸 {n} 篇已匹配好，用时 {s}s")
    elif args:
        t0 = time.time(); k = start(args)
        P = json.load(open(OUT / k / "show.json"))
        print(f"key {k}，{len(P['dancers'])} 位舞者，用时 {time.time() - t0:.1f}s（剧本 {P['plan_seconds']}s）")
        for d in P["dancers"]:
            print(f"  x={d['x']:+.1f}  {d['date']}  {d['topic']}/{d['note']}（{d['topic_source']}）  {d['genre']} {d['seq']} 帧{d['match_frame']} "
                  f"{d['angle']}°  亮相=第{d['pose_index']}格  动线 {d['walk']}（挨近/出台 {d['path_score']}）  {d['title'][:40]}")
        print("音乐：", {tp: P["patterns"][0][tp] for tp in P["topics_on"]})
        print("状态：", status(k), "  Blender 任务：", blender_job(k))
    else:
        print(__doc__)
