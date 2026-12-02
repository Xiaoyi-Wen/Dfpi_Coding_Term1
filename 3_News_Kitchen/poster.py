"""
菜单海报：把一个话题下的新闻首页图，自动排成一张海报

用到两个模型：
  1) 人像分割模型（rembg 库里的 u2net_human_seg）：把照片里的人从背景中抠出来
  2) CLIP（clip-vit-large-patch14，main.py 已经下载过）：
       a. 零样本分类：这张图是「人物照」还是「插画 / logo / 场景」
       b. 图像相似度：把看起来很像的人物照归成一组（同一个人、同一场合的不同照片）
          每组只放一张；这一组有几张，人物就排得越靠前、越大

版式：
  - 抠出的人物转成黑白，站在一个食材颜色的大圆前面，按「组的大小」分主次
  - 不是人物的图染成食材颜色的单色调，缩成底部一排小方块
  - 一张人物照都没有时：把最有代表性的一张图（离这批图的平均向量最近）裁成圆形放在中间

安装（只需一次）：
    conda activate dfpi
    pip install rembg onnxruntime pillow
第一次运行会自动下载分割模型（约 170 MB）。
没装 rembg 或 CLIP 加载失败时不会报错，会退回简单版式（只有单色小方块）。

单独测试：
    cd 3_News_Kitchen
    python poster.py          # 用 2026-09-14 那周的 Safety 话题，生成 test/poster_auto_safety.png
"""

import hashlib, json, math
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageEnhance, ImageFont, ImageOps

HERE = Path(__file__).resolve().parent
DATA = HERE / "data"
CUTS = DATA / "cutouts"                      # 抠图结果的缓存：每张图只抠一次
CHECKPOINTS = HERE.parent / "2_Data_Analysis" / "workshop2_data" / "checkpoints"
CLIP_NAME = "clip-vit-large-patch14"

W, H = 1200, 1500
PAPER, INK = (244, 236, 220), (40, 28, 22)
GROUP_COLOR = {"money": (110, 58, 32), "products": (74, 138, 40), "infrastructure": (222, 150, 14),
               "risk": (190, 36, 28), "people": (128, 40, 100)}
INGREDIENT = {"money": "PATTY", "products": "LETTUCE", "infrastructure": "CHEESE", "risk": "TOMATO", "people": "ONION"}
SAME_GROUP = 0.86                            # 两张人物抠图的 CLIP 相似度超过这个值，就算同一组
PERSON_PROMPTS = ["a photo of a person", "a logo, illustration or graphic", "a photo of objects, buildings or a place with no people"]

FONTS = {"bold": ["/System/Library/Fonts/Supplemental/Georgia Bold.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSerif-Bold.ttf"],
         "regular": ["/System/Library/Fonts/Supplemental/Georgia.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSerif.ttf"]}

def font(kind, size):
    for p in FONTS[kind]:
        if Path(p).exists():
            try:
                return ImageFont.truetype(p, size)
            except OSError:
                pass
    return ImageFont.load_default()


# ---------------- 模型（第一次用到时才加载）----------------
_seg, _clip = {}, {}

def segmenter():
    if "session" not in _seg:
        try:
            from rembg import new_session, remove
            _seg.update(session=new_session("u2net_human_seg"), remove=remove)
        except Exception as e:
            print("⚠ 人像分割不可用（pip install rembg onnxruntime）：", e)
            _seg.update(session=None, remove=None)
    return _seg

def clip():
    """返回 dict(model, processor, tokenizer, torch)；加载失败时 model 为 None"""
    if "model" not in _clip:
        try:
            import torch
            from transformers import CLIPModel, CLIPProcessor, CLIPTokenizer
            local = CHECKPOINTS / CLIP_NAME
            src = str(local) if (local / "config.json").exists() else f"openai/{CLIP_NAME}"
            print("加载 CLIP：", src)
            _clip.update(model=CLIPModel.from_pretrained(src).eval(), processor=CLIPProcessor.from_pretrained(src),
                         tokenizer=CLIPTokenizer.from_pretrained(src), torch=torch)
        except Exception as e:
            print("⚠ CLIP 不可用：", e)
            _clip.update(model=None)
    return _clip

def clip_text(texts):
    c = clip(); torch = c["torch"]
    with torch.inference_mode():
        v = c["model"].get_text_features(**c["tokenizer"](texts, return_tensors="pt", padding=True, truncation=True, max_length=77))
        return torch.nn.functional.normalize(v, dim=-1).numpy()

def clip_images(images):
    c = clip(); torch = c["torch"]
    with torch.inference_mode():
        v = c["model"].get_image_features(**c["processor"](images=images, return_tensors="pt"))
        return torch.nn.functional.normalize(v, dim=-1).numpy()


# ---------------- 第 1 步：抠图 ----------------
def cutout(path):
    """返回抠好的人物（RGBA，已裁到人物的外接框）和人物占整张图的比例；没有分割模型时返回 (None, 0)"""
    seg = segmenter()
    if not seg["session"]:
        return None, 0.0
    CUTS.mkdir(parents=True, exist_ok=True)
    cache = CUTS / (Path(path).stem + ".png")
    if cache.exists():
        out = Image.open(cache).convert("RGBA")
    else:
        out = seg["remove"](Image.open(path).convert("RGB"), session=seg["session"])
        out.save(cache)
    alpha = np.array(out)[..., 3] > 128
    cover = float(alpha.mean())
    box = out.getbbox()
    return (out.crop(box) if box else None), cover


# ---------------- 第 2 步：分析这批图 ----------------
def analyse(paths):
    """
    返回 (people, others)
      people：[{path, cut, size}]  每组一个代表，size = 这一组有几张图；按 size 从大到小
      others：[path]               不是人物照的图；第一张是最有代表性的
    """
    seen, uniq = set(), []
    for p in map(Path, paths):
        if p.exists():
            d = hashlib.md5(p.read_bytes()).hexdigest()
            if d not in seen:
                seen.add(d); uniq.append(p)
    if not uniq:
        return [], []
    cuts = [cutout(p) for p in uniq]
    use_clip = clip()["model"] is not None

    # a. 哪些是人物照：分割出的人物面积要合适；有 CLIP 时还要 CLIP 也认为是人物照
    is_person = [c is not None and 0.06 < cover < 0.75 for c, cover in cuts]
    feats = None
    if use_clip:
        feats = clip_images([Image.open(p).convert("RGB") for p in uniq])
        probs = feats @ clip_text(PERSON_PROMPTS).T
        is_person = [ok and int(np.argmax(pr)) == 0 for ok, pr in zip(is_person, probs)]

    idx = [i for i, ok in enumerate(is_person) if ok]
    others = [uniq[i] for i in range(len(uniq)) if i not in idx]

    # b. 相似的人物照归成一组：用「抠出的人物贴在灰底上」再算 CLIP 向量，背景就不会干扰
    groups = [[i] for i in idx]
    if use_clip and len(idx) > 1:
        def on_grey(c):
            bg = Image.new("RGB", c.size, (128, 128, 128)); bg.paste(c, (0, 0), c); return bg
        pf = clip_images([on_grey(cuts[i][0]) for i in idx])
        sim = pf @ pf.T
        groups = [[k] for k in range(len(idx))]
        while len(groups) > 1:                                   # 层次聚类（平均连接）
            best, pair = -1, None
            for a in range(len(groups)):
                for b in range(a + 1, len(groups)):
                    s = float(np.mean([sim[x, y] for x in groups[a] for y in groups[b]]))
                    if s > best:
                        best, pair = s, (a, b)
            if best < SAME_GROUP:
                break
            groups[pair[0]] += groups.pop(pair[1])
        groups = [[idx[k] for k in g] for g in groups]

    people = []
    for g in groups:
        rep = max(g, key=lambda i: cuts[i][0].height * cuts[i][0].width)      # 组里人物最大的那张当代表
        people.append({"path": uniq[rep], "cut": cuts[rep][0], "size": len(g)})
    people.sort(key=lambda d: (-d["size"], -d["cut"].height))

    # c. 非人物图：按「离这批图的平均向量有多近」排序，最近的最有代表性
    if use_clip and len(others) > 1:
        mean = feats.mean(0); mean /= np.linalg.norm(mean)
        order = {uniq[i]: float(feats[i] @ mean) for i in range(len(uniq))}
        others.sort(key=lambda p: -order[p])
    return people, others


# ---------------- 第 3 步：排版 ----------------
def bw(cut, height):
    """抠图 → 高对比的黑白，缩放到指定高度"""
    g = ImageEnhance.Contrast(ImageOps.autocontrast(cut.convert("L"), cutoff=1)).enhance(1.15)
    out = Image.merge("RGBA", (g, g, g, cut.split()[3]))
    r = height / out.height
    if out.width * r > W * 0.62:                                 # 太宽的（横着的半身）限制宽度
        r = W * 0.62 / out.width
    return out.resize((max(1, int(out.width * r)), max(1, int(out.height * r))), Image.LANCZOS)

def duotone(path, size, color, circle=False):
    g = ImageOps.fit(Image.open(path).convert("L"), (size, size), Image.LANCZOS)
    dark = tuple(int(c * 0.35) for c in color)
    out = ImageOps.colorize(ImageOps.autocontrast(g), black=dark, white=PAPER, mid=color).convert("RGBA")
    if circle:
        mask = Image.new("L", (size, size), 0); ImageDraw.Draw(mask).ellipse((0, 0, size, size), fill=255)
        out.putalpha(mask)
    return out

# 人物的位置：(横向位置, 高度)。第 0 个最大，在前排；后面的依次变小，在后排
SLOTS = [(0.63, 780), (0.27, 640), (0.90, 450), (0.08, 430), (0.47, 400), (0.78, 380)]

def make_poster(image_paths, out_path, title, group="risk", subtitle="", count=None):
    color = GROUP_COLOR.get(group, INK)
    people, others = analyse(image_paths)
    page = Image.new("RGBA", (W, H), PAPER + (255,))
    d = ImageDraw.Draw(page)
    base = 1290 if others[:1] and people else 1400                # 人物脚下的基线；底部有小方块时留出位置
    disc = (70, 330, 1130, 1390)
    d.ellipse(disc, fill=color)

    if people:
        placed = list(zip(people[:len(SLOTS)], SLOTS))
        for person, (x, h) in placed[2:][::-1] + placed[:2][::-1]:      # 先画后排，再画第 2、第 1
            fig = bw(person["cut"], h)
            page.alpha_composite(fig, (int(x * W - fig.width / 2), base - fig.height))
        d = ImageDraw.Draw(page)
        d.rectangle((0, base, W, H), fill=PAPER)
        tiles = others[:6]
    elif others:                                                  # 没有人物：最有代表性的一张图放进圆里
        size = disc[2] - disc[0]
        page.alpha_composite(duotone(others[0], size, color, circle=True), (disc[0], disc[1]))
        d = ImageDraw.Draw(page); base = 1290 if others[1:] else 1400
        d.rectangle((0, max(base, 1400), W, H), fill=PAPER)
        tiles = others[1:7]
    else:
        tiles = []

    d.line((70, base, W - 70, base), fill=INK, width=4)
    if tiles and base < 1400:
        s = 150; gap = (W - 140 - 6 * s) / 5
        x0 = 70 + (6 - len(tiles)) * (s + gap) / 2
        for k, p in enumerate(tiles):
            page.paste(duotone(p, s, color).convert("RGB"), (int(x0 + k * (s + gap)), base + 26))

    # 抬头
    d.text((70, 46), f"{INGREDIENT.get(group, '')}  ·  {subtitle.upper()}", font=font("regular", 28), fill=INK)
    f_title = font("bold", 150)
    while d.textlength(title, font=f_title) > W - 420 and f_title.size > 60:
        f_title = font("bold", f_title.size - 8)
    d.text((64, 78), title, font=f_title, fill=INK)
    if count is not None:
        t = str(count); f_big = font("bold", 150)
        d.text((W - 70 - d.textlength(t, font=f_big), 78), t, font=f_big, fill=color)
        d.text((W - 70 - d.textlength("STORIES", font=font("regular", 28)), 46), "STORIES", font=font("regular", 28), fill=INK)

    out_path = Path(out_path); out_path.parent.mkdir(parents=True, exist_ok=True)
    page.convert("RGB").save(out_path, quality=92)
    return {"path": str(out_path), "people": [{"image": p["path"].name, "group_size": p["size"]} for p in people],
            "others": len(others), "used_clip": clip()["model"] is not None, "used_seg": segmenter()["session"] is not None}


if __name__ == "__main__":
    import recipes as R
    rows = R.load()
    week = [a for a in rows if "2026-09-14" <= a["date"] <= "2026-09-20" and "Safety" in a["topics"]]
    r = make_poster([DATA / "images" / a["image_file"] for a in week if a.get("image_file")],
                    HERE / "test" / "poster_auto_safety.png", "Safety", "risk", "Week of 14 Sep 2026", len(week))
    print(json.dumps(r, ensure_ascii=False, indent=1))
