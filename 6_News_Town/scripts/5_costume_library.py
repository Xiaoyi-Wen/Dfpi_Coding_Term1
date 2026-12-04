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
    S = R.STEP
    np.savez_compressed(LIB / f"{g['id']}.npz",
                        z=r["z"][::S, ::S].astype(np.float32), zb=r["zb"][::S, ::S].astype(np.float32),
                        mask_grid=r["mask"][::S, ::S], px=r["px"] * S,
                        mask=r["mask"], L=L.astype(np.float32), Lb=Lb.astype(np.float32))
    return r["z"][::S, ::S].shape


def paint(met_id, colors, handwriting, front_file, back_file, grid_file):
    """进店时用：读缓存 → 按新闻上色 + 笔迹印花，写出正 / 背面贴图和给 Blender 的高度网格（和 4 号脚本的格式一样）"""
    d = np.load(LIB / f"{met_id}.npz")
    R._paint(d["mask"], d["L"], colors, handwriting, front_file)
    R._paint(d["mask"], d["Lb"], colors, handwriting, back_file)
    np.savez_compressed(grid_file, z=d["z"], zb=d["zb"], mask=d["mask_grid"], px=d["px"])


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
                shape = build_one(g, sam, depth_pipe)
                print(f"  {k + 1}/{len(todo)}  {g['id']}  膨胀度 {float(g['bulge']):.2f}  网格 {shape}  {time.time() - t:.1f} 秒  {g['name']}")
            except Exception as e:                         # 个别照片抠图异常：记下来，不让整批停下
                print(f"  {k + 1}/{len(todo)}  {g['id']}  失败：{e}")
    # 索引：只列已经做好的衣服，按膨胀度排
    index = [dict(id=g["id"], name=g["name"], date=g["date"], bulge=float(g["bulge"]))
             for g in rows if (LIB / f"{g['id']}.npz").exists()]
    json.dump(index, open(LIB / "index.json", "w"), ensure_ascii=False, indent=1)
    print(f"索引：library/index.json 共 {len(index)} 件")


if __name__ == "__main__":
    main()
