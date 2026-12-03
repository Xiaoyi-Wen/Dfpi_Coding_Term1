"""
Blender 厨房 · 文字汉堡
================================================
server.py 通过 MCP 把这段代码 + 一份菜谱交给 Blender 执行（也可以手动 Run Script 测试）。

菜谱（server.py 生成）：
  patties：每块肉饼 = 一组“讲同一件事”的新闻
      members     这块肉饼里的新闻（1 条 = 单层；2 条 = 双层……）
      lean_words  实体词及出现次数（人名、公司、金额、数字……）→ 深红色 3D 字
      fat_words   模糊与强化词及出现次数（could、reportedly、groundbreaking……）→ 浅色 3D 字
      lean_share  实体占比 → 决定两种字的数量比例，也决定肉饼芯的颜色
  wrapper_images：这些新闻的首页图 → 拼成垫在汉堡下面的包装纸

形态规则：
  - 肉饼由这些新闻里的词压成：顶面铺满平放的字，侧面一圈立着的字，中间是肉饼芯
  - 肉饼芯的颜色 = 这篇新闻的实体占比在全部新闻里的排名：越靠前越深褐，越靠后越浅粉
  - 字越大 = 这个词在文章里出现越多
  - 融合肉饼：每条新闻占一层，层与层之间有一道深色接缝
  - 每块肉饼从高处掉下来（关键帧动画，会导出进 glb）

只用 bpy.data / bmesh 建模；渲染和导出 glb 用 bpy.ops 并做兜底（MCP 执行时可能没有窗口上下文）。
"""

import bpy, bmesh, json, math, random, time
from pathlib import Path
import numpy as np

SCENE_NAME = "News Kitchen"
LEAN = (0.62, 0.07, 0.05)          # 实体词：鲜红
FAT = (1.00, 0.94, 0.88)           # 模糊与强化词：奶白
CORE_DARK = (0.27, 0.13, 0.07)     # 肉饼芯：实体占比排名靠前 → 深褐
CORE_PALE = (0.86, 0.66, 0.58)     #         实体占比排名靠后 → 浅粉
BUN = (0.86, 0.52, 0.20)
SEAM = (0.18, 0.06, 0.04)          # 融合肉饼的接缝
R = 1.25                           # 肉饼半径
LAYER_H = 0.34                     # 每条新闻一层的厚度
WORDS_TOP, WORDS_SIDE = 24, 48     # 每层：顶面 / 侧面放多少个字（顶面会被上一层挡住，所以侧面多放）
FPS, DROP = 24, 10


# ---------------- 通用 ----------------
def lin(c):
    return tuple(x ** 2.2 for x in c)

def lerp(a, b, t):
    return tuple(x + (y - x) * t for x, y in zip(a, b))

def fresh_scene():
    old = bpy.data.scenes.get(SCENE_NAME)
    if old:
        for ob in list(old.objects):
            bpy.data.objects.remove(ob, do_unlink=True)
        bpy.data.scenes.remove(old)
    for block in (bpy.data.meshes, bpy.data.curves, bpy.data.materials, bpy.data.images,
                  bpy.data.cameras, bpy.data.lights, bpy.data.worlds):
        for b in list(block):
            if b.users == 0:
                block.remove(b)
    scn = bpy.data.scenes.new(SCENE_NAME)
    wm = bpy.context.window_manager
    if wm and wm.windows:
        wm.windows[0].scene = scn
    world = bpy.data.worlds.new("KitchenWorld"); world.use_nodes = True
    bg = world.node_tree.nodes["Background"]
    bg.inputs["Color"].default_value = (*lin((0.97, 0.92, 0.82)), 1); bg.inputs["Strength"].default_value = 0.9
    scn.world = world
    return scn

def material(name, color, image=None, rough=0.6):
    m = bpy.data.materials.new(name); m.use_nodes = True
    bsdf = m.node_tree.nodes["Principled BSDF"]
    bsdf.inputs["Roughness"].default_value = rough
    if image is None:
        bsdf.inputs["Base Color"].default_value = (*lin(color), 1)
    else:
        tex = m.node_tree.nodes.new("ShaderNodeTexImage"); tex.image = image
        m.node_tree.links.new(tex.outputs["Color"], bsdf.inputs["Base Color"])
    return m

def link_mesh(scn, name, bm, mat, smooth=True):
    me = bpy.data.meshes.new(name); bm.to_mesh(me); bm.free()
    if smooth:
        for p in me.polygons:
            p.use_smooth = True
    me.materials.append(mat)
    ob = bpy.data.objects.new(name, me); scn.collection.objects.link(ob)
    return ob

def cylinder(r, h, segs=48):
    bm = bmesh.new(); bm.loops.layers.uv.verify()
    bmesh.ops.create_cone(bm, cap_ends=True, segments=segs, radius1=r, radius2=r, depth=h, calc_uvs=True)
    return bm

def dome(r, squash):
    bm = bmesh.new(); bm.loops.layers.uv.verify()
    bmesh.ops.create_uvsphere(bm, u_segments=48, v_segments=24, radius=r, calc_uvs=True)
    bmesh.ops.delete(bm, geom=[v for v in bm.verts if v.co.z < -1e-4], context="VERTS")
    for v in bm.verts:
        v.co.z *= squash
    return bm

def drop(ob, start_frame, height=8.0):
    z = ob.location.z
    for f, dz in ((start_frame, height), (start_frame + DROP, 0), (start_frame + DROP + 3, .15), (start_frame + DROP + 6, 0)):
        ob.location.z = z + dz; ob.keyframe_insert("location", index=2, frame=f)


# ---------------- 3D 文字 ----------------
def word_mesh(scn, text, size, mat):
    """生成一个 3D 文字，并转换成网格（glb 里只能放网格）"""
    cu = bpy.data.curves.new("w", "FONT")
    cu.body = text; cu.size = size; cu.extrude = size * 0.12
    cu.align_x = "CENTER"; cu.align_y = "CENTER"
    tmp = bpy.data.objects.new("tmp_word", cu); scn.collection.objects.link(tmp)
    dg = scn.view_layers[0].depsgraph; dg.update()
    me = bpy.data.meshes.new_from_object(tmp.evaluated_get(dg))
    bpy.data.objects.remove(tmp, do_unlink=True); bpy.data.curves.remove(cu)
    me.materials.append(mat)
    ob = bpy.data.objects.new(text, me); scn.collection.objects.link(ob)
    return ob, me.dimensions if hasattr(me, "dimensions") else None

def pick_words(lean_words, fat_words, lean_share, n):
    """按实体占比抽 n 个词（实体词 + 模糊与强化词）；出现越多的词越容易被抽到、字也越大"""
    n_fat = round(n * (1 - lean_share)) if fat_words else 0
    out = []
    for words, k, kind in ((lean_words, n - n_fat, "lean"), (fat_words, n_fat, "fat")):
        if not words or k <= 0:
            continue
        ws = [w for w, _ in words]; cs = np.array([c for _, c in words], dtype=float)
        p = cs / cs.sum()
        for i in np.random.choice(len(ws), size=k, replace=True, p=p):
            out.append((ws[i], kind, cs[i] / cs.max()))
    random.shuffle(out)
    return out


# ---------------- 一层肉 ----------------
def patty_layer(scn, z0, member_words, mats, tag):
    """在 z0..z0+LAYER_H 之间做一层：肉饼芯 + 顶面平放的字 + 侧面立着的字。返回这一层的所有物体"""
    lean_words, fat_words, share, rank = member_words
    core_col = lerp(CORE_PALE, CORE_DARK, rank)
    core = link_mesh(scn, f"{tag}_core", cylinder(R * 0.93, LAYER_H * 0.82), material(f"{tag}_core", core_col, rough=.8))
    core.location.z = z0 + LAYER_H / 2
    objs = [core]
    # 顶面：字平放，随机位置和方向
    for k, (w, kind, weight) in enumerate(pick_words(lean_words, fat_words, share, WORDS_TOP)):
        size = 0.10 + 0.16 * weight
        ob, _ = word_mesh(scn, w, size, mats[kind])
        rr = R * 0.8 * math.sqrt(random.random()); a = random.uniform(0, math.tau)
        ob.location = (rr * math.cos(a), rr * math.sin(a), z0 + LAYER_H * 0.82 + random.uniform(-.01, .03))
        ob.rotation_euler = (random.uniform(-.15, .15), random.uniform(-.15, .15), random.uniform(0, math.tau))
        objs.append(ob)
    # 侧面：字立起来朝外，绕一圈
    half = WORDS_SIDE // 2
    for k, (w, kind, weight) in enumerate(pick_words(lean_words, fat_words, share, WORDS_SIDE)):
        size = 0.09 + 0.08 * weight
        ob, _ = word_mesh(scn, w, size, mats[kind])
        ring = k // half                                             # 上下两圈错开
        a = (k % half + ring * 0.5) / half * math.tau + random.uniform(-.05, .05)
        zz = z0 + (0.10 if ring == 0 else 0.24) * LAYER_H / 0.34 + random.uniform(-.015, .015)
        ob.location = ((R * 0.95) * math.cos(a), (R * 0.95) * math.sin(a), zz)
        ob.rotation_euler = (math.pi / 2, random.uniform(-.2, .2), a + math.pi / 2)
        objs.append(ob)
    return objs


def patty(scn, p, z0, k, mats):
    """一块肉饼（可能由几条新闻融合）。所有零件挂在一个空物体下面，方便一起做掉落动画"""
    root = bpy.data.objects.new(f"patty_{k}", None); scn.collection.objects.link(root)
    root.location.z = 0
    n = len(p["members"])
    for j, m in enumerate(p["members"]):
        zj = z0 + j * (LAYER_H + 0.03)
        for ob in patty_layer(scn, zj, (m["lean_words"], m["fat_words"], m["lean_share"], m.get("lean_rank", .5)), mats, f"p{k}_{j}"):
            ob.parent = root
        if j > 0:                                                         # 融合肉饼：层间接缝
            seam = link_mesh(scn, f"p{k}_seam{j}", cylinder(R * 0.96, 0.03), mats["seam"])
            seam.location.z = zj - 0.015; seam.parent = root
    return root, n * LAYER_H + (n - 1) * 0.03


# ---------------- 包装纸 ----------------
def wrapper_texture(paths, out_path, size=1536):
    """把几张首页图排成网格，印在一张米色的纸上"""
    paper = np.ones((size, size, 4), dtype=np.float32); paper[..., :3] = (0.95, 0.92, 0.85)
    paths = [p for p in paths if p and Path(p).exists()][:9]
    if paths:
        cols = math.ceil(math.sqrt(len(paths))); rows = math.ceil(len(paths) / cols)
        margin, gap = int(size * 0.08), int(size * 0.025)
        cw = (size - 2 * margin - (cols - 1) * gap) // cols
        ch = (size - 2 * margin - (rows - 1) * gap) // rows
        for i, path in enumerate(paths):
            img = bpy.data.images.load(str(path), check_existing=True)
            w, h = img.size
            px = np.empty(w * h * 4, dtype=np.float32); img.pixels.foreach_get(px); px = px.reshape(h, w, 4)
            s = max(cw / w, ch / h)                                     # 等比缩放后居中裁切（最近邻采样，够用）
            ys = np.clip(((np.arange(ch) - ch / 2) / s + h / 2).astype(int), 0, h - 1)
            xs = np.clip(((np.arange(cw) - cw / 2) / s + w / 2).astype(int), 0, w - 1)
            tile = px[ys][:, xs]
            r, c = divmod(i, cols)
            y0 = size - margin - (r + 1) * ch - r * gap                 # Blender 图片的原点在左下角
            x0 = margin + c * (cw + gap)
            paper[y0:y0 + ch, x0:x0 + cw] = tile * 0.92 + 0.08          # 像印在纸上一样略微发白
    out = bpy.data.images.new(Path(out_path).stem, size, size)
    out.pixels.foreach_set(paper.ravel()); out.filepath_raw = str(out_path); out.file_format = "PNG"; out.save()
    return out

def wrapper(scn, paths, out_path):
    """一张 6×6 的纸，中间平、四边微微卷起、表面有褶皱"""
    bm = bmesh.new(); uv = bm.loops.layers.uv.verify()
    bmesh.ops.create_grid(bm, x_segments=60, y_segments=60, size=3.0, calc_uvs=True)
    for v in bm.verts:
        x, y = v.co.x, v.co.y; e = max(abs(x), abs(y)) / 3.0
        v.co.z = 0.35 * max(0, e - 0.7) ** 2 * 10 + 0.015 * math.sin(x * 7 + y * 3) + 0.01 * math.sin(y * 11)
    img = wrapper_texture(paths, out_path)
    ob = link_mesh(scn, "wrapper", bm, material("wrapper", (1, 1, 1), img, rough=.9))
    ob.rotation_euler.z = math.radians(12)
    return ob


# ---------------- 场景 ----------------
def stage(scn, total_h):
    sun = bpy.data.objects.new("sun", bpy.data.lights.new("sun", "SUN")); sun.data.energy = 3.2
    sun.rotation_euler = (math.radians(48), 0, math.radians(30)); scn.collection.objects.link(sun)
    fill = bpy.data.objects.new("fill", bpy.data.lights.new("fill", "AREA")); fill.data.energy = 500; fill.data.size = 6
    fill.location = (-5, -4, 5); scn.collection.objects.link(fill)
    target = bpy.data.objects.new("look_at", None); target.location = (0, 0, total_h * .42)
    scn.collection.objects.link(target)
    d = max(8.0, total_h * 2.2)
    cam = bpy.data.objects.new("camera", bpy.data.cameras.new("camera")); cam.data.lens = 50
    cam.location = (d * .6, -d * .8, total_h * .6 + 2.8); scn.collection.objects.link(cam)
    cam.constraints.new("TRACK_TO").target = target
    scn.camera = cam

def run_op(fn):
    try:
        return fn()
    except RuntimeError:
        with bpy.context.temp_override(window=bpy.context.window_manager.windows[0]):
            return fn()


# ---------------- 主函数 ----------------
def cook(recipe, images_dir, out_dir, stamp="dish", render=True):
    t0 = time.time()
    random.seed(stamp); np.random.seed(abs(hash(stamp)) % 2**32)
    out_dir = Path(out_dir); out_dir.mkdir(parents=True, exist_ok=True)
    scn = fresh_scene()
    mats = {"lean": material("lean", LEAN, rough=.35), "fat": material("fat", FAT, rough=.3),
            "seam": material("seam", SEAM, rough=.9)}
    bun = material("bun", BUN, rough=.5)

    # 包装纸（垫在最底下）
    paths = [Path(images_dir) / m["image_file"] for p in recipe["patties"] for m in p["members"] if m.get("image_file")]
    wrapper(scn, paths, out_dir / f"{stamp}_wrapper.png")

    # 下层面包
    bottom = link_mesh(scn, "bun_bottom", cylinder(1.35, .45), bun); bottom.location.z = .25
    drop(bottom, 1)
    z = .5
    for k, p in enumerate(recipe["patties"]):                         # 肉饼：从下往上叠
        root, h = patty(scn, p, z, k, mats)
        drop(root, 1 + (k + 1) * 6)
        z += h + .04
    top = link_mesh(scn, "bun_top", dome(1.38, .62), bun); top.location.z = z
    sesame = material("sesame", (1, .95, .8))
    for j in range(30):
        th, ph = random.uniform(0, math.tau), random.uniform(.15, 1.25)
        s = link_mesh(scn, f"sesame_{j}", dome(.05, 1.0), sesame)
        s.location = (math.sin(ph) * math.cos(th) * 1.36, math.sin(ph) * math.sin(th) * 1.36, math.cos(ph) * .85)
        s.parent = top
    drop(top, 1 + (len(recipe["patties"]) + 1) * 6)
    total_h = z + .86

    stage(scn, total_h)
    scn.render.fps = FPS
    scn.frame_start, scn.frame_end = 1, 1 + (len(recipe["patties"]) + 1) * 6 + DROP + 8
    scn.frame_set(scn.frame_end)
    engines = [e.identifier for e in bpy.types.RenderSettings.bl_rna.properties["engine"].enum_items]
    scn.render.engine = next((e for e in engines if "EEVEE" in e), "CYCLES")
    scn.render.resolution_x = scn.render.resolution_y = 1000
    scn.render.image_settings.file_format = "PNG"

    out = {"status": "ok", "scene": scn.name, "patties": len(recipe["patties"]),
           "objects": len(scn.objects), "height": round(total_h, 2)}
    glb = out_dir / f"{stamp}.glb"
    def export():
        with bpy.context.temp_override(scene=scn):
            bpy.ops.export_scene.gltf(filepath=str(glb), export_format="GLB", use_active_scene=True,
                                      export_animations=True, export_cameras=False, export_lights=False)
    run_op(export); out["glb"] = glb.name
    if render:
        png = out_dir / f"{stamp}.png"; scn.render.filepath = str(png)
        try:
            run_op(lambda: bpy.ops.render.render(write_still=True, scene=scn.name)); out["png"] = png.name
        except Exception as e:
            out["render_error"] = repr(e)
    out["seconds"] = round(time.time() - t0, 1)
    return out


def _script_dir(name):
    """找到本脚本所在的文件夹：优先 __file__，否则从 Blender 文本编辑器里打开的同名文件推出来。"""
    f = globals().get("__file__")
    if f and Path(f).is_file():
        return Path(f).resolve().parent
    for t in bpy.data.texts:
        if t.filepath and Path(bpy.path.abspath(t.filepath)).name == name:
            return Path(bpy.path.abspath(t.filepath)).resolve().parent
    raise RuntimeError(f"找不到 {name} 所在的文件夹：请在 Blender → Scripting 里用 Open 打开磁盘上的 {name} 再运行")


if "MCP_CALL" not in globals():                                      # 手动 Run Script 测试
    here = _script_dir("blender_cook.py")
    print(cook(json.loads((here / "recipe.json").read_text()), here / "data" / "images", here / "blender_out"))
