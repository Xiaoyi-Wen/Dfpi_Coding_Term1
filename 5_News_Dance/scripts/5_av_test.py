"""
5 · 音乐 + 舞蹈放在一起看（测试版视频，不是网页）

规则（和之前讨论的一致，没有新规则）：
  - 一天 = 一小节。音乐：每个主话题一个固定音高，当天这个话题有几篇新闻就在这一小节里敲几下（3c_rhythm.py）
  - 每篇新闻 = 一个舞者：E4 笔迹 → 方法 A 匹配最像的舞姿（只在有 SMPL 动作的 411 段里找）
    → 播放原舞蹈里这个舞姿附近、长度正好一小节的片段，每小节从头循环一次
  - 每天播 BARS_PER_DAY 小节，然后换到下一天：音乐和舞者一起换

输出：match_tests/av/av_<起始日期>.mp4
运行：python3 scripts/5_av_test.py            （默认 2026-10-17 起 6 天）
     python3 scripts/5_av_test.py 2026-10-26 4
"""
import json, math, subprocess, sys, time
T0 = time.time()
BUDGET = 140   # 秒：每次运行最多算这么久，没算完就保存进度退出，再运行一次接着算
from pathlib import Path
import numpy as np

pos = [a for a in sys.argv[1:] if not a.startswith("--")]
START = pos[0] if pos else "2026-10-17"
N_DAYS = int(pos[1]) if len(pos) > 1 else 6
BARS_PER_DAY = 2
BAR = 1.5                        # 一小节 1.5 秒（和舞蹈循环片段一样长）
FPS = 30
W, H = 1280, 720
CELL_W, CELL_H = 150, 270

sys.argv = [sys.argv[0], "--timbre", "punch", "--bar", str(BAR)]     # 让 3c 用 punch 音色、1.5 秒一小节
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import importlib.util
def _load(name, file):
    spec = importlib.util.spec_from_file_location(name, HERE / file)
    m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m); return m
R = _load("rhythm", "3c_rhythm.py")
B = _load("body", "4b_match_body.py")
T = B.T
T.BAR_SECONDS = BAR

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from PIL import Image, ImageDraw, ImageFont

ROOT = HERE.parent
OUT = ROOT / "match_tests" / "av"
OUT.mkdir(parents=True, exist_ok=True)
CACHE = OUT / "cache"          # 每个舞者渲染好的画面存在这里（可以随时删掉重算）
CACHE.mkdir(exist_ok=True)
topics = json.load(open(ROOT / "source" / "topics.json"))
note_of = {v["topic"]: v["note"] for v in R.voices}


def font(size):
    for p in ["/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", "/System/Library/Fonts/Helvetica.ttc"]:
        try: return ImageFont.truetype(p, size)
        except OSError: pass
    return ImageFont.load_default()


def render_clip(name, start, angle):
    """一个舞者一小节的所有画面（每帧一张 CELL_W×CELL_H 的图）"""
    n = int(BAR * FPS)
    frames = [start + int(round(i * BAR * 60 / n)) for i in range(n)]
    verts = [B.body(name, k) for k in frames]
    c, s = math.cos(angle), math.sin(angle)
    allx = np.concatenate([v[:, 0] * c - v[:, 2] * s for v in verts]); ally = np.concatenate([v[:, 1] for v in verts])
    cx, cy = (allx.min() + allx.max()) / 2, (ally.min() + ally.max()) / 2
    half = max(np.ptp(allx) * CELL_H / CELL_W, np.ptp(ally)) * 0.55
    fig = plt.figure(figsize=(CELL_W / 100, CELL_H / 100), dpi=100, facecolor=(0.07, 0.07, 0.09))
    ax = fig.add_axes([0, 0, 1, 1])
    imgs = []
    for v in verts:
        ax.clear(); ax.axis("off"); ax.set_facecolor((0.07, 0.07, 0.09))
        B.draw_body(ax, v, angle)
        ax.set_xlim(cx - half * CELL_W / CELL_H, cx + half * CELL_W / CELL_H); ax.set_ylim(cy - half, cy + half)
        fig.canvas.draw()
        imgs.append(Image.fromarray(np.asarray(fig.canvas.buffer_rgba())[:, :, :3].copy()))
    plt.close(fig)
    return imgs


def main():
    arts = {a["id"]: a for a in T.load_articles()}
    di0 = R.days.index(START)
    day_list = R.days[di0:di0 + N_DAYS]
    seqs = B.load_sequences()
    v_axis, v_sign = T.vertical_axis(seqs)
    lib, lib_pts, _ = T.build_library(seqs, v_axis, v_sign)
    print(f"舞姿库 {len(seqs)} 段；日期 {day_list[0]} → {day_list[-1]}", flush=True)

    # 每天：当天所有新闻 → 匹配 → 渲染一小节
    days = []
    for d in day_list:
        dancers = []
        for aid, a in arts.items():
            if a["date"] != d or topics.get(str(aid), {}).get("main") in (None, "Other"):
                continue
            cf, mf = CACHE / f"{aid}.npy", CACHE / f"{aid}.json"
            if cf.exists() and mf.exists():                       # 之前算过：直接读
                meta = json.load(open(mf))
                imgs = [Image.fromarray(x) for x in np.load(cf)]
            else:
                if time.time() - T0 > BUDGET:
                    print("本次时间用完，进度已保存；请再运行一次", flush=True); sys.exit(2)
                g = T.normalize(T.sample_polyline(T.glyph(a["body"]), T.N_POINTS)).astype(np.float32)
                name, f, ai, _ = lib[int(np.argmin(T.chamfer_all(g, lib_pts)))]
                st, _ = T.loop_clip(seqs[name], f, v_axis, v_sign)
                imgs = render_clip(name, st, ai * 2 * math.pi / T.ANGLES)
                meta = {"seq": name, "frame": int(f), "loop_start": int(st), "angle_deg": ai * 360 // T.ANGLES}
                np.save(cf, np.stack([np.asarray(x) for x in imgs])); json.dump(meta, open(mf, "w"))
            dancers.append({"id": aid, "title": a["title"], "topic": topics[str(aid)]["main"],
                            "genre": T.GENRES.get(meta["seq"][1:3], ""), **meta, "imgs": imgs})
        dancers.sort(key=lambda x: R.voices.index(next(v for v in R.voices if v["topic"] == x["topic"])))
        days.append((d, dancers))
        print(f"  {d}: {len(dancers)} 个舞者", flush=True)

    # 声音：每天重复 BARS_PER_DAY 小节
    idx = [R.days.index(d) for d in day_list for _ in range(BARS_PER_DAY)]
    wav = OUT / "tmp_audio.wav"
    R.save_wav(R.render_bars(idx), wav)

    # 画面：逐帧拼起来，用 ffmpeg 合成视频
    f_big, f_small, f_tiny = font(26), font(13), font(11)
    mp4 = OUT / f"av_{START}_{N_DAYS}d.mp4"
    ff = subprocess.Popen(["ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24",
                           "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-", "-i", str(wav),
                           "-c:v", "libx264", "-preset", "veryfast", "-pix_fmt", "yuv420p",
                           "-c:a", "aac", "-shortest", str(mp4)], stdin=subprocess.PIPE)
    per_bar = int(BAR * FPS)
    for d, dancers in days:
        n = len(dancers)
        cols = min(n, 8); rows = math.ceil(n / 8) if n else 1
        for b in range(BARS_PER_DAY):
            for k in range(per_bar):
                frame = Image.new("RGB", (W, H), (18, 18, 23))
                dr = ImageDraw.Draw(frame)
                dr.text((30, 22), d, font=f_big, fill=(235, 235, 235))
                dr.text((30, 56), f"{n} articles  ·  bar {b + 1}/{BARS_PER_DAY}", font=f_small, fill=(150, 150, 160))
                # 小节进度条：16 格，当前格高亮
                step = int(k / per_bar * R.STEPS)
                for s in range(R.STEPS):
                    x = W - 30 - (R.STEPS - s) * 22
                    dr.rectangle([x, 30, x + 16, 46], fill=(230, 120, 90) if s == step else (60, 60, 70))
                y0 = 100 + (H - 100 - rows * (CELL_H + 34)) // 2
                for i, dc in enumerate(dancers):
                    r, c = divmod(i, 8)
                    cn = cols if r < rows - 1 else n - 8 * (rows - 1)
                    x0 = (W - cn * CELL_W) // 2 + c * CELL_W
                    y = y0 + r * (CELL_H + 34)
                    frame.paste(dc["imgs"][k], (x0, y))
                    dr.text((x0 + 6, y + CELL_H + 2), f"{dc['topic']} · {note_of[dc['topic']]}", font=f_small, fill=(230, 230, 230))
                    dr.text((x0 + 6, y + CELL_H + 18), dc["genre"], font=f_tiny, fill=(140, 140, 150))
                ff.stdin.write(frame.tobytes())
    ff.stdin.close(); ff.wait(); wav.unlink()
    json.dump([{"date": d, "dancers": [{k: v for k, v in x.items() if k != "imgs"} for x in ds]} for d, ds in days],
              open(OUT / f"av_{START}_{N_DAYS}d.json", "w"), indent=1, ensure_ascii=False)
    print(f"已保存 {mp4.relative_to(ROOT)}", flush=True)


if __name__ == "__main__":
    main()
