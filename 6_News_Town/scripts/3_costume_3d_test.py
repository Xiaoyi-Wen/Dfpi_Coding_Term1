"""
服装店 3D 测试：3 篇新闻 → 3 件衣服 → Blender 渲染

挑 3 篇新闻：模糊/强化词密度（fat_per100）最低、中位、最高
配衣服：新闻的密度在全部历史新闻里排第几（0–1），就取膨胀度排同样位置的衣服
新闻的数值全部从 news_values() 一个函数读：读"新闻卡片"（scripts/news_cards.py，存在 raw/cards/<id>.json）；
历史新闻还没做卡片的，用 3_News_Kitchen/data/articles.jsonl 那一行现场做一张
每件衣服：
    外形   SAM 剪影每个高度的宽度 → 绕中轴转一圈（前后方向压扁成椭圆）
    颜色   新闻卡片的 palette（配图取色）：第 1 色做布料，第 2 色画印花
    印花   新闻卡片的 handwriting（句子笔迹，E4 规则），平铺在布料上

运行（先跑过 scripts/1_met_costume_sample.py）：
    cd 6_News_Town
    python scripts/3_costume_3d_test.py
结果：
    raw/costume_3d/            中间文件：剪影轮廓、印花贴图、给 Blender 的 garments.json、渲染图
    samples/costume_3d_test.png  对比图：Met 原图 | 新闻和颜色 | 3D 渲染
"""

import csv, importlib.util, json, subprocess, sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

HERE = Path(__file__).resolve().parent.parent          # 6_News_Town/
REPO = HERE.parent
WORK = HERE / "raw" / "costume_3d"
WORK.mkdir(parents=True, exist_ok=True)
OUT = HERE / "samples"
BLENDER = "/Applications/Blender.app/Contents/MacOS/Blender"


def _load(name, file):
    spec = importlib.util.spec_from_file_location(name, file)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


sys.argv = sys.argv[:1]
M = _load("met_sample", HERE / "scripts" / "1_met_costume_sample.py")             # silhouette()：SAM 抠剪影


# ---------- 1. 新闻的数值（服装店只从这里读） ----------
sys.path.insert(0, str(HERE / "scripts"))
import news_cards as NC                                    # 新闻分析流水线：所有店共用的"新闻卡片"
_KITCHEN = {str(a["id"]): a for a in json.load(open(REPO / "3_News_Kitchen" / "data" / "kitchen.json"))["articles"]}
_HISTORY = None


def news_values(news_id):
    """服装店需要的一篇新闻的全部数值，都来自新闻卡片。
    返回 title、hedge_density（模糊/强化词密度）、hedge_rank（在 433 篇历史新闻里的排名 0–1）、
         palette（4 种颜色）、handwriting（E4 笔迹折线）"""
    global _HISTORY
    card = NC.load_card(news_id)
    if card is None:                                       # 历史新闻还没做卡片：现场做一张（会存下来）
        if _HISTORY is None:
            _HISTORY = {str(json.loads(l)["id"]): json.loads(l) for l in open(REPO / "3_News_Kitchen" / "data" / "articles.jsonl")}
        card = NC.make_card(_HISTORY[str(news_id)])
    return dict(id=str(news_id), title=card["title"], hedge_density=float(card["hedge_density"]),
                hedge_rank=float(card["ranks"]["hedge_density"]), palette=card["palette"],
                handwriting=card["handwriting"])


# ---------- 2. 挑新闻、按排名配衣服 ----------
def garment_for(rank, garments):
    """garments 已按膨胀度从小到大排好；新闻排名 0–1 → 取同样位置的那件"""
    return garments[int(round(rank * (len(garments) - 1)))]


def pick():
    have_body = {str(json.loads(l)["id"]) for l in open(REPO / "5_News_Dance" / "source" / "articles.jsonl")}
    ids = [i for i, a in _KITCHEN.items() if i in have_body and a.get("image_file")]
    ids.sort(key=lambda i: float(_KITCHEN[i]["fat_per100"]))
    news = [news_values(i) for i in (ids[0], ids[len(ids) // 2], ids[-1])]
    garments = [r for r in csv.DictReader(open(OUT / "costume_sample.csv")) if r["keep"] == "True"]
    garments.sort(key=lambda r: float(r["bulge"]))
    return [(n, garment_for(n["hedge_rank"], garments)) for n in news]


# ---------- 3. 剪影 → 每个高度的宽度 ----------
def profile(mask, n=90):
    from scipy.ndimage import binary_fill_holes, median_filter
    m = binary_fill_holes(mask)
    rows = np.where(m.any(1))[0]
    top, bottom = rows[0], rows[-1]
    h = bottom - top
    cx = int(np.median(np.where(m)[1]))
    width = np.zeros(m.shape[0])
    for y in rows:
        if not m[y, cx]:
            continue
        row = m[y]
        l = cx
        while l > 0 and row[l - 1]:
            l -= 1
        r = cx
        while r < len(row) - 1 and row[r + 1]:
            r += 1
        width[y] = r - l + 1
    width = median_filter(width, size=max(3, int(0.03 * h) | 1))
    # 衣服从肩膀开始（宽度第一次超过高度的 15%，上面是人台的脖子），到下摆结束（之后只剩细细的支架）
    rel = width / h
    start = next(y for y in range(top, bottom) if rel[y] > 0.15)
    end = max(y for y in range(start, bottom + 1) if rel[y] > 0.10)
    H = end - start
    hw = width / 2 / H                                     # 半宽，以衣服高度为 1

    # 腰：肩膀往下 15%–45% 之间最窄的一行
    band = np.arange(start + int(0.15 * H), start + int(0.45 * H))
    waist_y = band[np.argmin(hw[band])]
    waist = float(hw[waist_y])
    v_waist = (waist_y - start) / H

    # 腰以下（裙子）：用剪影的宽度，先强平滑（上下 7% 高度取平均），再规定只能越往下越宽——裙摆不会中途收进去
    skirt_y = np.arange(waist_y, end + 1)
    k = max(3, int(0.07 * H) | 1)
    sm = np.convolve(np.pad(hw[skirt_y], k // 2, mode="edge"), np.ones(k) / k, mode="valid")
    sm = np.maximum.accumulate(np.maximum(sm, waist))

    # 腰以上（上身）：照片里手臂、蓬袖贴着身体，量出来不是身体的宽度，所以改用一个固定的躯干形状，按腰宽缩放
    #   t = 0 肩膀 → 1 腰；数值 = 半宽 ÷ 腰的半宽
    torso_t = [0.0, 0.12, 0.35, 0.7, 1.0]
    torso_r = [1.05, 1.32, 1.30, 1.12, 1.0]
    prof = [[-0.035, waist * 0.55], [-0.012, waist * 0.95]]          # 肩膀顶上收圆，接到人台脖子
    for t in np.linspace(0, 1, 18)[:-1]:
        prof.append([float(t * v_waist), float(waist * np.interp(t, torso_t, torso_r))])
    for y, r in zip(skirt_y[:: max(1, len(skirt_y) // 70)], sm[:: max(1, len(skirt_y) // 70)]):
        prof.append([float((y - start) / H), float(r)])
    return prof, (start, end, int(waist_y))


# ---------- 4. 印花贴图：笔迹平铺 ----------
def print_texture(handwriting, colors, file, size=512):
    pts = np.array(handwriting)
    pts = pts - pts.min(0)
    pts = pts / max(pts.max(), 1e-9) * size * 0.8 + size * 0.1
    im = Image.new("RGB", (size, size), colors[0])
    d = ImageDraw.Draw(im)
    edge = "#f2efe8"                                # 浅色描边，让笔迹在深浅布料上都看得清
    for width, color in ((26, edge), (14, colors[1])):
        for dx in (-size, 0, size):                 # 画 3×3 份，贴图拼起来时笔迹在边缘也连续
            for dy in (-size, 0, size):
                d.line([(x + dx, size - y + dy) for x, y in pts], fill=color, width=width, joint="curve")
    im.save(file)


def main():
    from ultralytics import SAM
    sam = SAM(str(M.SAM_WEIGHTS))
    items = []
    for k, (news, g) in enumerate(pick()):
        img = M.IMG_DIR / f"met_{g['id']}.jpg"
        prof, cut = profile(M.silhouette(sam, img))
        colors = news["palette"]
        tex = WORK / f"print_{k}.png"
        print_texture(news["handwriting"], colors, tex)
        items.append(dict(news_id=news["id"], title=news["title"], fat_per100=news["hedge_density"],
                          hedge_rank=news["hedge_rank"], garment_id=g["id"], garment_date=g["date"],
                          bulge=float(g["bulge"]), met_image=str(img.relative_to(HERE)), cut=cut, colors=colors,
                          texture=str(tex.relative_to(HERE)), profile=prof))
        print(f"  {k + 1}. 密度 {news['hedge_density']:.2f}（排名 {news['hedge_rank']:.0%}）→ 膨胀度 {float(g['bulge']):.2f}（{g['date']}）  {news['title'][:50]}")
    json.dump(items, open(WORK / "garments.json", "w"), ensure_ascii=False, indent=1)

    print("Blender 后台渲染……")
    render = WORK / "render.png"
    subprocess.run([BLENDER, "-b", "--python", str(HERE / "scripts" / "costume_blender.py"), "--",
                    str(WORK / "garments.json"), str(render)], check=True, capture_output=True)
    sheet(items, render)


# ---------- 5. 对比图 ----------
def sheet(items, render):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    plt.rcParams["font.sans-serif"] = ["PingFang SC", "Heiti SC", "Arial Unicode MS"]
    fig = plt.figure(figsize=(12, 11))
    gs = fig.add_gridspec(2, 3, height_ratios=[1, 1.15])
    for k, it in enumerate(items):
        ax = fig.add_subplot(gs[0, k])
        ax.imshow(Image.open(HERE / it["met_image"]))
        ax.axhline(it["cut"][0], color="cyan", lw=0.8); ax.axhline(it["cut"][1], color="cyan", lw=0.8)
        ax.axhline(it["cut"][2], color="magenta", lw=0.8, ls="--")          # 腰：以上用躯干形状，以下用剪影
        ax.axis("off")
        title = it["title"] if len(it["title"]) < 48 else it["title"][:46] + "…"
        ax.set_title(f"模糊/强化词密度 {it['fat_per100']:.2f}（排名 {it['hedge_rank']:.0%}）→ 膨胀度 {it['bulge']:.2f}\n"
                     f"Met {it['garment_date']}\n{title}", fontsize=8)
        for j, (c, name) in enumerate(zip(it["colors"][:2], ("布料", "印花"))):   # 配图取的两种颜色
            ax.add_patch(plt.Rectangle((0.03 + j * 0.2, 0.02), 0.08, 0.06, color=c, transform=ax.transAxes,
                                       clip_on=False, ec="0.3", lw=0.5))
            ax.text(0.12 + j * 0.2, 0.05, name, transform=ax.transAxes, fontsize=7, va="center")
    ax = fig.add_subplot(gs[1, :])
    ax.imshow(Image.open(render)); ax.axis("off")
    fig.suptitle("服装店 3D 测试：新闻的模糊/强化词越多，配到的衣服越膨胀；颜色来自新闻配图，印花是句子笔迹\n"
                 "上：Met 原图（青线之间做成 3D；紫色虚线是腰：以上用固定躯干形状，以下用剪影宽度）  下：Blender 渲染", fontsize=10)
    fig.tight_layout()
    fig.savefig(OUT / "costume_3d_test.png", dpi=120)
    print("已保存 samples/costume_3d_test.png")


if __name__ == "__main__":
    main()
