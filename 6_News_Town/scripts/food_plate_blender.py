"""
餐厅 · Blender 摆盘
================================================
把 food_match.py 配好的食物摆到桌上：每篇新闻一个盘子，盘里是配到的那一块真实扫描的食物。

  - 食物按营养表里的**真实重量**缩放：假设密度约 1 g/cm³，把模型缩放到体积 = 重量（cm³），
    所以 133 g 的鸡腿真的比 32 g 的大，6 g 的薯条就只有一根。
  - 有的模型扫描时是竖着的，自动把最薄的方向转成竖直，让食物平躺。
  - 两种摆法：
      一桌（build_table）：每篇一个直径 26 cm 的白瓷盘，排成一排，盘前立一张卡片写标题；
      一盘菜（build_dish）：所有食物摆进同一个盘子。从最大的一块开始，每块放在离盘心最近、
                           又不和别的重叠的位置；盘子按需要放大（盘沿宽度不变），盘前一张卡片列出每篇新闻。
  - 扫描模型自带贴图，只加一点自发光，让颜色接近原照片。

后台测试（在 6_News_Town 文件夹里）：
    /Applications/Blender.app/Contents/MacOS/Blender -b -P scripts/food_plate_blender.py -- <输出.png> <新闻 id> [<新闻 id> ...]
    /Applications/Blender.app/Contents/MacOS/Blender -b -P scripts/food_plate_blender.py -- --dish <输出.png> <新闻 id> ...
    /Applications/Blender.app/Contents/MacOS/Blender -b -P scripts/food_plate_blender.py -- --glb <输出文件夹> <新闻 id> ...
      （一盘菜 + 给网页用的 dish.glb：减面、贴图 ≤ 1024，只含盘子和食物；另存 dish.png、matches.json）
"""

import math, sys
from pathlib import Path

import bpy, bmesh
from mathutils import Matrix, Vector


def _script_dir(name):
    """找到本脚本所在的文件夹：优先 __file__，否则从 Blender 文本编辑器里打开的同名文件推出来。"""
    f = globals().get("__file__")
    if f and Path(f).is_file():
        return Path(f).resolve().parent
    for t in bpy.data.texts:
        if t.filepath and Path(bpy.path.abspath(t.filepath)).name == name:
            return Path(bpy.path.abspath(t.filepath)).resolve().parent
    raise RuntimeError(f"找不到 {name} 所在的文件夹：请在 Blender → Scripting 里用 Open 打开磁盘上的 {name} 再运行")


SCRIPTS = _script_dir("food_plate_blender.py")
sys.path.insert(0, str(SCRIPTS))
import importlib
import food_match
importlib.reload(food_match)                         # Blender 一直开着：改过 food_match.py 后要重新载入，否则还在用旧的配对
from food_match import FoodMatcher, FOOD_DIR          # noqa: E402

# 小镇统一调色板（总规划"粉彩对称小镇"；以后由 web/lib/town_style.js 统一，这里先照抄颜色）
MUSTARD, CREAM, APRICOT, NAVY = "#E3B448", "#F4EBDD", "#F6E7DC", "#2E3A59"   # 餐厅主色、展台、天空、文字


def hex_rgb(h):
    """网页颜色 #RRGGBB → Blender 用的线性 RGB"""
    c = [int(h[i:i + 2], 16) / 255 for i in (1, 3, 5)]
    return tuple(v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4 for v in c)


PLATE_R, PLATE_TOP = 0.13, 0.010       # 盘子半径 13 cm；盘心表面高 1 cm（单位：米）
GAP = 0.34                              # 盘子之间的距离
DENSITY = 1.0                           # g/cm³，食物大致和水一样重
# 盘子的剖面（半径, 高度），从盘心表面 → 盘沿 → 盘底，绕中轴转一圈就是盘子
PLATE_PROFILE = [(0, .010), (.080, .010), (.098, .013), (.120, .021), (.130, .023), (.131, .021),
                 (.122, .018), (.100, .010), (.085, .002), (.080, 0), (0, 0)]


def material(name, color, rough=0.85):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    b = m.node_tree.nodes["Principled BSDF"]
    b.inputs["Base Color"].default_value = (*color, 1)
    b.inputs["Roughness"].default_value = rough
    return m


_CTX = None


def clear_scene():
    """清空成空白场景。不用 read_factory_settings：经 MCP 调开着的 Blender 时会被插件的安全检查拒绝。
    经 MCP 在开着的 Blender 里跑时，read_homefile 之后当前窗口会变成空，导入模型等操作会报
    context is incorrect，所以清完把窗口接回来（-b 后台没有窗口，跳过）。写法来自「后端」会话（backend.md 第 3 节）。"""
    global _CTX
    bpy.ops.wm.read_homefile(use_empty=True, use_factory_startup=True)
    wm = bpy.context.window_manager
    if bpy.context.window is None and wm.windows:
        w = wm.windows[0]
        _CTX = bpy.context.temp_override(window=w, screen=w.screen)
        _CTX.__enter__()


def new_scene():
    clear_scene()
    sc = bpy.context.scene
    engines = [e.identifier for e in bpy.types.RenderSettings.bl_rna.properties["engine"].enum_items]
    sc.render.engine = next((e for e in engines if "EEVEE" in e), "CYCLES")
    for vt in ("Khronos PBR Neutral", "AgX"):        # 中性的色调映射，不要高对比
        try:
            sc.view_settings.view_transform = vt; break
        except TypeError:
            pass
    sc.world = bpy.data.worlds.new("world")          # 天光为主：淡杏色的天空把整个场景均匀照亮
    sc.world.use_nodes = True
    sc.world.node_tree.nodes["Background"].inputs["Color"].default_value = (*hex_rgb(APRICOT), 1)
    sc.world.node_tree.nodes["Background"].inputs["Strength"].default_value = 0.75
    return sc


def add_table(sc, length, depth=None):
    """橱窗：芥末黄的地面和背墙做衬底，中间一张奶白色的展台（名字叫 Table），盘子放在展台上（台面 z = 0）。
    展台只比盘子和前面的卡片大一圈。"""
    depth = depth or 2 * PLATE_R
    mustard = material("mustard", hex_rgb(MUSTARD))
    bpy.ops.mesh.primitive_plane_add(size=12, location=(0, 0, -0.06))
    bpy.context.object.name = "Floor"; bpy.context.object.data.materials.append(mustard)
    bpy.ops.mesh.primitive_plane_add(size=12, location=(0, 0.75, 2.0), rotation=(math.pi / 2, 0, 0))
    bpy.context.object.name = "BackWall"; bpy.context.object.data.materials.append(mustard)
    front = depth / 2 + 0.15                                  # 前面留出放卡片的地方
    bpy.ops.mesh.primitive_cube_add(size=1, location=(0, (depth / 2 + 0.04 - front) / 2, -0.03))
    t = bpy.context.object
    t.name = "Table"
    t.scale = (length + 0.10, depth / 2 + 0.04 + front, 0.06)
    bev = t.modifiers.new("bevel", "BEVEL"); bev.width = 0.006; bev.segments = 2
    t.data.materials.append(material("pedestal", hex_rgb(CREAM)))
    return t


def add_plate(x, radius=PLATE_R):
    """按剖面绕中轴转一圈做出带盘沿的盘子；radius 大于 13 cm 时只把平底拉大，盘沿宽度不变"""
    grow = radius - PLATE_R
    bm = bmesh.new()
    vs = [bm.verts.new((r * (0.080 + grow) / 0.080 if r <= 0.080 else r + grow, 0, z)) for r, z in PLATE_PROFILE]
    es = [bm.edges.new((a, b)) for a, b in zip(vs, vs[1:])]
    bmesh.ops.spin(bm, geom=vs + es, cent=(0, 0, 0), axis=(0, 0, 1), angle=math.tau, steps=96, use_merge=True)
    bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=1e-5)
    me = bpy.data.meshes.new("Plate"); bm.to_mesh(me); bm.free()
    for poly in me.polygons:
        poly.use_smooth = True
    p = bpy.data.objects.new("Plate", me)
    bpy.context.scene.collection.objects.link(p)
    p.location = (x, 0, 0)
    p.data.materials.append(bpy.data.materials.get("plate") or material("plate", (0.95, 0.94, 0.92), 0.6))
    return p


def wrap(text, width):
    lines, line = [], ""
    for w in text.split():
        if len(line) + len(w) + 1 > width and line:
            lines.append(line); line = w
        else:
            line = (line + " " + w).strip()
    return lines + [line]


def add_card(match, x):
    """盘子前面立一张小卡片：新闻标题 + 配到的食物和重量"""
    y = -PLATE_R - 0.05
    tilt = math.radians(70)
    bpy.ops.mesh.primitive_cube_add(size=1, location=(x, y, 0.028))
    card = bpy.context.object
    card.name = "Card"
    card.scale = (0.17, 0.002, 0.06); card.rotation_euler = (tilt - math.pi / 2, 0, 0)
    card.data.materials.append(bpy.data.materials.get("card") or material("card", hex_rgb(NAVY), 0.9))
    title = "\n".join(wrap(match["title"], 27)[:3])
    food = f"{match['food'].replace('-', ' ')} · {match['weight_g']:g} g"
    for i, (body, size, color) in enumerate(((title, 0.0105, hex_rgb(CREAM)), (food, 0.0095, hex_rgb(MUSTARD)))):
        cu = bpy.data.curves.new(f"cardtext{i}", "FONT")
        cu.body = body; cu.size = size; cu.align_x = "CENTER"; cu.align_y = "TOP"
        t = bpy.data.objects.new(f"CardText{i}", cu)
        bpy.context.scene.collection.objects.link(t)
        t.rotation_euler = (tilt, 0, 0)
        # 文字贴在卡片正面：沿卡片斜面往上排
        up = Vector((0, math.cos(tilt), math.sin(tilt)))
        normal = Vector((0, -math.sin(tilt), math.cos(tilt)))
        top = Vector((x, y, 0.028)) + up * (0.024 if i == 0 else -0.016) + normal * 0.0015
        t.location = top
        t.data.materials.append(bpy.data.materials.get(f"ink{i}") or material(f"ink{i}", color, 0.8))
    return card


def mesh_volume_m3(ob):
    bm = bmesh.new()
    bm.from_mesh(ob.data)
    bm.transform(ob.matrix_world)
    v = abs(bm.calc_volume(signed=False))
    bm.free()
    return v


def add_food(match, x, y=0.0):
    """导入一块食物，按真实重量缩放，平躺着放在 (x, y)；返回物体、尺寸（cm）、占地半径（m）"""
    before = set(bpy.data.objects)
    bpy.ops.wm.obj_import(filepath=str(FOOD_DIR / match["model"]))
    ob = next(o for o in bpy.data.objects if o not in before)
    ob.name = f"{match['food']}_{match['id']}"
    bpy.context.view_layer.update()
    v = mesh_volume_m3(ob)
    pts = [ob.matrix_world @ Vector(c) for c in ob.bound_box]
    box = Vector([max(p[k] for p in pts) - min(p[k] for p in pts) for k in range(3)])
    if v <= 0:                                     # 扫描模型不封闭时体积算不准，退回用外框体积的一半
        v = box.x * box.y * box.z * 0.5
    target = match["weight_g"] / DENSITY * 1e-6    # cm³ → m³
    s = (target / v) ** (1 / 3)
    ob.scale = [c * s for c in ob.scale]
    # 有的模型扫描时是竖着放的（薯条、切开的肉饼）：把最薄的方向转成竖直，让它平躺在盘里
    thin = min(range(3), key=lambda k: box[k])
    bpy.context.view_layer.update()                # 先让缩放生效，再旋转
    if thin == 0:
        ob.matrix_world = Matrix.Rotation(math.pi / 2, 4, "Y") @ ob.matrix_world
    elif thin == 1:
        ob.matrix_world = Matrix.Rotation(math.pi / 2, 4, "X") @ ob.matrix_world
    bpy.context.view_layer.update()
    pts = [ob.matrix_world @ Vector(c) for c in ob.bound_box]
    lo = Vector([min(p[k] for p in pts) for k in range(3)]); hi = Vector([max(p[k] for p in pts) for k in range(3)])
    ob.location += Vector((x - (lo.x + hi.x) / 2, y - (lo.y + hi.y) / 2, PLATE_TOP - lo.z))
    for slot in ob.material_slots:                 # 扫描贴图里已有光照，加一点自发光让颜色接近原照片
        m = slot.material
        if m and m.use_nodes:
            nt = m.node_tree
            tex = next((n for n in nt.nodes if n.type == "TEX_IMAGE"), None)
            bsdf = next((n for n in nt.nodes if n.type == "BSDF_PRINCIPLED"), None)
            if tex and bsdf:
                nt.links.new(tex.outputs["Color"], bsdf.inputs["Emission Color"])
                bsdf.inputs["Emission Strength"].default_value = 0.15
    size_cm = [round((hi[k] - lo[k]) * 100, 1) for k in range(3)]
    footprint = max(hi.x - lo.x, hi.y - lo.y) / 2         # 占地半径：外框长边的一半
    return ob, size_cm, footprint


def add_camera_and_light(sc, n, half=None, cx=None, elev_deg=35, target_y=-0.05, target_z=0.02):
    cx = (n - 1) * GAP / 2 if cx is None else cx
    cam = bpy.data.objects.new("Camera", bpy.data.cameras.new("Camera"))
    sc.collection.objects.link(cam)
    cam.data.lens = 50
    half = half or (n - 1) * GAP / 2 + PLATE_R + 0.06      # 画面要装下的半宽
    dist = max(0.55, half / math.tan(math.atan(18 / 50)) * 1.05)
    elev = math.radians(elev_deg)
    cam.location = (cx, target_y - dist * math.cos(elev), target_z + dist * math.sin(elev))
    target = bpy.data.objects.new("CamTarget", None)
    sc.collection.objects.link(target)
    target.location = (cx, target_y, target_z)
    c = cam.constraints.new("TRACK_TO"); c.target = target
    c.track_axis = "TRACK_NEGATIVE_Z"; c.up_axis = "UP_Y"
    sc.camera = cam
    sun = bpy.data.objects.new("Sun", bpy.data.lights.new("Sun", "SUN"))     # 一盏很柔的斜射太阳，阴影浅而软
    sc.collection.objects.link(sun)
    sun.data.energy = 2.2; sun.data.angle = math.radians(20)
    sun.rotation_euler = (math.radians(40), 0, math.radians(-25))


def build_table(matches):
    """matches = FoodMatcher().match_bag(...) 的结果 → 搭好整桌，返回每盘食物的实际尺寸"""
    sc = new_scene()
    n = len(matches)
    add_table(sc, (n - 1) * GAP + 2 * PLATE_R)
    sizes = []
    for i, m in enumerate(matches):
        x = i * GAP
        add_plate(x)
        _, size, _ = add_food(m, x)
        add_card(m, x)
        sizes.append(size)
    bpy.ops.object.select_all(action="DESELECT")
    bpy.context.view_layer.objects.active = None
    sc.objects["Table"].location.x = (n - 1) * GAP / 2
    add_camera_and_light(sc, n)
    return sc, sizes


# ---------------- 一盘菜：所有食物摆进一个大盘子 ----------------

def dish_layout(radii, gap=0.006):
    """给每块食物找位置：从最大的一块开始，每块放在离盘心最近、又不和已放好的重叠的地方
    （把每块看成一个圆，半径 = 外框长边的一半）。返回 位置列表、盘子平底需要的半径"""
    order = sorted(range(len(radii)), key=lambda i: -radii[i])
    pos = [None] * len(radii)
    placed = []
    for i in order:
        r = radii[i]
        best = None
        for step in range(0, 120):                            # 从盘心往外，一圈圈找空位
            d = step * 0.004
            for j in range(max(1, int(step * 3))):
                a = j / max(1, int(step * 3)) * math.tau + 0.7
                x, y = d * math.cos(a), d * math.sin(a)
                if all(math.hypot(x - px, y - py) >= r + pr + gap for px, py, pr in placed):
                    best = (x, y); break
            if best:
                break
        pos[i] = best
        placed.append((*best, r))
    xs = [x - r for (x, _), r in zip(pos, radii)] + [x + r for (x, _), r in zip(pos, radii)]
    ys = [y - r for (_, y), r in zip(pos, radii)] + [y + r for (_, y), r in zip(pos, radii)]
    cx, cy = (min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2
    pos = [(x - cx, y - cy) for x, y in pos]                  # 整体挪到盘子正中
    flat = max(math.hypot(*pos[i]) + radii[i] for i in range(len(radii))) + 0.01
    return pos, flat


def add_dish_card(matches, plate_r):
    """盘子前面一张卡片：每篇新闻一行（食物 · 重量 · 标题）"""
    lines = [f"{m['food'].replace('-', ' ')} {m['weight_g']:g} g  ·  " +
             (m["title"] if len(m["title"]) <= 46 else m["title"][:44].rstrip() + "…") for m in matches]
    tilt = math.radians(35)                                   # 卡片往后躺得更平，不挡住盘子
    h = 0.016 + 0.0088 * len(lines)
    y = -plate_r - 0.03 - h / 2 * math.cos(tilt)
    zc = h / 2 * math.sin(tilt)
    bpy.ops.mesh.primitive_cube_add(size=1, location=(0, y, zc))
    card = bpy.context.object
    card.name = "Card"
    card.scale = (0.30, 0.002, h); card.rotation_euler = (tilt - math.pi / 2, 0, 0)
    card.data.materials.append(bpy.data.materials.get("card") or material("card", hex_rgb(NAVY), 0.9))
    cu = bpy.data.curves.new("cardtext", "FONT")
    cu.body = "\n".join(lines); cu.size = 0.0068; cu.align_x = "LEFT"; cu.align_y = "TOP"
    t = bpy.data.objects.new("CardText", cu)
    bpy.context.scene.collection.objects.link(t)
    t.rotation_euler = (tilt, 0, 0)
    up = Vector((0, math.cos(tilt), math.sin(tilt))); normal = Vector((0, -math.sin(tilt), math.cos(tilt)))
    t.location = Vector((-0.138, y, zc)) + up * (h / 2 - 0.008) + normal * 0.0015
    t.data.materials.append(bpy.data.materials.get("ink0") or material("ink0", hex_rgb(CREAM), 0.9))
    return card


def heap_up(obs, radii, overlap=0.45, sink=0.3):
    """把食物堆成一堆：最大的一块放在盘心，其余从大到小，每块都尽量靠近盘心、可以压在已放好的食物上
    （两块的中心距离只要 ≥ overlap × 两块半径之和就行，所以会互相挤、叠在一起）。
    高度：从上往下"射线"探测这块脚下已有食物的高度，取中间值（不是最高点），再往下陷 sink × 自身厚度，
    像被压进去一样，所以几块会互相嵌在一起。"""
    order = sorted(range(len(obs)), key=lambda i: -radii[i])
    placed = []
    dg = bpy.context.evaluated_depsgraph_get
    for ob in obs:                                            # 还没摆的先挪到远处，免得"射线"碰到它们
        ob.location.z -= 10
    for i in order:
        ob, r = obs[i], radii[i]
        ob.location.z += 10
        best = (0.0, 0.0)
        for step in range(0, 200):                            # 从盘心往外找第一个够近又不完全重合的位置
            d = step * 0.003
            hit = None
            for j in range(max(1, step * 3)):
                a = j / max(1, step * 3) * math.tau + 0.7 + i
                x, y = d * math.cos(a), d * math.sin(a)
                if all(math.hypot(x - px, y - py) >= overlap * (r + pr) for px, py, pr in placed):
                    hit = (x, y); break
            if hit:
                best = hit; break
        bpy.context.view_layer.update()
        pts = [ob.matrix_world @ Vector(c) for c in ob.bound_box]
        lo = Vector([min(p[k] for p in pts) for k in range(3)]); hi = Vector([max(p[k] for p in pts) for k in range(3)])
        cx, cy = (lo.x + hi.x) / 2, (lo.y + hi.y) / 2
        # 这块落下去的地方，已有食物最高到哪里（5×5 个点往下探）
        hits = []
        for u in range(5):
            for v in range(5):
                px = best[0] + (u / 4 - 0.5) * (hi.x - lo.x) * 0.8
                py = best[1] + (v / 4 - 0.5) * (hi.y - lo.y) * 0.8
                ok, loc, *_ = bpy.context.scene.ray_cast(dg(), Vector((px, py, 2.0)), Vector((0, 0, -1)))
                hits.append(loc.z if ok else PLATE_TOP)
        top = sorted(hits)[len(hits) // 2]                     # 脚下高度的中间值
        z0 = max(PLATE_TOP, top - sink * (hi.z - lo.z)) if top > PLATE_TOP else PLATE_TOP
        ob.location += Vector((best[0] - cx, best[1] - cy, z0 - lo.z))
        bpy.context.view_layer.update()
        placed.append((best[0], best[1], r))
    # 合并成一个物体：一盘菜 = 一个实体
    ctx = {"active_object": obs[order[0]], "selected_editable_objects": obs, "selected_objects": obs}
    with bpy.context.temp_override(**ctx):
        bpy.ops.object.join()
    dish = obs[order[0]]
    dish.name = "Dish"
    bpy.context.view_layer.update()
    pts = [dish.matrix_world @ Vector(c) for c in dish.bound_box]
    lo = Vector([min(p[k] for p in pts) for k in range(3)]); hi = Vector([max(p[k] for p in pts) for k in range(3)])
    dish.location.x -= (lo.x + hi.x) / 2; dish.location.y -= (lo.y + hi.y) / 2     # 整堆挪到盘子正中
    flat = max(hi.x - lo.x, hi.y - lo.y) / 2 + 0.015
    return dish, flat, [round((hi[k] - lo[k]) * 100, 1) for k in range(3)]


def build_dish(matches, style="heap"):
    """所有食物放进一个盘子。style="heap"：堆成一个实体（默认）；style="spread"：在盘里分开摆"""
    sc = new_scene()
    obs, sizes, radii = [], [], []
    for m in matches:                                         # 先全部导入到原点，量好占地大小
        ob, size, r = add_food(m, 0.0)
        obs.append(ob); sizes.append(size); radii.append(r)
    if style == "heap":
        dish, flat, dish_size = heap_up(obs, radii)
        heap_h = dish_size[2] / 100
        print(f"[摆盘] 整堆尺寸 {dish_size} cm")
    else:
        heap_h = 0.04
        pos, flat = dish_layout(radii)
        for ob, (x, y) in zip(obs, pos):
            ob.location.x += x; ob.location.y += y
    # 盘子剖面里平底半径 8 cm、盘沿宽 5 cm：平底不够大时只拉大平底
    plate_r = max(PLATE_R, flat + (PLATE_R - 0.080))
    add_plate(0.0, plate_r)
    add_table(sc, 2 * plate_r, 2 * plate_r)
    card = add_dish_card(matches, plate_r)
    bpy.ops.object.select_all(action="DESELECT")
    bpy.context.view_layer.objects.active = None
    add_camera_and_light(sc, max(2, len(matches) // 2), half=plate_r + 0.06, cx=0.0, elev_deg=40,
                         target_y=(card.location.y - card.scale.z / 2) / 2,   # 画面中心在盘子和卡片中间
                         target_z=heap_h * 0.4)
    return sc, sizes, plate_r


# ---------------- 给网页用：导出 glb ----------------

TRIS_PER_PIECE, TRIS_MAX, TEX_MAX = 20_000, 300_000, 1024     # 每块约 2 万三角面、整盘 ≤ 30 万、贴图 ≤ 1024


def tri_count(ob):
    ob.data.calc_loop_triangles()
    return len(ob.data.loop_triangles)


def export_glb(path, n_pieces):
    """只导出盘子和食物（桌子、卡片、灯、相机由网页的 town_style.js 负责）。
    导出前减面、把贴图缩到 TEX_MAX 以内；单位米，y 轴朝上（glTF 规定，导出器自动转换）。
    返回导出的三角面数。注意：会改动场景，要在渲染 PNG 之后再调用。"""
    food = [o for o in bpy.context.scene.objects if o.type == "MESH" and o.name not in ("Plate", "Table", "Floor", "BackWall", "Card")]
    budget = min(TRIS_PER_PIECE * n_pieces, TRIS_MAX - 5_000)   # 盘子约 2000 面，留点余量
    total = sum(tri_count(o) for o in food)
    if total > budget:
        for o in food:
            d = o.modifiers.new("decimate", "DECIMATE")
            d.ratio = budget / total
            with bpy.context.temp_override(object=o, active_object=o):
                bpy.ops.object.modifier_apply(modifier=d.name)
    for img in bpy.data.images:                                 # 贴图缩小（导出时按 JPEG 重新压缩）
        w, h = img.size
        if max(w, h) > TEX_MAX:
            k = TEX_MAX / max(w, h)
            img.scale(max(1, round(w * k)), max(1, round(h * k)))
    keep = food + [o for o in bpy.context.scene.objects if o.name == "Plate"]
    bpy.ops.object.select_all(action="DESELECT")
    for o in keep:
        o.select_set(True)
    bpy.ops.export_scene.gltf(filepath=str(path), export_format="GLB", use_selection=True,
                              export_image_format="JPEG", export_apply=True,
                              export_cameras=False, export_lights=False)
    return sum(tri_count(o) for o in keep)


def write_progress(folder, progress, step):
    """后端约定：运行中往结果文件夹写 progress.json，server.py 读它转给网页显示进度"""
    import json
    if folder:
        (folder / "progress.json").write_text(json.dumps({"progress": progress, "step": step}, ensure_ascii=False), encoding="utf-8")


def main(args):
    import json
    # --glb <文件夹>：一盘菜，输出 dish.png（渲染图）+ dish.glb（给网页）+ matches.json（配对结果）
    glb_dir = None
    if "--glb" in args:
        i = args.index("--glb")
        glb_dir = Path(args[i + 1]); del args[i:i + 2]
        glb_dir.mkdir(parents=True, exist_ok=True)
        (glb_dir / "error.json").unlink(missing_ok=True)
        args = ["--dish", str(glb_dir / "dish.png")] + [a for a in args if a != "--dish"]
    try:
        one_dish = "--dish" in args or "--spread" in args          # --dish：堆成一个实体；--spread：一盘里分开摆
        style = "spread" if "--spread" in args else "heap"
        args = [a for a in args if a not in ("--dish", "--spread")]
        out, ids = args[0], args[1:]
        write_progress(glb_dir, 0.05, "配对食物")
        from food_match import load_news
        matches = FoodMatcher().match_bag(load_news(ids))         # 卡片要事先做好（Blender 里没有 spaCy）
        write_progress(glb_dir, 0.15, "摆盘")
        if one_dish:
            sc, sizes, plate_r = build_dish(matches, style)
            sc.render.resolution_x, sc.render.resolution_y = 1400, 1150
            print(f"[摆盘] 一盘菜，盘子直径 {plate_r * 200:.0f} cm")
        else:
            sc, sizes = build_table(matches)
            sc.render.resolution_x, sc.render.resolution_y = 700 + 300 * len(ids), 720
        write_progress(glb_dir, 0.5, "渲染")
        sc.render.filepath = out
        bpy.ops.render.render(write_still=True)
        for m, s in zip(matches, sizes):
            print(f"[摆盘] {m['title'][:50]} → {m['food']} {m['weight_g']:g} g，尺寸 {s} cm")
        print("[摆盘] 已保存", out)
        if glb_dir:
            write_progress(glb_dir, 0.8, "导出模型")
            json.dump(matches, open(glb_dir / "matches.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
            tris = export_glb(glb_dir / "dish.glb", len(matches))
            print(f"[摆盘] 已导出 {glb_dir / 'dish.glb'}：{tris} 三角面，{(glb_dir / 'dish.glb').stat().st_size / 1e6:.1f} MB")
            write_progress(glb_dir, 1.0, "做好了")
    except Exception as e:                                        # 出错时留一个 error.json，后端的 status() 读它
        if glb_dir:
            (glb_dir / "error.json").write_text(json.dumps({"error": f"{type(e).__name__}: {e}"}, ensure_ascii=False), encoding="utf-8")
        raise


if __name__ == "__main__" and "--" in sys.argv:
    main(sys.argv[sys.argv.index("--") + 1:])
