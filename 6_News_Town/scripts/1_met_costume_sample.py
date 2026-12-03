"""
服装店小样本：从 Met 服装部抓 N 件公有领域的衣服 → CLIP 筛掉不合适的照片 → SAM 抠剪影 → 量膨胀度 → 拼图

运行：
    cd 6_News_Town
    python scripts/1_met_costume_sample.py          # 默认 30 件
    python scripts/1_met_costume_sample.py 3        # 先试 3 件
    python scripts/1_met_costume_sample.py 150      # 扩充：约 2/3 普通款（搜 dress）+ 约 1/3 夸张款（舞会礼服、裙撑、宫廷裙）
    python scripts/1_met_costume_sample.py 10 --query crinoline   # 只试一个搜索词，结果放 raw/met_costume/test_crinoline.*
结果：
    raw/met_costume/images/      下载的衣服图片（不上传）
    raw/met_costume/objects/     每件藏品的信息（Met 接口返回的原样 JSON，作缓存）
    samples/costume_sample.csv   每件衣服的膨胀度等数字
    samples/costume_sample.png   从最朴素到最夸张的拼图，最后是被剔除的照片

筛照片：CLIP 比较照片和 4 句描述（人台正面 / 平铺 / 侧面 / 两件），只保留最像"人台正面"的；
        再看剪影顶部有没有窄窄的人台脖子，没有的（平铺的衣服）也剔除。
膨胀度 = 下摆最宽处 ÷ 剪影高度
    人台站着拍，高度都差不多，所以只看裙摆有多宽：直筒裙约 0.3，大裙撑约 0.9。
    每一行只量包含中轴的那一段连续剪影，和裙子分开的手臂不算。
"""

import csv, json, re, sys, time, urllib.parse, urllib.request
from pathlib import Path

import numpy as np
from PIL import Image

HERE = Path(__file__).resolve().parent.parent          # 6_News_Town/
RAW = HERE / "raw" / "met_costume"
IMG_DIR, OBJ_DIR = RAW / "images", RAW / "objects"
OUT = HERE / "samples"
for d in (IMG_DIR, OBJ_DIR, OUT):
    d.mkdir(parents=True, exist_ok=True)
SAM_WEIGHTS = HERE.parent / "2_Data_Analysis" / "sam2.1_b.pt"   # 项目 2 下载过的 SAM 2.1

N = int(sys.argv[1]) if len(sys.argv) > 1 and sys.argv[1].isdigit() else 30
ONLY_QUERY = sys.argv[sys.argv.index("--query") + 1] if "--query" in sys.argv else None
FANCY = ("ball gown", "crinoline", "robe a la francaise", "court dress")   # 补"最夸张"那头：大裙撑、宽裙架
SEARCH = "https://collectionapi.metmuseum.org/public/collection/v1.1/search"
OBJECT = "https://collectionapi.metmuseum.org/public/collection/v1/objects/"
HEADERS = {"User-Agent": "student-course-project/1.0 (educational use)"}
GARMENT_WORDS = ("dress", "gown", "ensemble", "robe")   # 只要整件女装裙子：不要配饰；suit、coat 多是男装（带马裤，穿不到小人身上），12-03 去掉


def get_json(url, tries=4):
    """请求太密时 Met 会暂时拒绝（403），等一会儿再试"""
    for k in range(tries):
        try:
            req = urllib.request.Request(url, headers=HEADERS)
            return json.load(urllib.request.urlopen(req, timeout=30))
        except urllib.error.HTTPError as e:
            if e.code not in (403, 429) or k == tries - 1:
                raise
            time.sleep(5 * (k + 1))


def met_object(oid):
    f = OBJ_DIR / f"{oid}.json"
    if f.exists():
        return json.load(open(f))
    try:
        o = get_json(OBJECT + str(oid))
    except Exception as e:                       # 个别编号在接口里已经下架（404），记下来跳过
        o = {"objectID": oid, "error": str(e)}
    json.dump(o, open(f, "w"))
    time.sleep(0.2)
    return o


# ---------- 1. 抓取 ----------
def search_ids(q, most=1000):
    """服装部（departmentId=8）里搜 q，有图的编号；存下来，重复运行不再请求"""
    cache = RAW / ("search_ids.json" if q == "dress" else f"search_ids_{q.replace(' ', '_')}.json")
    if cache.exists():
        return json.load(open(cache))
    ids = []
    for offset in range(0, most, 100):           # 前 1000 件够挑
        got = get_json(f"{SEARCH}?q={urllib.parse.quote(q)}&departmentId=8&hasImages=true&offset={offset}&limit=100")
        ids += got.get("objectIDs") or []
        if offset + 100 >= (got.get("total") or 0):
            break
        time.sleep(0.5)
    json.dump(ids, open(cache, "w"))
    return ids


def collect(n, queries=("dress",), skip=()):
    """几个搜索词轮流挑，共 n 件整件衣服；skip 里的编号不要（前面已经挑过）"""
    pools = []
    for q in queries:
        ids = list(search_ids(q))
        np.random.default_rng(0).shuffle(ids)    # 打乱，避免全是同一批入藏的衣服
        pools.append(iter(ids))
    seen = set(skip)
    picked = []
    while len(picked) < n and pools:
        for pool in list(pools):
            oid = next((i for i in pool if i not in seen), None)
            if oid is None:
                pools.remove(pool)
                continue
            seen.add(oid)
            o = _take(oid)
            if o:
                picked.append(o)
                print(f"  {len(picked):3d}/{n}  {o['objectName'][:24]:24s} {o['objectDate']}")
            if len(picked) >= n:
                break
    return picked


def _take(oid):
    """整件衣服、公有领域、有图 → 下载图片，返回藏品信息；否则 None"""
    o = met_object(oid)
    name = (o.get("objectName") or "").lower()
    if not (o.get("isPublicDomain") and o.get("primaryImageSmall")):
        return None
    if not any(re.search(rf"\b{w}\b", name) for w in GARMENT_WORDS):   # 整词：petticoat（衬裙）不算 coat
        return None
    img = IMG_DIR / f"met_{oid}.jpg"
    if not img.exists():
        url = urllib.parse.quote(o["primaryImageSmall"], safe=":/")   # 有的文件名里有破折号等非英文字符
        req = urllib.request.Request(url, headers=HEADERS)
        img.write_bytes(urllib.request.urlopen(req, timeout=60).read())
        time.sleep(0.3)
    return o


# ---------- 2. CLIP 筛照片：只要穿在人台上的正面照 ----------
VIEWS = {   # CLIP 会比较照片和每句话有多像，取最像的那句
    "front":  "a photo of a dress displayed on a mannequin, front view",
    "flat":   "a photo of a garment laid flat on a table",
    "side":   "a photo of a dress on a mannequin seen from the side",
    "two":    "a photo of two dresses on two mannequins",
}
VIEW_CN = {"front": "人台正面", "flat": "平铺", "side": "侧面", "two": "两件", "no_neck": "没有人台", "bad_mask": "抠图异常"}
BULGE_MAX = 1.5   # 裙摆比衣服还高一半，现实里不会有，说明 SAM 只抠到了一部分
BULGE_MIN = 0.2   # 比最窄的直筒裙（约 0.3）还窄很多：深色衣服上 SAM 只抠到中间一条（12-03 实测 0.11）
NECK_MAX = 0.15   # 剪影最上面 6% 的总宽度 ÷ 高度，超过就当作没有人台（平铺）


def clip_views(paths):
    import torch
    from transformers import CLIPModel, CLIPProcessor
    src = HERE.parent / "2_Data_Analysis" / "workshop2_data" / "checkpoints" / "clip-vit-base-patch32"  # 项目 2 下载过的 CLIP
    model, proc = CLIPModel.from_pretrained(src).eval(), CLIPProcessor.from_pretrained(src)
    out = []
    with torch.no_grad():
        for p in paths:
            x = proc(text=list(VIEWS.values()), images=Image.open(p).convert("RGB"), return_tensors="pt", padding=True)
            prob = model(**x).logits_per_image.softmax(-1)[0].numpy()
            out.append((list(VIEWS)[int(prob.argmax())], float(prob.max())))
    return out


# ---------- 3. SAM 抠剪影 ----------
def silhouette(sam, path):
    im = Image.open(path).convert("RGB")
    W, H = im.size
    # 正点：画面中间偏下（衣服的身体部分）；负点：左上、右上角（灰色背景）
    pts = [[W / 2, H * 0.55], [W * 0.03, H * 0.03], [W * 0.97, H * 0.03]]
    r = sam(str(path), points=[pts], labels=[[1, 0, 0]], verbose=False)[0]
    masks = r.masks.data.cpu().numpy().astype(bool)
    return masks[0] if len(masks) else np.zeros((H, W), bool)


# ---------- 4. 量膨胀度 = 下摆最宽处 ÷ 剪影高度 ----------
def measure(m):
    from scipy.ndimage import binary_fill_holes, median_filter
    m = binary_fill_holes(m)                               # 补上剪影里的小洞（花纹、蕾丝处 SAM 会漏掉）
    rows = np.where(m.any(1))[0]
    if len(rows) < 20:
        return None
    top, bottom = rows[0], rows[-1]
    h = bottom - top
    cx = int(np.median(np.where(m)[1]))                    # 剪影的中轴（所有像素横坐标的中位数）
    width = np.zeros(m.shape[0], int)
    for y in rows:
        # 只量包含中轴的那一段连续剪影：和裙子分开的手臂不算进宽度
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
    width = median_filter(width, size=max(3, int(0.03 * h) | 1))   # 上下 3% 高度内取中位数，去掉单行的毛刺
    # 有没有人台：穿在人台上时，剪影最上面是窄窄的脖子；平铺的衣服最上面直接是肩膀，很宽
    # 用最上面 6% 高度里剪影的总宽（不只中轴那段：平铺衣服顶部正中是领口的空缺）
    top_rows = m[top:int(top + 0.06 * h) + 1]
    xs = np.where(top_rows.any(0))[0]
    neck = round(float(xs[-1] - xs[0] + 1) / h, 3)
    low = np.arange(int(top + 0.5 * h), int(top + 0.97 * h))      # 只看下半身：裙摆
    if width[low].max() == 0:
        return None
    hem_y = low[np.argmax(width[low])]
    return dict(hem_y=int(hem_y), hem_w=int(width[hem_y]), height=int(h), neck=neck,
                bulge=round(width[hem_y] / h, 3))


# ---------- 5. 拼图 ----------
def contact_sheet(rows, file):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    plt.rcParams["font.sans-serif"] = ["PingFang SC", "Heiti SC", "Arial Unicode MS"]
    cols = 6
    n_rows = int(np.ceil(len(rows) / cols))
    fig, axes = plt.subplots(n_rows, cols, figsize=(cols * 2.2, n_rows * 3.2))
    for ax in np.ravel(axes):
        ax.axis("off")
    for ax, r in zip(np.ravel(axes), rows):
        ax.imshow(np.asarray(Image.open(r["path"]).convert("RGB")))
        if r["keep"]:
            ax.contour(r["mask"], levels=[0.5], colors="red", linewidths=0.8)
            ax.axhline(r["hem_y"], color="yellow", lw=0.9)        # 下摆最宽处
            ax.set_title(f"{r['bulge']:.2f}\n{r['name'][:14]} · {r['date'][:10]}", fontsize=7)
        else:
            why = {"no_neck": f"顶部宽 {r['view_p']:.2f}", "bad_mask": f"膨胀度 {r['view_p']:.2f}"}.get(r["view"], f"CLIP {r['view_p']:.0%}")
            ax.set_title(f"剔除：{VIEW_CN[r['view']]}（{why}）\n{r['date'][:10]}", fontsize=7, color="crimson")
    fig.suptitle("Met Costume Institute · 膨胀度（下摆最宽处 ÷ 剪影高度）从小到大；最后是 CLIP 剔除的照片   黄线 = 下摆最宽处", fontsize=9,
                 y=1 - 0.15 / fig.get_figheight())         # 拼图很长时标题贴着最上面，不压住第一排
    fig.tight_layout(rect=(0, 0, 1, 1 - 0.45 / fig.get_figheight()))
    fig.savefig(file, dpi=70)                  # 150 件的拼图很长，dpi 130 有 17 MB；70 约 5 MB


def main():
    from ultralytics import SAM

    print(f"1. 抓取 {N} 件公有领域服装")
    if ONLY_QUERY:                               # 只试一个搜索词：结果放 raw/，不动正式的 samples/
        objs, out_csv, out_png = collect(N, (ONLY_QUERY,)), RAW / f"test_{ONLY_QUERY.replace(' ', '_')}.csv", \
            RAW / f"test_{ONLY_QUERY.replace(' ', '_')}.png"
    else:                                        # 约 2/3 普通款 + 1/3 夸张款；原来的 30 件仍在普通款的最前面
        plain = collect(N - N // 3, ("dress",))
        objs = plain + collect(N // 3, FANCY, skip={o["objectID"] for o in plain})
        out_csv, out_png = OUT / "costume_sample.csv", OUT / "costume_sample.png"
    paths = [IMG_DIR / f"met_{o['objectID']}.jpg" for o in objs]
    print("2. CLIP 筛照片")
    views = clip_views(paths)
    print("3–4. SAM 抠剪影、量膨胀度")
    sam = SAM(str(SAM_WEIGHTS))
    rows = []
    for o, path, (view, p) in zip(objs, paths, views):
        r = dict(id=o["objectID"], name=o["objectName"], date=o["objectDate"], title=o["title"],
                 path=path, view=view, view_p=p, keep=view == "front", bulge="", hem_w="", height="", neck="")
        if r["keep"]:
            m = silhouette(sam, path)
            k = measure(m)
            if k is None:
                print(f"  抠图失败：{o['objectID']}")
                r["keep"] = False
            elif k["bulge"] > BULGE_MAX or k["bulge"] < BULGE_MIN:
                r.update(keep=False, view="bad_mask", view_p=k["bulge"])
            elif k["neck"] > NECK_MAX:
                r.update(keep=False, view="no_neck", view_p=k["neck"])
            else:
                r.update(mask=m, **k)
        rows.append(r)
    kept = sorted([r for r in rows if r["keep"]], key=lambda r: r["bulge"])
    dropped = [r for r in rows if not r["keep"]]
    keys = ["id", "name", "date", "title", "view", "view_p", "keep", "bulge", "hem_w", "height", "neck"]
    with open(out_csv, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=keys)
        w.writeheader()
        for r in kept + dropped:
            w.writerow({k: r[k] for k in keys})
    contact_sheet(kept + dropped, out_png)
    b = [r["bulge"] for r in kept]
    print(f"保留 {len(kept)} 件：膨胀度 {min(b):.2f} – {max(b):.2f}，中位数 {np.median(b):.2f}；"
          f"剔除 {len(dropped)} 件（" + "、".join(f"{VIEW_CN[v]} {sum(r['view'] == v for r in dropped)}"
                                       for v in VIEW_CN if any(r['view'] == v for r in dropped)) + "）")
    print(f"已保存 {out_png.relative_to(HERE)}、{out_csv.relative_to(HERE)}")


if __name__ == "__main__":
    main()
