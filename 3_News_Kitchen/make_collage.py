"""
T4 测试：把一个话题下的新闻首页图拼成一张菜单风格的海报

用法（测试）：
    cd 3_News_Kitchen
    python make_collage.py
会用 2026-09-14 那周 Safety 话题的首页图，生成 test/collage_safety_2026-09-14.png

以后 server.py 会直接调用 collage() 这个函数。
需要 Pillow（dfpi 环境里装 torch / transformers 时已经带上了；没有就 pip install pillow）。
"""

import hashlib, json, math, random, re
from pathlib import Path
from PIL import Image, ImageDraw, ImageFilter, ImageFont, ImageOps

HERE = Path(__file__).resolve().parent
PAPER = (244, 236, 220)        # 菜单纸的颜色
INK = (40, 28, 22)
GROUP_COLOR = {                # 和汉堡里食材的颜色对应
    "money": (110, 58, 32), "products": (86, 150, 46), "infrastructure": (226, 160, 20),
    "risk": (190, 36, 28), "people": (128, 40, 100),
}
INGREDIENT = {"money": "PATTY", "products": "LETTUCE", "infrastructure": "CHEESE", "risk": "TOMATO", "people": "ONION"}

FONT_CANDIDATES = {            # 按顺序找，找到哪个用哪个（前面是 macOS 自带字体，后面是 Linux 的）
    "title": ["/System/Library/Fonts/Supplemental/Didot.ttc", "/System/Library/Fonts/Supplemental/Georgia Bold.ttf",
              "/usr/share/fonts/truetype/dejavu/DejaVuSerif-Bold.ttf"],
    "text": ["/System/Library/Fonts/Supplemental/Georgia.ttf", "/System/Library/Fonts/Supplemental/Georgia Italic.ttf",
             "/usr/share/fonts/truetype/dejavu/DejaVuSerif.ttf"],
}

def font(kind, size):
    for path in FONT_CANDIDATES[kind]:
        if Path(path).exists():
            try:
                return ImageFont.truetype(path, size)
            except OSError:
                continue
    return ImageFont.load_default()


def unique_images(paths):
    """去掉不存在的和内容完全相同的图（有些新闻共用同一张首页图）"""
    seen, out = set(), []
    for p in paths:
        p = Path(p)
        if not p.exists():
            continue
        digest = hashlib.md5(p.read_bytes()).hexdigest()
        if digest not in seen:
            seen.add(digest); out.append(p)
    return out


def sticker(path, width, angle, border=10):
    """一张图 → 带白边、转了角度、带阴影的贴纸（RGBA）"""
    img = Image.open(path).convert("RGB")
    img = ImageOps.fit(img, (width, int(width * 0.66)), Image.LANCZOS)            # 统一裁成 3:2
    img = ImageOps.expand(img, border=border, fill=(252, 250, 246))
    img = img.convert("RGBA").rotate(angle, expand=True, resample=Image.BICUBIC)
    shadow = Image.new("RGBA", (img.width + 40, img.height + 40), (0, 0, 0, 0))
    shadow.paste((0, 0, 0, 90), (20 + 6, 20 + 8), img.split()[3])                 # 用贴纸的透明度当阴影的形状
    shadow = shadow.filter(ImageFilter.GaussianBlur(9))
    shadow.alpha_composite(img, (20, 20))
    return shadow


def collage(image_paths, out_path, title, group="risk", subtitle="", count=None, size=(1200, 1500), seed=0):
    """
    image_paths  这个话题下各篇新闻的首页图
    title        话题名，例如 "Safety"
    group        话题组，决定标题的颜色和食材名
    subtitle     例如 "Week of 14 Sep 2026"
    count        篇数（像菜单上的价格一样印在右上角）
    """
    rnd = random.Random(seed)
    W, H = size
    paths = unique_images(image_paths)
    color = GROUP_COLOR.get(group, INK)
    page = Image.new("RGBA", size, PAPER + (255,))
    draw = ImageDraw.Draw(page)

    # ---- 菜单抬头 ----
    head_h = 250
    draw.text((70, 48), INGREDIENT.get(group, "").upper() + "  ·  " + subtitle.upper(), font=font("text", 30), fill=INK)
    draw.text((66, 88), title, font=font("title", 130), fill=color)
    if count is not None:
        label = f"{count}"
        f_big = font("title", 130)
        w = draw.textlength(label, font=f_big)
        draw.text((W - 70 - w, 88), label, font=f_big, fill=INK)
        w2 = draw.textlength("STORIES", font=font("text", 30))
        draw.text((W - 70 - w2, 48), "STORIES", font=font("text", 30), fill=INK)
    draw.line((70, head_h, W - 70, head_h), fill=INK, width=4)
    draw.line((70, head_h + 9, W - 70, head_h + 9), fill=INK, width=1)

    # ---- 图片：排成松散的网格，每张稍微偏移、旋转、互相压住 ----
    n = len(paths)
    if n:
        area_top, area_h = head_h + 30, H - head_h - 80
        cols = 2 if n <= 4 else 3 if n <= 12 else 4
        rows = math.ceil(n / cols)
        cell_w, cell_h = (W - 60) / cols, area_h / rows
        width = int(min(cell_w * 1.12, cell_h * 1.12 / 0.66))
        order = list(range(n)); rnd.shuffle(order)                               # 随机决定谁压在谁上面
        for k in order:
            r, c = divmod(k, cols)
            in_row = min(cols, n - r * cols)                                     # 最后一行不满时居中
            x0 = 30 + (W - 60 - in_row * cell_w) / 2
            cx = x0 + (c + 0.5) * cell_w + rnd.uniform(-.10, .10) * cell_w
            cy = area_top + (r + 0.5) * cell_h + rnd.uniform(-.08, .08) * cell_h
            st = sticker(paths[k], width, rnd.uniform(-9, 9))
            page.alpha_composite(st, (int(cx - st.width / 2), int(cy - st.height / 2)))

    draw = ImageDraw.Draw(page)
    draw.line((70, H - 58, W - 70, H - 58), fill=INK, width=1)
    draw.text((70, H - 48), "OVERLOAD DINER", font=font("text", 24), fill=INK)
    note = "images: TechCrunch, local use only"
    draw.text((W - 70 - draw.textlength(note, font=font("text", 20)), H - 46), note, font=font("text", 20), fill=(120, 105, 95))

    out_path = Path(out_path); out_path.parent.mkdir(parents=True, exist_ok=True)
    page.convert("RGB").save(out_path, quality=92)
    return {"path": str(out_path), "images": n}


if __name__ == "__main__":
    data = HERE / "data"
    keep = {str(i) for i in json.loads((data / "kitchen.json").read_text(encoding="utf-8"))["ids"]}
    rows = [json.loads(l) for l in (data / "articles.jsonl").read_text(encoding="utf-8").splitlines() if l.strip()]
    pat = re.compile(r"safety|rogue|doom|\brisk|slow ?down|alignment|red-team|worried", re.I)
    week = [a for a in rows if str(a["id"]) in keep and "2026-09-14" <= a["date"] <= "2026-09-20"
            and pat.search(a["title"] + " " + a["excerpt"])]
    result = collage([data / "images" / a["image_file"] for a in week if a.get("image_file")],
                     HERE / "test" / "collage_safety_2026-09-14.png",
                     title="Safety", group="risk", subtitle="Week of 14 Sep 2026", count=len(week))
    print(result)
