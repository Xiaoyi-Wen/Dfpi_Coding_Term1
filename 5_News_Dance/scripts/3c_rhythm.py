"""
节奏版声音：每篇新闻 = 一次敲击

规则只有一条（替换掉原来的「篇数 → 音量」）：
  - 话题 → 音高（和 3_score_sound.py 完全一样，读 data/score.json 里的音高）
  - 某天这个话题有几篇新闻 → 这个音在一小节里敲几下
一小节分成 16 格（STEPS）。某话题当天有 k 篇，就把 k 下敲击尽量均匀地分布在 16 格里。
所有话题都从第 1 格开始排：只有 1 篇的话题落在第 1 格，2 篇落在第 1、9 格，4 篇落在第 1、5、9、13 格……
所以小节开头总有一个所有话题一起响的重拍，篇数多的话题把小节切得更细。
每一下敲击是一个「短促的音」：一开始最响，然后很快衰减消失。

输出（都在 music_tests/ 文件夹）：
  rhythm_day_<日期>.wav      单独一天：这一小节循环播放 DAY_SECONDS 秒
  rhythm_day_<日期>.png      这一小节的格子图：每行一个话题，黑格 = 敲击
  rhythm_timeline_excerpt.wav 连续播放 EXCERPT_DAYS 天：每天一小节，听节奏随日子的变化

运行：
    cd 5_News_Dance
    python scripts/3c_rhythm.py                # 默认 2026-10-20
    python scripts/3c_rhythm.py 2026-09-30
    python scripts/3c_rhythm.py --all          # 全部日期连续播放：music_tests/rhythm_timeline_full.wav + .png
    python scripts/3c_rhythm.py --all --timbre saw --bar 1.5    # 换音色、加快（一小节 1.5 秒）
音色可选：soft（原来的，像钢琴）、saw（锯齿波合成器）、square（方波，8-bit）、punch（锯齿波 + 起音滑落的冲击感）
"""

import json, sys, wave
from pathlib import Path
import numpy as np
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"                       # score.json 在这里（网页也读它）
TESTS = ROOT / "music_tests"               # 试听用的 wav / png 都放这里
TESTS.mkdir(exist_ok=True)
SAMPLE_RATE = 44100

# ---------------- 可以自己改的设置 ----------------
STEPS = 16                 # 一小节分几格
BAR_SECONDS = 2.0          # 一小节多长（2 秒 16 格 = 每格 0.125 秒，相当于每分钟 120 拍）
DAY_SECONDS = 10.0         # 单独一天的声音播放多久（小节循环）
EXCERPT_DAYS = 10          # 连续版播放多少天
EXCERPT_START = "2026-10-13"
DECAY = 0.25               # 每一下敲击的衰减时间（秒）：越短越像「哒」，越长越像「当——」

# 命令行：--timbre soft|saw|square|punch   --bar 1.5（一小节几秒）
def _arg(name, default):
    return sys.argv[sys.argv.index(name) + 1] if name in sys.argv else default
TIMBRE = _arg("--timbre", "soft")
BAR_SECONDS = float(_arg("--bar", BAR_SECONDS))
SUFFIX = "" if (TIMBRE == "soft" and BAR_SECONDS == 2.0) else f"_{TIMBRE}_{BAR_SECONDS:g}s"

score = json.load(open(DATA / "score.json"))
days, voices = score["days"], score["voices"]


def spread(k, steps, offset):
    """把 k 下敲击尽量均匀地放进 steps 格里，返回哪些格要敲（这种分法叫欧几里得节奏）"""
    if k <= 0:
        return []
    k = min(k, steps)
    return sorted({(int(i * steps / k) + offset) % steps for i in range(k)})


def hit(freq):
    """一下敲击的声音。音高永远是这个话题的频率 freq；不同音色只改变「声音的质感」，不改变规则。
      soft   原来的：正弦波 + 一点高八度，衰减较慢，像钢琴 / 木琴
      saw    锯齿波合成器：很多个倍频叠加，声音明亮、有「嗞」的质感；高频部分比基音衰减得更快，像电子乐里的 pluck
      square 方波：只叠加奇数倍频，声音空、硬，像老游戏机（8-bit）
      punch  在 saw 的基础上，开头 30 毫秒音高从高处快速滑落到本音，起音有「咚」的冲击感，低音话题尤其明显
    """
    decay = {"soft": DECAY, "saw": 0.16, "square": 0.12, "punch": 0.16}[TIMBRE]
    n = int(decay * 5 * SAMPLE_RATE)
    t = np.arange(n) / SAMPLE_RATE
    a = int(0.003 * SAMPLE_RATE)
    attack = np.ones(n); attack[:a] = np.linspace(0, 1, a)
    if TIMBRE == "soft":
        env = np.exp(-t / decay) * attack
        return env * (np.sin(2 * np.pi * freq * t) + 0.3 * np.sin(2 * np.pi * 2 * freq * t))
    if TIMBRE == "punch":                          # 音高从 3 倍处滑落到本音
        inst_f = freq * (1 + 2 * np.exp(-t / 0.03))
        phase = 2 * np.pi * np.cumsum(inst_f) / SAMPLE_RATE
    else:
        phase = 2 * np.pi * freq * t
    sig = np.zeros(n)
    harmonics = range(1, 13) if TIMBRE in ("saw", "punch") else range(1, 13, 2)   # 方波只有奇数倍频
    for h in harmonics:
        if freq * h > 9000:                        # 太高的倍频去掉，避免刺耳
            break
        h_env = np.exp(-t / (decay / (1 + 0.35 * (h - 1))))   # 倍频越高，衰减越快（声音从亮变暗）
        sig += h_env * np.sin(h * phase) / h
    return sig * attack

def bar_pattern(day_index):
    """这一天的一小节：[(话题, 频率, 要敲的格子列表), ...]"""
    pattern = []
    for row, v in enumerate(voices):
        k = v["per_day"][day_index]
        pattern.append((v["topic"], v["freq_hz"], spread(k, STEPS, offset=0)))
    return pattern


def render_bars(day_indices, total_seconds=None):
    bars = list(day_indices)
    length = total_seconds if total_seconds else len(bars) * BAR_SECONDS
    out = np.zeros(int(length * SAMPLE_RATE) + int(DECAY * 4 * SAMPLE_RATE))
    step_len = BAR_SECONDS / STEPS
    n_bars = int(np.ceil(length / BAR_SECONDS))
    cache = {}
    for b in range(n_bars):
        di = bars[b % len(bars)]
        for topic, freq, steps in bar_pattern(di):
            if freq not in cache:
                cache[freq] = hit(freq)
            for s in steps:
                start = int((b * BAR_SECONDS + s * step_len) * SAMPLE_RATE)
                if start / SAMPLE_RATE >= length:
                    continue
                seg = cache[freq]
                out[start:start + len(seg)] += seg[: len(out) - start]
    out = out[: int(length * SAMPLE_RATE)]
    out /= np.max(np.abs(out)) + 1e-9
    if TIMBRE != "soft":                           # 轻微「压缩」：把小声的部分抬高一点，整体更有冲击力
        out = np.tanh(2.2 * out) / np.tanh(2.2)
    out *= 0.9
    f = int(0.3 * SAMPLE_RATE)
    out[-f:] *= np.linspace(1, 0, f)
    return out


def save_wav(signal, path):
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(SAMPLE_RATE)
        w.writeframes((signal * 32767).astype(np.int16).tobytes())


def draw_bar(day_index, path):
    pat = [p for p in bar_pattern(day_index) if p[2]]
    fig, ax = plt.subplots(figsize=(9, 0.42 * len(pat) + 1.2))
    for r, (topic, freq, steps) in enumerate(pat):
        for s in range(STEPS):
            ax.add_patch(plt.Rectangle((s, -r - 0.4), 0.85, 0.8,
                                       color="black" if s in steps else "0.9"))
        v = next(v for v in voices if v["topic"] == topic)
        ax.text(-0.4, -r, f"{topic} · {v['note']} · {len(steps)}", ha="right", va="center", fontsize=9)
    ax.set_xlim(-0.2, STEPS); ax.set_ylim(-len(pat) + 0.4, 0.6); ax.axis("off")
    ax.set_title(f"{days[day_index]} — one bar = {STEPS} steps = {BAR_SECONDS:g} s · black = one article",
                 loc="left", fontsize=10)
    fig.savefig(path, dpi=170, bbox_inches="tight", facecolor="white")
    plt.close(fig)


def draw_timeline(path):
    """全部日期的格子图：横向是时间（每天 16 格），每行一个话题，黑点 = 一次敲击"""
    fig, ax = plt.subplots(figsize=(22, 0.42 * len(voices) + 1.6))
    for di in range(len(days)):
        if di % 2 == 0:                                   # 隔天加浅灰底，方便分辨每一天
            ax.add_patch(plt.Rectangle((di * STEPS, -len(voices) + 0.5), STEPS, len(voices), color="0.95", lw=0))
        for row, (topic, freq, steps) in enumerate(bar_pattern(di)):
            for st in steps:
                ax.add_patch(plt.Rectangle((di * STEPS + st, -row - 0.35), 0.9, 0.7, color="black", lw=0))
    for row, v in enumerate(voices):
        ax.text(-4, -row, f"{v['topic']} · {v['note']}", ha="right", va="center", fontsize=8)
    from datetime import date as _d
    ticks = [i for i, d in enumerate(days) if _d.fromisoformat(d).weekday() == 0]
    for i in ticks:
        ax.text(i * STEPS, 1.0, f"{_d.fromisoformat(days[i]):%d %b}\n{i * BAR_SECONDS:.0f}s", fontsize=8, va="bottom")
    ax.set_xlim(-2, len(days) * STEPS); ax.set_ylim(-len(voices) + 0.4, 2.2); ax.axis("off")
    ax.set_title(f"All days — one day = one bar ({STEPS} steps, {BAR_SECONDS:g} s) · black = one article", loc="left", fontsize=11)
    fig.savefig(path, dpi=160, bbox_inches="tight", facecolor="white")
    plt.close(fig)


if __name__ == "__main__":
    if "--all" in sys.argv:
        save_wav(render_bars(range(len(days))), TESTS / f"rhythm_timeline_full{SUFFIX}.wav")
        draw_timeline(TESTS / f"rhythm_timeline_full{SUFFIX}.png")
        print(f"已保存 music_tests/rhythm_timeline_full{SUFFIX}.wav / .png（{len(days)} 天，{len(days) * BAR_SECONDS:g} 秒）")
        sys.exit()
    pos = [a for i, a in enumerate(sys.argv[1:], 1) if not a.startswith("--") and not sys.argv[i - 1].startswith("--")]
    day = pos[0] if pos else "2026-10-20"
    di = days.index(day)
    save_wav(render_bars([di], total_seconds=DAY_SECONDS), TESTS / f"rhythm_day_{day}{SUFFIX}.wav")
    draw_bar(di, TESTS / f"rhythm_day_{day}.png")
    s = days.index(EXCERPT_START)
    save_wav(render_bars(range(s, s + EXCERPT_DAYS)), TESTS / f"rhythm_timeline_excerpt{SUFFIX}.wav")
    print(f"已保存 rhythm_day_{day}.wav / .png，以及 rhythm_timeline_excerpt.wav"
          f"（{EXCERPT_START} 起 {EXCERPT_DAYS} 天，每天 {BAR_SECONDS:g} 秒）")
