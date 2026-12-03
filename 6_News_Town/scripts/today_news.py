"""
今日报纸：抓 TechCrunch AI 分类最近几天的新闻 → 逐篇做成新闻卡片

规则（12-03 定）：
    只抓 AI 分类；默认最近 3 天，至少 8 篇，不够就一天一天往前补（最多往前 10 天）。
    去掉活动宣传稿（TechCrunch Disrupt、StrictlyVC 等，和项目 3 用同一条规则）。
    报刊亭分两摞："今天"（抓到的新闻里最新的日期，TechCrunch 用美国时间）和"前几天"。

抓取的写法沿用 3_News_Kitchen/collect_news.py（同一个 TechCrunch WordPress 接口、同样的清洗和挑图），
那个文件是一次抓 500 篇的脚本、一运行就开始抓，所以这里把要用的几个小函数抄过来，没有直接导入。

运行：
    cd 6_News_Town
    python scripts/today_news.py            # 最近 3 天、至少 8 篇
    python scripts/today_news.py 1 4        # 最近 1 天、至少 4 篇（试一下）
结果（都在 raw/ 里，有版权，不上传）：
    raw/today/articles.jsonl    抓到的新闻（和项目 3 的 articles.jsonl 同样格式）
    raw/today/images/           首页图
    raw/today/index.json        报刊亭用的清单：抓取时间、两摞各有哪几篇
    raw/cards/<id>.json         每篇的新闻卡片（news_cards.make_card）
"""

import datetime as dt, html, json, re, sys, time
from pathlib import Path

import requests

sys.path.insert(0, str(Path(__file__).resolve().parent))
import news_cards as NC

HERE = NC.HERE                                            # 6_News_Town/
TODAY_DIR = HERE / "raw" / "today"
IMG_DIR = TODAY_DIR / "images"
BASE = "https://techcrunch.com/wp-json/wp/v2"
CATEGORY_SLUG = "artificial-intelligence"
HEADERS = {"User-Agent": "student-coursework/1.0 (educational data project)"}
PER_PAGE, PAUSE, MAX_DAYS = 20, 1.0, 10

session = requests.Session(); session.headers.update(HEADERS)


# ---------- 抄自 3_News_Kitchen/collect_news.py ----------
def get(url, **params):
    """GET + 失败重试：超时、连接断开、429/5xx 都等一会儿再试"""
    for wait in (0, 5, 10, 20):
        time.sleep(wait)
        try:
            r = session.get(url, params=params, timeout=90)
        except (requests.Timeout, requests.ConnectionError):
            continue
        if r.status_code == 200:
            return r
        if r.status_code not in (429, 500, 502, 503, 504):
            r.raise_for_status()
    raise RuntimeError(f"多次重试仍失败：{url}")


def clean(html_text):
    """HTML → 纯文字：去标签、还原 &amp; 这类转义、合并空白"""
    text = re.sub(r"<(script|style)[^>]*>.*?</\1>", " ", html_text, flags=re.S)
    text = re.sub(r"<[^>]+>", " ", text)
    return re.sub(r"\s+", " ", html.unescape(text)).strip()


def pick_image(media):
    """从首页图的多个尺寸里挑一个 ~1024 宽的"""
    sizes = media.get("media_details", {}).get("sizes", {})
    for key in ("large", "medium_large", "full"):
        if key in sizes:
            return sizes[key]["source_url"]
    return media.get("source_url")


# ---------- 抓取 ----------
def ai_category_id():
    return get(f"{BASE}/categories", slug=CATEGORY_SLUG).json()[0]["id"]


def fetch_since(cat_id, since):
    """since 之后发布的全部 AI 新闻（TechCrunch 的原始数据）"""
    posts, page = [], 1
    while True:
        r = get(f"{BASE}/posts", categories=cat_id, per_page=PER_PAGE, page=page, after=since.isoformat(),
                _embed="wp:featuredmedia", orderby="date", order="desc")
        batch = r.json()
        posts += batch
        if len(batch) < PER_PAGE or page >= int(r.headers.get("X-WP-TotalPages", page)):
            return posts
        page += 1; time.sleep(PAUSE)


def to_article(p):
    """TechCrunch 原始数据 → 和项目 3 的 articles.jsonl 一样的一行，顺便下载首页图"""
    body = clean(p["content"]["rendered"])
    a = {"id": p["id"], "date": p["date"][:10], "title": clean(p["title"]["rendered"]), "link": p["link"],
         "words": len(body.split()), "image_file": "",
         "excerpt": clean(p["excerpt"]["rendered"]), "body": body}
    media = (p.get("_embedded", {}).get("wp:featuredmedia") or [{}])[0]
    url = pick_image(media) if media else None
    if url:
        path = IMG_DIR / f"{p['id']}.jpg"
        if not path.exists():
            try:
                img = session.get(url, timeout=60); img.raise_for_status()
                path.write_bytes(img.content); time.sleep(0.3)
            except Exception as e:
                print(f"  ! 图片下载失败 {p['id']}：{e}")
        if path.exists():
            a["image_file"] = path.name
    return a


def todays_paper(days=3, min_n=8):
    IMG_DIR.mkdir(parents=True, exist_ok=True)
    promo = NC.kitchen_rules().PROMO                       # 活动宣传稿的规则，和项目 3 一样
    cat_id = ai_category_id()
    now = dt.datetime.now(dt.timezone.utc)
    while True:
        since = (now - dt.timedelta(days=days)).replace(microsecond=0)
        posts = [p for p in fetch_since(cat_id, since) if not promo.search(clean(p["title"]["rendered"]))]
        print(f"[1] 最近 {days} 天：{len(posts)} 篇（已去掉宣传稿）")
        if len(posts) >= min_n or days >= MAX_DAYS:
            break
        days += 1

    print(f"[2] 整理正文、下载首页图")
    arts = [to_article(p) for p in posts]
    with open(TODAY_DIR / "articles.jsonl", "w", encoding="utf-8") as f:
        for a in arts:
            f.write(json.dumps(a, ensure_ascii=False) + "\n")

    print(f"[3] 做新闻卡片")
    t0 = time.time()
    for k, a in enumerate(arts):
        if NC.load_card(a["id"]) is None:                # 做过的不重做
            NC.make_card(a, image_dir=IMG_DIR)
        print(f"  {k + 1}/{len(arts)}  {a['date']}  {a['title'][:70]}")
    print(f"    用时 {time.time() - t0:.1f} 秒（含第一次加载模型）")

    # "今天"取抓到的新闻里最新的那个日期：TechCrunch 的日期是美国时间，英国凌晨时美国还是前一天
    today = max((a["date"] for a in arts), default=dt.date.today().isoformat())
    index = {"fetched_at": now.isoformat(timespec="seconds"), "days": days, "today": today,
             "stacks": {"today": [str(a["id"]) for a in arts if a["date"] == today],
                        "earlier": [str(a["id"]) for a in arts if a["date"] != today]}}
    json.dump(index, open(TODAY_DIR / "index.json", "w"), ensure_ascii=False, indent=1)
    print(f"[4] 报刊亭：今天 {len(index['stacks']['today'])} 篇，前几天 {len(index['stacks']['earlier'])} 篇 "
          f"→ raw/today/index.json")
    return index


if __name__ == "__main__":
    args = [int(x) for x in sys.argv[1:3]]
    todays_paper(*args)
