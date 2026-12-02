"""
一场演出的「剧本」：给定挑选的新闻 id，算出 Blender 搭舞台需要的一切，和网页舞台用的是同一套规则。
  - 出场顺序 = 发布日期；每人上台占 2 小节（这 2 小节镜头给这位舞者近景）；全员合跳 6 小节；
    最后 1 小节全员一起谢幕（灯光熄灭）；再留 1 小节结尾。8 人 24 小节 / 36 秒
    （2026-11-23：先缩短成每人 1 小节，Wendy 看了觉得近景太短、画面乱，改回每人 2 小节）
  - 音乐：台上每个话题有几篇 → 这个话题一小节敲几下（16 格里均匀分布）
  - 动作：每篇用最像的片段；同一场里撞了同一个舞蹈单位就用备选
  - 走位：自己的 E4 笔迹，等比放大到 11 × 5.5 米（竖长的先转 90°），从上台走到退场。
    为了不让舞者撞在一起（2026-11-23 Wendy 要求）：舞台上排好两行站位（每行最多 4 个，左右相距 2.5 米、前后相距 3.6 米），
    每人的笔迹以一个站位为中心；笔迹还可以「倒着走」或「整体转 180°」（形状不变）。
    按出场顺序，给每人挑「站位 × 走法」里和已经在台上的人挨得最少的一种。
    测试（8 人）：两人距离小于 1 米的时刻从 600 个（全都以舞台中心为中心）降到 0 个；舞台范围约 18 × 9 米
  - 颜色：服装 = 配图最鲜艳的颜色；灯光 / 地砖用同一颜色调得更饱和、更亮
输出：show.json（给 Blender 脚本）和 show.wav（声音，punch 音色）
用法：python3 show_plan.py <输出文件夹> <id> <id> ...
"""
import colorsys, json, sys, wave
from pathlib import Path
import numpy as np

HERE = Path(__file__).resolve().parent
WEB_DATA = HERE.parent / "web" / "data"
STEPS, ENTER, TUTTI, BOW, END = 16, 2, 6, 1, 1          # 2026-11-23：上台改回每人 2 小节（整段都是这位舞者的近景）
STAGE_W, STAGE_D = 11.0, 5.5        # 每条笔迹放大到的范围
SLOT_DX, SLOT_DY = 2.5, 1.8          # 站位：左右间距 2.5 米；两行，分别在舞台前后 ±1.8 米
MIN_GAP = 1.3                        # 两位舞者小于这个距离（米）就算「撞在一起」
SR = 44100


def hex2rgb(h): h = h.lstrip("#"); return [int(h[i:i+2], 16) / 255 for i in (0, 2, 4)]
def vivid(h):
    r, g, b = hex2rgb(h); hh, l, s = colorsys.rgb_to_hls(r, g, b)
    return list(colorsys.hls_to_rgb(hh, min(max(l, .5), .62), max(s, .75)))
def spread(k): return sorted({int(i * STEPS / k) for i in range(min(k, STEPS))}) if k > 0 else []


def plan(ids, data_dir=WEB_DATA):
    A = json.load(open(data_dir / "articles.json"))
    arts = {a["id"]: a for a in A["articles"]}
    BAR = A["bar_seconds"]
    order = sorted(ids, key=lambda i: (arts[i]["date"], i))
    N = len(order)
    enter = [i * ENTER for i in range(N)]
    exit_ = [N * ENTER + TUTTI + BOW] * N                 # 全员一起退场：谢幕那一小节结束时一起下台
    total_bars = exit_[0] + END
    used, dancers = set(), []
    for i, aid in enumerate(order):
        a = arts[aid]
        clip = next((c for c in a["clips"] if c["key"] not in used), a["clips"][0]); used.add(clip["key"])
        g = np.array(a["glyph"], float)
        if np.ptp(g[:, 1]) > np.ptp(g[:, 0]): g = np.stack([g[:, 1], -g[:, 0]], 1)
        c = (g.max(0) + g.min(0)) / 2
        s = min(STAGE_W / max(np.ptp(g[:, 0]), 1e-6), STAGE_D / max(np.ptp(g[:, 1]), 1e-6))
        path = (g - c) * s          # 舞台平面坐标：x 向右，y 向舞台深处（离观众远）
        dancers.append({"id": aid, "title": a["title"], "date": a["date"], "topic": a["topic"], "note": a["note"],
                        "freq": a["freq"], "genre": clip["genre"], "clip": clip["clip"], "angle": clip["angle"],
                        "floor": clip["floor"], "colors": a["colors"], "light": vivid(a["colors"][0]),
                        "enter_bar": enter[i], "exit_bar": exit_[i], "path": np.round(path, 4).tolist()})
    # 站位 × 走法：按出场顺序，给每人挑和已经在台上的人挨得最少的一种
    def pos(path, u):
        p = np.asarray(path); seg = np.linalg.norm(np.diff(p, axis=0), axis=1); cum = np.concatenate([[0], np.cumsum(seg)])
        L = cum[-1] * np.clip(u, 0, 1); k = np.clip(np.searchsorted(cum, L), 1, len(p) - 1)
        s_ = (L - cum[k - 1]) / np.maximum(cum[k] - cum[k - 1], 1e-6); return p[k - 1] + (p[k] - p[k - 1]) * np.clip(s_, 0, 1)[:, None]
    ts = np.linspace(0, total_bars * BAR, 480)
    rows = 1 if N == 1 else 2; cols = int(np.ceil(N / rows))
    slots = [np.array([(c_ - (cols - 1) / 2) * SLOT_DX, (r_ - (rows - 1) / 2) * 2 * SLOT_DY]) for r_ in range(rows) for c_ in range(cols)]
    free = list(range(len(slots))); placed = []
    for d in dancers:
        p0 = np.array(d["path"])
        u = (ts / BAR - d["enter_bar"]) / (d["exit_bar"] - d["enter_bar"])
        on = (ts / BAR >= d["enter_bar"]) & (ts / BAR < d["exit_bar"])
        best = None
        for si in free:
            for name, cand in [("as written", p0), ("reversed", p0[::-1]), ("rotated 180", -p0), ("rotated 180, reversed", (-p0)[::-1])]:
                xy = pos(cand + slots[si], u); score = 0.0
                for oxy, oon in placed:
                    both = on & oon
                    if both.any(): score += np.sum(np.clip(MIN_GAP - np.linalg.norm(xy[both] - oxy[both], axis=1), 0, None))
                if best is None or score < best[0]: best = (score, si, name, cand + slots[si], xy, on)
        free.remove(best[1]); placed.append((best[4], best[5]))
        d["path"] = np.round(best[3], 4).tolist(); d["walk"] = best[2]; d["slot"] = [round(float(v), 2) for v in slots[best[1]]]
    allp = np.concatenate([np.array(d["path"]) for d in dancers])
    stage = [round(float(np.ptp(allp[:, 0])), 2), round(float(np.ptp(allp[:, 1])), 2)]
    patterns = []
    for b in range(total_bars):
        cnt = {}
        for d in dancers:
            if d["enter_bar"] <= b < d["exit_bar"]: cnt[d["topic"]] = cnt.get(d["topic"], 0) + 1
        patterns.append({t: spread(k) for t, k in cnt.items()})
    topics_on = sorted({d["topic"] for d in dancers}, key=lambda t: next(d["freq"] for d in dancers if d["topic"] == t))
    return {"bar_seconds": BAR, "steps": STEPS, "enter": ENTER, "tutti": TUTTI, "bow": BOW, "total_bars": total_bars,
            "stage": stage, "dancers": dancers, "patterns": patterns, "topics_on": topics_on,
            "topic_light": {t: next(d["light"] for d in dancers if d["topic"] == t) for t in topics_on},
            "freq": {d["topic"]: d["freq"] for d in dancers},
            "motion": {"frames": A["frames"], "fps": A["fps"], "pose_scale": A["pose_scale"], "trans_scale": A["trans_scale"]}}


def hit(freq, decay=0.16):          # punch：锯齿波 + 起音 30 毫秒内从 3 倍音高滑落（和 3c_rhythm.py、网页一样）
    n = int(decay * 5 * SR); t = np.arange(n) / SR; a = int(.003 * SR)
    att = np.ones(n); att[:a] = np.linspace(0, 1, a)
    ph = 2 * np.pi * np.cumsum(freq * (1 + 2 * np.exp(-t / .03))) / SR
    sig = np.zeros(n)
    for h in range(1, 13):
        if freq * h > 9000: break
        sig += np.exp(-t / (decay / (1 + .35 * (h - 1)))) * np.sin(h * ph) / h
    return sig * att


def audio(P, path):
    BAR = P["bar_seconds"]; total = P["total_bars"] * BAR
    out = np.zeros(int((total + 1) * SR)); cache = {}
    for b, pat in enumerate(P["patterns"]):
        for tp, steps in pat.items():
            f = P["freq"][tp]; h = cache.setdefault(f, hit(f))
            for s in steps:
                st = int((b * BAR + s * BAR / STEPS) * SR); out[st:st + len(h)] += h[:len(out) - st]
    out = out[:int(total * SR)]; out /= np.abs(out).max() + 1e-9; out = np.tanh(2.2 * out) / np.tanh(2.2) * .9
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(SR); w.writeframes((out * 32767).astype(np.int16).tobytes())


if __name__ == "__main__":
    out = Path(sys.argv[1]); out.mkdir(parents=True, exist_ok=True)
    ids = [int(x) for x in sys.argv[2:]]
    P = plan(ids)
    json.dump(P, open(out / "show.json", "w"), ensure_ascii=False)
    audio(P, out / "show.wav")
    print(f"{len(ids)} 位舞者，{P['total_bars']} 小节，{P['total_bars'] * P['bar_seconds']:.1f} 秒 → {out}")
