"""
Blender 厨房 · 话题汉堡（T2 测试版）
================================================
一个汉堡 = 一段时间内的新闻。每一层食材 = 一个话题。

配方（recipe，由 make_recipes / 以后的 server.py 生成）：
  label        这段时间的名字，例如 "Week of 14 Sep 2026"
  layers       每一层：
      topic     话题名（印在这一层的侧面）
      group     话题组 → 决定食材种类
                  money → 肉饼   products → 生菜   infrastructure → 芝士
                  risk  → 番茄   people   → 洋葱圈
      count     这段时间这个话题有几篇新闻            → 厚度（成正比）
      ratio     这个话题的占比 ÷ 7 周平均占比          → 宽度（多的往外伸，少的缩进去）
      keywords  这个话题里出现最多的具体词（公司、人名…）→ 不印在汉堡上，存进 glb，由网页显示

面包只是容器，不对应数据。所有汉堡用同一个机位和同一个比例尺，才能互相比较。

运行方式：
  1) 手动：Blender → Scripting → 打开本文件 → Run Script
     会读取 3_News_Kitchen/test/ 里所有 recipe_*.json，每个生成一张 png 和一个 glb，存到 blender_out/
  2) 以后由 server.py 通过 MCP 调用 cook()
"""

import bpy, bmesh, json, math, random, time
from mathutils import Vector, noise
from pathlib import Path

SCENE_NAME = "News Kitchen"

# ---------------- 映射参数（想更夸张 / 更收敛就改这里）----------------
R = 1.25               # 标准半径：ratio = 1 的食材就是这么宽
H_PER_ARTICLE = 0.042  # 每篇新闻对应的厚度
WIDTH_POWER = 0.85     # 宽度 = R × ratio^0.85
WIDTH_MIN, WIDTH_MAX = 0.6, 1.8   # 宽度截断在 0.6R ~ 1.8R
GAP = 0.035            # 层与层之间的缝
BUN_R = 1.45
REF_H = 6.5            # 机位按这个高度固定，保证不同汉堡同一比例尺
FPS, DROP = 24, 10
PATTY_UNIT = 0.30       # 一块肉饼的标准厚度：这一层更厚时，叠成几块肉饼
TOMATO_UNIT = 0.17
LETTUCE_UNIT = 0.15
CHEESE_UNIT = 0.10
ONION_UNIT = 0.16      # 一片番茄的标准厚度：这一层更厚时，叠成几片

STYLE = {  # 食材种类：颜色、粗糙度、侧面文字颜色
    "money":          dict(shape="patty",   color=(0.33, 0.17, 0.09), rough=.85, text=(1.00, 0.93, 0.82)),
    "products":       dict(shape="lettuce", color=(0.40, 0.68, 0.20), rough=.55, text=(0.10, 0.25, 0.05)),
    "infrastructure": dict(shape="cheese",  color=(0.99, 0.74, 0.14), rough=.40, text=(0.45, 0.22, 0.02)),
    "risk":           dict(shape="tomato",  color=(0.60, 0.04, 0.04), rough=.25, text=(1.00, 0.95, 0.90)),
    "people":         dict(shape="onion",   color=(0.50, 0.10, 0.36), rough=.30, text=(1.00, 0.95, 1.00)),
}
BUN = (0.86, 0.52, 0.20)


def layer_size(layer):
    """数据 → 尺寸：返回（半径，厚度）"""
    h = layer["count"] * H_PER_ARTICLE
    w = min(WIDTH_MAX, max(WIDTH_MIN, layer["ratio"] ** WIDTH_POWER))
    return R * w, h


# ---------------- 通用 ----------------
def lin(c):
    return tuple(x ** 2.2 for x in c)

def fresh_scene():
    old = bpy.data.scenes.get(SCENE_NAME)
    scn = bpy.data.scenes.new(SCENE_NAME + "_new")
    wm = bpy.context.window_manager
    if wm and wm.windows:
        wm.windows[0].scene = scn
    if old:
        for ob in list(old.objects):
            bpy.data.objects.remove(ob, do_unlink=True)
        bpy.data.scenes.remove(old)
    scn.name = SCENE_NAME
    for block in (bpy.data.meshes, bpy.data.curves, bpy.data.materials, bpy.data.images,
                  bpy.data.cameras, bpy.data.lights, bpy.data.worlds):
        for b in list(block):
            if b.users == 0:
                block.remove(b)
    world = bpy.data.worlds.new("KitchenWorld"); world.use_nodes = True
    bg = world.node_tree.nodes["Background"]
    bg.inputs["Color"].default_value = (*lin((0.97, 0.92, 0.82)), 1); bg.inputs["Strength"].default_value = 0.9
    scn.world = world
    return scn

def material(name, color, rough=0.6):
    m = bpy.data.materials.new(name); m.use_nodes = True
    bsdf = m.node_tree.nodes["Principled BSDF"]
    bsdf.inputs["Roughness"].default_value = rough
    bsdf.inputs["Base Color"].default_value = (*lin(color), 1)
    return m

def link_mesh(scn, name, bm, mat, smooth="side"):
    """smooth='side'：只有侧面做平滑着色，顶面和底面保持平的（否则边缘会有奇怪的阴影）"""
    bm.normal_update()
    me = bpy.data.meshes.new(name); bm.to_mesh(me); bm.free()
    for p in me.polygons:
        p.use_smooth = (smooth == "all") or (smooth == "side" and abs(p.normal.z) < 0.5)
    me.materials.append(mat)
    ob = bpy.data.objects.new(name, me); scn.collection.objects.link(ob)
    return ob

def drop(ob, start_frame, height=9.0):
    z = ob.location.z
    for f, dz in ((start_frame, height), (start_frame + DROP, 0), (start_frame + DROP + 3, .12), (start_frame + DROP + 6, 0)):
        ob.location.z = z + dz; ob.keyframe_insert("location", index=2, frame=f)


# ---------------- 五种食材的形状（都以原点为中心，厚度 h，半径 r）----------------
def disc(r, h, segs=72, wobble=0.0, lobes=0, wave=0.0, seed=0):
    """圆饼。wobble：边缘不规则的程度；lobes + wave：边缘上下起伏的波浪（生菜）"""
    rnd = random.Random(seed)
    bm = bmesh.new()
    bmesh.ops.create_cone(bm, cap_ends=True, segments=segs, radius1=r, radius2=r, depth=h)
    phase = rnd.uniform(0, math.tau)
    for v in bm.verts:
        a = math.atan2(v.co.y, v.co.x)
        k = 1 + wobble * (math.sin(3 * a + phase) * .5 + math.sin(7 * a + 2 * phase) * .3 + math.sin(13 * a) * .2)
        v.co.x *= k; v.co.y *= k
        if lobes:
            v.co.z += wave * math.sin(lobes * a + phase)
    return bm

def super_r(s, t, p=5):
    """圆角方形在角度 t 处的半径（s = 中心到边的距离）"""
    return s / (abs(math.cos(t)) ** p + abs(math.sin(t)) ** p) ** (1 / p)

def slab(r, h, rot, segs=96):
    """芝士片：圆角方形，中心到边 = 0.9r，四个角会从汉堡里露出来"""
    bm = bmesh.new()
    bmesh.ops.create_cone(bm, cap_ends=True, segments=segs, radius1=1, radius2=1, depth=h)
    for v in bm.verts:
        a = math.atan2(v.co.y, v.co.x); rr = super_r(r * 0.9, a - rot)
        v.co.x, v.co.y = rr * math.cos(a), rr * math.sin(a)
        v.co.z -= 0.35 * max(0.0, rr - r * 0.9 * 1.02)          # 四个角超出的部分往下垂
    return bm

def round_disc(r, h, edge, segs=64, bump=0.0, freq=3.0, wobble=0.0, seed=0):
    """
    边缘鼓出来的圆饼（肉饼、番茄片用）。
    edge：侧面鼓出的量（顶面和底面的半径是 r - edge，腰部是 r）
    bump / freq：表面凹凸的幅度和细碎程度（肉饼粗糙，番茄光滑）
    wobble：轮廓不是正圆的程度
    """
    edge = min(edge, h * 0.5, r * 0.3)
    prof = [(0.45 * (r - edge), h / 2), (0.8 * (r - edge), h / 2), (r - edge, h / 2)]
    for t in (0.75, 0.4, 0.0, -0.4, -0.75):
        prof.append((r - edge + edge * math.sqrt(1 - t * t), h / 2 * t))
    prof += [(r - edge, -h / 2), (0.8 * (r - edge), -h / 2), (0.45 * (r - edge), -h / 2)]
    rnd = random.Random(seed); phase = rnd.uniform(0, math.tau); off = Vector((seed * 3.1, seed * 1.7, seed * 0.9))
    bm = bmesh.new()
    top = bm.verts.new((0, 0, h / 2)); bot = bm.verts.new((0, 0, -h / 2))
    rings = []
    for rad, z in prof:
        ring_v = []
        for i in range(segs):
            a = i / segs * math.tau
            k = 1 + wobble * (math.sin(3 * a + phase) * .6 + math.sin(5 * a + 2 * phase) * .4)
            ring_v.append(bm.verts.new((rad * k * math.cos(a), rad * k * math.sin(a), z)))
        rings.append(ring_v)
    for i in range(segs):
        j = (i + 1) % segs
        bm.faces.new((top, rings[0][i], rings[0][j]))
        bm.faces.new((bot, rings[-1][j], rings[-1][i]))
        for a_, b_ in zip(rings, rings[1:]):
            bm.faces.new((a_[i], b_[i], b_[j], a_[j]))
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    if bump:
        bm.normal_update()
        for v in bm.verts:
            n = noise.noise(v.co * freq + off) + 0.4 * noise.noise(v.co * freq * 3.3 + off)
            v.co += v.normal * bump * n
    return bm

def tomato_slice(r, h, seed=0, chambers=5, segs=120):
    """
    一片番茄（横切面）：
      - 外轮廓是带几个鼓包的波浪形，不是正圆
      - 一圈外壁 + 中心的芯 + 从芯伸向外壁的几道隔膜
      - 隔膜之间是籽囊：镂空下去，底部是一层橙红色的果冻状果肉
    做法：在极坐标上画网格（角度 × 半径），每个小格要么是实心果肉，要么是籽囊；
    实心格生成顶面和底面，实心格与籽囊（或外界）相邻的边生成竖直的壁。
    面的材质编号：0 = 表皮（外壁），1 = 果肉切面，2 = 籽囊里的果冻
    """
    rnd = random.Random(seed); phase = rnd.uniform(0, math.tau)
    def outline(a):      # 这个角度上的外轮廓半径：鼓包对着籽囊，再加一点不规则
        return r * (1 + 0.055 * math.cos(chambers * a) + 0.02 * math.sin(2 * a + phase) + 0.012 * math.sin(7 * a + 2 * phase))
    fr = [0.0, 0.17, 0.27, 0.45, 0.63, 0.79, 0.90, 1.0]     # 半径方向的分段（占外轮廓的比例）
    CH_IN, CH_OUT = 2, 5                                      # 籽囊占第 2~5 段之间（0.27 ~ 0.79）
    def is_hole(i, j):   # 第 i 个半径段、第 j 个角度段是不是籽囊
        if not (CH_IN <= i < CH_OUT):
            return False
        t = ((j + 0.5) / segs * chambers + 0.5) % 1.0        # 在一个籽囊扇区里的位置 0~1，0.5 是籽囊正中
        half = 0.34                                           # 籽囊占扇区的 68%，剩下的是隔膜
        return abs(t - 0.5) < half
    bm = bmesh.new()
    zt, zb, zg = h / 2, -h / 2, -h / 2 + h * 0.45
    V = {}
    def vert(i, j, z):
        key = (i, j % segs, round(z, 5))
        if key not in V:
            a = (j % segs) / segs * math.tau
            rad = outline(a) * fr[i]
            V[key] = bm.verts.new((rad * math.cos(a), rad * math.sin(a), z))
        return V[key]
    def face(vs, mat):
        vs = [v for k, v in enumerate(vs) if v is not vs[k - 1]]      # 中心点会重复，去掉
        if len(vs) >= 3:
            try:
                bm.faces.new(vs).material_index = mat
            except ValueError:
                pass
    nr = len(fr) - 1
    for i in range(nr):
        for j in range(segs):
            hole = is_hole(i, j)
            if hole:      # 籽囊：只有一层凹下去的果冻底
                face([vert(i, j, zg), vert(i + 1, j, zg), vert(i + 1, j + 1, zg), vert(i, j + 1, zg)], 2)
                continue
            face([vert(i, j, zt), vert(i + 1, j, zt), vert(i + 1, j + 1, zt), vert(i, j + 1, zt)], 1)
            face([vert(i, j + 1, zb), vert(i + 1, j + 1, zb), vert(i + 1, j, zb), vert(i, j, zb)], 1)
            # 四条边：邻居是籽囊就竖一道内壁（从顶面到果冻底），最外圈竖外壁（表皮）
            if i + 1 == nr:
                face([vert(i + 1, j, zb), vert(i + 1, j + 1, zb), vert(i + 1, j + 1, zt), vert(i + 1, j, zt)], 0)
            elif is_hole(i + 1, j):
                face([vert(i + 1, j, zb), vert(i + 1, j + 1, zb), vert(i + 1, j + 1, zt), vert(i + 1, j, zt)], 1)
            if i > 0 and is_hole(i - 1, j):
                face([vert(i, j + 1, zb), vert(i, j, zb), vert(i, j, zt), vert(i, j + 1, zt)], 1)
            if is_hole(i, j + 1):
                face([vert(i, j + 1, zb), vert(i + 1, j + 1, zb), vert(i + 1, j + 1, zt), vert(i, j + 1, zt)], 1)
            if is_hole(i, j - 1):
                face([vert(i + 1, j, zb), vert(i, j, zb), vert(i, j, zt), vert(i + 1, j, zt)], 1)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    return bm

def tomato_seeds(scn, slice_ob, r, h, seed, mat, chambers=5):
    """最上面那片的籽囊里放几粒籽"""
    rnd = random.Random(seed)
    for q in range(chambers):
        a0 = q * math.tau / chambers
        for _ in range(4):
            a = a0 + rnd.uniform(-0.28, 0.28); rr = r * rnd.uniform(0.36, 0.68)
            sb = bmesh.new(); bmesh.ops.create_uvsphere(sb, u_segments=8, v_segments=5, radius=1)
            sd = link_mesh(scn, "tomato_seed", sb, mat, smooth="all")
            sd.scale = (r * 0.05, r * 0.028, 0.014)
            sd.location = (rr * math.cos(a), rr * math.sin(a), -h / 2 + h * 0.45 + 0.012)
            sd.rotation_euler.z = a + rnd.uniform(-.5, .5); sd.parent = slice_ob

def ring(ro, ri, h, segs=64):
    """一个环（洋葱圈用）。材质编号：0 = 外皮（外壁），1 = 切面和内壁"""
    bm = bmesh.new()
    cols = []
    for i in range(segs):
        a = i / segs * math.tau; c, s_ = math.cos(a), math.sin(a)
        cols.append([bm.verts.new((rr * c, rr * s_, zz)) for rr, zz in ((ro, -h / 2), (ro, h / 2), (ri, h / 2), (ri, -h / 2))])
    for i in range(segs):
        p, q = cols[i], cols[(i + 1) % segs]
        for k in range(4):
            bm.faces.new((p[k], q[k], q[(k + 1) % 4], p[(k + 1) % 4])).material_index = 0 if k == 0 else 1
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    return bm

def onion_slice(scn, name, r, h, mats, seed):
    """一片紫洋葱：几个同心的环套在一起，每个环外皮是紫色、切面是白色，环与环之间有缝，略微歪斜"""
    rnd = random.Random(seed)
    root = bpy.data.objects.new(name, None); scn.collection.objects.link(root)
    ro = r
    band = r * 0.105
    k = 0
    while ro > r * 0.22:
        ob = link_mesh(scn, f"{name}_ring{k}", ring(ro, ro - band, h * rnd.uniform(0.8, 1.0)), mats["people"])
        ob.data.materials.append(mats["onion_flesh"])
        ob.scale = (1 + rnd.uniform(-.025, .025), 1 + rnd.uniform(-.025, .025), 1)
        ob.location = (rnd.uniform(-.02, .02) * r, rnd.uniform(-.02, .02) * r, rnd.uniform(-.1, .1) * h)
        ob.rotation_euler = (rnd.uniform(-.02, .02), rnd.uniform(-.02, .02), rnd.uniform(0, math.tau))
        ob.parent = root
        ro -= band + r * rnd.uniform(0.045, 0.075); k += 1
    return root

def cheese_rot(seed):
    return math.radians(20 + (seed * 37) % 50)

def stack(scn, name, n, h, make_piece, jitter, seed):
    """把一层食材做成 n 片叠起来（每片稍微错开、转一个角度），返回一个父物体"""
    rnd = random.Random(seed)
    root = bpy.data.objects.new(name, None); scn.collection.objects.link(root)
    gap = 0.012 if n > 1 else 0
    piece_h = (h - gap * (n - 1)) / n
    for i in range(n):
        ob = make_piece(i, piece_h)
        ob.location = (rnd.uniform(-jitter, jitter), rnd.uniform(-jitter, jitter), -h / 2 + piece_h / 2 + i * (piece_h + gap))
        ob.rotation_euler.z = rnd.uniform(0, math.tau)
        ob.parent = root
    return root

def ingredient(scn, name, shape, r, h, mat, seed, mats=None):
    if shape == "patty":      # 厚的一层 = 叠几块肉饼；每块边缘鼓出、表面粗糙、轮廓不规则
        n = max(1, round(h / PATTY_UNIT))
        return stack(scn, name, n, h, lambda i, ph: link_mesh(scn, f"{name}_{i}", round_disc(
            r, ph, edge=ph * 0.45, bump=0.035, freq=3.5, wobble=0.02, seed=seed * 10 + i), mat, smooth="all"), jitter=0.035, seed=seed)
    if shape == "lettuce":    # 厚的一层 = 叠几片生菜叶；每片边缘的波浪不一样
        n = max(1, round(h / LETTUCE_UNIT))
        rnd = random.Random(seed)
        return stack(scn, name, n, h, lambda i, ph: link_mesh(scn, f"{name}_{i}", disc(
            r * rnd.uniform(0.94, 1.04), ph, segs=120, wobble=0.06, lobes=rnd.choice((7, 8, 9, 11)),
            wave=min(0.06, ph * 0.45), seed=seed * 10 + i), mat), jitter=0.05, seed=seed)
    if shape == "tomato":     # 厚的一层 = 叠几片番茄；每片是波浪形轮廓 + 镂空的籽囊
        n = max(1, round(h / TOMATO_UNIT))
        def piece(i, ph):
            ob = link_mesh(scn, f"{name}_{i}", tomato_slice(r, ph, seed=seed * 10 + i), mat)
            ob.data.materials.append(mats["tomato_flesh"]); ob.data.materials.append(mats["tomato_gel"])
            if i == n - 1:
                tomato_seeds(scn, ob, r, ph, seed, mats["tomato_seed"])
            return ob
        return stack(scn, name, n, h, piece, jitter=0.06, seed=seed)
    if shape == "onion":      # 厚的一层 = 叠几片洋葱；每片是几个同心环
        n = max(1, round(h / ONION_UNIT))
        return stack(scn, name, n, h, lambda i, ph: onion_slice(scn, f"{name}_{i}", r, ph, mats, seed * 10 + i), jitter=0.03, seed=seed)
    if shape == "cheese":     # 厚的一层 = 叠几片芝士；每片转一个角度，四个角往下垂
        n = max(1, round(h / CHEESE_UNIT))
        rnd = random.Random(seed)
        return stack(scn, name, n, h, lambda i, ph: link_mesh(scn, f"{name}_{i}", slab(r, ph, 0.0), mat), jitter=0.03, seed=seed)
    raise ValueError(shape)


# ---------------- 侧面的 3D 文字：沿着圆周弯过去贴在食材侧面 ----------------
def rim_text(scn, text, size, rfun, angle, z, mat, max_arc=1.9):
    """
    先生成一行平的 3D 文字（x = 阅读方向，y = 字的上方，z = 字的厚度方向），
    rfun(角度) 给出食材侧面在该角度离圆心多远（圆形食材是常数，芝士是圆角方形）。
    再把每个顶点改写到侧面上：x 变成绕圆周的角度，z 变成离圆心的距离，y 变成高度。
    这样文字会贴着食材的侧面弯过去。max_arc：这行字最多占多少弧度，超过就整体缩小。
    """
    cu = bpy.data.curves.new("w", "FONT")
    cu.body = text; cu.size = size; cu.extrude = size * 0.10; cu.resolution_u = 4
    cu.align_x = "CENTER"; cu.align_y = "CENTER"
    tmp = bpy.data.objects.new("tmp_word", cu); scn.collection.objects.link(tmp)
    dg = scn.view_layers[0].depsgraph; dg.update()
    me = bpy.data.meshes.new_from_object(tmp.evaluated_get(dg))
    bpy.data.objects.remove(tmp, do_unlink=True); bpy.data.curves.remove(cu)
    if not me.vertices:
        return None
    xs = [v.co.x for v in me.vertices]
    width = max(xs) - min(xs)
    r = rfun(angle)
    k = min(1.0, max_arc * r / max(width, 1e-6))        # 太长就缩小
    for v in me.vertices:
        x, y, zz = v.co.x * k, v.co.y * k, v.co.z * k
        th = angle + x / r
        rad = rfun(th) + 0.012 + zz + size * 0.10 * k
        v.co = (rad * math.cos(th), rad * math.sin(th), z + y)
    me.materials.append(mat)
    ob = bpy.data.objects.new(f"txt_{text}", me); scn.collection.objects.link(ob)
    return ob


# ---------------- 一层食材 ----------------
def build_layer(scn, k, layer, z0, mats):
    st = STYLE[layer["group"]]
    r, h = layer_size(layer)
    root = bpy.data.objects.new(f"layer_{k:02d}_{layer['topic']}", None); scn.collection.objects.link(root)
    root["topic"] = layer["topic"]; root["group"] = layer["group"]; root["count"] = layer["count"]; root["ratio"] = layer["ratio"]
    body = ingredient(scn, f"{layer['topic']}_{st['shape']}", st["shape"], r, h, mats[layer["group"]], seed=k, mats=mats)
    body.location.z = z0 + h / 2; body.parent = root

    # 侧面文字：只印「话题名 + 篇数」，绕一圈放三处，转到哪个角度都能看到。
    # 具体关键词不印在汉堡上（太小、会被挡住），改由网页在爆炸图旁边显示。
    rr = r * {"lettuce": 1.10, "patty": 1.03, "tomato": 1.085, "cheese": 1.13, "onion": 1.035}[st["shape"]]   # 边缘不齐的食材，字往外放一点
    rfun = lambda th: rr
    angles = [-math.pi / 2 + i / 3 * math.tau for i in range(3)]          # 第 0 个正对相机
    size_main = max(0.10, min(0.30, h * 0.62))
    title = f"{layer['topic']} {layer['count']}"
    for a in angles:
        ob = rim_text(scn, title, size_main, rfun, a, z0 + h / 2, mats["text_" + layer["group"]], max_arc=1.1)
        if ob:
            ob.parent = root
    root["keywords"] = ", ".join(layer.get("keywords", []))
    return root, h


# ---------------- 面包、盘子、灯光、相机 ----------------
def bun_bottom(scn, mat):
    return link_mesh(scn, "bun_bottom", disc(BUN_R, 0.38, wobble=0.01), mat)

def bun_top(scn, mat, sesame_mat):
    bm = bmesh.new()
    bmesh.ops.create_uvsphere(bm, u_segments=48, v_segments=24, radius=BUN_R)
    bmesh.ops.delete(bm, geom=[v for v in bm.verts if v.co.z < -1e-4], context="VERTS")
    for v in bm.verts:
        v.co.z *= 0.55
    bmesh.ops.holes_fill(bm, edges=bm.edges)
    top = link_mesh(scn, "bun_top", bm, mat, smooth="side")
    rnd = random.Random(7)
    for j in range(26):
        th = rnd.uniform(0, math.tau); ph = rnd.uniform(.12, 1.15)
        sb = bmesh.new(); bmesh.ops.create_uvsphere(sb, u_segments=10, v_segments=6, radius=.05)
        s = link_mesh(scn, f"sesame_{j}", sb, sesame_mat, smooth="all")
        s.scale = (1, .6, .45)
        s.location = (math.sin(ph) * math.cos(th) * BUN_R * .97, math.sin(ph) * math.sin(th) * BUN_R * .97, math.cos(ph) * BUN_R * .55 + .01)
        s.rotation_euler.z = th
        s.parent = top
    return top

def stage(scn):
    plate = link_mesh(scn, "plate", disc(3.4, 0.06, segs=96), material("plate", (0.96, 0.94, 0.90), rough=.5))
    plate.location.z = -0.03
    sun = bpy.data.objects.new("sun", bpy.data.lights.new("sun", "SUN")); sun.data.energy = 3.0
    sun.rotation_euler = (math.radians(50), 0, math.radians(25)); scn.collection.objects.link(sun)
    fill = bpy.data.objects.new("fill", bpy.data.lights.new("fill", "AREA")); fill.data.energy = 700; fill.data.size = 7
    fill.location = (-5, -5, 5); scn.collection.objects.link(fill)
    target = bpy.data.objects.new("look_at", None); target.location = (0, 0, REF_H * .40)
    scn.collection.objects.link(target)
    cam = bpy.data.objects.new("camera", bpy.data.cameras.new("camera")); cam.data.lens = 50
    cam.location = (0, -REF_H * 2.45, REF_H * .40 + 6.0); scn.collection.objects.link(cam)
    cam.constraints.new("TRACK_TO").target = target
    scn.camera = cam

def run_op(fn):
    try:
        return fn()
    except RuntimeError:
        with bpy.context.temp_override(window=bpy.context.window_manager.windows[0]):
            return fn()


# ---------------- 主函数 ----------------
def cook(recipe, out_dir, stamp="burger", render=True, export_glb=True, transparent=False, resolution=(900, 1200)):
    """transparent=True：背景透明、不要盘子（首页的汉堡图标用）"""
    t0 = time.time()
    out_dir = Path(out_dir); out_dir.mkdir(parents=True, exist_ok=True)
    scn = fresh_scene()
    mats = {g: material(g, st["color"], st["rough"]) for g, st in STYLE.items()}
    mats.update({"text_" + g: material("text_" + g, st["text"], .5) for g, st in STYLE.items()})
    mats["onion_flesh"] = material("onion_flesh", (0.97, 0.91, 0.96), .35)
    mats["tomato_flesh"] = material("tomato_flesh", (0.84, 0.12, 0.08), .35)
    mats["tomato_gel"] = material("tomato_gel", (0.93, 0.34, 0.08), .12); mats["tomato_seed"] = material("tomato_seed", (0.98, 0.90, 0.62), .4)
    bun = material("bun", BUN, .65); sesame = material("sesame", (0.98, 0.93, 0.80), .5)

    bottom = bun_bottom(scn, bun); bottom.location.z = 0.19
    z = 0.38 + GAP
    summary = []
    for k, layer in enumerate(recipe["layers"]):
        root, h = build_layer(scn, k, layer, z, mats)
        drop(root, 1 + k * 5)
        r, _ = layer_size(layer)
        summary.append({"topic": layer["topic"], "group": layer["group"], "count": layer["count"],
                        "radius": round(r, 2), "thickness": round(h, 2)})
        z += h + GAP
    top = bun_top(scn, bun, sesame); top.location.z = z
    drop(top, 1 + len(recipe["layers"]) * 5)
    total_h = z + BUN_R * 0.55

    stage(scn)
    scn.render.fps = FPS
    scn.frame_start, scn.frame_end = 1, 1 + len(recipe["layers"]) * 5 + DROP + 8
    scn.frame_set(scn.frame_end)
    engines = [e.identifier for e in bpy.types.RenderSettings.bl_rna.properties["engine"].enum_items]
    scn.render.engine = next((e for e in engines if "EEVEE" in e), "CYCLES")
    scn.render.resolution_x, scn.render.resolution_y = resolution
    scn.render.film_transparent = transparent
    scn.render.image_settings.color_mode = "RGBA"
    if transparent:
        scn.objects["plate"].hide_render = True
    scn.render.image_settings.file_format = "PNG"

    out = {"status": "ok", "label": recipe.get("label", ""), "layers": summary,
           "objects": len(scn.objects), "height": round(total_h, 2)}
    if export_glb:
        glb = out_dir / f"{stamp}.glb"
        def export():
            with bpy.context.temp_override(scene=scn):
                bpy.ops.export_scene.gltf(filepath=str(glb), export_format="GLB", use_active_scene=True,
                                          export_animations=True, export_cameras=False, export_lights=False,
                                          export_extras=True)
        try:
            run_op(export); out["glb"] = glb.name
        except Exception as e:
            out["glb_error"] = repr(e)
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
    here = _script_dir("blender_burger.py")
    recipes = sorted((here / "test").glob("recipe_*.json"))
    if not recipes:
        print("没有找到配方：", here / "test" / "recipe_*.json")
    for f in recipes:
        result = cook(json.loads(f.read_text(encoding="utf-8")), here / "blender_out", stamp="test_" + f.stem.replace("recipe_", ""))
        print(json.dumps(result, ensure_ascii=False))
