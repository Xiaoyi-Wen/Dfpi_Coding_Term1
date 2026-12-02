"""
任务 3 原型：新闻话题 → 声音

做三件事：
  1. 统计「每一天 × 每个主话题」有几篇新闻，存成乐谱 data/score.json（之后网页也读这个文件）
  2. 按乐谱合成一段声音，存成 music_tests/sound_prototype.wav
  3. 画一张和声音对应的图 music_tests/sound_prototype.png，可以边听边看

声音的规则（详细解释见对话记录）：
  - 每个主话题 = 一个正弦波，频率固定（= 固定的音高）。不同话题的音高从同一个音阶里取，同时响起来不刺耳
  - 篇数越多的话题，分到的音越低：常见话题在低音区，少见话题在高音区，一听到高音就知道是少见的话题出现了
  - 某一天这个话题的新闻篇数 → 这个正弦波在那一秒的振幅（音量）；0 篇 = 不出声
  - 每天播放 SECONDS_PER_DAY 秒；相邻两天之间音量平滑过渡，不突变
  - 19 个话题的声音逐点相加，就是最终的声音
  - 只统计主话题（每篇新闻算一次）；Other（1 篇）不做声部

运行：
    cd 5_News_Dance
    python scripts/3_score_sound.py
需要的库：numpy、matplotlib（Workshop 3 已经装过）。WAV 用 Python 自带的 wave 模块写。
"""

import json, wave
from collections import Counter, defaultdict
from datetime import date, timedelta
from pathlib import Path

import numpy as np
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

ROOT = Path(__file__).resolve().parent.parent
SRC, OUT = ROOT / "source", ROOT / "data"          # score.json 放 data/（网页会读）
TESTS = ROOT / "music_tests"                          # 试听用的 wav / png 放 music_tests/
OUT.mkdir(exist_ok=True); TESTS.mkdir(exist_ok=True)

# ---------------- 可以自己改的设置 ----------------
SECONDS_PER_DAY = 1.0      # 每一天播放几秒
SAMPLE_RATE = 44100        # 每秒记录多少个数字（CD 的标准）
FADE = 0.25                # 两天之间，音量用多少秒平滑过渡
LOWEST_NOTE = 48           # 最低的音（MIDI 编号 48 = C3，约 131 Hz）
# 五声音阶：每个八度里只取 5 个音（C D E G A），这些音任意同时响都比较和谐
PENTATONIC = [0, 2, 4, 7, 9]

NOTE_NAMES = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"]


def load():
    ids = set(json.load(open(SRC / "ids.json"))["ids"])
    topics = json.load(open(SRC / "topics.json"))
    dates = {}
    for line in open(SRC / "articles.jsonl", encoding="utf-8"):
        a = json.loads(line)
        if a["id"] in ids:
            dates[a["id"]] = a["date"]
    return dates, topics


def build_score(dates, topics):
    days = []
    d, end = date.fromisoformat(min(dates.values())), date.fromisoformat(max(dates.values()))
    while d <= end:                                   # 连续的每一天，包括没有新闻的日子
        days.append(d.isoformat()); d += timedelta(days=1)
    counts = defaultdict(Counter)                     # counts[话题][日期] = 篇数
    for aid, day in dates.items():
        main = topics[str(aid)]["main"]
        if main != "Other":
            counts[main][day] += 1
    # 话题按总篇数从多到少排，最多的分到最低的音
    order = sorted(counts, key=lambda t: -sum(counts[t].values()))
    voices = []
    for i, t in enumerate(order):
        midi = LOWEST_NOTE + 12 * (i // 5) + PENTATONIC[i % 5]
        freq = 440 * 2 ** ((midi - 69) / 12)          # MIDI 编号 → 频率（Hz）；69 号是 440 Hz 的 A
        voices.append({"topic": t, "total": sum(counts[t].values()),
                       "midi": midi, "note": f"{NOTE_NAMES[midi % 12]}{midi // 12 - 1}",
                       "freq_hz": round(freq, 2),
                       "per_day": [counts[t][d] for d in days]})
    return {"days": days, "seconds_per_day": SECONDS_PER_DAY, "voices": voices,
            "max_per_day": max(max(v["per_day"]) for v in voices)}


def synthesize(score):
    n_days = len(score["days"])
    n = int(n_days * SECONDS_PER_DAY * SAMPLE_RATE)
    t = np.arange(n) / SAMPLE_RATE                    # 每个采样点对应的时间（秒）
    centers = (np.arange(n_days) + 0.5) * SECONDS_PER_DAY
    mix = np.zeros(n)
    for v in score["voices"]:
        level = np.array(v["per_day"], dtype=float) / score["max_per_day"]
        level = np.sqrt(level)                        # 开平方：1 篇也能听见，不会被 7 篇的完全盖住
        # 每天的音量是一个台阶；把台阶的边缘在 FADE 秒内拉成斜坡，避免「咔」的一声
        step = np.repeat(level, int(SECONDS_PER_DAY * SAMPLE_RATE))
        step = np.pad(step, (0, n - len(step)), mode="edge")
        k = max(int(FADE * SAMPLE_RATE), 1)
        kernel = np.ones(k) / k
        amp = np.convolve(step, kernel, mode="same")
        mix += amp * np.sin(2 * np.pi * v["freq_hz"] * t)
    mix /= np.max(np.abs(mix)) + 1e-9                 # 把整体音量缩放到 -1 ~ 1，防止爆音
    mix *= 0.9
    fade = int(0.05 * SAMPLE_RATE)                    # 开头结尾各 0.05 秒淡入淡出
    mix[:fade] *= np.linspace(0, 1, fade); mix[-fade:] *= np.linspace(1, 0, fade)
    with wave.open(str(TESTS / "sound_prototype.wav"), "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(SAMPLE_RATE)
        w.writeframes((mix * 32767).astype(np.int16).tobytes())


def draw(score):
    days, voices = score["days"], score["voices"]
    fig, ax = plt.subplots(figsize=(18, 0.55 * len(voices) + 1.5))
    for row, v in enumerate(voices):
        y = -row
        ax.axhline(y, color="0.85", lw=0.5, zorder=0)
        for i, c in enumerate(v["per_day"]):
            if c:
                ax.plot([i, i + 1], [y, y], color="black", lw=1.5 + c * 2.2, solid_capstyle="butt")
        ax.text(-0.8, y, f"{v['topic']}  ·  {v['note']}  ·  {v['total']}", ha="right", va="center", fontsize=9)
    ticks = [i for i, d in enumerate(days) if date.fromisoformat(d).weekday() == 0]
    ax.set_xticks(ticks, [f"{date.fromisoformat(days[i]):%d %b}\n{i * SECONDS_PER_DAY:.0f}s" for i in ticks], fontsize=8)
    ax.set_yticks([]); ax.set_xlim(-0.5, len(days) + 0.5); ax.set_ylim(-len(voices) + 0.3, 0.8)
    for s in ("top", "right", "left"):
        ax.spines[s].set_visible(False)
    ax.set_title("Score — one row per topic (topic · note · total articles); line thickness = articles that day; "
                 f"1 day = {SECONDS_PER_DAY:g} s", loc="left", fontsize=11)
    fig.savefig(TESTS / "sound_prototype.png", dpi=170, bbox_inches="tight", facecolor="white")
    plt.close(fig)


if __name__ == "__main__":
    dates, topics = load()
    score = build_score(dates, topics)
    json.dump(score, open(OUT / "score.json", "w"), indent=1)
    synthesize(score)
    draw(score)
    secs = len(score["days"]) * SECONDS_PER_DAY
    print(f"{len(score['days'])} 天，{len(score['voices'])} 个声部，声音长 {secs:.0f} 秒")
    for v in score["voices"]:
        print(f"  {v['topic']:14s} {v['note']:4s} {v['freq_hz']:7.1f} Hz  共 {v['total']} 篇")
    print("已保存 data/score.json、music_tests/sound_prototype.wav、music_tests/sound_prototype.png")
