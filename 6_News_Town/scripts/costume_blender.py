"""
服装店 · Blender 部分：读 garments.json，把每件衣服的剪影轮廓转成 3D，穿在简易人台上，渲染一张图

后台运行（3_costume_3d_test.py 会自动调用）：
    Blender -b --python scripts/costume_blender.py -- raw/costume_3d/garments.json raw/costume_3d/render.png

garments.json 里每件衣服：
    profile   [[v, 半宽], ...]  v = 0 肩膀 → 1 下摆；半宽以衣服高度为 1
    colors    新闻配图的颜色（第 1 个是布料底色）
    texture   印花贴图（句子笔迹），路径相对 6_News_Town/
"""

import json, math, sys
from pathlib import Path

import bpy

GARMENT_H = 1.35        # 衣服高度（米），大约是真人从肩到脚踝
BASE_Z = 0.12           # 下摆离地高度（人台支架露出来的一段）
SEGMENTS = 64           # 一圈分多少段
SPACING = 1.55          # 几件衣服之间的距离
TILE = (4, 6)           # 印花在一圈 / 从上到下各重复几次


def depth_ratio(v):
    """前后厚度 ÷ 左右宽度：上身扁一些，裙子接近圆"""
    return 0.62 if v < 0.3 else 0.62 + (v - 0.3) / 0.7 * 0.25


def hex_rgba(h):
    h = h.lstrip("#")
    srgb = [int(h[i:i + 2], 16) / 255 for i in (0, 2, 4)]
    lin = [c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in srgb]   # Blender 颜色用线性值
    return (*lin, 1.0)


def clear_scene():
    bpy.ops.wm.read_factory_settings(use_empty=True)


def fabric(name, tex_path):
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    nt = mat.node_tree
    bsdf = nt.nodes["Principled BSDF"]
    bsdf.inputs["Roughness"].default_value = 0.75
    img = nt.nodes.new("ShaderNodeTexImage")
    img.image = bpy.data.images.load(str(tex_path))
    uv = nt.nodes.new("ShaderNodeTexCoord")
    mp = nt.nodes.new("ShaderNodeMapping")
    mp.inputs["Scale"].default_value = (TILE[0], TILE[1], 1)
    nt.links.new(uv.outputs["UV"], mp.inputs["Vector"])
    nt.links.new(mp.outputs["Vector"], img.inputs["Vector"])
    nt.links.new(img.outputs["Color"], bsdf.inputs["Base Color"])
    return mat


def plain(name, rgba, rough=0.5):
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    b = mat.node_tree.nodes["Principled BSDF"]
    b.inputs["Base Color"].default_value = rgba
    b.inputs["Roughness"].default_value = rough
    return mat


def garment_mesh(name, profile, x0):
    """每一行轮廓转一圈成一个椭圆环，相邻两环连成四边形；多留一列顶点给贴图的接缝"""
    verts, uvs = [], []
    top = BASE_Z + GARMENT_H
    for v, hw in profile:
        rx = max(hw * GARMENT_H, 0.02)
        ry = rx * depth_ratio(v)
        z = top - v * GARMENT_H
        for j in range(SEGMENTS + 1):
            a = 2 * math.pi * j / SEGMENTS
            verts.append((x0 + rx * math.sin(a), -ry * math.cos(a), z))
    n = SEGMENTS + 1
    faces = []
    for i in range(len(profile) - 1):
        for j in range(SEGMENTS):
            a, b = i * n + j, i * n + j + 1
            faces.append((a, b, b + n, a + n))
    me = bpy.data.meshes.new(name)
    me.from_pydata(verts, [], faces)
    uv_layer = me.uv_layers.new(name="UVMap")
    for poly in me.polygons:
        for li in poly.loop_indices:
            vi = me.loops[li].vertex_index
            i, j = divmod(vi, n)
            uv_layer.data[li].uv = (j / SEGMENTS, 1 - profile[i][0])
    me.update()
    for p in me.polygons:
        p.use_smooth = True
    ob = bpy.data.objects.new(name, me)
    bpy.context.collection.objects.link(ob)
    return ob


def mannequin(x0, top_rx, mat):
    """简易人台：脖子 + 头 + 支架 + 底座（和 Met 照片里的人台差不多）"""
    top = BASE_Z + GARMENT_H
    neck_r = max(top_rx * 0.35, 0.045)
    bpy.ops.mesh.primitive_cylinder_add(radius=neck_r, depth=0.16, location=(x0, 0, top + 0.06))
    bpy.context.object.data.materials.append(mat)
    bpy.ops.mesh.primitive_uv_sphere_add(radius=0.1, location=(x0, 0, top + 0.21), segments=32, ring_count=16)
    bpy.context.object.scale = (0.85, 0.95, 1.15)
    bpy.context.object.data.materials.append(mat)
    bpy.ops.mesh.primitive_cylinder_add(radius=0.015, depth=BASE_Z + 0.3, location=(x0, 0, (BASE_Z + 0.3) / 2))
    bpy.context.object.data.materials.append(mat)
    bpy.ops.mesh.primitive_cylinder_add(radius=0.22, depth=0.025, location=(x0, 0, 0.0125))
    bpy.context.object.data.materials.append(mat)
    for ob in bpy.context.selected_objects:
        bpy.ops.object.shade_smooth()


def stage(n):
    bpy.ops.mesh.primitive_plane_add(size=30, location=(0, 0, 0))
    bpy.context.object.data.materials.append(plain("floor", (0.55, 0.55, 0.55, 1), 0.9))
    width = (n - 1) * SPACING
    cam_data = bpy.data.cameras.new("cam")
    cam_data.lens = 50
    cam = bpy.data.objects.new("cam", cam_data)
    bpy.context.collection.objects.link(cam)
    cam.location = (0, -(width + 3.2) * 1.15, 1.05)
    cam.rotation_euler = (math.radians(88), 0, 0)
    bpy.context.scene.camera = cam
    for loc, energy, size in (((-2.5, -4, 4.5), 900, 4), ((3, -3, 3), 350, 3), ((0, 3, 4), 400, 4)):
        ld = bpy.data.lights.new("light", "AREA")
        ld.energy, ld.size = energy, size
        lo = bpy.data.objects.new("light", ld)
        bpy.context.collection.objects.link(lo)
        lo.location = loc
        d = [-c for c in loc]
        lo.rotation_euler = (math.atan2(math.hypot(d[0], d[1]), -d[2]) * -1 + math.pi, 0, math.atan2(d[0], -d[1]))
        lo.rotation_mode = "XYZ"
        # 朝向原点附近
        dirv = (0 - loc[0], 0 - loc[1], 1.0 - loc[2])
        import mathutils
        lo.rotation_euler = mathutils.Vector(dirv).to_track_quat("-Z", "Y").to_euler()
    world = bpy.data.worlds.new("world")
    world.use_nodes = True
    world.node_tree.nodes["Background"].inputs["Color"].default_value = (0.82, 0.82, 0.82, 1)
    world.node_tree.nodes["Background"].inputs["Strength"].default_value = 0.6
    bpy.context.scene.world = world


def render(out, w=1800, h=820):
    sc = bpy.context.scene
    for engine in ("BLENDER_EEVEE", "BLENDER_EEVEE_NEXT"):
        try:
            sc.render.engine = engine
            break
        except TypeError:
            continue
    sc.render.resolution_x, sc.render.resolution_y = w, h
    sc.view_settings.view_transform = "Standard"           # 颜色和配图取的颜色一致，不被调色
    sc.render.filepath = str(out)
    bpy.ops.render.render(write_still=True)


def build(items, root):
    clear_scene()
    form = plain("mannequin", (0.86, 0.84, 0.80, 1), 0.6)
    n = len(items)
    for k, it in enumerate(items):
        x0 = (k - (n - 1) / 2) * SPACING
        ob = garment_mesh(f"garment_{k}", it["profile"], x0)
        ob.data.materials.append(fabric(f"fabric_{k}", root / it["texture"]))
        mannequin(x0, it["profile"][0][1] * GARMENT_H, form)
    stage(n)


if __name__ == "__main__":
    argv = sys.argv[sys.argv.index("--") + 1:]
    src, out = Path(argv[0]).resolve(), Path(argv[1]).resolve()
    root = src.parents[2]                                   # raw/costume_3d/garments.json → 6_News_Town/
    build(json.load(open(src)), root)
    render(out)
