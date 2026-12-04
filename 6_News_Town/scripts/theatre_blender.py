"""
剧院 · Blender 渲染一场演出（粉彩版 News Ball）：show.json + show.wav → show.mp4（21 秒，带声音）

由 server.py 经 MCP 发给开着的 Blender 执行（效果等于 Blender -b -P theatre_blender.py -- <结果文件夹>）。
show.json 由 theatre_backend.py 的 start() 做好；这里只搭舞台、设动画、渲染。

舞台（"粉彩对称小镇"风格：全部哑光、柔光、不用发光霓虹和雾）
  台口      酒红 #8C3B4A 的拱框 + 奶白线脚，两边酒红幕布（一褶一褶），上沿扇形垂幔
  台面      奶白 #F4EBDD 木地板；后墙淡杏 #F6E7DC
  舞者      SMPL 人体，服装 = 卡片 palette；第 1 帧排成一排亮相（姿势 = 和笔迹最像的那一帧），
            开跳后沿自己的笔迹动线走（show.json 的 path，由 theatre_backend.py 排好）：大家步速差不多（每秒约 0.7 米），
            走到尽头沿原路折返、来回走，谢幕时停在最后走到的位置
  地面总谱  台前 16 列 × 台上话题行的小方砖：话题敲响时亮成这篇新闻的颜色，再慢慢退回奶白
  追光      每位舞者一盏柔和的聚光，颜色取自自己的服装；自己话题敲响时变亮
  背景 VJ   后墙前一块奶白边框的屏：每个话题一列圆点灯，敲响时亮起往上冲；底色跟着最近敲响的话题染色（沿用项目 5 的 LED 墙，改成粉彩）
  镜头      正面居中对称（小镇的签名构图），整场不动（推近会让两边幕布的边一像素一像素地爬，看着像闪）
  时间      合跳 13 小节（每小节正好是一段 1.5 秒的循环，所以每小节开头都回到亮相姿势）+ 谢幕 1 小节（停在亮相姿势）

运行：
  经 server.py（正式）：自动
  测试（只渲染几张图、计时）：Blender -b -P scripts/theatre_blender.py -- <结果文件夹> --test 3
输出（都在 <结果文件夹>/）：
  lineup.png   第 1 帧静帧 = 亮相（先渲染这张，网页马上就能显示）
  layout.json  亮相时每位舞者在画面里的位置（0–1，左下为原点），网页按它摆标签
  show.mp4     整场视频；运行中写 progress.json；出错写 error.json
"""
import importlib.util, json, math, sys, time, traceback
from pathlib import Path
import numpy as np
import bpy


def _script_dir(name):
    """找到本脚本所在的文件夹：优先 __file__，否则从 Blender 文本编辑器里打开的同名文件推出来"""
    f = globals().get("__file__")
    if f and Path(f).is_file():
        return Path(f).resolve().parent
    for t in bpy.data.texts:
        if t.filepath and Path(bpy.path.abspath(t.filepath)).name == name:
            return Path(bpy.path.abspath(t.filepath)).resolve().parent
    raise RuntimeError(f"找不到 {name} 所在的文件夹：请在 Blender → Scripting 里用 Open 打开磁盘上的 {name} 再运行")


HERE = _script_dir("theatre_blender.py")
REPO = HERE.parent.parent
P5 = REPO / "5_News_Dance"

# 调色板（和 web/lib/town_style.js 一致）
CREAM, APRICOT, WINE, INK, GROUND = "#F4EBDD", "#F6E7DC", "#8C3B4A", "#2E3A59", "#CFC4B8"


def lin(h):
    """#RRGGBB → Blender 用的线性颜色"""
    h = h.lstrip("#"); c = [int(h[i:i + 2], 16) / 255 for i in (0, 2, 4)]
    return tuple(v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4 for v in c)


def pastel(rgb, k=0.45):
    """把一个鲜艳颜色往奶白里调（灯光、方砖用），避免"霓虹"感"""
    c = np.array(lin(CREAM)); return tuple(np.array(rgb) * (1 - k) + c * k)


def _p5_stage():
    """借用项目 5 8_blender_stage.py 的 SMPL 类（含姿势修正形变，输出 Blender 的 z 朝上坐标）"""
    spec = importlib.util.spec_from_file_location("p5_stage", P5 / "scripts" / "8_blender_stage.py")
    m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m); return m


# ---------------------------------------------------------------- 参数
def parse_args(argv):
    a = argv[argv.index("--") + 1:] if "--" in argv else []
    opt = {"show": Path(a[0]) if a else None, "test": 0, "res": (1280, 720), "fps": 24, "samples": 16}
    i = 1
    while i < len(a):
        if a[i] == "--test": opt["test"] = int(a[i + 1]); i += 2
        elif a[i] == "--res": w, h = a[i + 1].split("x"); opt["res"] = (int(w), int(h)); i += 2
        elif a[i] == "--fps": opt["fps"] = int(a[i + 1]); i += 2
        elif a[i] == "--samples": opt["samples"] = int(a[i + 1]); i += 2
        else: i += 1
    return opt


# ---------------------------------------------------------------- 小工具
def matte(name, color, rough=0.85, use_object_color=False):
    m = bpy.data.materials.new(name); m.use_nodes = True
    nt = m.node_tree; pb = nt.nodes["Principled BSDF"]
    pb.inputs["Roughness"].default_value = rough
    if use_object_color:
        oi = nt.nodes.new("ShaderNodeObjectInfo"); nt.links.new(oi.outputs["Color"], pb.inputs["Base Color"])
    else:
        pb.inputs["Base Color"].default_value = (*color, 1)
    return m


def box(name, size, loc, mat, coll):
    bpy.ops.mesh.primitive_cube_add(size=1, location=loc)
    ob = bpy.context.object; ob.name = name; ob.scale = size
    ob.data.materials.append(mat)
    for c in list(ob.users_collection): c.objects.unlink(ob)
    coll.objects.link(ob)
    return ob


def cyl(name, r, h, loc, mat, coll, verts=24):
    bpy.ops.mesh.primitive_cylinder_add(vertices=verts, radius=r, depth=h, location=loc)
    ob = bpy.context.object; ob.name = name; ob.data.materials.append(mat)
    for c in list(ob.users_collection): c.objects.unlink(ob)
    coll.objects.link(ob)
    return ob


_CTX = None


def reset():
    """清空成空白场景（写法照后端交接文档 12-04）。MCP 插件不允许 read_factory_settings，用 read_homefile；
    经 MCP 在开着的 Blender 里跑时，read_homefile 之后当前窗口会变成空，要窗口的操作会报 context is incorrect，
    所以清完把窗口接回来（-b 后台没有窗口，跳过）。"""
    global _CTX
    bpy.ops.wm.read_homefile(use_empty=True, use_factory_startup=True)
    wm = bpy.context.window_manager
    if bpy.context.window is None and wm.windows:
        w = wm.windows[0]
        _CTX = bpy.context.temp_override(window=w, screen=w.screen)
        _CTX.__enter__()
    return bpy.context.scene


def setup_render(sc, opt, total_frames):
    engines = [e.identifier for e in bpy.types.RenderSettings.bl_rna.properties["engine"].enum_items]
    sc.render.engine = "BLENDER_EEVEE" if "BLENDER_EEVEE" in engines else "BLENDER_EEVEE_NEXT"
    sc.render.resolution_x, sc.render.resolution_y = opt["res"]; sc.render.resolution_percentage = 100
    sc.render.fps = opt["fps"]; sc.frame_start = 1; sc.frame_end = total_frames
    ee = sc.eevee
    for k, v in [("taa_render_samples", opt["samples"]), ("use_shadows", True), ("use_raytracing", False),
                 ("shadow_ray_count", 2), ("shadow_step_count", 6)]:
        if hasattr(ee, k):
            try: setattr(ee, k, v)
            except Exception: pass
    for vt in ("Khronos PBR Neutral", "Standard"):     # 和网页 town_style.js 的 NeutralToneMapping 是同一种色调映射：颜色接近调色板
        try: sc.view_settings.view_transform = vt; break
        except TypeError: pass
    sc.view_settings.look = "None"; sc.view_settings.exposure = 0.0


def setup_world(sc):
    w = bpy.data.worlds.new("Theatre"); sc.world = w; w.use_nodes = True
    bg = w.node_tree.nodes["Background"]
    bg.inputs["Color"].default_value = (*lin(APRICOT), 1); bg.inputs["Strength"].default_value = 0.55


def setup_output(sc, show_dir):
    """H.264 视频 + AAC 声音（show.wav 放进视频编辑器，渲染时一起混进 mp4；做法同项目 5）"""
    se = sc.sequence_editor_create()
    seqs = se.strips if hasattr(se, "strips") else se.sequences
    for old in list(seqs): seqs.remove(old)
    seqs.new_sound("music", str(show_dir / "show.wav"), 1, 1)
    im = sc.render.image_settings
    if hasattr(im, "media_type"): im.media_type = "VIDEO"
    im.file_format = "FFMPEG"
    sc.render.ffmpeg.format = "MPEG4"; sc.render.ffmpeg.codec = "H264"; sc.render.ffmpeg.constant_rate_factor = "HIGH"
    sc.render.ffmpeg.audio_codec = "AAC"; sc.render.ffmpeg.audio_bitrate = 192
    sc.render.filepath = str(show_dir / "show_rendering.mp4")
    sc.render.use_sequencer = True        # 只有声音条时画面仍是 3D 场景，但声音会混进去


# ---------------------------------------------------------------- 舞台
def build_stage(coll, width, n_topics):
    """台口、幕布、地板、后墙。台口内宽 width，舞者站在 y = 0，观众在 -y 方向"""
    wine, cream, apricot = matte("Wine", lin(WINE)), matte("Cream", lin(CREAM)), matte("Apricot", lin(APRICOT), 0.95)
    boards = matte("Boards", lin(CREAM), 0.75)
    H = 7.2; half = width / 2
    box("StageFloor", (width + 6, 9, 0.6), (0, 1.5, -0.3), boards, coll)
    for k in range(int(width + 6)):                                   # 木地板的缝：细细的暖灰线
        box(f"Seam{k}", (0.012, 9, 0.002), (-(width + 6) / 2 + k + 0.5, 1.5, 0.001), matte(f"SeamM{k}", lin(GROUND)) if k == 0 else bpy.data.materials["SeamM0"], coll)
    box("StageApron", (width + 6, 0.5, 1.1), (0, -3.25, -0.55), cream, coll)     # 台唇：奶白，台面高出观众席 1 米
    box("Stalls", (width + 30, 30, 0.2), (0, -18.5, -1.1), matte("Stalls", lin(GROUND), 0.95), coll)   # 观众席地面：暖灰
    box("BackWall", (width + 8, 0.3, H + 2), (0, 5.8, H / 2), apricot, coll)
    # 台口拱框：两根酒红方柱 + 顶梁，奶白线脚
    for sx in (-1, 1):
        box(f"Pillar{sx}", (1.4, 0.8, H + 1.5), (sx * (half + 0.7), -3.0, (H + 1.5) / 2), wine, coll)
        # 线脚往台口里多伸 1 厘米：原来它和酒红方柱的内侧面在同一个平面上，渲染时两种颜色逐帧抢着显示（画面两边一直闪；用户 12-04 发现）
        box(f"PillarTrim{sx}", (0.14, 0.84, H), (sx * (half + 0.05), -3.0, H / 2), cream, coll)
        box(f"PillarBase{sx}", (1.6, 0.95, 0.35), (sx * (half + 0.7), -3.0, 0.175), cream, coll)
    box("Header", (width + 2.8, 0.8, 1.5), (0, -3.0, H + 0.75), wine, coll)
    box("HeaderTrim", (width, 0.84, 0.14), (0, -3.0, H + 0.05), cream, coll)      # 同上：下沿比顶梁低 1 厘米，不再和顶梁底面重合
    # 侧幕：一排竖着的半圆柱 = 一褶一褶的酒红丝绒，收在两边
    for sx in (-1, 1):
        for k in range(5):                                            # 收在两边，只占台口边上约 0.8 米
            x = sx * (half - 0.14 - k * 0.17)
            cyl(f"Curtain{sx}_{k}", 0.13, H - 0.1, (x, -2.45 + 0.05 * (k % 2), (H - 0.1) / 2), wine, coll, 12)
    # 上沿垂幔：一排扇形（压扁的球）
    nv = int(width / 0.9)
    for k in range(nv):
        x = -half + (k + 0.5) * width / nv
        bpy.ops.mesh.primitive_uv_sphere_add(segments=16, ring_count=8, radius=width / nv / 2, location=(x, -2.6, H - 0.15))
        ob = bpy.context.object; ob.name = f"Valance{k}"; ob.scale = (1, 0.35, 0.9); ob.data.materials.append(wine)
        for c in list(ob.users_collection): c.objects.unlink(ob)
        coll.objects.link(ob)
    box("ValanceBar", (width, 0.4, 0.55), (0, -2.6, H - 0.05), wine, coll)


def build_lights(coll, dancers, width):
    # 主光：台口上方前面一盏很大的面光（柔、阴影浅）
    ld = bpy.data.lights.new("Key", "AREA"); ld.size = width; ld.size_y = 3; ld.shape = "RECTANGLE"
    ld.energy = 1600; ld.color = (1.0, 0.95, 0.9)
    ob = bpy.data.objects.new("Key", ld); coll.objects.link(ob)
    ob.location = (0, -7, 8); ob.rotation_euler = (math.radians(52), 0, 0)
    ld2 = bpy.data.lights.new("Fill", "AREA"); ld2.size = width + 4; ld2.energy = 500; ld2.color = (1.0, 0.92, 0.88)
    ob2 = bpy.data.objects.new("Fill", ld2); coll.objects.link(ob2); ob2.location = (0, 2, 9.5)
    spots = []
    for i, d in enumerate(dancers):
        sd = bpy.data.lights.new(f"Spot{i}", "SPOT"); sd.color = pastel(d["light"], 0.35)
        sd.spot_size = math.radians(26); sd.spot_blend = 0.8; sd.shadow_soft_size = 0.6; sd.energy = 0
        so = bpy.data.objects.new(f"Spot{i:02d}", sd); coll.objects.link(so)
        so.location = (d["x"], -3.5, 7.5)
        tgt = bpy.data.objects.new(f"SpotTarget{i:02d}", None); coll.objects.link(tgt); tgt.location = (d["x"], 0, 0)
        c = so.constraints.new("TRACK_TO"); c.target = tgt; c.track_axis = "TRACK_NEGATIVE_Z"; c.up_axis = "UP_Y"
        spots.append(sd)
    return spots


def build_dancers(coll, P, model):
    D = P["dancers"]; NF = P["frames_per_bar"]; obs = []
    part = np.array([0, 3, 3, 1, 3, 3, 1, 3, 3, 1, 3, 3, 1, 2, 2, 1, 2, 2, 2, 2, 2, 2, 2, 2])[np.argmax(model.W, 1)]
    for i, d in enumerate(D):
        mot = np.array(d["motion"], float)
        shapes = []
        for f in range(NF):
            tr = mot[f, 72:] - np.array([0, d["floor"], 0])
            shapes.append(model.verts(mot[f, :72], tr))
        me = bpy.data.meshes.new(f"Dancer{i}")
        me.from_pydata(shapes[0].tolist(), [], model.f.tolist())
        if hasattr(me, "shade_smooth"): me.shade_smooth()
        ob = bpy.data.objects.new(f"Dancer{i:02d}", me); coll.objects.link(ob)
        # 服装颜色：0 下身躯干 / 1 上身和头 / 2 手臂 / 3 腿（和项目 5 一样：palette 第 1 色给上身）
        pc = [d["palette"][k] for k in (1, 0, 2, 3)]
        rgb = np.array([lin(h) for h in pc])
        ca = me.color_attributes.new("costume", "FLOAT_COLOR", "POINT")
        ca.data.foreach_set("color", np.concatenate([rgb[part], np.ones((len(part), 1))], 1).ravel())
        m = bpy.data.materials.new(f"Costume{i}"); m.use_nodes = True
        nt = m.node_tree; pb = nt.nodes["Principled BSDF"]
        attr = nt.nodes.new("ShaderNodeAttribute"); attr.attribute_name = "costume"
        nt.links.new(attr.outputs["Color"], pb.inputs["Base Color"])
        pb.inputs["Roughness"].default_value = 0.8
        for nm, v in [("Sheen Weight", 0.4), ("Sheen Roughness", 0.5)]:
            if nm in pb.inputs: pb.inputs[nm].default_value = v
        me.materials.append(m)
        # 45 个形状 → 形状键；属性 pf（0…45，小节内的位置）驱动，相邻两个形状线性过渡；pf 在 44–45 之间时过渡回第 0 个（循环）
        ob.shape_key_add(name="Basis")
        for k in range(1, NF):
            sk = ob.shape_key_add(name=f"f{k:02d}"); sk.data.foreach_set("co", shapes[k].ravel())
        ob["pf"] = float(d["pose_index"])
        for k in range(1, NF):
            fc = me.shape_keys.key_blocks[f"f{k:02d}"].driver_add("value"); drv = fc.driver
            drv.type = "SCRIPTED"; v = drv.variables.new(); v.name = "pf"
            v.targets[0].id = ob; v.targets[0].data_path = '["pf"]'
            drv.expression = f"max(0, 1 - abs(pf - {k}))"
        ob.location = (d["x"], 0, 0)
        ob.rotation_euler = (0, 0, -math.radians(d["angle"]))       # 和匹配时同一个角度：从正面看就是笔迹的形状
        obs.append(ob)
    return obs


def build_vj(coll, P, width):
    """背景 VJ 屏（用户 12-04 要求舞台别太单调，沿用项目 5 的背景）。
    项目 5 是黑底 LED 墙 + 每个话题一条霓虹竖条；这里改成粉彩小镇的样子，和剧院融在一起：
      · 后墙前面一块奶白边框的大屏（像舞台布景的一部分），夹在两边侧幕中间
      · 每个台上话题一列圆点灯（3 个一排），颜色 = 这个话题的灯光色调淡；这个话题敲响时整列亮起、往上冲，再落回
      · 屏的底色是淡淡的墨蓝灰，跟着最近敲响的话题慢慢染色（项目 5 的"背景换色"）
    返回 (底屏, {话题: 点阵竖条})，动画在主流程每帧设"""
    H_LO, H_HI = 0.35, 6.4; PW = width - 0.5; PH = H_HI - H_LO; y = 5.62
    cream = bpy.data.materials["Cream"]
    # 底屏：颜色用物体颜色（每帧设），微微自发光，所以不靠台上的灯也有一点亮
    pm = bpy.data.materials.new("VJPanel"); pm.use_nodes = True; nt = pm.node_tree; pb = nt.nodes["Principled BSDF"]
    oi = nt.nodes.new("ShaderNodeObjectInfo"); pb.inputs["Roughness"].default_value = 0.9
    nt.links.new(oi.outputs["Color"], pb.inputs["Base Color"])
    em = pb.inputs.get("Emission Color") or pb.inputs.get("Emission")
    nt.links.new(oi.outputs["Color"], em); pb.inputs["Emission Strength"].default_value = 0.3
    bpy.ops.mesh.primitive_plane_add(size=1, location=(0, y, (H_LO + H_HI) / 2), rotation=(math.radians(90), 0, 0))
    panel = bpy.context.object; panel.name = "VJPanel"; panel.scale = (PW, PH, 1); panel.data.materials.append(pm)
    for c in list(panel.users_collection): c.objects.unlink(panel)
    coll.objects.link(panel)
    # 奶白边框（比底屏凸出来，面都不重合）
    fw = 0.16
    for nm, sz, loc in [("Top", (PW + 2 * fw, 0.12, fw), (0, y - 0.04, H_HI + fw / 2)), ("Bottom", (PW + 2 * fw, 0.12, fw), (0, y - 0.04, H_LO - fw / 2)),
                        ("L", (fw, 0.12, PH), (-(PW + fw) / 2, y - 0.04, (H_LO + H_HI) / 2)), ("R", (fw, 0.12, PH), ((PW + fw) / 2, y - 0.04, (H_LO + H_HI) / 2))]:
        box(f"VJFrame{nm}", sz, loc, cream, coll)
    # 点阵竖条：一块平面 + 着色器画圆点；物体颜色 = 话题色，自定义属性 vj = 亮到多高（0–1）
    dm = bpy.data.materials.new("VJDots"); dm.use_nodes = True; nt = dm.node_tree
    for k in ("surface_render_method", "blend_method"):
        try: setattr(dm, k, "DITHERED" if k == "surface_render_method" else "HASHED")
        except Exception: pass
    out = nt.nodes["Material Output"]; nt.nodes.remove(nt.nodes["Principled BSDF"])
    C = 3
    n = max(1, len(P["topics_on"])); slot = PW / n; bw = min(slot * 0.62, 1.4); cell = bw / C; R = int(PH * 0.94 / cell)
    def node(t, **kw):
        nd = nt.nodes.new(t)
        for k, v in kw.items(): setattr(nd, k, v)
        return nd
    def math_(op, a, b=None):
        m_ = node("ShaderNodeMath", operation=op)
        for i, v in enumerate((a, b)):
            if v is None: continue
            if isinstance(v, (int, float)): m_.inputs[i].default_value = v
            else: nt.links.new(v, m_.inputs[i])
        return m_.outputs[0]
    tc = node("ShaderNodeTexCoord"); sep = node("ShaderNodeSeparateXYZ"); nt.links.new(tc.outputs["Generated"], sep.inputs[0])
    gx, gy = math_("MULTIPLY", sep.outputs[0], C), math_("MULTIPLY", sep.outputs[1], R)
    dx, dy = math_("SUBTRACT", math_("FRACT", gx), 0.5), math_("SUBTRACT", math_("FRACT", gy), 0.5)
    dist = math_("SQRT", math_("ADD", math_("MULTIPLY", dx, dx), math_("MULTIPLY", dy, dy)))
    dot = math_("LESS_THAN", dist, 0.36)                                       # 圆点
    att = node("ShaderNodeAttribute", attribute_type="OBJECT", attribute_name="vj")
    row = math_("DIVIDE", math_("ADD", math_("FLOOR", gy), 0.5), R)            # 这一排圆点的高度（0–1）
    lit = math_("LESS_THAN", row, att.outputs["Fac"])
    strength = math_("ADD", 1.1, math_("MULTIPLY", lit, 1.1))                  # 亮的点明显但不刺眼
    # 没亮的点：实心，颜色 = 话题色调成很淡（几乎是底屏的颜色），只留一个淡淡的圆印。
    # 不用半透明：半透明在 EEVEE 里是随机颗粒，视频里会一闪一闪
    oi = node("ShaderNodeObjectInfo"); emis = node("ShaderNodeEmission")
    mixc = node("ShaderNodeMix", data_type="RGBA"); mixc.inputs["A"].default_value = (*np.array(pastel(lin(INK), 0.8)) * 0.95, 1)
    nt.links.new(lit, mixc.inputs["Factor"]); nt.links.new(oi.outputs["Color"], mixc.inputs["B"])
    tint = node("ShaderNodeMix", data_type="RGBA"); tint.inputs["Factor"].default_value = 0.22   # 没亮时也带一点自己话题的颜色
    nt.links.new(mixc.outputs["Result"], tint.inputs["A"]); nt.links.new(oi.outputs["Color"], tint.inputs["B"])
    nt.links.new(tint.outputs["Result"], emis.inputs["Color"]); nt.links.new(strength, emis.inputs["Strength"])
    tr = node("ShaderNodeBsdfTransparent"); mix = node("ShaderNodeMixShader")
    nt.links.new(dot, mix.inputs[0]); nt.links.new(tr.outputs[0], mix.inputs[1]); nt.links.new(emis.outputs[0], mix.inputs[2])
    nt.links.new(mix.outputs[0], out.inputs["Surface"])
    bars = {}
    for r, tp in enumerate(P["topics_on"]):
        x = -PW / 2 + slot * (r + 0.5)
        bpy.ops.mesh.primitive_plane_add(size=1, location=(x, y - 0.02, H_LO + 0.12 + R * cell / 2), rotation=(math.radians(90), 0, 0))
        ob = bpy.context.object; ob.name = f"VJ_{tp}"; ob.scale = (bw, R * cell, 1); ob.data.materials.append(dm)
        for c in list(ob.users_collection): c.objects.unlink(ob)
        coll.objects.link(ob); ob["vj"] = 0.06; bars[tp] = ob
    return panel, bars


def build_score(coll, P, width):
    """地面总谱：台前 16 列 × 话题行的小方砖"""
    tile = matte("Tile", (1, 1, 1), 0.8, use_object_color=True)
    rows = P["topics_on"]; tiles = {}
    tw = min(0.62, (width - 1) / P["steps"]); y0 = -1.4
    for r, tp in enumerate(rows):
        for s in range(P["steps"]):
            x = (s - (P["steps"] - 1) / 2) * tw
            ob = box(f"Tile_{tp}_{s}", (tw * 0.86, 0.34, 0.03), (x, y0 - r * 0.42, 0.015), tile, coll)
            ob.color = (*lin(CREAM), 1); tiles[(tp, s)] = ob
    return tiles


# ---------------------------------------------------------------- 主流程
def build_and_render(show_dir, test=0, res=(1280, 720), fps=24, samples=16):
    show_dir = Path(show_dir); t_start = time.time()
    prog = show_dir / "progress.json"
    def progress(p, step):
        json.dump({"progress": round(p, 3), "step": step}, open(prog, "w"))
    for f in ("error.json", "show_rendering.mp4"):
        if (show_dir / f).exists(): (show_dir / f).unlink()
    progress(0.02, "setting the stage")

    P = json.load(open(show_dir / "show.json"))
    D = P["dancers"]; N = len(D); BAR = P["bar_seconds"]; NF = P["frames_per_bar"]; STEPS = P["steps"]
    total_frames = int(round(P["total_bars"] * BAR * fps))
    opt = {"res": tuple(res), "fps": fps, "samples": samples}

    sc = reset()
    setup_render(sc, opt, total_frames)
    setup_world(sc)
    coll = sc.collection
    width = P["stage_width"]                                           # 台口内宽（theatre_backend.stage_width）

    stage = _p5_stage()
    model = stage.SMPL(P5 / "raw" / "smpl" / "smpl_neutral_small.npz")
    build_stage(coll, width, len(P["topics_on"]))
    progress(0.05, "dressing the dancers")
    dancers = build_dancers(coll, P, model)
    spots = build_lights(coll, D, width)
    tiles = build_score(coll, P, width)
    vj_panel, vj_bars = build_vj(coll, P, width)
    progress(0.12, "rehearsing")

    # ---------- 动画
    color_of = {tp: next(pastel(d["light"], 0.25) for d in D if d["topic"] == tp) for tp in P["topics_on"]}
    hits = []                                                          # (秒, 话题, 第几格)
    for b, pat in enumerate(P["patterns"]):
        for tp, steps in pat.items():
            hits += [(b * BAR + s * BAR / STEPS, tp, s) for s in steps]
    def fr(t): return 1 + t * fps
    paths = [np.array(d["path"], float) for d in D]
    spot_obs = [bpy.data.objects[f"Spot{i:02d}"] for i in range(N)]
    for i in range(N):                                                 # 追光直接对准舞者（跟着人走）
        bpy.data.objects[f"Spot{i:02d}"].constraints[0].target = dancers[i]
    def at(p, u):
        seg = np.linalg.norm(np.diff(p, axis=0), axis=1); cum = np.concatenate([[0], np.cumsum(seg)])
        L = cum[-1] * u; k = int(np.clip(np.searchsorted(cum, L), 1, len(p) - 1))
        s_ = (L - cum[k - 1]) / max(cum[k] - cum[k - 1], 1e-6); q = p[k - 1] + (p[k] - p[k - 1]) * min(max(s_, 0), 1)
        return float(q[0]), float(q[1])
    dance_end = P["dance_bars"] * BAR
    # 动线：大家按差不多的步速走（每秒约 WALK_SPEED 米），走到路线尽头就沿原路折返，路线短的人来回次数多（用户 12-04 选的）；
    # 原来是每人用整段合跳时间慢慢走完一遍，21 秒版本里短路线每秒才走 0.2 米，看着像没在动。
    # 开头、结尾各用 RAMP 秒慢慢起步、慢慢停下；路线特别长、按这个步速走不完一遍的人，就走快一点，保证至少走完一遍
    WALK_SPEED, RAMP = 0.7, 0.8
    lens = [float(np.linalg.norm(np.diff(p, axis=0), axis=1).sum()) for p in paths]
    speeds = [max(WALK_SPEED, L / (dance_end - RAMP)) for L in lens]
    def walked(t, v):                                                  # 到 t 秒一共走了多少米（匀加速起步、匀速、匀减速停下）
        t = min(max(t, 0.0), dance_end)
        if t < RAMP: return v * t * t / (2 * RAMP)
        if t > dance_end - RAMP: return v * (dance_end - RAMP) - v * (dance_end - t) ** 2 / (2 * RAMP)
        return v * (t - RAMP / 2)
    def along(dist, L):                                                # 来回走：走过的米数 → 路线上的位置（0 = 起点，1 = 终点）
        if L < 1e-6: return 0.0
        q = dist % (2 * L)
        return q / L if q <= L else 2 - q / L
    for f in range(1, total_frames + 1):
        t = (f - 1) / fps
        for ob, d, xy, sp, L, v in zip(dancers, D, paths, spot_obs, lens, speeds):   # 舞步：每小节一整段循环，从亮相那一帧开始
            ob["pf"] = float((d["pose_index"] + t / BAR * NF) % NF) if t < dance_end else float(d["pose_index"])
            ob.keyframe_insert('["pf"]', frame=f)
            x, y = at(xy, along(walked(t, v), L))
            ob.location = (x, y, 0); ob.keyframe_insert("location", frame=f)
            sp.location = (x, y - 3.5, 7.5); sp.keyframe_insert("location", frame=f)
    for ob in dancers:
        for fc in ob.animation_data.action.fcurves if ob.animation_data and ob.animation_data.action and hasattr(ob.animation_data.action, "fcurves") else []:
            for kp in fc.keyframe_points: kp.interpolation = "CONSTANT"
    # 方砖：这个话题每敲一下，它那一整排砖一起变成话题颜色，0.45 秒退回奶白
    # （原来只亮敲到的那一格：每个话题只有 1 篇时一小节只敲第 1 格，只有最左一列在闪，用户 12-04 要求改成整排一起闪）
    cream = (*lin(CREAM), 1)
    for (tp, s), ob in tiles.items():
        ob.keyframe_insert("color", frame=1)
    for t, tp, _ in hits:
        for s in range(STEPS):
            ob = tiles[(tp, s)]
            ob.color = cream; ob.keyframe_insert("color", frame=max(1, fr(t) - 1))
            ob.color = (*color_of[tp], 1); ob.keyframe_insert("color", frame=fr(t))
            ob.color = cream; ob.keyframe_insert("color", frame=fr(t + 0.45))
    # 追光：开场慢慢亮起；自己话题敲响时更亮，再退回；谢幕那一小节慢慢变暗一半
    for sd, d in zip(spots, D):
        sd.energy = 0; sd.keyframe_insert("energy", frame=1)
        sd.energy = 1500; sd.keyframe_insert("energy", frame=fr(0.4))
        for t, tp, s in hits:
            if tp != d["topic"] or t < 0.5: continue
            sd.energy = 1500; sd.keyframe_insert("energy", frame=max(2, fr(t) - 1))
            sd.energy = 3200; sd.keyframe_insert("energy", frame=fr(t))
            sd.energy = 1500; sd.keyframe_insert("energy", frame=fr(t + 0.5))
        sd.energy = 700; sd.keyframe_insert("energy", frame=total_frames)
    # VJ 屏：话题敲响 → 这一列点灯亮起往上冲（0.25 秒退回）；底色跟着最近敲响的话题慢慢染色
    by_tp = {}
    for t, tp, _ in hits: by_tp.setdefault(tp, []).append(t)
    def since(tp, t):
        past = [h for h in by_tp.get(tp, []) if h <= t + 1e-6]
        return t - past[-1] if past else 99.0
    base = np.array(pastel(lin(INK), 0.78))                                    # 底色：很淡的墨蓝灰（偏奶白），和剧院的暖色不打架
    light_of = {tp: np.array(pastel(next(d["light"] for d in D if d["topic"] == tp), 0.15)) for tp in P["topics_on"]}
    for f in range(1, total_frames + 1):
        t = (f - 1) / fps; b = min(int(t // BAR), len(P["patterns"]) - 1); pat = P["patterns"][b]
        best, near = 99.0, None
        for tp, ob in vj_bars.items():
            d_ = since(tp, t); e = math.exp(-d_ / 0.25)
            ob["vj"] = (0.18 + 0.8 * e) if tp in pat else 0.06
            ob.keyframe_insert('["vj"]', frame=f)
            ob.color = (*light_of[tp], 1); ob.keyframe_insert("color", frame=f)
            if d_ < best: best, near = d_, tp
        col = base if near is None else base + (np.array(pastel(light_of[near], 0.5)) - base) * (0.15 + 0.25 * math.exp(-best / 0.3))
        vj_panel.color = (*col, 1); vj_panel.keyframe_insert("color", frame=f)
    # 镜头：正面居中，不再推近（原来整场推近 7%，两边幕布的边每隔几帧挪 1 像素，看着像在闪；用户 12-04 要求彻底不闪）
    cd = bpy.data.cameras.new("Camera"); cd.lens = 40
    cam = bpy.data.objects.new("Camera", cd); coll.objects.link(cam); sc.camera = cam
    dist = (width + 0.6) / 2 * 40 / 18                                 # 画面左右边刚好是两边的幕布（40 mm 镜头，水平视角 48°），台口柱子在画外
    cam.location = (0, -3 - dist, 2.5)
    tgt = bpy.data.objects.new("CamTarget", None); coll.objects.link(tgt); tgt.location = (0, 0, 1.9)
    c = cam.constraints.new("TRACK_TO"); c.target = tgt; c.track_axis = "TRACK_NEGATIVE_Z"; c.up_axis = "UP_Y"
    t_build = time.time() - t_start
    print(f"[theatre] 搭好舞台 {t_build:.1f}s，{N} 位舞者，{total_frames} 帧")

    if test:                                                           # 只渲染几张静帧（第 1 帧 = 亮相、合跳中间、谢幕），计时
        sc.render.image_settings.file_format = "PNG"
        times = []; picks = [1, int(fps * BAR * 2.4), total_frames - 6][:test] if test <= 3 else range(1, total_frames, max(1, total_frames // test))
        for f in picks:
            sc.frame_set(f); sc.render.filepath = str(show_dir / "test_frames" / f"f{f:04d}.png")
            t0 = time.time(); bpy.ops.render.render(write_still=True); times.append(time.time() - t0)
        res_ = {"build_seconds": round(t_build, 1), "frames": list(picks), "seconds_per_frame": [round(x, 2) for x in times],
                "estimated_full_seconds": round(t_build + float(np.mean(times[1:] if len(times) > 1 else times)) * total_frames, 0)}
        json.dump(res_, open(show_dir / "timing.json", "w"), indent=1)
        print(f"[theatre] 测试：{res_}")
        return res_

    # 先出亮相图 + 每位舞者在画面里的位置（网页马上就能摆出一排亮相和标签，不用等整场渲染完）
    from bpy_extras.object_utils import world_to_camera_view
    from mathutils import Vector
    progress(0.14, "lining up")
    sc.frame_set(1)
    sc.render.image_settings.file_format = "PNG"; sc.render.filepath = str(show_dir / "lineup.png")
    bpy.ops.render.render(write_still=True)
    lay = []
    for ob, d in zip(dancers, D):
        dg = bpy.context.evaluated_depsgraph_get(); ev = ob.evaluated_get(dg)
        vs = np.array([ob.matrix_world @ v.co for v in ev.data.vertices])
        top = Vector((float(ob.location.x), float(ob.location.y), float(vs[:, 2].max())))
        foot = Vector((float(ob.location.x), float(ob.location.y), 0.0))
        a, b = world_to_camera_view(sc, cam, foot), world_to_camera_view(sc, cam, top)
        lay.append({"id": d["id"], "u": round(a.x, 4), "foot_v": round(a.y, 4), "head_v": round(b.y, 4)})
    json.dump({"aspect": sc.render.resolution_x / sc.render.resolution_y, "dancers": lay}, open(show_dir / "layout.json", "w"))
    setup_output(sc, show_dir)
    t0 = time.time()
    def on_frame(scene, *_):
        progress(0.15 + 0.85 * scene.frame_current / scene.frame_end, f"filming {scene.frame_current}/{scene.frame_end}")
    bpy.app.handlers.render_write.append(on_frame)
    try:
        bpy.ops.render.render(animation=True)
    finally:
        if on_frame in bpy.app.handlers.render_write: bpy.app.handlers.render_write.remove(on_frame)
    out = show_dir / "show_rendering.mp4"
    if out.exists(): out.replace(show_dir / "show.mp4")
    json.dump({"frames": total_frames, "build_seconds": round(t_build, 1), "render_seconds": round(time.time() - t0, 1)},
              open(show_dir / "done.json", "w"))
    progress(1.0, "done")
    return {"video": str(show_dir / "show.mp4")}


if __name__ == "__main__" and "--" in sys.argv:
    o = parse_args(sys.argv)
    try:
        build_and_render(o["show"], test=o["test"], res=o["res"], fps=o["fps"], samples=o["samples"])
    except Exception as e:
        json.dump({"error": f"{type(e).__name__}: {e}", "trace": traceback.format_exc()}, open(Path(o["show"]) / "error.json", "w"))
        raise
