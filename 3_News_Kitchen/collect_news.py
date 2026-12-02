"""
采集 TechCrunch AI 新闻（WordPress REST API）
================================================
抓取 AI 分类下最新的 N 篇文章：标题、日期、链接、正文、分类、标签、首页图。

输出（都在 data/ 文件夹里）：
  articles.jsonl   每行一篇，含完整正文（只在本地分析用，不要公开上传）
  articles.csv     不含正文的总表，方便用 Excel 查看
  images/<id>.jpg  首页图（中等尺寸，约 1024 像素宽）

运行：
  conda activate dfpi
  cd 3_News_Kitchen
  python collect_news.py            # 默认 500 篇
  python collect_news.py 50         # 先抓 50 篇试试

中途断了可以直接重跑：已经下载的图片会跳过。
"""

import csv, html, json, re, sys, time
from pathlib import Path

import requests

N_ARTICLES = int(sys.argv[1]) if len(sys.argv) > 1 else 500
CATEGORY_SLUG = "artificial-intelligence"
PER_PAGE = 20                           # 每次请求取 20 篇：正文很长，一次太多服务器会超时
PAUSE = 1.0                             # 每次请求之间停 1 秒，礼貌抓取

BASE = "https://techcrunch.com/wp-json/wp/v2"
HEADERS = {"User-Agent": "UCL-DFPI-coursework/1.0 (student data project)"}
HERE = Path(__file__).resolve().parent
DATA = HERE / "data"; IMG_DIR = DATA / "images"
IMG_DIR.mkdir(parents=True, exist_ok=True)
session = requests.Session(); session.headers.update(HEADERS)


def get(url, **params):
    """GET + 失败重试：超时、连接断开、429/5xx 都等 5、10、20、40 秒再试"""
    for wait in (0, 5, 10, 20, 40):
        time.sleep(wait)
        try:
            r = session.get(url, params=params, timeout=90)
        except (requests.Timeout, requests.ConnectionError) as e:
            print(f"  ! {type(e).__name__}，{wait or 5} 秒后重试")
            continue
        if r.status_code == 200:
            return r
        print(f"  ! 状态码 {r.status_code}，重试")
        if r.status_code not in (429, 500, 502, 503, 504):
            r.raise_for_status()
    raise RuntimeError(f"多次重试仍失败：{url}")


NAMES = {}                              # 分类 / 标签编号 → 名字（查过的记下来）
def names(kind, ids):
    """kind = 'categories' 或 'tags'；把一串编号换成名字"""
    missing = [i for i in ids if (kind, i) not in NAMES]
    if missing:
        for t in get(f"{BASE}/{kind}", include=",".join(map(str, missing)), per_page=100, _fields="id,name").json():
            NAMES[(kind, t["id"])] = clean(t["name"])
        time.sleep(PAUSE)
    return "; ".join(NAMES.get((kind, i), "") for i in ids)


def clean(html_text):
    """HTML → 纯文字：去标签、还原 &amp; 这类转义、合并空白"""
    text = re.sub(r"<(script|style)[^>]*>.*?</\1>", " ", html_text, flags=re.S)
    text = re.sub(r"<[^>]+>", " ", text)
    return re.sub(r"\s+", " ", html.unescape(text)).strip()


def pick_image(media):
    """从首页图的多个尺寸里挑一个 ~1024 宽的（太大的原图没必要）"""
    sizes = media.get("media_details", {}).get("sizes", {})
    for key in ("large", "medium_large", "full"):
        if key in sizes:
            return sizes[key]["source_url"]
    return media.get("source_url")


# ---------- 1. 找到 AI 分类 ----------
cat = get(f"{BASE}/categories", slug=CATEGORY_SLUG).json()
if not cat:
    sys.exit(f"找不到分类 {CATEGORY_SLUG}")
cat_id = cat[0]["id"]
print(f"[1] 分类：{cat[0]['name']}（编号 {cat_id}，共 {cat[0]['count']} 篇），准备抓最新 {N_ARTICLES} 篇")

# ---------- 2. 分页抓文章 ----------
posts, page = [], 1
while len(posts) < N_ARTICLES:
    r = get(f"{BASE}/posts", categories=cat_id, per_page=PER_PAGE, page=page,
            _embed="wp:featuredmedia", orderby="date", order="desc")
    batch = r.json()
    if not batch:
        break
    posts += batch
    print(f"[2] 第 {page} 页：+{len(batch)} 篇，累计 {len(posts)}")
    page += 1; time.sleep(PAUSE)
posts = posts[:N_ARTICLES]

# ---------- 3. 整理字段 + 下载首页图 ----------
rows, n_img = [], 0
with open(DATA / "articles.jsonl", "w", encoding="utf-8") as fj:
    for k, p in enumerate(posts):
        emb = p.get("_embedded", {})
        media = (emb.get("wp:featuredmedia") or [{}])[0]
        body = clean(p["content"]["rendered"])
        row = {
            "id": p["id"],
            "date": p["date"][:10],
            "title": clean(p["title"]["rendered"]),
            "link": p["link"],
            "categories": names("categories", p.get("categories", [])),
            "tags": names("tags", p.get("tags", [])),
            "words": len(body.split()),
            "image_file": "",
        }
        url = pick_image(media) if media else None
        if url:
            path = IMG_DIR / f"{p['id']}.jpg"
            if not path.exists():
                try:
                    img = session.get(url, timeout=60); img.raise_for_status()
                    path.write_bytes(img.content); n_img += 1
                    time.sleep(0.3)
                except Exception as e:
                    print(f"  ! 图片下载失败 {p['id']}：{e}")
            if path.exists():
                row["image_file"] = path.name
        rows.append(row)
        fj.write(json.dumps({**row, "excerpt": clean(p["excerpt"]["rendered"]), "body": body}, ensure_ascii=False) + "\n")
        if (k + 1) % 50 == 0:
            print(f"[3] 已整理 {k + 1}/{len(posts)} 篇，新下载图片 {n_img} 张")

with open(DATA / "articles.csv", "w", encoding="utf-8", newline="") as f:
    w = csv.DictWriter(f, fieldnames=list(rows[0].keys())); w.writeheader(); w.writerows(rows)

# ---------- 4. 检查 ----------
words = sorted(r["words"] for r in rows)
dates = sorted(r["date"] for r in rows)
print(f"\n完成：{len(rows)} 篇，日期 {dates[0]} → {dates[-1]}")
print(f"正文字数：最少 {words[0]}，中位数 {words[len(words)//2]}，最多 {words[-1]}；少于 100 词的 {sum(w < 100 for w in words)} 篇")
print(f"有首页图 {sum(bool(r['image_file']) for r in rows)} 篇；编号重复 {len(rows) - len({r['id'] for r in rows})} 个")
print(f"文件：{DATA / 'articles.jsonl'}、{DATA / 'articles.csv'}、{IMG_DIR}")
