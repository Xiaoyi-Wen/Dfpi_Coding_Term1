"""
广场电视 · 今日播报：最近几天的 AI 新闻 → 本地大模型（Ollama）写一段 30 秒的播报稿 → 存成网页能读的 broadcast.json
声音不在这里做：网页上的电视用浏览器自带的朗读功能（Web Speech API）念稿，声音选 Daniel（英式男声）。

运行：
    cd 6_News_Town
    python scripts/tv_broadcast.py            # 今天的播报（今天已经生成过就直接用存好的）
    python scripts/tv_broadcast.py --force    # 重新生成
也可以被 server.py 调用：refresh()（网页每次打开时调：新闻重新抓过才重写稿子）、get_broadcast()

结果（都在 raw/tv/<日期>/，不上传：里面有新闻标题和配图）：
    news.json         这次用到的新闻列表（标题、摘要、链接、日期、配图文件名）
    broadcast.json    播报：稿子、拆好的句子、提到的新闻、配图文件名、建议的声音
    img/<id>.jpg      播报里提到的新闻的配图
    raw/tv/latest.json  最新一期的日期（网页的电视先读它）

规则：
    新闻：只从 load_news() 这一个函数拿（电视自己不抓 TechCrunch）。
          今日新闻由新闻分析流水线抓好：先运行 python scripts/today_news.py
          → raw/today/index.json（"今天"的日期、今天 / 前两天两摞的新闻编号）+ raw/today/articles.jsonl + raw/today/images/
          （最近 3 天、至少 8 篇、已去掉宣传稿）。电视按这份清单播。
          还没抓过今日新闻时，退回项目 3 的 433 篇历史新闻，以最后一天当作"今天"，取最近 3 天、不够 8 篇往前补
    稿子：开头、结尾是固定的两句，中间 55–70 词由 qwen3:4b 写，挑 3–4 条最重要的新闻
    Ollama 没开或出错：退回"只念标题"，电视照样能播
"""

import datetime as dt
import html, json, re, shutil, sys, time, urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent            # 6_News_Town/
TV_DIR = HERE / "raw" / "tv"
TODAY = HERE / "raw" / "today"                            # 今日新闻（scripts/today_news.py 抓好的）
KITCHEN = HERE.parent / "3_News_Kitchen" / "data"        # 历史新闻（还没抓今日新闻时的后备）
DAYS, MIN_NEWS, MAX_DAYS = 3, 8, 14

OLLAMA_URL = "http://localhost:11434/api/chat"
OLLAMA_MODEL = "qwen3:4b"
SHOW = "News Town Tonight"
OPENING = f"Good evening, this is {SHOW}."
SIGN_OFF = f"That's all for tonight. This has been {SHOW}."
VOICE = {"name": "Daniel", "lang": "en-GB", "rate": 0.95}  # 浏览器朗读用；rate 1 是正常语速


def clean(s):
    """去掉 HTML 标签、把 &amp; 之类换回字符、合并空白"""
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", "", s or ""))).strip()


# ---------- 1. 拿新闻：全脚本只有这一处读新闻，卡片做好后只改这里 ----------
def load_news():
    """返回 (新闻列表, 用了最近几天, 来源)。每篇：id、date、title、excerpt、link、image_file、image_path（配图在本机的位置，可能为空）
    有今日新闻清单（raw/today/index.json）就用它；没有就退回历史新闻。"""
    if (TODAY / "index.json").exists():
        index = json.load(open(TODAY / "index.json"))
        ids = index["stacks"]["today"] + index["stacks"]["earlier"]
        rows = {str(json.loads(l)["id"]): json.loads(l) for l in open(TODAY / "articles.jsonl")}
        picked = [rows[i] for i in ids if i in rows]
        news = [_one(r, TODAY / "images") for r in picked]
        source = f"today（抓取于 {index['fetched_at'][:16]}）"
        days = index.get("days", DAYS)
    else:
        ids = {str(i) for i in json.load(open(KITCHEN / "kitchen.json"))["ids"]}
        rows = [json.loads(l) for l in open(KITCHEN / "articles.jsonl")]
        rows = [r for r in rows if str(r["id"]) in ids]
        today = dt.date.fromisoformat(max(r["date"][:10] for r in rows))
        days = DAYS
        while True:
            start = (today - dt.timedelta(days=days - 1)).isoformat()      # 最近 3 天 = 今天和前两天
            picked = [r for r in rows if r["date"][:10] >= start]
            if len(picked) >= MIN_NEWS or days >= MAX_DAYS:
                break
            days += 1                                            # 周末新闻少：往前多补一天
        news = [_one(r, KITCHEN / "images") for r in picked]
        source = "history（项目 3 的历史新闻）"
    news.sort(key=lambda a: a["date"], reverse=True)
    return news, days, source


def _one(r, image_dir):
    img = r.get("image_file") or ""
    return dict(id=str(r["id"]), date=r["date"][:10], title=clean(r["title"]), excerpt=clean(r.get("excerpt", "")),
                link=r["link"], image_file=img, image_path=str(image_dir / img) if img else "")


# ---------- 2. 写稿 ----------
def ask_ollama(news):
    listing = "\n".join(f"[{k}] ({a['date'][:10]}) {a['title']}: {a['excerpt'][:300]}" for k, a in enumerate(news, 1))
    prompt = (
        f"You write the middle part of a 30-second TV news bulletin about AI. Below are {len(news)} numbered "
        "TechCrunch headlines from the last few days.\n"
        "Pick the 3 or 4 most important stories. Write 55 to 70 words of spoken English: name the companies or "
        "people, one or two short sentences per story. Do not greet and do not sign off (that is added separately). "
        "No lists, no markdown, no emojis. Use only facts in the headlines.\n"
        'Answer as JSON: {"bulletin": "<the spoken text>", "stories": [<the numbers of the stories you used>]}\n\n'
        + listing)
    # think=False：qwen3 默认会先在后台"思考"一大段，很慢（实测 60–90 秒）；
    # 关掉思考 + 要求 JSON 格式，实测 1–2 秒，输出也干净（只关思考不要 JSON 时，思考内容会混进正文）
    body = {"model": OLLAMA_MODEL, "messages": [{"role": "user", "content": prompt}], "stream": False,
            "think": False, "format": "json", "options": {"temperature": 0.3, "num_ctx": 12288}}
    req = urllib.request.Request(OLLAMA_URL, data=json.dumps(body).encode(), headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=300) as r:
        text = json.loads(r.read())["message"]["content"].split("</think>")[-1]
    out = json.loads(text)
    bulletin = clean(out["bulletin"])
    picked = [int(k) - 1 for k in out.get("stories", []) if str(k).isdigit() and 1 <= int(k) <= len(news)]
    if len(bulletin.split()) < 25:
        raise ValueError(f"稿子太短：{bulletin!r}")
    return bulletin, list(dict.fromkeys(picked))[:4]


def headlines_only(news):
    """Ollama 不可用时：直接念最新的 4 条标题"""
    picked = list(range(min(4, len(news))))
    return " ".join(f"{news[k]['title'].rstrip('.')}." for k in picked), picked


def split_sentences(text):
    """按句号、问号、感叹号拆句（字幕一句一句换）；Mr. / U.S. 这类缩写不拆"""
    parts = re.split(r"(?:(?<=[.!?])|(?<=[.!?][\"'”’]))\s+(?=[A-Z\"“])", text)   # 句末可能带引号
    out = []
    for p in parts:
        if out and re.search(r"\b(Mr|Mrs|Ms|Dr|St|vs|U\.S|Inc|Co)\.$", out[-1]):
            out[-1] += " " + p
        else:
            out.append(p)
    return [s.strip() for s in out if s.strip()]


# ---------- 3. 配图：复制到播报文件夹，网页只需要读这一个文件夹 ----------
def copy_image(src, folder):
    if not src or not Path(src).exists():
        return ""
    dst = folder / Path(src).name
    if not dst.exists():
        shutil.copy(src, dst)
    return dst.name


# ---------- 合在一起 ----------
def news_fetched_at():
    """今日新闻是几点抓的（raw/today/index.json 的 fetched_at）；还没抓过时返回 None"""
    try:
        return json.load(open(TODAY / "index.json")).get("fetched_at")
    except (OSError, ValueError):
        return None


def refresh():
    """网页打开时调：今天还没有稿子，或新闻在上次写稿后重新抓过，就重写；否则直接用现有的。
    返回 (播报, 这次是否重写了)"""
    day = dt.date.today().isoformat()
    out_file = TV_DIR / day / "broadcast.json"
    if out_file.exists():
        old = json.load(open(out_file))
        if old.get("news_fetched_at") == news_fetched_at() and "news_fetched_at" in old:
            return old, False
    return get_broadcast(day, force=True), True


def get_broadcast(day=None, force=False):
    day = day or dt.date.today().isoformat()
    folder = TV_DIR / day
    out_file = folder / "broadcast.json"
    if out_file.exists() and not force:
        return json.load(open(out_file))
    shutil.rmtree(folder / "img", ignore_errors=True)        # 重新生成时清掉上一版的配图
    (folder / "img").mkdir(parents=True, exist_ok=True)

    t0 = time.time()
    fetched_at = news_fetched_at()                            # 先记下，写稿期间新闻又被重抓也不会记错
    news, days, source = load_news()
    json.dump([{k: v for k, v in a.items() if k != "image_path"} for a in news],
              open(folder / "news.json", "w"), ensure_ascii=False, indent=1)
    print(f"[1] 最近 {days} 天的 AI 新闻 {len(news)} 篇（{news[-1]['date']} ~ {news[0]['date']}），来源：{source}")

    t1 = time.time()
    try:
        bulletin, picked = ask_ollama(news)
        mode, error = "ollama", ""
    except Exception as e:
        bulletin, picked = headlines_only(news)
        mode, error = "headlines", str(e)
        print(f"[2] Ollama 不可用（{e}），改成只念标题")
    script = f"{OPENING} {bulletin} {SIGN_OFF}"
    print(f"[2] 稿子 {len(script.split())} 词，方式 {mode}（{time.time() - t1:.1f} 秒）")

    stories = []
    for k in picked:
        a = news[k]
        img = copy_image(a["image_path"], folder / "img")
        stories.append(dict(id=a["id"], title=a["title"], date=a["date"], link=a["link"],
                            image=f"img/{img}" if img else ""))
    print(f"[3] 提到 {len(stories)} 条新闻，配图 {sum(bool(s['image']) for s in stories)} 张")

    result = dict(day=day, show=SHOW, generated_at=dt.datetime.now().isoformat(timespec="seconds"),
                  mode=mode, model=OLLAMA_MODEL if mode == "ollama" else "", error=error,
                  news_days=days, news_count=len(news), news_source=source.split("（")[0], news_until=news[0]["date"],
                  news_fetched_at=fetched_at, voice=VOICE,
                  script=script, sentences=split_sentences(script), stories=stories,
                  headlines=[dict(title=a["title"], date=a["date"]) for a in news])
    json.dump(result, open(out_file, "w"), ensure_ascii=False, indent=1)
    json.dump({"day": day}, open(TV_DIR / "latest.json", "w"))          # 网页先读它，知道最新一期在哪个文件夹
    print(f"已保存 raw/tv/{day}/broadcast.json（共 {time.time() - t0:.1f} 秒）")
    return result


if __name__ == "__main__":
    b = get_broadcast(force="--force" in sys.argv)
    print()
    for s in b["sentences"]:
        print("  " + s)
