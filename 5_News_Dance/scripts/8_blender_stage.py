"""
8 · 用 Blender 搭舞台、渲染整场演出（在 Blender 里运行）

两种运行方式：
  A. 终端（测速 / 不经过网页）：
     /Applications/Blender.app/Contents/MacOS/Blender -b -P scripts/8_blender_stage.py -- <show 文件夹> [--test 30] [--res 1280x720] [--fps 30] [--samples 16] [--no-volume]
  B. 网页 → server.py → MCP → 打开着的 Blender：执行 start_show_from_mcp(...)：在 Blender 里搭好舞台（用户能在 Blender 窗口里看到）、
     存成 show.blend，再开一个后台 Blender 渲染整场（不卡住前台 Blender 和 MCP），进度写进 progress.json，完成后出 show.mp4

<show 文件夹> 里要有 show_plan.py 生成的 show.json 和 show.wav；或者加 --ids <id> <id> …，脚本会先自己生成。
--test N：只渲染前 N 帧（从全员合跳那一段取），每帧计时，结果写进 <show 文件夹>/timing.json，不出视频。
不加 --test：渲染整场，输出 <show 文件夹>/show.mp4（带声音）。

舞台上的东西和网页规则一一对应：
  舞者      SMPL 人体（含姿势修正形变），每人的 1.5 秒循环片段预先算成 45 个形状，播放时按小节内的位置切换
  走位      沿自己的 E4 笔迹（show.json 的 path），从上台走到退场
  地面总谱  16 列 × 台上话题行的发光地砖；敲击时亮成该话题的颜色，再衰减
  追光      每人一盏聚光灯 + 舞台里一层薄雾 → 看得见的光柱；自己话题敲响时变亮
  重拍闪光  每小节第 1 拍顶灯闪一下，台上人越多越亮
  背景换色  整场，背景变成最近敲响的那个话题的颜色
  LED 屏    舞台后方，台上每个话题一条竖条，敲响时亮起上冲
  侧面光束  每个话题左右各一束，从舞台两侧上方斜着打到地面，光点在舞台上匀速画圈（不随小节重置），敲响时变亮
  轮廓光    每位舞者背后一盏自己颜色的灯
  镜头      上台的 2 小节给这位舞者近景（景深），其余全景慢慢转
"""
import json, math, sys, time
from pathlib import Path
import numpy as np
import bpy
from mathutils import Vector

def _script_dir(name):
    """找到本脚本所在的文件夹：优先 __file__，否则从 Blender 文本编辑器里打开的同名文件推出来。"""
    f = globals().get("__file__")
    if f and Path(f).is_file():
        return Path(f).resolve().parent
    for t in bpy.data.texts:
        if t.filepath and Path(bpy.path.abspath(t.filepath)).name == name:
            return Path(bpy.path.abspath(t.filepath)).resolve().parent
    raise RuntimeError(f"找不到 {name} 所在的文件夹：请在 Blender → Scripting 里用 Open 打开磁盘上的 {name} 再运行")


ROOT = _script_dir("8_blender_stage.py").parent
BG = (0.006, 0.006, 0.008)


# ---------------------------------------------------------------- 参数
def parse_args(argv):
    a = argv[argv.index("--") + 1:] if "--" in argv else []
    opt = {"show": Path(a[0]) if a else None, "ids": [], "test": 0, "res": (1280, 720), "fps": 30, "samples": 16, "volume": True, "max_frames": 0, "render_saved": False}
    i = 1
    while i < len(a):
        if a[i] == "--test": opt["test"] = int(a[i + 1]); i += 2
        elif a[i] == "--res": w, h = a[i + 1].split("x"); opt["res"] = (int(w), int(h)); i += 2
        elif a[i] == "--fps": opt["fps"] = int(a[i + 1]); i += 2
        elif a[i] == "--samples": opt["samples"] = int(a[i + 1]); i += 2
        elif a[i] == "--no-volume": opt["volume"] = False; i += 1
        elif a[i] == "--max-frames": opt["max_frames"] = int(a[i + 1]); i += 2
        elif a[i] == "--render-saved": opt["render_saved"] = True; i += 1
        elif a[i] == "--ids":
            j = i + 1; ids = []
            # 每个 id 单独一个参数，或者几个 id 放在同一个参数里用空格隔开（Mac 的 zsh 里 $IDS 不会被拆开），两种都接受
            while j < len(a) and a[j].replace(" ", "").isdigit(): ids += [int(x) for x in a[j].split()]; j += 1
            opt["ids"] = ids; i = j
        else: i += 1
    return opt


# ---------------------------------------------------------------- SMPL：把一个片段的 45 帧算成人体形状
class SMPL:
    def __init__(self, path):
        d = np.load(path)
        self.vt = d["v_template"].astype(np.float64); self.pd = d["posedirs"].astype(np.float64)
        self.W = d["weights"].astype(np.float64); self.f = d["f"].astype(np.int64)
        self.parents = d["kintree_table"][0].astype(np.int64); self.parents[0] = -1
        self.J = d["J_regressor"].astype(np.float64) @ self.vt

    @staticmethod
    def rod(r):
        th = np.linalg.norm(r, axis=-1, keepdims=True) + 1e-8; k = r / th
        K = np.zeros(r.shape[:-1] + (3, 3))
        K[..., 0, 1], K[..., 0, 2], K[..., 1, 2] = -k[..., 2], k[..., 1], -k[..., 0]
        K = K - np.swapaxes(K, -1, -2)
        s, c = np.sin(th)[..., None], np.cos(th)[..., None]
        return np.eye(3) + s * K + (1 - c) * K @ K

    def verts(self, pose72, trans):
        R = self.rod(pose72.reshape(24, 3))
        vp = self.vt + self.pd @ (R[1:] - np.eye(3)).reshape(-1)        # 姿势修正形变：关节弯曲处的形状
        G = np.zeros((24, 4, 4))
        for i in range(24):
            T = np.eye(4); T[:3, :3] = R[i]; p = self.parents[i]
            T[:3, 3] = self.J[i] - (self.J[p] if p >= 0 else 0)
            G[i] = T if p < 0 else G[p] @ T
        A = G.copy(); A[:, :3, 3] -= np.einsum("nij,nj->ni", G[:, :3, :3], self.J)
        Tm = np.einsum("vn,nij->vij", self.W, A)
        v = np.einsum("vij,vj->vi", Tm[:, :3, :3], vp) + Tm[:, :3, 3] + trans
        return np.stack([v[:, 0], -v[:, 2], v[:, 1]], 1)               # SMPL（y 朝上）→ Blender（z 朝上）


def clip_shapes(model, motion, meta, clip_index, floor):
    NF = meta["frames"]; REC = 75
    blk = motion[clip_index * NF * REC:(clip_index + 1) * NF * REC].reshape(NF, REC).astype(np.float64)
    out = []
    for f in range(NF):
        pose = blk[f, :72] / meta["pose_scale"]; tr = blk[f, 72:] / meta["trans_scale"]
        tr = tr - np.array([0, floor, 0])
        out.append(model.verts(pose, tr))
    return out


# ---------------------------------------------------------------- 场景基础
def reset():
    """终端里（后台模式）：清空成空白文件。在打开的 Blender 里（经过 MCP）：不能清空整个文件（会把 MCP 插件也关掉），
    所以新建一个场景来搭舞台，并删掉上一场演出留下的场景和数据"""
    if bpy.app.background:
        bpy.ops.wm.read_factory_settings(use_empty=True)
        return bpy.context.scene
    win = bpy.context.window or bpy.context.window_manager.windows[0]
    old = [sc for sc in bpy.data.scenes if sc.name.startswith("NewsBall")]
    sc = bpy.data.scenes.new("NewsBall"); win.scene = sc
    for o in old:
        for ob in list(o.objects): bpy.data.objects.remove(ob, do_unlink=True)
        bpy.data.scenes.remove(o)
    try: bpy.data.orphans_purge(do_recursive=True)
    except Exception: pass
    return sc


def mat_emission(name, color=(0, 0, 0), strength=1.0, use_object_color=False):
    m = bpy.data.materials.new(name); m.use_nodes = True
    nt = m.node_tree; nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial"); em = nt.nodes.new("ShaderNodeEmission")
    em.inputs["Strength"].default_value = strength
    if use_object_color:
        oi = nt.nodes.new("ShaderNodeObjectInfo"); nt.links.new(oi.outputs["Color"], em.inputs["Color"])
    else:
        em.inputs["Color"].default_value = (*color, 1)
    nt.links.new(em.outputs[0], out.inputs["Surface"])
    return m


def setup_render(sc, opt, total_frames):
    sc.render.engine = "BLENDER_EEVEE" if "BLENDER_EEVEE" in [e.identifier for e in bpy.types.RenderSettings.bl_rna.properties["engine"].enum_items] else "BLENDER_EEVEE_NEXT"
    sc.render.resolution_x, sc.render.resolution_y = opt["res"]; sc.render.resolution_percentage = 100
    sc.render.fps = opt["fps"]; sc.frame_start = 1; sc.frame_end = total_frames
    ee = sc.eevee
    for k, v in [("taa_render_samples", opt["samples"]), ("use_shadows", True), ("use_raytracing", True),
                 ("volumetric_tile_size", "8"), ("volumetric_samples", 32), ("volumetric_end", 30.0),
                 ("use_volumetric_shadows", True)]:
        if hasattr(ee, k):
            try: setattr(ee, k, v)
            except Exception: pass
    sc.view_settings.view_transform = "AgX" if "AgX" in [i.identifier for i in sc.view_settings.bl_rna.properties["view_transform"].enum_items] else "Filmic"
    sc.view_settings.look = "None"


def setup_world(sc, opt):
    w = bpy.data.worlds.new("Stage"); sc.world = w; w.use_nodes = True
    nt = w.node_tree; nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputWorld"); bg = nt.nodes.new("ShaderNodeBackground")
    bg.inputs["Color"].default_value = (*BG, 1); bg.inputs["Strength"].default_value = 1.0
    nt.links.new(bg.outputs[0], out.inputs["Surface"])
    if opt["volume"]:                                   # 只在舞台上方放一团薄雾（不是整个世界），聚光灯穿过时出现光柱，背景保持干净
        bpy.ops.mesh.primitive_cube_add(size=1, location=(0, 4, 6))
        fog = bpy.context.object; fog.name = "StageFog"; fog.scale = (40, 40, 12)
        fm = bpy.data.materials.new("Fog"); fm.use_nodes = True; fnt = fm.node_tree; fnt.nodes.clear()
        fo = fnt.nodes.new("ShaderNodeOutputMaterial"); vol = fnt.nodes.new("ShaderNodeVolumePrincipled")
        vol.inputs["Density"].default_value = 0.02; vol.inputs["Anisotropy"].default_value = 0.45
        fnt.links.new(vol.outputs[0], fo.inputs["Volume"]); fog.data.materials.append(fm)
        fog.visible_shadow = False
    return bg


# ---------------------------------------------------------------- 主流程
def build_and_render(show_dir, root=ROOT, test=0, res=(1280, 720), fps=30, samples=16, volume=True, max_frames=0, build_only=False, log=print):
    opt = {"test": test, "res": tuple(res), "fps": fps, "samples": samples, "volume": volume}
    show_dir = Path(show_dir); t_start = time.time()
    P = json.load(open(show_dir / "show.json"))
    BAR, STEPS = P["bar_seconds"], P["steps"]; D = P["dancers"]; N = len(D)
    meta = P["motion"]; NF = meta["frames"]
    total_bars = P["total_bars"]; total_sec = total_bars * BAR
    total_frames = int(round(total_sec * fps))
    tutti = (N * P["enter"], N * P["enter"] + P["tutti"])
    bow = tutti[1]                                                     # 谢幕那一小节：所有灯慢慢熄灭

    sc = reset()
    setup_render(sc, opt, total_frames)
    bg = setup_world(sc, opt)

    model = SMPL(root / "raw" / "smpl" / "smpl_neutral_small.npz")
    motion = np.fromfile(root / "web" / "data" / "motions.bin", dtype=np.int16)

    # 地面：深色、半光滑，能看到倒影
    bpy.ops.mesh.primitive_plane_add(size=200); floor = bpy.context.object; floor.name = "Floor"
    fm = bpy.data.materials.new("FloorMat"); fm.use_nodes = True
    bsdf = fm.node_tree.nodes["Principled BSDF"]
    bsdf.inputs["Base Color"].default_value = (0.012, 0.012, 0.015, 1); bsdf.inputs["Roughness"].default_value = 0.28
    floor.data.materials.append(fm)

    # 时间工具
    def frame_of(t): return 1 + t * fps
    hits_by_topic = {}
    for b, pat in enumerate(P["patterns"]):
        for tp, steps in pat.items():
            hits_by_topic.setdefault(tp, []).extend(b * BAR + s * BAR / STEPS for s in steps)
    def last_hit(tp, t):
        hs = [h for h in hits_by_topic.get(tp, []) if h <= t]
        return t - hs[-1] if hs else 1e9

    # ---------- 舞者
    dancer_objs = []
    for i, d in enumerate(D):
        shapes = clip_shapes(model, motion, meta, d["clip"], d["floor"])
        me = bpy.data.meshes.new(f"Dancer{i}")
        me.from_pydata(shapes[0].tolist(), [], model.f.tolist())
        me.shade_smooth() if hasattr(me, "shade_smooth") else None
        ob = bpy.data.objects.new(f"Dancer{i:02d}", me); sc.collection.objects.link(ob)
        # 服装颜色：0 下身躯干 / 1 上身和头 / 2 手臂 / 3 腿（和网页一样）
        part = np.array([0, 3, 3, 1, 3, 3, 1, 3, 3, 1, 3, 3, 1, 2, 2, 1, 2, 2, 2, 2, 2, 2, 2, 2])[np.argmax(model.W, 1)]
        pc = [d["colors"][k] if k < len(d["colors"]) else "#bbbbbb" for k in (1, 0, 2, 3)]
        rgb = np.array([[int(h.lstrip("#")[j:j+2], 16) / 255 for j in (0, 2, 4)] for h in pc]) ** 2.2
        ca = me.color_attributes.new("costume", "FLOAT_COLOR", "POINT")
        ca.data.foreach_set("color", np.concatenate([rgb[part], np.ones((len(part), 1))], 1).ravel())
        m = bpy.data.materials.new(f"Costume{i}"); m.use_nodes = True
        nt = m.node_tree; pb = nt.nodes["Principled BSDF"]
        attr = nt.nodes.new("ShaderNodeAttribute"); attr.attribute_name = "costume"
        nt.links.new(attr.outputs["Color"], pb.inputs["Base Color"])
        pb.inputs["Roughness"].default_value = 0.62
        for nm, v in [("Sheen Weight", 0.6), ("Sheen Roughness", 0.4)]:
            if nm in pb.inputs: pb.inputs[nm].default_value = v
        me.materials.append(m)
        # 45 帧形状 → 形状键；用一个属性 pf（小节内的位置 0…44）驱动，相邻两个形状之间线性过渡
        ob.shape_key_add(name="Basis")
        for k in range(1, NF):
            sk = ob.shape_key_add(name=f"f{k:02d}"); sk.data.foreach_set("co", shapes[k].ravel())
        ob["pf"] = 0.0
        for k in range(1, NF):
            fc = me.shape_keys.key_blocks[f"f{k:02d}"].driver_add("value"); drv = fc.driver
            drv.type = "SCRIPTED"; v = drv.variables.new(); v.name = "pf"
            v.targets[0].id = ob; v.targets[0].data_path = '["pf"]'
            drv.expression = f"max(0, 1 - abs(pf - {k}))"
        ob.rotation_euler = (0, 0, -math.radians(d["angle"]))
        dancer_objs.append(ob)

    # ---------- 聚光灯 + 光柱目标
    spots = []
    for i, d in enumerate(D):
        ld = bpy.data.lights.new(f"Spot{i}", "SPOT"); ld.color = tuple(np.array(d["light"]) * .5 + .5)
        ld.spot_size = math.radians(16); ld.spot_blend = 0.5; ld.shadow_soft_size = 0.15
        if hasattr(ld, "volume_factor"): ld.volume_factor = 1.0
        lo = bpy.data.objects.new(f"Spot{i:02d}", ld); sc.collection.objects.link(lo)
        tgt = bpy.data.objects.new(f"SpotTarget{i:02d}", None); sc.collection.objects.link(tgt)
        c = lo.constraints.new("TRACK_TO"); c.target = tgt; c.track_axis = "TRACK_NEGATIVE_Z"; c.up_axis = "UP_Y"
        spots.append((lo, ld, tgt))

    # ---------- 顶灯（重拍闪光）
    ad = bpy.data.lights.new("Flash", "AREA"); ad.size = 14; ad.energy = 0
    if hasattr(ad, "volume_factor"): ad.volume_factor = 0.0
    fo = bpy.data.objects.new("Flash", ad); sc.collection.objects.link(fo); fo.location = (0, 0, 9)
    fill = bpy.data.lights.new("Fill", "AREA"); fill.size = 16; fill.energy = 120
    if hasattr(fill, "volume_factor"): fill.volume_factor = 0.0
    fl = bpy.data.objects.new("Fill", fill); sc.collection.objects.link(fl); fl.location = (2, -8, 7); fl.rotation_euler = (math.radians(55), 0, 0)

    # ---------- 地面总谱
    W, Dp = P["stage"]; ROWS = len(P["topics_on"]); FW = max(W, 11.0) + 1; TW = FW / STEPS; TD = min((Dp + 1) / ROWS, 1.8)   # 地砖铺满舞台的宽和深，行距拉开
    tile_mat = mat_emission("Tile", strength=6.0, use_object_color=True)
    bpy.ops.mesh.primitive_plane_add(size=1); proto = bpy.context.object; proto.data.materials.append(tile_mat)
    tiles = {}
    for r, tp in enumerate(P["topics_on"]):
        for s in range(STEPS):
            t = proto.copy(); t.data = proto.data; sc.collection.objects.link(t)
            t.scale = (TW * .9, min(TD * .55, .8), 1); t.location = (-FW / 2 + TW * (s + .5), -ROWS * TD / 2 + TD * (r + .5), .004)
            t.color = (0, 0, 0, 1); tiles[(r, s)] = t
    bpy.data.objects.remove(proto)
    ph = bpy.data.objects.new("Playhead", None)   # 播放头：亮一列，用每块地砖的底色表示（下面一起设关键帧）

    # ---------- 背后的 LED 屏：一块铺满舞台后方的大屏（深色底板 60 × 18 米），屏上每个台上话题一条宽竖条（和 v3 一样），
    #            颜色 = 话题的灯光色；平时只亮下面一截，敲响时亮起、往上冲到顶，再落回去
    frame_mat = bpy.data.materials.new("LEDFrame"); frame_mat.use_nodes = True
    fpb = frame_mat.node_tree.nodes["Principled BSDF"]; fpb.inputs["Base Color"].default_value = (0.006, 0.006, 0.008, 1)
    fpb.inputs["Roughness"].default_value = 0.35
    WALL_Y = P["stage"][1] / 2 + 3
    bpy.ops.mesh.primitive_plane_add(size=1, location=(0, WALL_Y + .05, 9), rotation=(math.radians(90), 0, 0))
    wall = bpy.context.object; wall.name = "LEDWall"; wall.scale = (62, 18, 1); wall.data.materials.append(frame_mat)
    LED_W, LED_H, LED_BOTTOM = max(P["stage"][0], 11.0) + 10, 13.0, 0.0
    led_mat = mat_emission("LED", strength=4.0, use_object_color=True)
    bars_led = {}
    for r, tp in enumerate(P["topics_on"]):
        bpy.ops.mesh.primitive_plane_add(size=1, rotation=(math.radians(90), 0, 0))
        st = bpy.context.object; st.name = f"LED_{tp}"; st.data.materials.append(led_mat)
        w = LED_W / ROWS
        st.scale = (w * .86, LED_H, 1); st.location = (-LED_W / 2 + w * (r + .5), WALL_Y, LED_BOTTOM + LED_H / 2)
        bars_led[tp] = st

    # ---------- 侧面光束：每个话题左右各一束，从舞台两侧上方斜着往下打到舞台上；
    #            打到地面的光点在舞台上匀速画圈（每 2 小节一圈，不随小节重置），这个话题敲响时变亮
    laser_mat = mat_emission("Laser", strength=25.0, use_object_color=True)
    lasers = {}
    for r, tp in enumerate(P["topics_on"]):
        pair = []
        for side in (-1, 1):
            bpy.ops.mesh.primitive_cylinder_add(vertices=8, radius=0.03, depth=1)
            lz = bpy.context.object; lz.name = f"Laser_{tp}_{side}"; lz.data.materials.append(laser_mat)
            lz.visible_shadow = False; lz.rotation_mode = "QUATERNION"
            src = np.array([side * (P["stage"][0] / 2 + 3), -2.5 + r * 6.0 / max(ROWS - 1, 1), 9.0])
            pair.append((side, lz, src))
        lasers[tp] = pair

    # ---------- 轮廓光：每位舞者背后一盏自己颜色的灯，打出一圈彩色边
    rims = []
    for i, d in enumerate(D):
        rl = bpy.data.lights.new(f"Rim{i}", "POINT"); rl.color = tuple(d["light"]); rl.shadow_soft_size = 0.3
        if hasattr(rl, "volume_factor"): rl.volume_factor = 0.0
        ro = bpy.data.objects.new(f"Rim{i:02d}", rl); sc.collection.objects.link(ro); rims.append((ro, rl))

    # ---------- 镜头
    cd = bpy.data.cameras.new("Cam"); cam = bpy.data.objects.new("Cam", cd); sc.collection.objects.link(cam); sc.camera = cam
    ct = bpy.data.objects.new("CamTarget", None); sc.collection.objects.link(ct)
    c = cam.constraints.new("TRACK_TO"); c.target = ct; c.track_axis = "TRACK_NEGATIVE_Z"; c.up_axis = "UP_Y"
    cd.dof.use_dof = True; cd.dof.focus_object = ct

    def path_at(d, u):
        p = np.array(d["path"]); seg = np.linalg.norm(np.diff(p, axis=0), axis=1); cum = np.concatenate([[0], np.cumsum(seg)])
        L = cum[-1] * min(max(u, 0), 1); k = int(np.clip(np.searchsorted(cum, L), 1, len(p) - 1))
        s = (L - cum[k - 1]) / max(cum[k] - cum[k - 1], 1e-6); return p[k - 1] + (p[k] - p[k - 1]) * min(max(s, 0), 1)

    log(f"场景搭好：{N} 位舞者，{total_frames} 帧，用时 {time.time() - t_start:.1f}s；开始设关键帧")

    # ---------- 每一帧的关键帧（位置、可见、灯光、背景、镜头）
    frames = range(1, total_frames + 1)
    for f in frames:
        t = (f - 1) / fps; b = int(t // BAR); inbar = (t % BAR) / BAR; pat = P["patterns"][min(b, total_bars - 1)]
        on = [d for d in D if d["enter_bar"] <= b < d["exit_bar"]]
        fade = 1.0 - inbar if b == bow else (0.0 if b > bow else 1.0)   # 谢幕这一小节灯光慢慢熄灭
        entering = next((j for j, d in enumerate(D) if d["enter_bar"] <= b < d["enter_bar"] + P["enter"] and b < N * P["enter"]), None)
        for j, (d, ob) in enumerate(zip(D, dancer_objs)):
            vis = d["enter_bar"] <= b < d["exit_bar"]
            u = (t / BAR - d["enter_bar"]) / (d["exit_bar"] - d["enter_bar"])
            p = path_at(d, u); a = path_at(d, u + .06)
            ob.location = (p[0], p[1], 0); ob.keyframe_insert("location", frame=f)
            ob.hide_render = not vis; ob.keyframe_insert("hide_render", frame=f)
            ob["pf"] = inbar * (NF - 1); ob.keyframe_insert('["pf"]', frame=f)
            lo, ld, tgt = spots[j]
            env = math.exp(-last_hit(d["topic"], t) / .16) if vis else 0
            ld.energy = ((900 + 6000 * env) if vis else 0) * fade; ld.keyframe_insert("energy", frame=f)
            ro, rl = rims[j]; ro.location = (p[0], p[1] + 1.4, 2.2); ro.keyframe_insert("location", frame=f)
            rl.energy = (450 if vis else 0) * fade; rl.keyframe_insert("energy", frame=f)
            lo.location = (p[0] * .4, p[1] * .4 - 4, 9); lo.keyframe_insert("location", frame=f)
            tgt.location = (a[0], a[1], .9); tgt.keyframe_insert("location", frame=f)
        dbt = t - b * BAR; flash = math.exp(-dbt / .12) * (len(on) / N) if on else 0
        ad.energy = 2500 * flash * fade; ad.keyframe_insert("energy", frame=f)
        for tp, st in bars_led.items():                                  # LED 屏（和 v3 一样的弹跳）
            e = math.exp(-last_hit(tp, t) / .25) if tp in pat else 0
            lit = (.12 + .88 * e) if tp in pat else .03
            c = np.array(P["topic_light"][tp]) ** 2.2 * lit * fade
            st.color = (*c, 1); st.keyframe_insert("color", frame=f)
            h = LED_H * ((.25 + .75 * e) if tp in pat else .08)
            st.scale = (st.scale[0], h, 1); st.location = (st.location[0], st.location[1], LED_BOTTOM + h / 2)
            st.keyframe_insert("scale", frame=f); st.keyframe_insert("location", frame=f)
        for r_i, (tp, pair) in enumerate(lasers.items()):                # 侧面光束
            e = math.exp(-last_hit(tp, t) / .2) if tp in pat else 0
            c = np.array(P["topic_light"][tp]) ** 2.2 * ((.10 + .9 * e) if tp in pat else 0) * fade
            for side, lz, src in pair:
                ph_ = r_i * 0.9 + (0 if side < 0 else math.pi) + side * 2 * math.pi * t / (2 * BAR)
                tgt = np.array([math.cos(ph_) * P["stage"][0] * .32, math.sin(ph_) * P["stage"][1] * .32, 0.0])
                v = tgt - src; L = float(np.linalg.norm(v)); mid = (src + tgt) / 2
                lz.location = tuple(mid); lz.scale = (1, 1, L)
                lz.rotation_quaternion = Vector((0, 0, 1)).rotation_difference(Vector(tuple(v / L)))
                lz.keyframe_insert("location", frame=f); lz.keyframe_insert("scale", frame=f); lz.keyframe_insert("rotation_quaternion", frame=f)
                lz.color = (*c, 1); lz.keyframe_insert("color", frame=f)
        col = np.array(BG)
        if on and b <= bow:                                              # 整场：背景 = 最近敲响的话题的颜色
            best, mix = 1e9, np.zeros(3)
            for tp in pat:
                dd = last_hit(tp, t)
                if dd < best: best, mix = dd, np.array(P["topic_light"][tp])
            col = col + (mix ** 2.2 - col) * (.18 + .35 * math.exp(-best / .3)) * .5 * fade
        col = col + .02 * flash
        bg.inputs["Color"].default_value = (*col, 1); bg.inputs["Color"].keyframe_insert("default_value", frame=f)
        step = int(inbar * STEPS)
        for (r, s), tile in tiles.items():
            tp = P["topics_on"][r]; c = np.zeros(3)
            if tp in pat:
                c += .006
                if s == step: c += .012
                if s in pat[tp]:
                    dt = t - (b * BAR + s * BAR / STEPS)
                    c += (np.array(P["topic_light"][tp]) ** 2.2) * (.25 + .9 * (math.exp(-dt / .35) if dt >= 0 else 0))
            tile.color = (*c, 1); tile.keyframe_insert("color", frame=f)
        if entering is not None:                                         # 上台的那 2 小节都给这位舞者近景
            p0 = dancer_objs[entering].location
            cam.location = (p0[0] + 2.4, p0[1] - 3.6, 1.6); ct.location = (p0[0], p0[1], 1.0); cd.lens = 42; cd.dof.aperture_fstop = 2.8
        else:
            an = math.sin(t * .08) * .4; rad = 16.5 if tutti[0] <= b < tutti[1] else 18
            cam.location = (math.sin(an) * rad, -(math.cos(an) * rad + 1), 5.8 if tutti[0] <= b < tutti[1] else 6.8)
            ct.location = (0, 1.5, 2.2); cd.lens = 36; cd.dof.aperture_fstop = 11
        cam.keyframe_insert("location", frame=f); ct.keyframe_insert("location", frame=f)
        cd.keyframe_insert("lens", frame=f); cd.dof.keyframe_insert("aperture_fstop", frame=f)
    # 镜头、可见性等都用「常量」插值，避免在两帧之间被平滑掉
    for ac in bpy.data.actions:
        for fc in getattr(ac, "fcurves", []):
            for kp in fc.keyframe_points: kp.interpolation = "LINEAR"
    t_build = time.time() - t_start
    log(f"关键帧设好，搭场景共用时 {t_build:.1f}s")

    if test:
        start = int(tutti[0] * BAR * fps) + 1                          # 从全员合跳开始取，最复杂的一段
        sc.render.image_settings.file_format = "PNG"
        times = []
        for k, f in enumerate(range(start, min(start + test, total_frames + 1))):
            sc.frame_set(f); sc.render.filepath = str(show_dir / "test_frames" / f"f{f:05d}.png")
            t0 = time.time(); bpy.ops.render.render(write_still=True); times.append(time.time() - t0)
            log(f"  帧 {f}：{times[-1]:.2f}s")
        res = {"build_seconds": round(t_build, 1), "frames": len(times), "first_frame_s": round(times[0], 2),
               "mean_s_per_frame": round(float(np.mean(times[1:] if len(times) > 1 else times)), 3),
               "total_frames_full_show": total_frames, "settings": {k: v for k, v in opt.items()}}
        res["estimated_full_minutes"] = round((res["mean_s_per_frame"] * total_frames + t_build) / 60, 1)
        json.dump(res, open(show_dir / "timing.json", "w"), indent=1, default=str)
        log(f"测速结果：每帧 {res['mean_s_per_frame']}s，整场 {total_frames} 帧预计 {res['estimated_full_minutes']} 分钟")
        return res

    setup_output(sc, show_dir, max_frames)
    if build_only:                                                     # 网页流程：只搭场景、存成 .blend，渲染交给另一个后台 Blender
        bpy.ops.wm.save_as_mainfile(filepath=str(show_dir / "show.blend"))
        return {"status": "ok", "blend": str(show_dir / "show.blend"), "frames": sc.frame_end, "build_seconds": round(t_build, 1)}
    t0 = time.time(); bpy.ops.render.render(animation=True)
    if (show_dir / "show_rendering.mp4").exists(): (show_dir / "show_rendering.mp4").replace(show_dir / "show.mp4")
    log(f"整场渲染完：{time.time() - t0:.0f}s")
    return {"video": str(show_dir / "show.mp4"), "render_seconds": round(time.time() - t0, 1), "build_seconds": round(t_build, 1)}


def setup_output(sc, show_dir, max_frames=0):
    """整场输出：H.264 视频 + AAC 声音（show.wav 放进 Blender 的视频编辑器里，渲染时一起混进 mp4）"""
    se = sc.sequence_editor_create()
    seqs = se.strips if hasattr(se, "strips") else se.sequences
    for old in list(seqs): seqs.remove(old)
    seqs.new_sound("music", str(Path(show_dir) / "show.wav"), 1, 1)
    im = sc.render.image_settings
    if hasattr(im, "media_type"): im.media_type = "VIDEO"
    im.file_format = "FFMPEG"
    sc.render.ffmpeg.format = "MPEG4"; sc.render.ffmpeg.codec = "H264"; sc.render.ffmpeg.constant_rate_factor = "HIGH"
    sc.render.ffmpeg.audio_codec = "AAC"; sc.render.ffmpeg.audio_bitrate = 192
    sc.render.filepath = str(Path(show_dir) / "show_rendering.mp4")
    sc.render.use_sequencer = True     # 必须开着：Blender 只有在用视频编辑器输出时才会把声音条混进视频（只有声音条时画面仍是 3D 场景）
    if max_frames: sc.frame_end = min(sc.frame_end, max_frames)       # 只用于检查流程：渲染前几帧就停


def render_saved(show_dir):
    """后台 Blender 打开 show.blend 后调用：渲染整场，每渲染完一帧写一次进度（网页的进度条读它），完成后改名成 show.mp4"""
    show_dir = Path(show_dir); sc = bpy.context.scene
    prog = show_dir / "progress.json"; t0 = time.time()
    def on_frame(scene, *_):
        json.dump({"frame": scene.frame_current, "total": scene.frame_end, "seconds": round(time.time() - t0, 1)}, open(prog, "w"))
    bpy.app.handlers.render_write.append(on_frame)
    json.dump({"frame": 0, "total": sc.frame_end, "seconds": 0}, open(prog, "w"))
    bpy.ops.render.render(animation=True)
    out = show_dir / "show_rendering.mp4"
    if out.exists(): out.replace(show_dir / "show.mp4")
    json.dump({"frames": sc.frame_end, "render_seconds": round(time.time() - t0, 1)}, open(show_dir / "done.json", "w"))


def start_show_from_mcp(show_dir, root=ROOT, res=(960, 540), fps=24, samples=8, volume=True):
    """MCP 调用的入口（在打开的 Blender 里执行）：搭好场景给用户看、存档，再开一个后台 Blender 去渲染，马上返回"""
    import subprocess
    show_dir = Path(show_dir)
    for f in ("done.json", "progress.json", "show.mp4", "show_rendering.mp4"):
        if (show_dir / f).exists(): (show_dir / f).unlink()
    win = bpy.context.window or bpy.context.window_manager.windows[0]
    with bpy.context.temp_override(window=win):                         # MCP 可能在没有窗口的上下文里执行代码，这里指定 Blender 主窗口
        info = build_and_render(show_dir, root=root, res=res, fps=fps, samples=samples, volume=volume, build_only=True)
    log = open(show_dir / "render_log.txt", "w")
    p = subprocess.Popen([bpy.app.binary_path, "-b", str(show_dir / "show.blend"), "-P", str(root / "scripts" / "8_blender_stage.py"),
                          "--", str(show_dir), "--render-saved"], stdout=log, stderr=subprocess.STDOUT)
    info["pid"] = p.pid
    return info


def make_show(show_dir, ids, root=ROOT):
    """用 show_plan.py 生成 show.json 和 show.wav（在 Blender 自带的 Python 里也能跑）"""
    sys.path.insert(0, str(root / "scripts"))
    import show_plan
    show_dir = Path(show_dir); show_dir.mkdir(parents=True, exist_ok=True)
    P = show_plan.plan(ids, root / "web" / "data")
    json.dump(P, open(show_dir / "show.json", "w"), ensure_ascii=False)
    show_plan.audio(P, show_dir / "show.wav")
    return P


if __name__ == "__main__" and "--" in sys.argv:
    o = parse_args(sys.argv)
    if o["render_saved"]:
        render_saved(o["show"]); sys.exit(0)
    if o["ids"]: make_show(o["show"], o["ids"])
    elif not (Path(o["show"]) / "show.json").exists():
        sys.exit(f"{o['show']} 里没有 show.json，也没有给 --ids：不知道要演哪几篇新闻")
    build_and_render(o["show"], test=o["test"], res=o["res"], fps=o["fps"], samples=o["samples"], volume=o["volume"], max_frames=o["max_frames"])
