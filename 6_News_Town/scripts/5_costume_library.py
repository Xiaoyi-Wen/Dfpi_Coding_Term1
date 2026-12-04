"""
服装店 · 衣服库浮雕缓存：衣服库（79 件）提前算好"照片 → 高度网格 + 明暗"

为什么要提前算：进店时后端的 start() 要几秒内返回，而 SAM 抠图 + 深度估计每件要几秒、还要载入两个模型。
这两步只和衣服照片有关、和新闻无关，所以一次算好存起来；进店时只剩"按新闻上色 + 笔迹印花"（不到 1 秒）。

每件衣服存一个 raw/costume_relief/library/<met_id>.npz：
    z, zb      正面 / 背面高度网格（米，每隔 STEP 个像素取一点），给 Blender 建网格
    mask_grid  网格上哪些点属于衣服
    px         网格相邻两点相距多少米
    mask       贴图大小的剪影
    L, Lb      正面 / 背面的照片明暗（和 4_costume_relief_test.py 的 shading() 完全一样）
    arm        贴图大小的人台手臂（上色时涂成奶白、不印笔迹，见 arms()）
另有 library/index.json：每件的编号、名字、年代、膨胀度，按膨胀度从小到大排（配衣服时按排名取）。
EXCLUDE 里的衣服不做、不进索引（12-04 逐件看过检查拼图后剔除，衣服库 85 → 79 件）；
samples/costume_sample.csv 不改，以前的结果照样能重做。

运行：
    cd 6_News_Town
    python scripts/5_costume_library.py              # 全部 79 件（做过的跳过）
    python scripts/5_costume_library.py --first 2    # 小样本：只做膨胀度最小的 2 件
    python scripts/5_costume_library.py --id 12345   # 只做这一件
    python scripts/5_costume_library.py --force      # 做过的也重做
"""

import csv, importlib.util, json, sys, time
from pathlib import Path

import numpy as np
from PIL import Image

HERE = Path(__file__).resolve().parent.parent          # 6_News_Town/
LIB = HERE / "raw" / "costume_relief" / "library"

# 命令行参数要在载入 4 号脚本之前读（它载入的 3 号脚本会清空 sys.argv）
ARGS = sys.argv[1:]
FIRST = int(ARGS[ARGS.index("--first") + 1]) if "--first" in ARGS else None
ONLY_ID = ARGS[ARGS.index("--id") + 1] if "--id" in ARGS else None
FORCE = "--force" in ARGS


# 12-04 检查拼图（原照片 | 抠出来的部分）后剔除，用户确认
EXCLUDE = {
    "85436": "抠坏：只抠到中间的白衬裙，黑丝绒外袍丢了（膨胀度也是按衬裙量的）",
    "82627": "抠坏：只抠到里面的内裙和人台底座，外套丢了",
    "159102": "抠坏：只剩一小团",
    "80594": "侧面照片 + 长拖尾：膨胀度被拖尾撑大，正面浮雕会怪",
    "84062": "斜侧面照片 + 长拖尾：同上",
    "85393": "侧面照片 + 后撑拖尾：同上",
}

# 自动认手臂会认错的几件：衣服本身是奶白、和人台一个颜色，认出来的是布不是手臂 → 这几件不分手臂
NO_ARM = {"82495", "86980", "107893", "81666"}


def _load(name, file):
    spec = importlib.util.spec_from_file_location(name, file)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


R = _load("costume_relief", HERE / "scripts" / "4_costume_relief_test.py")   # relief()、shading()、_paint()
C = R.C                                                                        # profile()、M.silhouette()、M.IMG_DIR


def garments():
    """衣服库：保留的 85 件去掉 EXCLUDE 的 6 件 = 79 件，按膨胀度从小到大"""
    rows = [r for r in csv.DictReader(open(HERE / "samples" / "costume_sample.csv"))
            if r["keep"] == "True" and r["id"] not in EXCLUDE]
    rows.sort(key=lambda r: float(r["bulge"]))
    return rows


def _lab(rgb):
    """RGB（0–1）→ Lab 颜色：Lab 里两个颜色的距离（ΔE）接近人眼觉得的差别"""
    c = np.where(rgb > 0.04045, ((rgb + 0.055) / 1.055) ** 2.4, rgb / 12.92)
    xyz = c @ np.array([[0.4124, 0.3576, 0.1805], [0.2126, 0.7152, 0.0722], [0.0193, 0.1192, 0.9505]]).T
    xyz = xyz / np.array([0.9505, 1.0, 1.089])
    f = np.where(xyz > 0.008856, np.cbrt(xyz), 7.787 * xyz + 16 / 116)
    return np.stack([116 * f[..., 1] - 16, 500 * (f[..., 0] - f[..., 1]), 200 * (f[..., 1] - f[..., 2])], -1)


def arms(photo, mask, r, cut, met_id=None):
    """认出照片里人台的手臂（贴图大小的 True / False）。
    做法：人台露在领口上面的那截脖子是什么颜色，衣服上和它颜色很近（ΔE < 12）、又很光滑（不是印花布）、
    细长、在身体两侧（不在胸前正中，那里常是同色的胸衣片）、不太大、在上半身的那几块，就是手臂。
    衣服本身和人台颜色太近（中位 ΔE ≤ 18）的分不出来，就不分；NO_ARM 里的几件也不分（检查拼图看过会认错）。"""
    from scipy import ndimage as nd
    m = r["mask"]
    arm = np.zeros_like(m)
    if met_id in NO_ARM:
        return arm
    full = nd.binary_fill_holes(mask)
    rows_all = np.where(full.any(1))[0]
    neck = full.copy()
    neck[cut - 2:] = False                              # 肩线（cut）以上、剪影最顶上几行以下 = 人台脖子
    neck[:rows_all[0] + 3] = False
    neck = nd.binary_erosion(neck, iterations=2)
    if neck.sum() <= 30:
        return arm
    im = r["img"].astype(float) / 255
    dE = np.linalg.norm(_lab(im) - np.median(_lab(np.asarray(photo, float) / 255)[neck], 0), axis=-1)
    if np.median(dE[m]) <= 18:
        return arm
    Lm = im @ np.array([0.299, 0.587, 0.114])
    sd = np.sqrt(np.maximum(nd.uniform_filter(Lm ** 2, 7) - nd.uniform_filter(Lm, 7) ** 2, 0))   # 附近明暗起伏
    cand = nd.binary_opening(m & (dE < 12) & (sd < 0.05), np.ones((3, 3)))
    lab, _ = nd.label(cand)
    h = m.shape[0]
    cols = np.where(m.any(0))[0]
    W = cols.max() - cols.min()
    tops = np.where(m[np.where(m.any(1))[0][0]:][:8].any(0))[0]
    ncx = (tops.min() + tops.max()) / 2                  # 领口中心
    for i, sl in enumerate(nd.find_objects(lab), 1):
        comp = lab[sl] == i
        hh, ww = sl[0].stop - sl[0].start, sl[1].stop - sl[1].start
        ccx = np.nonzero(comp)[1].mean() + sl[1].start
        if (0.002 * m.sum() < comp.sum() < 0.03 * m.sum() and hh > ww
                and (sl[0].start + sl[0].stop) / 2 / h < 0.75 and abs(ccx - ncx) > 0.12 * W
                and dE[sl][comp].mean() < 9):
            arm[sl] |= comp
    return nd.binary_closing(arm, np.ones((5, 5))) & m


def build_one(g, sam, depth_pipe):
    path = C.M.IMG_DIR / f"met_{g['id']}.jpg"
    photo = Image.open(path).convert("RGB")
    mask = C.M.silhouette(sam, path)
    _, cut = C.profile(mask)
    depth = np.array(depth_pipe(photo)["predicted_depth"], float)
    if depth.shape != mask.shape:
        depth = np.array(Image.fromarray(depth.astype(np.float32)).resize(photo.size, Image.BILINEAR))
    r = R.relief(np.asarray(photo), mask, depth, cut[0])
    L, Lb = R.shading(r)
    arm = arms(photo, mask, r, cut[0], g["id"])
    S = R.STEP
    np.savez_compressed(LIB / f"{g['id']}.npz",
                        z=r["z"][::S, ::S].astype(np.float32), zb=r["zb"][::S, ::S].astype(np.float32),
                        mask_grid=r["mask"][::S, ::S], px=r["px"] * S,
                        mask=r["mask"], L=L.astype(np.float32), Lb=Lb.astype(np.float32), arm=arm)
    return r["z"][::S, ::S].shape, arm.sum() / r["mask"].sum()


def paint(met_id, colors, handwriting, front_file, back_file, grid_file, arm_file=None):
    """进店时用：读缓存 → 按新闻上色 + 笔迹印花，写出正 / 背面贴图和给 Blender 的高度网格（和 4 号脚本的格式一样）。
    arm_file：手臂在贴图上的位置（黑白 PNG，白 = 手臂）。网页试衣间用它：报童穿上后，衣服里的人台手臂改成布料色"""
    d = np.load(LIB / f"{met_id}.npz")
    arm = d["arm"] if "arm" in d else None             # 12-04 以前的缓存没有手臂
    R._paint(d["mask"], d["L"], colors, handwriting, front_file, arm)
    R._paint(d["mask"], d["Lb"], colors, handwriting, back_file, arm)
    if arm_file and arm is not None and arm.any():
        Image.fromarray(arm_map(d["mask"], arm)).save(arm_file)


def arm_map(mask, arm):
    """手臂位置图（黑白 PNG，给网页试衣间）：0 = 不是手臂；255 = 垂在身体旁边的手臂；128 = 搭在布料前面的手。
    先把认出的手臂往外扩 6 像素、往下延长自身高度的 30%（手掌在阴影里颜色深，认手臂时常漏掉）。
    分旁边 / 前面：同一横排里，手臂在布料（去掉手臂、再去掉细条残边）最左、最右之间 → 前面
    （挖掉正面后背面那里得补成布料，不然是窟窿）；在外面 → 旁边（正面、背面一起挖掉，整条手臂就没了）"""
    from scipy import ndimage as nd
    lab, _ = nd.label(arm)
    grown = nd.binary_dilation(arm, iterations=6)
    for sl in nd.find_objects(lab):
        y0, y1, x0, x1 = sl[0].start, sl[0].stop, sl[1].start, sl[1].stop
        grown[y1:y1 + int(0.3 * (y1 - y0)), max(0, x0 - 6):x1 + 6] = True
    grown &= mask
    body = nd.binary_opening(mask & ~grown, np.ones((9, 9)))
    out = np.zeros(mask.shape, np.uint8)
    for y in np.where(grown.any(1))[0]:
        xs = np.where(body[y])[0]
        row = grown[y]
        out[y, row] = 255
        if len(xs):
            inside = np.zeros_like(row)
            inside[xs.min():xs.max() + 1] = True
            out[y, row & inside] = 128
    return out


def main():
    LIB.mkdir(parents=True, exist_ok=True)
    rows = garments()
    todo = rows
    if ONLY_ID:
        todo = [g for g in rows if g["id"] == ONLY_ID]
    elif FIRST:
        todo = rows[:FIRST]
    todo = [g for g in todo if FORCE or not (LIB / f"{g['id']}.npz").exists()]
    print(f"衣服库 {len(rows)} 件，这次要做 {len(todo)} 件")
    if todo:
        from transformers import pipeline
        from ultralytics import SAM
        sam = SAM(str(C.M.SAM_WEIGHTS))
        depth_pipe = pipeline("depth-estimation", model=R.DEPTH_MODEL)
        for k, g in enumerate(todo):
            t = time.time()
            try:
                shape, a = build_one(g, sam, depth_pipe)
                print(f"  {k + 1}/{len(todo)}  {g['id']}  膨胀度 {float(g['bulge']):.2f}  网格 {shape}  手臂 {a:.1%}  {time.time() - t:.1f} 秒  {g['name']}")
            except Exception as e:                         # 个别照片抠图异常：记下来，不让整批停下
                print(f"  {k + 1}/{len(todo)}  {g['id']}  失败：{e}")
    # 索引：只列已经做好的衣服，按膨胀度排
    index = [dict(id=g["id"], name=g["name"], date=g["date"], bulge=float(g["bulge"]))
             for g in rows if (LIB / f"{g['id']}.npz").exists()]
    json.dump(index, open(LIB / "index.json", "w"), ensure_ascii=False, indent=1)
    print(f"索引：library/index.json 共 {len(index)} 件")


if __name__ == "__main__":
    main()
