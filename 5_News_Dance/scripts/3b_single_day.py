"""
单独选一天的声音：同一条规则（话题 → 音高，当天篇数 → 音量），只是这一天的声音一直持续

运行：
    cd 5_News_Dance
    python scripts/3b_single_day.py                  # 自动选「话题种类最多」的那一天，10 秒
    python scripts/3b_single_day.py 2026-10-21       # 指定日期
    python scripts/3b_single_day.py 2026-10-21 20    # 指定日期和秒数
先要运行过 scripts/3_score_sound.py（这里读它生成的 data/score.json，音高和音量规则完全一样）。
结果：music_tests/day_<日期>.wav
"""

import json, sys, wave
from pathlib import Path
import numpy as np

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
TESTS = ROOT / "music_tests"
TESTS.mkdir(exist_ok=True)
SAMPLE_RATE = 44100

score = json.load(open(DATA / "score.json"))
days, voices = score["days"], score["voices"]

args = sys.argv[1:]
if args:
    day = args[0]
else:   # 默认：当天出现的话题种类最多的一天，能同时听到最多的声部
    day = max(days, key=lambda d: (sum(v["per_day"][days.index(d)] > 0 for v in voices),
                                   sum(v["per_day"][days.index(d)] for v in voices)))
seconds = float(args[1]) if len(args) > 1 else 10.0
i = days.index(day)

t = np.arange(int(seconds * SAMPLE_RATE)) / SAMPLE_RATE
mix = np.zeros_like(t)
print(f"{day}：")
for v in voices:
    c = v["per_day"][i]
    if c:
        level = np.sqrt(c / score["max_per_day"])          # 和 3_score_sound.py 一样：开平方
        mix += level * np.sin(2 * np.pi * v["freq_hz"] * t)
        print(f"  {v['topic']:14s} {v['note']:4s} {c} 篇  音量 {level:.2f}")
mix /= np.max(np.abs(mix)) + 1e-9
mix *= 0.9
fade = int(0.4 * SAMPLE_RATE)                               # 开头淡入、结尾淡出
mix[:fade] *= np.linspace(0, 1, fade); mix[-fade:] *= np.linspace(1, 0, fade)
out = TESTS / f"day_{day}.wav"
with wave.open(str(out), "wb") as w:
    w.setnchannels(1); w.setsampwidth(2); w.setframerate(SAMPLE_RATE)
    w.writeframes((mix * 32767).astype(np.int16).tobytes())
print(f"已保存 music_tests/{out.name}（{seconds:g} 秒）")
