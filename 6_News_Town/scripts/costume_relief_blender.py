"""
服装店 · Blender 部分（做法 A：照片浮雕）：读 garments.json，把每件衣服的高度网格做成浮雕，摆进粉彩橱窗，渲染一张图

后台运行（4_costume_relief_test.py 会自动调用）：
    Blender -b --python scripts/costume_relief_blender.py -- raw/costume_relief/garments.json raw/costume_relief/render.png
多拍几个角度检查（第 3 个参数是存图的文件夹）：
    Blender -b --python scripts/costume_relief_blender.py -- raw/costume_relief/garments.json raw/costume_relief/render.png raw/costume_relief/views

衣服是封闭的整件：正面浮雕 + 背面（平滑的起伏 + 模糊掉扣子细褶的背面贴图），在轮廓上接起来（以后能给网页里的人物穿）。
风格按小镇的"粉彩对称"规范：粉色衬底 #E8A5A5、奶白展台 #F4EBDD、淡杏色环境光 #F6E7DC、地面暖灰 #CFC4B8；
全部哑光、柔光浅阴影；正面居中的固定机位，几件衣服左右对称排开。
"""

import json, math, sys
from pathlib import Path

import bpy
import numpy as np

PINK, CREAM, APRICOT, STONE, NAVY = "#E8A5A5", "#F4EBDD", "#F6E7DC", "#CFC4B8", "#2E3A59"
PLINTH_H = 0.25         # 展台高度
GAP = 0.12              # 下摆和展台之间露出的支架
SPACING = 1.75          # 几件衣服之间的距离


def lin(hexstr, a=1.0):
    h = hexstr.lstrip("#")
    srgb = [int(h[i:i + 2], 16) / 255 for i in (0, 2, 4)]
    return (*[c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in srgb], a)


def matte(name, hexstr, rough=0.88):
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    b = mat.node_tree.nodes["Principled BSDF"]
    b.inputs["Base Color"].default_value = lin(hexstr)
    b.inputs["Roughness"].default_value = rough
    if "Specular IOR Level" in b.inputs:
        b.inputs["Specular IOR Level"].default_value = 0.2
    return mat


def fabric(name, tex_path):
    mat = matte(name, "#ffffff", 0.92)
    nt = mat.node_tree
    img = nt.nodes.new("ShaderNodeTexImage")
    img.image = bpy.data.images.load(str(tex_path))
    img.image.alpha_mode = "NONE"      # 不用透明度：剪影外透明的像素否则会被当成黑色，在前后接缝上露出一条黑线
    nt.links.new(img.outputs["Color"], nt.nodes["Principled BSDF"].inputs["Base Color"])
    return mat


def relief_mesh(name, grid_file, x0):
    """正面浮雕 + 镜像出来的背面，在衣服轮廓上接起来，成为一个封闭的整件衣服。
    轮廓上的点（剪影外紧挨着的一圈，厚度 0）前后共用；背面用同一张贴图（从背后看就是镜像）。"""
    g = np.load(grid_file)
    z, m, px = g["z"], g["mask"], float(g["px"])
    zb = g["zb"] if "zb" in g else z                         # 背面的高度（旧文件没有就用正面的）
    h, w = m.shape
    rows = np.where(m.any(1))[0]
    top_cols = np.where(m[rows[0]])[0]
    cx = (top_cols.min() + top_cols.max()) / 2              # 以肩膀正中为中轴
    top = PLINTH_H + GAP + (h - 1) * px
    # 轮廓外紧挨的一圈（上下左右斜角 8 个方向，只要挨着剪影就算）：前后两半在这圈上缝起来
    pad = np.pad(m, 1)
    near_mask = np.zeros_like(m)
    for di in (-1, 0, 1):
        for dj in (-1, 0, 1):
            near_mask |= pad[1 + di:1 + di + h, 1 + dj:1 + dj + w]
    front = -np.ones((h, w), int)
    back = -np.ones((h, w), int)
    verts, uvs, rim = [], [], set()
    for i in range(h):
        for j in range(w):
            if near_mask[i, j]:
                x, zz, uv = x0 + (j - cx) * px, top - i * px, ((j + 0.5) / w, 1 - (i + 0.5) / h)
                front[i, j] = len(verts)
                verts.append((x, -float(z[i, j]), zz)); uvs.append(uv)
                if m[i, j]:                                  # 剪影里面的点：背面另做一个
                    back[i, j] = len(verts)
                    verts.append((x, float(zb[i, j]), zz)); uvs.append(uv)
                else:                                        # 轮廓外紧挨的一圈：厚度 0，前后共用
                    back[i, j] = front[i, j]
                    rim.add(front[i, j])
    faces, back_face = [], []
    for i in range(h - 1):
        for j in range(w - 1):
            if m[i:i + 2, j:j + 2].sum() == 0:                 # 四个角至少一个在剪影里才连面，接缝处不留洞
                continue
            q = (front[i, j], front[i, j + 1], front[i + 1, j + 1], front[i + 1, j])
            b = (back[i, j], back[i + 1, j], back[i + 1, j + 1], back[i, j + 1])   # 背面反过来绕，法线朝外
            if min(q) < 0:
                continue
            # 拆成两个三角形；三个角都在轮廓圈上的三角形前后会重合成两片反向的面（渲染出一条深色接缝），不要
            for tf, tb in (((q[0], q[1], q[2]), (b[0], b[2], b[3])), ((q[0], q[2], q[3]), (b[0], b[1], b[2]))):
                if all(v in rim for v in tf):
                    continue
                faces.append(tf); faces.append(tb)
                back_face.extend((False, True))
    me = bpy.data.meshes.new(name)
    me.from_pydata(verts, [], faces)
    me.validate()
    uv = me.uv_layers.new(name="UVMap")
    for poly in me.polygons:
        for li in poly.loop_indices:
            uv.data[li].uv = uvs[me.loops[li].vertex_index]
        poly.use_smooth = True
        poly.material_index = int(back_face[poly.index])    # 0 = 正面贴图，1 = 背面贴图
    ob = bpy.data.objects.new(name, me)
    bpy.context.collection.objects.link(ob)

    # 轮廓一圈（和它往里两圈）单独磨平：像素网格的锯齿边在侧面会变成一根根尖刺
    near = set(rim)
    for _ in range(2):
        ring = set()
        for e in me.edges:
            a, b2 = e.vertices
            if a in near or b2 in near:
                ring.update((a, b2))
        near |= ring
    vg = ob.vertex_groups.new(name="rim")
    vg.add([int(v) for v in sorted(near)], 1.0, "REPLACE")
    sm = ob.modifiers.new("rim_smooth", "SMOOTH")
    sm.vertex_group, sm.factor, sm.iterations = "rim", 0.9, 12
    return ob, top, float(z[rows[0]].max()), len(faces)


def add(prim, mat, **kw):
    getattr(bpy.ops.mesh, prim)(**kw)
    ob = bpy.context.object
    ob.data.materials.append(mat)
    bpy.ops.object.shade_smooth()
    return ob


def stand(x0, top, depth, cream, navy):
    add("primitive_cube_add", cream, size=1, location=(x0, 0.1, PLINTH_H / 2)).scale = (1.25, 0.9, PLINTH_H)
    add("primitive_cylinder_add", navy, radius=0.012, depth=GAP + 0.4, location=(x0, 0, PLINTH_H + (GAP + 0.4) / 2))
    neck = add("primitive_cylinder_add", cream, radius=0.055, depth=0.16, location=(x0, 0, top + 0.05))
    head = add("primitive_uv_sphere_add", cream, radius=0.1, segments=32, ring_count=16,
               location=(x0, 0, top + 0.2))
    head.scale = (0.85, 0.95, 1.15)


def scene(n):
    pink, stone = matte("pink", PINK), matte("stone", STONE)
    width = (n - 1) * SPACING + 1.9
    add("primitive_plane_add", stone, size=1, location=(0, 0, 0)).scale = (width + 6, 14, 1)
    wall = add("primitive_plane_add", pink, size=1, location=(0, 1.0, 2.0))
    wall.rotation_euler = (math.radians(90), 0, 0)
    wall.scale = (width + 6, 4.5, 1)

    world = bpy.data.worlds.new("world")
    world.use_nodes = True
    bg = world.node_tree.nodes["Background"]
    bg.inputs["Color"].default_value = lin(APRICOT)
    bg.inputs["Strength"].default_value = 1.0
    bpy.context.scene.world = world

    sun_d = bpy.data.lights.new("sun", "SUN")
    sun_d.energy, sun_d.angle = 1.6, math.radians(25)        # 很柔的斜射太阳，阴影浅而软
    sun_d.color = lin("#FFF4EA")[:3]
    sun = bpy.data.objects.new("sun", sun_d)
    bpy.context.collection.objects.link(sun)
    sun.rotation_euler = (math.radians(50), 0, math.radians(-25))

    cam_d = bpy.data.cameras.new("cam")
    cam_d.lens = 50
    cam = bpy.data.objects.new("cam", cam_d)
    bpy.context.collection.objects.link(cam)
    dist = (width / 2) / math.tan(math.radians(19.8)) * 0.92     # 画面宽度刚好装下几件衣服和展台
    cam.location = (0, -dist, 1.2)
    cam.rotation_euler = (math.radians(90), 0, 0)             # 正面、水平、居中
    bpy.context.scene.camera = cam


def render(out, w=1800, h=900):
    sc = bpy.context.scene
    for engine in ("BLENDER_EEVEE", "BLENDER_EEVEE_NEXT"):
        try:
            sc.render.engine = engine
            break
        except TypeError:
            continue
    sc.render.resolution_x, sc.render.resolution_y = w, h
    sc.view_settings.view_transform = "Standard"
    sc.render.filepath = str(out)
    bpy.ops.render.render(write_still=True)


def build(items, root):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    cream, navy = matte("cream", CREAM), matte("navy", NAVY, 0.6)
    n = len(items)
    tris = 0
    for k, it in enumerate(items):
        x0 = (k - (n - 1) / 2) * SPACING
        ob, top, depth, t = relief_mesh(f"garment_{k}", root / it["grid"], x0)
        ob.data.materials.append(fabric(f"fabric_{k}", root / it["texture"]))
        ob.data.materials.append(fabric(f"fabric_{k}_back", root / it.get("texture_back", it["texture"])))
        stand(x0, top, depth, cream, navy)
        tris += t
    scene(n)
    print(f"衣服共 {tris} 个三角面")


def render_views(out_dir, n, angles=(0, 45, 90, 135, 180)):
    """检查用：绕中间那件衣服转一圈，从几个角度各拍一张；再从斜前方 30° 拍整排"""
    import mathutils
    out_dir.mkdir(parents=True, exist_ok=True)
    cam = bpy.context.scene.camera
    wall = next(o for o in bpy.data.objects
                if o.type == "MESH" and o.data.materials and o.data.materials[0].name == "pink")
    target = mathutils.Vector((0, 0, 1.05))
    for a in angles:
        wall.hide_render = a >= 90                          # 转到侧面、背面时墙会挡住镜头
        r = math.radians(a)
        dist = 3.6 if a in (0, 180) else 4.4                 # 侧面时离得远一点，免得挨着旁边那件
        cam.location = target + mathutils.Vector((dist * math.sin(r), -dist * math.cos(r), 0.35))
        cam.rotation_euler = (target - cam.location).to_track_quat("-Z", "Y").to_euler()
        render(out_dir / f"view_{a:03d}.png", 900, 1100)
    wall.hide_render = False
    r = math.radians(30)
    d = 7.5
    target = mathutils.Vector((0, 0, 1.0))
    cam.location = target + mathutils.Vector((d * math.sin(r), -d * math.cos(r), 0.8))
    cam.rotation_euler = (target - cam.location).to_track_quat("-Z", "Y").to_euler()
    render(out_dir / "view_row_30.png", 1800, 900)


if __name__ == "__main__":
    argv = sys.argv[sys.argv.index("--") + 1:]
    src, out = Path(argv[0]).resolve(), Path(argv[1]).resolve()
    items = json.load(open(src))
    root = next(p for p in src.parents if (p / "scripts").is_dir())   # 往上找到 6_News_Town/
    build(items, root)
    render(out)
    if len(argv) > 2:                                      # 第 3 个参数：多视角图存到哪个文件夹
        render_views(Path(argv[2]).resolve(), len(items))
