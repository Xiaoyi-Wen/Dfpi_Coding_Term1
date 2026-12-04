"""
服装店 · 做法 A 测试：照片浮雕 + 按新闻重新染色

和 3_costume_3d_test.py 选同样的 3 篇新闻、配同样的 3 件衣服（新闻数值都从新闻卡片读），只换"照片 → 3D"这一步：
    1. SAM 抠出衣服（去掉肩膀以上的人台脖子，脖子和头在 Blender 里另做）
    2. 深度估计（Depth Anything V2 Small）：照片里每个点离镜头多远 → 褶皱、袖子、裙子层次的起伏
    3. 鼓起来：剪影先像枕头一样鼓成圆润的厚度（离边越远越厚），再叠上深度估计的起伏
    4. 染色：照片变黑白只留明暗（褶皱、蕾丝的阴影）× 新闻配图的第 1 种颜色；笔迹印花用第 2 种颜色，也乘上明暗
       整体亮度不超过展台的奶白 #F4EBDD，避免在柔光下"发白漂浮"
    5. Blender：粉彩橱窗（粉色衬底、奶白展台、淡杏色环境光、哑光、柔光），正面居中固定机位，渲染一张图

运行：
    cd 6_News_Town
    python scripts/4_costume_relief_test.py
结果：
    raw/costume_relief/              中间文件：每件衣服的高度网格（npz）、染好色的贴图、garments.json、渲染图
    samples/costume_relief_test.png  对比图
"""

import importlib.util, json, subprocess, sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

HERE = Path(__file__).resolve().parent.parent          # 6_News_Town/
REPO = HERE.parent
WORK = HERE / "raw" / "costume_relief"
WORK.mkdir(parents=True, exist_ok=True)
OUT = HERE / "samples"
BLENDER = "/Applications/Blender.app/Contents/MacOS/Blender"
DEPTH_MODEL = "depth-anything/Depth-Anything-V2-Small-hf"
GARMENT_H = 1.35        # 衣服从肩到下摆的高度（米）
STEP = 2                # 网格每隔几个像素取一个点（控制面数：每件约 5–10 万个三角面）
CREAM = "#F4EBDD"       # 展台奶白：衣服不能比它亮
EDGE_ROUND = 0.03       # 下摆、肩膀边缘收口的圆角半径（米）
EDGE_BAND = 3           # 贴图最外几圈像素：照片里衣服边上的阴影 / 背景残边，换成往里一点的颜色


def _load(name, file):
    spec = importlib.util.spec_from_file_location(name, file)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


# 小样本：--only K 只重做第 K 件（要在载入 3 号脚本之前读：它会清空命令行参数）
ONLY = int(sys.argv[sys.argv.index("--only") + 1]) if "--only" in sys.argv else None
C = _load("costume_3d", HERE / "scripts" / "3_costume_3d_test.py")   # news_values()、pick()、profile()、M.silhouette()


def hex_rgb(h):
    h = h.lstrip("#")
    return np.array([int(h[i:i + 2], 16) for i in (0, 2, 4)], float) / 255


# ---------- 剪影 + 深度 → 高度网格 ----------
def relief(img, mask, depth, start):
    from scipy.ndimage import binary_closing, binary_fill_holes, distance_transform_edt, gaussian_filter
    m = binary_fill_holes(binary_closing(mask, np.ones((9, 9)), iterations=2))   # 先补上领口、蕾丝处的小缺口
    m = gaussian_filter(m.astype(float), 2.0) > 0.5                              # 边缘磨圆，不出锯齿
    m[:start] = False                                      # 肩膀以上（人台脖子）不要
    ys, xs = np.where(m)
    y0, y1, x0, x1 = ys.min(), ys.max() + 1, xs.min(), xs.max() + 1
    m, d, im = m[y0:y1, x0:x1], depth[y0:y1, x0:x1], img[y0:y1, x0:x1]
    px = GARMENT_H / (y1 - y0)                             # 1 个像素 = 多少米

    # 鼓起来：离剪影左右两边越远越厚（圆弧截面）
    # 量距离时把下摆和领口往外延长：厚度只跟"左右多宽"有关，下摆、肩膀不会像以前那样一路变薄成"梭子"
    edt = distance_transform_edt(m)
    ext = m.shape[1]
    mo = np.vstack([np.repeat(m[:1], ext, 0), m, np.repeat(m[-1:], ext, 0)])
    edt_side = distance_transform_edt(mo)[ext:ext + m.shape[0]]
    R = edt_side[m].max()
    pillow = np.sqrt(np.clip(edt_side * (2 * R - edt_side), 0, None)) * px * 0.55
    # 下摆、肩膀的边：用约 3 厘米的小圆角收口（以前是整件从中间一路收到 0）
    rc = EDGE_ROUND / px
    s = np.clip(edt / rc, 0, 1)
    pillow = pillow * np.sqrt(1 - (1 - s) ** 2)
    # 深度估计的起伏：只取衣服内部的相对高低，去掉整体倾斜，最多 ±6 厘米
    dm = gaussian_filter(np.where(m, d, np.median(d[m])), 1.5)
    lo, hi = np.percentile(dm[m], [3, 97])
    detail = (np.clip((dm - lo) / max(hi - lo, 1e-6), 0, 1) - 0.5) * 0.12
    z = np.where(m, pillow + detail * np.clip(edt / 6, 0, 1), 0)        # 贴边处不加起伏，边缘保持干净
    # 背面：只要平滑的起伏（照片里的扣子、细褶是正面才有的），不再是正面的镜像
    zb = np.where(m, pillow + gaussian_filter(detail, 6) * 0.5 * np.clip(edt / 6, 0, 1), 0)
    return dict(mask=m, z=z, zb=zb, img=im, px=px, top=y0)


# ---------- 染色 + 印花 ----------
def shading(r):
    """照片的明暗（正面 L、背面 Lb）：只和衣服照片有关，和新闻无关，所以衣服库可以提前算好存起来"""
    from scipy.ndimage import distance_transform_edt, gaussian_filter
    im = r["img"].astype(float) / 255
    m = r["mask"]
    L = im @ np.array([0.299, 0.587, 0.114])                # 照片的明暗
    L = L / max(np.percentile(L[m], 92), 1e-6)
    # 最外几圈像素常是照片里的边缘阴影或背景残边（侧面接缝那条深线），换成往里一点的明暗
    inner = distance_transform_edt(m) > EDGE_BAND
    _, (iy, ix) = distance_transform_edt(~inner, return_indices=True)
    L = L[iy, ix]
    # 背面：明暗大幅模糊，只留大的起伏，没有扣子、细褶
    Lb = gaussian_filter(np.where(inner, L, np.median(L[m])), 8)
    return L, Lb


def recolor(r, colors, handwriting, file, back_file=None):
    L, Lb = shading(r)
    _paint(r["mask"], L, colors, handwriting, file)
    if back_file:
        _paint(r["mask"], Lb, colors, handwriting, back_file)


def _paint(m, L, colors, handwriting, file, arm=None):
    """arm：人台手臂（True / False 图，和 m 一样大）。那里涂成奶白 × 明暗、不印笔迹，不跟着新闻配色"""
    shade = np.clip(0.45 + 0.55 * L, 0, 1.08)[..., None]   # 保留褶皱阴影，但不会黑成一片

    h, w = m.shape
    base = np.ones((h, w, 3)) * hex_rgb(colors[0])
    # 笔迹印花：同一条笔迹平铺，每格错开半格（像布料上的印花，不像整齐的格子）
    pts = np.array(handwriting, float)
    pts = pts - pts.min(0)
    cell = w / 3.2
    pts = pts / max(pts.max(), 1e-9) * cell * 0.85
    layer = Image.new("L", (w, h), 0)
    dr = ImageDraw.Draw(layer)
    lw = max(3, int(cell / 40))
    for row, cy in enumerate(np.arange(-cell, h + cell, cell)):
        for cx in np.arange(-cell, w + cell, cell) + (cell / 2 if row % 2 else 0):
            dr.line([(cx + x, cy + cell - y) for x, y in pts], fill=255, width=lw, joint="curve")
    ink = (np.asarray(layer, float) / 255)[..., None]
    tex = base * (1 - ink) + hex_rgb(colors[1]) * ink
    if arm is not None:                                     # 边缘柔化 1–2 像素，不是一刀切的硬边
        from scipy.ndimage import gaussian_filter
        a = np.clip(gaussian_filter(arm.astype(float), 1.5) * 1.5, 0, 1)[..., None]
        tex = tex * (1 - a) + hex_rgb(CREAM) * a
    tex = tex * shade

    # 亮度上限：不比展台的奶白亮
    cap = hex_rgb(CREAM) @ np.array([0.299, 0.587, 0.114])
    lum = tex @ np.array([0.299, 0.587, 0.114])
    tex = tex * np.minimum(1, cap / np.maximum(lum, 1e-6))[..., None]

    # 剪影外面的像素换成离它最近的衣服颜色：前后两半在轮廓上接缝时，不会采到照片背景的浅色
    from scipy.ndimage import distance_transform_edt
    _, (iy, ix) = distance_transform_edt(~m, return_indices=True)
    tex = tex[iy, ix]
    rgba = np.dstack([np.clip(tex, 0, 1), m.astype(float)])
    Image.fromarray((rgba * 255).astype(np.uint8), "RGBA").save(file)


def main():
    # 小样本：python scripts/4_costume_relief_test.py --only 2  → 只重做第 3 件，结果放 raw/costume_relief/only_2/，旧结果不动
    only = ONLY
    work = WORK / f"only_{only}" if only is not None else WORK
    work.mkdir(parents=True, exist_ok=True)
    from transformers import pipeline
    from ultralytics import SAM
    sam = SAM(str(C.M.SAM_WEIGHTS))
    depth_pipe = pipeline("depth-estimation", model=DEPTH_MODEL)
    items = []
    for k, (news, g) in enumerate(C.pick()):
        if only is not None and k != only:
            continue
        path = C.M.IMG_DIR / f"met_{g['id']}.jpg"
        photo = Image.open(path).convert("RGB")
        mask = C.M.silhouette(sam, path)
        _, cut = C.profile(mask)
        depth = np.array(depth_pipe(photo)["predicted_depth"], float)
        if depth.shape != mask.shape:
            depth = np.array(Image.fromarray(depth.astype(np.float32)).resize(photo.size, Image.BILINEAR))
        r = relief(np.asarray(photo), mask, depth, cut[0])
        tex, tex_b = work / f"garment_{k}.png", work / f"garment_{k}_back.png"
        recolor(r, news["palette"], news["handwriting"], tex, tex_b)
        grid = work / f"garment_{k}.npz"
        np.savez_compressed(grid, z=r["z"][::STEP, ::STEP].astype(np.float32),
                            zb=r["zb"][::STEP, ::STEP].astype(np.float32), mask=r["mask"][::STEP, ::STEP],
                            px=r["px"] * STEP)
        items.append(dict(news_id=news["id"], title=news["title"], hedge_density=news["hedge_density"],
                          hedge_rank=news["hedge_rank"], colors=news["palette"], garment_id=g["id"],
                          garment_date=g["date"], bulge=float(g["bulge"]), met_image=str(path.relative_to(HERE)),
                          grid=str(grid.relative_to(HERE)), texture=str(tex.relative_to(HERE)),
                          texture_back=str(tex_b.relative_to(HERE))))
        print(f"  {k + 1}. 排名 {news['hedge_rank']:.0%} → 膨胀度 {float(g['bulge']):.2f}  网格 {r['z'][::STEP, ::STEP].shape}  {news['title'][:50]}")
    json.dump(items, open(work / "garments.json", "w"), ensure_ascii=False, indent=1)

    print("Blender 后台渲染……")
    render = work / "render.png"
    cmd = [BLENDER, "-b", "--python", str(HERE / "scripts" / "costume_relief_blender.py"), "--",
           str(work / "garments.json"), str(render)]
    if only is not None:
        cmd.append(str(work / "views"))                    # 小样本：顺便出多角度图
    res = subprocess.run(cmd, capture_output=True, text=True)
    if res.returncode or not render.exists():
        print(res.stdout[-3000:], res.stderr[-3000:])
        raise SystemExit("Blender 渲染失败")
    if only is None:
        sheet(items, render)


def sheet(items, render):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    plt.rcParams["font.sans-serif"] = ["PingFang SC", "Heiti SC", "Arial Unicode MS"]
    fig = plt.figure(figsize=(12, 12))
    gs = fig.add_gridspec(3, 3, height_ratios=[1, 1, 1.25])
    for k, it in enumerate(items):
        ax = fig.add_subplot(gs[0, k])
        ax.imshow(Image.open(HERE / it["met_image"])); ax.axis("off")
        title = it["title"] if len(it["title"]) < 48 else it["title"][:46] + "…"
        ax.set_title(f"模糊/强化词密度 {it['hedge_density']:.2f}（排名 {it['hedge_rank']:.0%}）→ 膨胀度 {it['bulge']:.2f}\n"
                     f"Met {it['garment_date']}\n{title}", fontsize=8)
        ax = fig.add_subplot(gs[1, k])
        ax.set_facecolor("#E8A5A5")
        ax.imshow(Image.open(HERE / it["texture"])); ax.set_xticks([]); ax.set_yticks([])
        ax.set_title("染色 + 笔迹印花后的贴图", fontsize=8)
        for j, (c, name) in enumerate(zip(it["colors"][:2], ("布料", "印花"))):
            ax.add_patch(plt.Rectangle((0.03 + j * 0.25, 0.02), 0.08, 0.06, color=c, transform=ax.transAxes,
                                       clip_on=False, ec="0.3", lw=0.5))
            ax.text(0.12 + j * 0.25, 0.05, name, transform=ax.transAxes, fontsize=7, va="center")
    ax = fig.add_subplot(gs[2, :])
    ax.imshow(Image.open(render)); ax.axis("off")
    fig.suptitle("服装店 · 做法 A：照片浮雕 + 按新闻重新染色（上：Met 原图  中：贴图  下：Blender 渲染，粉彩橱窗）", fontsize=10)
    fig.tight_layout()
    fig.savefig(OUT / "costume_relief_test.png", dpi=120)
    print("已保存 samples/costume_relief_test.png")


if __name__ == "__main__":
    main()
