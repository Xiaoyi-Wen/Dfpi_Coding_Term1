"""
News Ball · 本地后端
====================
网页不能直接操作电脑上的 Blender，所以中间需要这个程序。

  网页点「Start the show」  POST /api/show        {"ids": [...]}
      1. show_plan.py 算出这场演出的剧本（出场、动作、走位、每小节的敲击）和声音 show.wav
      2. 作为 MCP client，调用 Blender MCP 的 execute_blender_code：
         让打开着的 Blender 执行 8_blender_stage.py 里的 start_show_from_mcp()
         → Blender 窗口里搭好舞台、存成 show.blend，再开一个后台 Blender 渲染整场（不卡住前台 Blender）
  网页轮询进度              GET  /api/show/<key>   读 progress.json / done.json
  渲染好的视频              GET  /shows/<key>/show.mp4

链路：网页 →（HTTP）→ server.py →（MCP）→ Blender MCP server →（TCP）→ Blender 插件 →（bpy）→ Blender → 后台 Blender 渲染

运行：
  1. 打开 Blender，确认 MCP 插件显示 Server is running（和第三周一样）
  2. conda activate dfpi
     cd 5_News_Dance
     python server.py
  3. 浏览器打开 http://localhost:5070
同一组演员渲染过一次就会存下来，再点开演直接播放，不重新渲染。
"""
import asyncio, hashlib, json, shutil, sys, threading, time, traceback
from pathlib import Path

from flask import Flask, jsonify, request, send_from_directory

HERE = Path(__file__).resolve().parent
WEB = HERE / "web"
SHOWS = WEB / "shows"; SHOWS.mkdir(exist_ok=True)
MCP_DIR = HERE.parent / "tools" / "blender_mcp" / "mcp"           # 仓库根目录下的 tools/blender_mcp（需自行克隆）
UV = shutil.which("uv") or "/opt/homebrew/bin/uv"
RENDER = {"res": (960, 540), "fps": 24, "samples": 8, "volume": True}      # 2026-11-23 测速后定的设置

sys.path.insert(0, str(HERE / "scripts"))
import show_plan

LOCK = threading.Lock()          # Blender 一次只搭一个舞台
STATE = {}                       # key → {"state": "building" / "rendering" / "error", "error": ...}


def show_key(ids):
    return hashlib.md5(",".join(map(str, sorted(ids))).encode()).hexdigest()[:12]


def explain(e):
    subs = getattr(e, "exceptions", None)
    return " | ".join(explain(x) for x in subs) if subs else f"{type(e).__name__}: {e}"


# ---------------- MCP：让打开着的 Blender 搭舞台、开始后台渲染 ----------------
def mcp_code(show_dir):
    script = HERE / "scripts" / "8_blender_stage.py"
    r = RENDER
    return (
        "MCP_CALL = True\n"
        "import importlib.util\n"
        f"spec = importlib.util.spec_from_file_location('news_ball_stage', {str(script)!r})\n"
        "m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)\n"
        f"result = m.start_show_from_mcp({str(show_dir)!r}, root=m.ROOT, res={r['res']!r}, fps={r['fps']}, "
        f"samples={r['samples']}, volume={r['volume']})\n"
    )


def payload(res):
    data = getattr(res, "structuredContent", None)
    if not data:
        text = next((c.text for c in res.content if getattr(c, "type", "") == "text"), "{}")
        data = json.loads(text)
    if "status" not in data and isinstance(data.get("result"), dict):
        data = data["result"]
    return data


async def build_in_blender(show_dir):
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client
    server = StdioServerParameters(command=UV, args=["--directory", str(MCP_DIR), "run", "blender-mcp"])
    async with stdio_client(server) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()
            res = await session.call_tool("execute_blender_code", {"code": mcp_code(show_dir)})
            data = payload(res)
            if getattr(res, "isError", False) or data.get("status") != "ok":
                raise RuntimeError(data.get("message") or str(res.content))
            result = data.get("result", {})
            if isinstance(result, dict) and result.get("status") not in (None, "ok"):
                raise RuntimeError(json.dumps(result))
            return result


def run_show(key, ids):
    show_dir = SHOWS / key
    try:
        with LOCK:
            STATE[key] = {"state": "building"}
            show_dir.mkdir(parents=True, exist_ok=True)
            P = show_plan.plan(ids, WEB / "data")
            json.dump(P, open(show_dir / "show.json", "w"), ensure_ascii=False)
            show_plan.audio(P, show_dir / "show.wav")
            t0 = time.time()
            info = asyncio.run(build_in_blender(show_dir))
            print(f"[{key}] Blender 搭好舞台 {time.time() - t0:.1f}s，开始后台渲染：{info}")
            STATE[key] = {"state": "rendering", "info": info}
    except Exception as e:
        traceback.print_exception(e)
        STATE[key] = {"state": "error", "error": explain(e)}


# ---------------- 网页接口 ----------------
app = Flask(__name__, static_folder=None)


@app.get("/")
def index():
    return send_from_directory(WEB, "index.html")


@app.get("/<path:p>")
def static_files(p):
    return send_from_directory(WEB, p)


@app.post("/api/show")
def api_show():
    ids = [int(x) for x in request.get_json(force=True).get("ids", [])]
    if not 2 <= len(ids) <= 8:
        return jsonify(ok=False, error="choose 2 to 8 stories"), 400
    key = show_key(ids)
    if (SHOWS / key / "show.mp4").exists() and (SHOWS / key / "done.json").exists():
        return jsonify(ok=True, key=key, state="done")
    if STATE.get(key, {}).get("state") in ("building", "rendering"):
        return jsonify(ok=True, key=key, state=STATE[key]["state"])
    if LOCK.locked():
        return jsonify(ok=False, error="Blender is busy with another show — try again in a minute"), 409
    threading.Thread(target=run_show, args=(key, ids), daemon=True).start()
    return jsonify(ok=True, key=key, state="building")


@app.get("/api/show/<key>")
def api_status(key):
    d = SHOWS / key
    if (d / "done.json").exists() and (d / "show.mp4").exists():
        return jsonify(state="done", video=f"shows/{key}/show.mp4", **json.load(open(d / "done.json")))
    st = STATE.get(key, {"state": "unknown"})
    if st["state"] == "error":
        return jsonify(state="error", error=st["error"])
    prog = {}
    if (d / "progress.json").exists():
        try: prog = json.load(open(d / "progress.json"))
        except Exception: pass
    if st["state"] == "rendering" and not prog and (d / "render_log.txt").exists():
        tail = (d / "render_log.txt").read_text(errors="ignore")[-400:]
        if "Error" in tail or "Traceback" in tail:
            return jsonify(state="error", error=tail)
    return jsonify(state=st["state"], **prog)


@app.get("/api/ping")
def ping():
    return jsonify(ok=True)


if __name__ == "__main__":
    print("打开 http://localhost:5070 （先确认 Blender 里 MCP 插件在运行）")
    app.run(port=5070, debug=False, threaded=True)
