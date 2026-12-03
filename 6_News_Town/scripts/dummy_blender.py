"""
假的 Blender 任务（配合 dummy_backend.py 测试 server.py 的 Blender 队列）。

做 5 步，每步停一下并写 progress.json，最后渲染一张小图 result.png。
  Blender -b -P dummy_blender.py -- <结果文件夹>
"""

import json, sys, time
from pathlib import Path

import bpy

out = Path(sys.argv[sys.argv.index("--") + 1])
out.mkdir(parents=True, exist_ok=True)


def progress(p, step):
    (out / "progress.json").write_text(json.dumps({"progress": p, "step": step}), encoding="utf-8")


progress(0.0, "清空场景")
bpy.ops.wm.read_homefile(use_empty=True, use_factory_startup=True)   # MCP 不允许 read_factory_settings
for k in range(1, 4):
    time.sleep(1)
    bpy.ops.mesh.primitive_cube_add(location=(k * 2.5 - 5, 0, 0))
    progress(k / 5, f"放第 {k} 个方块")

sc = bpy.context.scene
cam = bpy.data.objects.new("Cam", bpy.data.cameras.new("Cam"))
sc.collection.objects.link(cam)
cam.location, cam.rotation_euler = (0, -12, 4), (1.25, 0, 0)
sc.camera = cam
sc.render.engine = "BLENDER_WORKBENCH"
sc.render.resolution_x, sc.render.resolution_y = 320, 180
sc.render.filepath = str(out / "result.png")
progress(0.8, "渲染")
bpy.ops.render.render(write_still=True)
progress(1.0, "完成")
