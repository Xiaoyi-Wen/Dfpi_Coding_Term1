"""
新闻小镇 · 本地后端（端口 5080）
================================
网页（浏览器）不能直接操作电脑上的 Blender，所以中间需要这个程序。它只做四件事：

  1. 提供网页和数据：/6_News_Town/web/…、/6_News_Town/raw/…、/5_News_Dance/web/…
     （保持仓库里的文件夹结构，网页里的相对路径 ../raw/、../../5_News_Dance/ 才找得到）
  2. 各店的接口：POST /api/<店>/start        {"ids": [...]}      → {"key": ...}
                GET  /api/<店>/status/<key>                     → {"state", "progress", "files", ...}
     店的逻辑在 scripts/<店>_backend.py（start / blender_job / status，格式见 scripts/dummy_backend.py），
     这里只调用。
  3. 唯一一条 Blender 队列：Blender 只有一个，同一时间只跑一个任务，其余排队。
     任务经 MCP 发给开着的 Blender 执行：
     网页 →（HTTP）→ server.py →（MCP）→ Blender MCP server →（TCP）→ Blender 插件 →（bpy）→ Blender
  4. 今日报纸刷新：POST /api/today/refresh（后台调 scripts/today_news.py；抓完接着更新电视稿）
  5. 电视稿更新：POST /api/tv/refresh（后台调 scripts/tv_broadcast.py 的 refresh()：
     新闻重新抓过才让 Ollama 重写，否则直接用现有稿子）；网页每次打开都调一次

其他：GET /api/queue（队列一览）、GET /api/blender（Blender 连得上吗）。

运行：
  1. 打开 Blender，确认 MCP 插件显示 Server is running
  2. conda activate dfpi
     cd 6_News_Town
     python server.py
  3. 浏览器打开 http://localhost:5080
"""

import asyncio, base64, importlib, json, queue, shutil, sys, threading, time, traceback
from pathlib import Path

from flask import Flask, abort, jsonify, redirect, request, send_from_directory

HERE = Path(__file__).resolve().parent              # 6_News_Town
ROOT = HERE.parent                                  # 仓库根目录
SCRIPTS = HERE / "scripts"
RAW = HERE / "raw"
MCP_DIR = ROOT / "tools" / "blender_mcp" / "mcp"    # 第三方 Blender MCP（需自行克隆，不进仓库）
UV = shutil.which("uv") or "uv"
sys.path.insert(0, str(SCRIPTS))

SHOPS = {"restaurant": "restaurant_backend", "costume": "costume_backend",
         "theatre": "theatre_backend", "dummy": "dummy_backend"}
STATIC = ["6_News_Town/web", "6_News_Town/raw", "5_News_Dance/web"]   # 只开放这几个文件夹
BAG_MIN, BAG_MAX = 1, 8                             # 一袋新闻的篇数（小镇规定 2–8，测试允许 1）

app = Flask(__name__)
app.json.ensure_ascii = False                       # 返回的中文直接可读


def explain(e):
    subs = getattr(e, "exceptions", None)
    return " | ".join(explain(x) for x in subs) if subs else f"{type(e).__name__}: {e}"


# ---------------- 各店后端模块 ----------------
_modules = {}

def shop(name):
    """按需载入 scripts/<店>_backend.py；还没写时返回 None"""
    if name not in SHOPS:
        abort(404, f"没有这家店：{name}")
    if name not in _modules:
        try:
            _modules[name] = importlib.import_module(SHOPS[name])
        except ModuleNotFoundError as e:
            if e.name != SHOPS[name]:
                raise
            return None
    return _modules[name]


def to_url(p, folder):
    """店给的文件（文件名或路径）→ 网页能打开的地址"""
    p = Path(p)
    if not p.is_absolute():
        p = folder / p
    return "/" + p.resolve().relative_to(ROOT).as_posix()


# ---------------- MCP：和 Blender 对话 ----------------
def build_code(script, args):
    """把"Blender -b -P script -- args"换成一段发给开着的 Blender 执行的代码"""
    return (
        "import runpy, sys, time, traceback\n"
        f"_script, _args = {str(script)!r}, {[str(a) for a in args]!r}\n"
        "_old_argv, _old_path = sys.argv[:], sys.path[:]\n"
        "sys.argv = ['blender', '--', *_args]\n"
        "sys.path.insert(0, _script.rsplit('/', 1)[0])\n"
        "_t0 = time.time()\n"
        "try:\n"
        "    runpy.run_path(_script, run_name='__main__')\n"
        "    result = {'ok': True, 'seconds': round(time.time() - _t0, 1)}\n"
        "except BaseException as e:\n"
        "    result = {'ok': False, 'error': f'{type(e).__name__}: {e}', 'trace': traceback.format_exc()[-3000:]}\n"
        "finally:\n"
        "    sys.argv, sys.path[:] = _old_argv, _old_path\n"
    )


def payload(res):
    data = getattr(res, "structuredContent", None)
    if not data:
        text = next((c.text for c in res.content if getattr(c, "type", "") == "text"), "{}")
        data = json.loads(text)
    if "status" not in data and isinstance(data.get("result"), dict):
        data = data["result"]
    return data


async def mcp_call(calls):
    """开一个 MCP 连接，依次调用 [(工具名, 参数)]，返回每次的结果"""
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client
    server = StdioServerParameters(command=UV, args=["--directory", str(MCP_DIR), "run", "blender-mcp"])
    async with stdio_client(server) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()
            return [await session.call_tool(name, params) for name, params in calls]


def run_in_blender(script, args, shot_to=None):
    """经 MCP 让开着的 Blender 跑一个脚本；shot_to 给了就顺便存一张 Blender 窗口截图"""
    calls = [("execute_blender_code", {"code": build_code(script, args)})]
    if shot_to:
        calls.append(("get_screenshot_of_window_as_image", {"size_limit_in_bytes": 1_500_000}))
    res = asyncio.run(mcp_call(calls))
    data = payload(res[0])
    if getattr(res[0], "isError", False) or data.get("status") != "ok":
        raise RuntimeError(data.get("message") or str(res[0].content))
    result = data["result"]
    if not result.get("ok"):
        raise RuntimeError(result.get("error", "Blender 脚本出错") + "\n" + result.get("trace", ""))
    if shot_to and len(res) > 1:
        img = next((c for c in res[1].content if getattr(c, "type", "") == "image"), None)
        if img:
            Path(shot_to).write_bytes(base64.b64decode(img.data))
    return result


# ---------------- 唯一一条 Blender 队列 ----------------
JOBS = {}                     # (店, key) → {"state": queued/running/done/error, ...}
WAITING = []                  # 排队中的 (店, key)，按先后
LOCK = threading.Lock()
TODO = queue.Queue()


def enqueue(name, key, job):
    with LOCK:
        j = JOBS.get((name, key))
        if j and j["state"] in ("queued", "running"):
            return                                   # 同一袋已经在排了，不重复排
        JOBS[(name, key)] = {"state": "queued", "job": job, "queued_at": time.time()}
        WAITING.append((name, key))
    TODO.put((name, key))


def worker():
    while True:
        name, key = TODO.get()
        with LOCK:
            j = JOBS[(name, key)]
            WAITING.remove((name, key))
            j.update(state="running", started_at=time.time())
        script, args = j["job"]["script"], j["job"].get("args", [])
        folder = RAW / name / key
        print(f"▶ Blender：{name}/{key}  {Path(script).name} {' '.join(map(str, args))}")
        try:
            folder.mkdir(parents=True, exist_ok=True)
            r = run_in_blender(script, args, shot_to=folder / "blender_window.png")
            with LOCK:
                j.update(state="done", seconds=r.get("seconds"))
            print(f"✓ Blender：{name}/{key}  {r.get('seconds')} 秒")
        except Exception as e:
            with LOCK:
                j.update(state="error", error=explain(e))
            print(f"✗ Blender：{name}/{key}  {explain(e)}")
            traceback.print_exception(e)
        finally:
            with LOCK:
                j["finished_at"] = time.time()


def read_progress(folder):
    try:
        return json.loads((folder / "progress.json").read_text(encoding="utf-8"))
    except Exception:
        return {}


# ---------------- 各店接口 ----------------
@app.post("/api/<name>/start")
def api_start(name):
    m = shop(name)
    if m is None:
        return jsonify(ok=False, error=f"{name} 的后端（scripts/{SHOPS[name]}.py）还没写"), 503
    ids = [str(i) for i in (request.get_json(silent=True) or {}).get("ids", [])]
    if not BAG_MIN <= len(ids) <= BAG_MAX:
        return jsonify(ok=False, error=f"一袋要 {BAG_MIN}–{BAG_MAX} 篇新闻，收到 {len(ids)} 篇"), 400
    try:
        key = str(m.start(ids))
        job = m.blender_job(key)
    except Exception as e:
        traceback.print_exception(e)
        return jsonify(ok=False, error=explain(e)), 500
    if job:
        enqueue(name, key, job)
    return jsonify(ok=True, key=key, **status_of(name, key))


def status_of(name, key):
    m = shop(name)
    folder = RAW / name / key
    s = dict(m.status(key))
    with LOCK:
        j = dict(JOBS.get((name, key), {}))
        position = WAITING.index((name, key)) + 1 if (name, key) in WAITING else 0
    j.pop("job", None)
    if j.get("state") == "queued":
        s.update(state="queued", position=position, progress=0)
    elif j.get("state") == "running":
        p = read_progress(folder)
        s.update(state="running", progress=p.get("progress", 0), step=p.get("step", ""),
                 seconds=round(time.time() - j["started_at"]))
    elif j.get("state") == "error":
        s.update(state="error", error=j["error"])
    elif j.get("state") == "done" and s.get("state") != "done":
        s.update(state="error", error="Blender 跑完了，但店里说结果没做好（看看结果文件夹）")
    s["files"] = [to_url(f, folder) for f in s.get("files", [])]
    if (folder / "blender_window.png").exists():
        s["window"] = to_url("blender_window.png", folder)
    return s


@app.get("/api/<name>/status/<key>")
def api_status(name, key):
    if shop(name) is None:
        return jsonify(ok=False, error=f"{name} 的后端还没写"), 503
    if not key.replace("-", "").replace("_", "").isalnum():
        abort(400)
    try:
        return jsonify(ok=True, key=key, **status_of(name, key))
    except Exception as e:
        traceback.print_exception(e)
        return jsonify(ok=False, error=explain(e)), 500


@app.get("/api/queue")
def api_queue():
    with LOCK:
        jobs = [{"shop": n, "key": k, "state": j["state"], "error": j.get("error")}
                for (n, k), j in JOBS.items()]
        return jsonify(waiting=[f"{n}/{k}" for n, k in WAITING], jobs=jobs)


@app.get("/api/blender")
def api_blender():
    """Blender 开着、MCP 插件在运行吗？"""
    try:
        res = asyncio.run(mcp_call([("execute_blender_code",
                                     {"code": "import bpy\nresult = {'version': bpy.app.version_string}"})]))
        data = payload(res[0])
        return jsonify(ok=data.get("status") == "ok", version=data.get("result", {}).get("version"))
    except Exception as e:
        return jsonify(ok=False, error=explain(e))


# ---------------- 今日报纸 ----------------
TODAY = {"state": "idle"}

def refresh_today():
    try:
        import today_news
        fn = getattr(today_news, "refresh", None) or today_news.todays_paper
        index = fn()
        TODAY.update(state="done", today=index.get("today") if isinstance(index, dict) else None)
    except Exception as e:
        traceback.print_exception(e)
        TODAY.update(state="error", error=explain(e))
    TODAY["finished_at"] = time.time()
    if TODAY["state"] == "done":
        start_tv_refresh()                          # 新闻换了，电视稿也跟着重写


@app.post("/api/today/refresh")
def api_today_refresh():
    if TODAY["state"] != "running":
        TODAY.clear(); TODAY.update(state="running", started_at=time.time())
        threading.Thread(target=refresh_today, daemon=True).start()
    return jsonify(TODAY)


@app.get("/api/today/status")
def api_today_status():
    return jsonify(TODAY)


# ---------------- 电视稿 ----------------
TV = {"state": "idle"}
_tv_lock = threading.Lock()

def refresh_tv():
    try:
        import tv_broadcast
        b, changed = tv_broadcast.refresh()
        TV.update(state="done", day=b["day"], changed=changed, mode=b.get("mode"))
    except Exception as e:
        traceback.print_exception(e)
        TV.update(state="error", error=explain(e))
    TV["finished_at"] = time.time()


def start_tv_refresh():
    with _tv_lock:
        if TV["state"] != "running":
            TV.clear(); TV.update(state="running", started_at=time.time())
            threading.Thread(target=refresh_tv, daemon=True).start()


@app.post("/api/tv/refresh")
def api_tv_refresh():
    start_tv_refresh()
    return jsonify(TV)


@app.get("/api/tv/status")
def api_tv_status():
    return jsonify(TV)


# ---------------- 网页和数据 ----------------
@app.get("/")
def index():
    return redirect("/6_News_Town/web/town.html")


@app.get("/<path:name>")
def files(name):
    if not any(name.startswith(d + "/") for d in STATIC):
        abort(404)
    return send_from_directory(ROOT, name, max_age=0)


if __name__ == "__main__":
    threading.Thread(target=worker, daemon=True).start()
    print("新闻小镇后端：http://localhost:5080")
    app.run(host="127.0.0.1", port=5080, debug=False, threaded=True)
