"""
服装店小样本：从 Met 服装部抓 N 件公有领域的衣服 → CLIP 筛掉不合适的照片 → SAM 抠剪影 → 量膨胀度 → 拼图

运行：
    cd 6_News_Town
    python scripts/1_met_costume_sample.py          # 默认 30 件
    python scripts/1_met_costume_sample.py 3        # 先试 3 件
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

import csv, json, sys, time, urllib.parse, urllib.request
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

N = int(sys.argv[1]) if len(sys.argv) > 1 else 30
SEARCH = "https://collectionapi.metmuseum.org/public/collection/v1.1/search"
OBJECT = "https://collectionapi.metmuseum.org/public/collection/v1/objects/"
HEADERS = {"User-Agent": "student-course-project/1.0 (educational use)"}
GARMENT_WORDS = ("dress", "gown", "ensemble", "coat", "suit", "robe")   # 只要整件衣服，不要项链、帽子等配饰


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
def collect(n):
    cache = RAW / "search_ids.json"              # 搜索结果存下来，重复运行不再请求
    if cache.exists():
        ids = json.load(open(cache))
    else:
        ids = []
        for offset in range(0, 1000, 100):       # 前 1000 件够挑
            ids += get_json(f"{SEARCH}?q=dress&departmentId=8&hasImages=true&offset={offset}&limit=100")["objectIDs"]
            time.sleep(0.5)
        json.dump(ids, open(cache, "w"))
    rng = np.random.default_rng(0)
    rng.shuffle(ids)                             # 打乱，避免全是同一批入藏的衣服
    picked = []
    for oid in ids:
        o = met_object(oid)
        name = (o.get("objectName") or "").lower()
        if not (o.get("isPublicDomain") and o.get("primaryImageSmall")):
            continue
        if not any(w in name for w in GARMENT_WORDS):
            continue
        img = IMG_DIR / f"met_{oid}.jpg"
        if not img.exists():
            url = urllib.parse.quote(o["primaryImageSmall"], safe=":/")   # 有的文件名里有破折号等非英文字符
            req = urllib.request.Request(url, headers=HEADERS)
            img.write_bytes(urllib.request.urlopen(req, timeout=60).read())
        picked.append(o)
        print(f"  {len(picked):2d}/{n}  {o['objectName']:16s} {o['objectDate']}")
        if len(picked) >= n:
            break
    return picked




# ---------- 2. CLIP 筛照片：只要穿在人台上的正面照 ----------
VIEWS = {   # CLIP 会比较照片和每句话有多像，取最像的那句
    "front":  "a photo of a dress displayed on a mannequin, front view",
    "flat":   "a photo of a garment laid flat on a table",
    "side":   "a photo of a dress on a mannequin seen from the side",
    "two":    "a photo of two dresses on two mannequins",
}
VIEW_CN = {"front": "人台正面", "flat": "平铺", "side": "侧面", "two": "两件", "no_neck": "没有人台", "bad_mask": "抠图异常"}
BULGE_MAX = 1.5   # 裙摆比衣服还高一半，现实里不会有，说明 SAM 只抠到了一部分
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
    fig.suptitle("Met Costume Institute · 膨胀度（下摆最宽处 ÷ 剪影高度）从小到大；最后是 CLIP 剔除的照片   黄线 = 下摆最宽处", fontsize=9)
    fig.tight_layout()
    fig.savefig(file, dpi=130)


def main():
    from ultralytics import SAM

    print(f"1. 抓取 {N} 件公有领域服装")
    objs = collect(N)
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
            elif k["bulge"] > BULGE_MAX:
                r.update(keep=False, view="bad_mask", view_p=k["bulge"])
            elif k["neck"] > NECK_MAX:
                r.update(keep=False, view="no_neck", view_p=k["neck"])
            else:
                r.update(mask=m, **k)
        rows.append(r)
    kept = sorted([r for r in rows if r["keep"]], key=lambda r: r["bulge"])
    dropped = [r for r in rows if not r["keep"]]
    keys = ["id", "name", "date", "title", "view", "view_p", "keep", "bulge", "hem_w", "height", "neck"]
    with open(OUT / "costume_sample.csv", "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=keys)
        w.writeheader()
        for r in kept + dropped:
            w.writerow({k: r[k] for k in keys})
    contact_sheet(kept + dropped, OUT / "costume_sample.png")
    b = [r["bulge"] for r in kept]
    print(f"保留 {len(kept)} 件：膨胀度 {min(b):.2f} – {max(b):.2f}，中位数 {np.median(b):.2f}；"
          f"剔除 {len(dropped)} 件（" + "、".join(f"{VIEW_CN[v]} {sum(r['view'] == v for r in dropped)}"
                                       for v in VIEW_CN if any(r['view'] == v for r in dropped)) + "）")
    print("已保存 samples/costume_sample.png、samples/costume_sample.csv")


if __name__ == "__main__":
    main()
