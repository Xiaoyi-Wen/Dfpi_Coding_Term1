"""
餐厅 · 玻璃柜食材库（预先做好，一次性）
================================================
进店后玻璃柜里展示"今日食材"：袋里每篇新闻配到的那一块食物，单独一件。
为了进店马上就能看到（不等 Blender 排队），把食物库里每个扫描模型事先各导出一个小 glb：

  - 和摆盘一样按**真实重量**缩放、最薄方向转竖直平躺（直接用 food_plate_blender.add_food）；
  - 底面在 y = 0，水平方向居中在原点；单位米，y 朝上（glTF）；
  - 减面到 ≤ TRIS 个三角面，贴图缩到 ≤ TEX 像素（JPEG）。

输出 raw/restaurant/ingredients/<模型文件夹名>.glb（raw/ 不上传），
另渲染一张同名 .png 小图（400 × 400，透明背景，斜上方看），给菜单书配图。
网页按 matches.json 里的 "model"（如 id-63-meatball-37g/poly.obj）取文件夹名找到对应文件。

后台运行（在 6_News_Town 文件夹里）：
    /Applications/Blender.app/Contents/MacOS/Blender -b -P scripts/food_ingredients_blender.py -- [模型文件夹名 ...]
  不给名字 = 整个食物库；已有的文件跳过（--force 重做）。
"""

import math, sys
from pathlib import Path

import bpy


def _script_dir(name):
    """找到本脚本所在的文件夹：优先 __file__，否则从 Blender 文本编辑器里打开的同名文件推出来。"""
    f = globals().get("__file__")
    if f and Path(f).is_file():
        return Path(f).resolve().parent
    for t in bpy.data.texts:
        if t.filepath and Path(bpy.path.abspath(t.filepath)).name == name:
            return Path(bpy.path.abspath(t.filepath)).resolve().parent
    raise RuntimeError(f"找不到 {name} 所在的文件夹：请在 Blender → Scripting 里用 Open 打开磁盘上的 {name} 再运行")


SCRIPTS = _script_dir("food_ingredients_blender.py")
sys.path.insert(0, str(SCRIPTS))
import food_plate_blender as plate                    # noqa: E402
from food_match import FoodMatcher                     # noqa: E402

OUT = SCRIPTS.parent / "raw" / "restaurant" / "ingredients"
TRIS = 8_000          # 每件食材的三角面上限（一袋最多 8 件 → 柜里约 6 万面）
TEX = 512             # 贴图边长上限
THUMB = 400           # 小图边长（像素）


def render_thumb(sc, ob, path):
    """透明背景的小图：从斜上方 35° 看，镜头距离按食物外框装满画面"""
    from mathutils import Vector
    bpy.context.view_layer.update()
    pts = [ob.matrix_world @ Vector(c) for c in ob.bound_box]
    lo = Vector([min(p[k] for p in pts) for k in range(3)]); hi = Vector([max(p[k] for p in pts) for k in range(3)])
    center, radius = (lo + hi) / 2, (hi - lo).length / 2
    cam = bpy.data.objects.new("Camera", bpy.data.cameras.new("Camera"))
    sc.collection.objects.link(cam)
    cam.data.lens = 50
    dist = radius / math.sin(math.atan(18 / 50)) * 1.08
    cam.data.clip_start = dist / 50                    # 默认 10 cm 会把很小的食物（1 g 的碎块）整个裁掉
    elev = math.radians(35)
    cam.location = center + Vector((0, -dist * math.cos(elev), dist * math.sin(elev)))
    cam.rotation_euler = (Vector(center) - cam.location).to_track_quat("-Z", "Y").to_euler()
    sc.camera = cam
    sun = bpy.data.objects.new("Sun", bpy.data.lights.new("Sun", "SUN"))
    sc.collection.objects.link(sun)
    sun.data.energy = 2.2; sun.data.angle = math.radians(20)
    sun.rotation_euler = (math.radians(40), 0, math.radians(-25))
    sc.render.film_transparent = True
    sc.render.resolution_x = sc.render.resolution_y = THUMB
    sc.render.image_settings.file_format = "PNG"
    sc.render.image_settings.color_mode = "RGBA"
    sc.render.filepath = str(path)
    bpy.ops.render.render(write_still=True)


def export_one(food, model, path):
    sc = plate.new_scene()
    m = {"food": food, "id": "x", "model": f"{model['folder']}/{model['obj']}", "weight_g": model["weight_g"]}
    ob, size_cm, _ = plate.add_food(m, 0.0, 0.0)
    # add_food 把底面放在盘面高度（PLATE_TOP）上，这里挪到 0
    ob.location.z -= plate.PLATE_TOP
    render_thumb(sc, ob, path.with_suffix(".png"))              # 先用原模型渲染小图，再减面导出
    n = plate.tri_count(ob)
    if n > TRIS:
        d = ob.modifiers.new("decimate", "DECIMATE")
        d.ratio = TRIS / n
        with bpy.context.temp_override(object=ob, active_object=ob):
            bpy.ops.object.modifier_apply(modifier=d.name)
    for img in bpy.data.images:
        w, h = img.size
        if max(w, h) > TEX:
            k = TEX / max(w, h)
            img.scale(max(1, round(w * k)), max(1, round(h * k)))
    bpy.ops.object.select_all(action="DESELECT")
    ob.select_set(True)
    bpy.ops.export_scene.gltf(filepath=str(path), export_format="GLB", use_selection=True,
                              export_image_format="JPEG", export_apply=True,
                              export_cameras=False, export_lights=False)
    return plate.tri_count(ob), size_cm


def main(args):
    force = "--force" in args
    names = [a for a in args if a != "--force"]
    OUT.mkdir(parents=True, exist_ok=True)
    todo = [(t, m) for t, f in FoodMatcher().foods.items() for m in f["models"]]
    if names:
        todo = [(t, m) for t, m in todo if m["folder"] in names]
    for i, (food, model) in enumerate(todo, 1):
        path = OUT / f"{model['folder']}.glb"
        if path.exists() and path.with_suffix(".png").exists() and not force:
            continue
        tris, size = export_one(food, model, path)
        print(f"[食材 {i}/{len(todo)}] {model['folder']}：{tris} 面，{path.stat().st_size / 1e3:.0f} KB，尺寸 {size} cm")


if __name__ == "__main__" and "--" in sys.argv:
    main(sys.argv[sys.argv.index("--") + 1:])
