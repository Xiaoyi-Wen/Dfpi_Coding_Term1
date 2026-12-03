"""
Overload Diner · 本地后端（第二版：按时间点餐）
================================================
网页（浏览器）不能直接操作电脑上的 Blender、Ollama 和模型文件，所以中间需要这个后端程序。
浏览器通过 HTTP 请求告诉它要做什么，它在本机完成后把结果（文件地址、文字）返回给网页。

  首页        GET  /api/weeks      7 个周的列表（图标是提前渲染好的）
  点一周      POST /api/cook       这一周的新闻 → 配方（recipes.py）
              或搜索一个词           → 作为 MCP client 调用 Blender MCP 的 execute_blender_code，
                                      把 blender_burger.py + 配方交给 Blender 执行
                                    → Blender 生成汉堡，导出 glb、渲染 png
  点一层食材  GET  /api/topic      这个话题下的新闻列表 + 菜单海报（poster.py：人像分割 + CLIP）
              GET  /api/summary    本地大模型（Ollama）写的一段总结

链路：网页 →（HTTP）→ server.py →（MCP）→ Blender MCP server →（TCP）→ Blender 插件 →（bpy）→ Blender

运行：
  1. 打开 Blender，确认 MCP 插件显示 Server is running
  2. 确认 Ollama 在运行（写总结用；没开也能看汉堡和海报）
  3. conda activate dfpi
     cd 3_News_Kitchen
     python server.py
  4. 浏览器打开 http://localhost:5050
"""

import asyncio, base64, hashlib, json, os, shutil, threading, time, traceback, urllib.request
from pathlib import Path

import numpy as np
from flask import Flask, jsonify, request, send_from_directory

import recipes as R
import poster as P

HERE = Path(__file__).resolve().parent
WEB = HERE / "web"
DATA = HERE / "data"
IMAGES = DATA / "images"
OUT = HERE / "blender_out"; OUT.mkdir(exist_ok=True)
POSTERS = DATA / "posters"; POSTERS.mkdir(exist_ok=True)
SUMMARIES = DATA / "summaries.json"
MCP_DIR = HERE.parent / "tools" / "blender_mcp" / "mcp"           # 仓库根目录下的 tools/blender_mcp（需自行克隆）
UV = shutil.which("uv") or "/opt/homebrew/bin/uv"
OLLAMA_URL = "http://localhost:11434/api/chat"
OLLAMA_MODEL = os.environ.get("DINER_MODEL", "qwen3:4b")       # 小模型（2.5 GB），写一段总结足够；原来用 qwen3-coder:30b
SEARCH_TOP = 40                                   # 搜索时取最相似的多少篇做汉堡
FAKE_BLENDER = os.environ.get("DINER_FAKE_BLENDER") == "1"      # 只给开发时测试用：不经过 MCP，直接在本进程里跑 bpy

# ---------------- 数据 ----------------
ROWS = R.load()
BASE = R.baseline(ROWS)
BY_ID = {str(a["id"]): a for a in ROWS}
WEEKS = R.full_weeks(ROWS)                        # [(周一日期, 文章列表)]
KITCHEN = json.loads((DATA / "kitchen.json").read_text(encoding="utf-8"))
E = np.load(DATA / "embeddings.npy")              # 每篇新闻的 CLIP 文本向量（main.py 生成），搜索用
E_IDS = [str(i) for i in KITCHEN["ids"]]
ORDERS = {}                                       # stamp → 配方（点食材时要用到里面每层的新闻 id）
POSTER_LOCK = threading.Lock()
COOK_LOCK = threading.Lock()                      # Blender 一次只能做一个汉堡
print(f"数据：{len(ROWS)} 篇新闻，{len(WEEKS)} 个完整周，向量 {E.shape}")


# ---------------- 错误信息 ----------------
def explain(e):
    subs = getattr(e, "exceptions", None)
    return " | ".join(explain(x) for x in subs) if subs else f"{type(e).__name__}: {e}"

def report(where, e):
    print(f"\n✗ {where} 出错：{explain(e)}"); traceback.print_exception(e)
    return explain(e)


# ---------------- MCP：和 Blender 对话 ----------------
def build_code(recipe, stamp):
    src = (HERE / "blender_burger.py").read_text(encoding="utf-8")
    slim = {**recipe, "layers": [{k: v for k, v in L.items() if k != "ids"} for L in recipe["layers"]]}
    call = f"result = cook(json.loads({json.dumps(slim)!r}), {str(OUT)!r}, {stamp!r}, resolution=(600, 800))"
    return "MCP_CALL = True\n" + src + "\n" + call + "\n"

def payload(res):
    data = getattr(res, "structuredContent", None)
    if not data:
        text = next((c.text for c in res.content if getattr(c, "type", "") == "text"), "{}")
        data = json.loads(text)
    if "status" not in data and isinstance(data.get("result"), dict):
        data = data["result"]
    return data

async def cook_in_blender(recipe, stamp):
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client
    server = StdioServerParameters(command=UV, args=["--directory", str(MCP_DIR), "run", "blender-mcp"])
    async with stdio_client(server) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()
            res = await session.call_tool("execute_blender_code", {"code": build_code(recipe, stamp)})
            data = payload(res)
            if getattr(res, "isError", False) or data.get("status") != "ok":
                raise RuntimeError(data.get("message") or str(res.content))
            result = data["result"]
            if result.get("status") != "ok":
                raise RuntimeError(json.dumps(result))
            try:
                shot = await session.call_tool("get_screenshot_of_window_as_image", {"size_limit_in_bytes": 1_500_000})
                img = next((c for c in shot.content if getattr(c, "type", "") == "image"), None)
                if img:
                    (OUT / f"{stamp}_window.png").write_bytes(base64.b64decode(img.data))
                    result["window"] = f"{stamp}_window.png"
            except Exception as e:
                result["window_error"] = repr(e)
            return result

def cook_fake(recipe, stamp):
    g = {"__name__": "blender_burger"}
    exec(compile(build_code(recipe, stamp), "blender_burger.py", "exec"), g)
    return g["result"]


# ---------------- 搜索：CLIP 文本向量 ----------------
def search_ids(q):
    """返回和搜索词意思最接近的新闻 id；CLIP 加载不了时退回字面匹配"""
    c = P.clip()
    if c["model"] is not None and E.shape[1] == c["model"].config.projection_dim:
        s = E @ P.clip_text([q])[0]
        return [E_IDS[k] for k in np.argsort(-s)[:SEARCH_TOP] if E_IDS[k] in BY_ID], "clip"
    ql = q.lower()
    return [i for i, a in BY_ID.items() if ql in (a["title"] + " " + a["excerpt"]).lower()][:SEARCH_TOP], "text"


# ---------------- 总结：Ollama ----------------
def ids_key(ids):
    return hashlib.md5(",".join(sorted(map(str, ids))).encode()).hexdigest()[:12]

def summarise(topic, label, articles):
    listing = "\n\n".join(f"[{i + 1}] {a['title']}\n{a['excerpt']}\n{a['body'][:500]}" for i, a in enumerate(articles[:20]))
    prompt = (f"Below are {len(articles)} news articles about '{topic}' from: {label}.\n"
              "Write one paragraph of 60 to 90 words that tells a reader what happened in this topic in that period. "
              "Mention the specific companies and events. Plain text only, no list, no heading. "
              "Use only what is in the articles.\n"
              'Answer as JSON: {"summary": "<the paragraph>"}\n\n' + listing)
    # think=False：qwen3 默认会先在后台"思考"一大段，很慢；关掉思考 + 要求 JSON 格式，几秒就好，输出也干净
    # （只关思考、不要 JSON 时，思考内容会混进正文；提示词里写 /no_think 则仍在后台思考）
    body = {"model": OLLAMA_MODEL, "messages": [{"role": "user", "content": prompt}], "stream": False,
            "think": False, "format": "json", "options": {"temperature": 0, "num_ctx": 12288}}
    req = urllib.request.Request(OLLAMA_URL, data=json.dumps(body).encode("utf-8"), headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=600) as resp:
        text = json.loads(resp.read())["message"]["content"]
    try:
        return json.loads(text)["summary"].strip()
    except (ValueError, KeyError, TypeError, AttributeError):
        return text.split("</think>")[-1].strip()        # 不是预期的 JSON：退回原文，只留 </think> 后面的正文


# ---------------- 网页接口 ----------------
app = Flask(__name__, static_folder=None)

@app.get("/api/weeks")
def api_weeks():
    out = []
    for w, arts in WEEKS:
        rec = R.make_recipe(arts, BASE, f"Week of {w:%d %b %Y}")
        top = sorted(rec["layers"], key=lambda L: -L["ratio"] * min(1, L["count"] / 5))[:2]     # 这一周最突出的两个话题
        top.sort(key=lambda L: -L["count"])
        out.append({"start": str(w), "label": f"{w:%d %b}", "n": len(arts), "icon": f"/icons/week_{w}.png",
                    "top": [{"topic": L["topic"], "group": L["group"], "count": L["count"]} for L in top]})
    return jsonify(ok=True, weeks=out)

@app.post("/api/cook")
def api_cook():
    body = request.get_json(force=True) or {}
    method = None
    if body.get("week"):
        arts = next((a for w, a in WEEKS if str(w) == body["week"]), None)
        if not arts:
            return jsonify(ok=False, error="unknown week"), 400
        label = f"Week of {R.datetime.date.fromisoformat(body['week']):%d %b %Y}"
    elif body.get("q", "").strip():
        q = body["q"].strip()
        try:
            ids, method = search_ids(q)
        except Exception as e:
            return jsonify(ok=False, error=report("搜索", e)), 500
        arts = [BY_ID[i] for i in ids]; label = f"Search: {q}"
        if len(arts) < 5:
            return jsonify(ok=False, error=f"only {len(arts)} stories match — try another word"), 400
    else:
        return jsonify(ok=False, error="nothing ordered"), 400

    recipe = R.make_recipe(arts, BASE, label, min_articles=3 if len(arts) >= 30 else 2)
    if not recipe["layers"]:
        return jsonify(ok=False, error="not enough stories on any one topic"), 400
    stamp = time.strftime("burger_%Y%m%d_%H%M%S")
    (OUT / f"{stamp}_recipe.json").write_text(json.dumps(recipe, ensure_ascii=False, indent=1), encoding="utf-8")
    t0 = time.time()
    try:
        with COOK_LOCK:
            result = cook_fake(recipe, stamp) if FAKE_BLENDER else asyncio.run(cook_in_blender(recipe, stamp))
    except Exception as e:
        return jsonify(ok=False, error=report("Blender", e)), 500
    ORDERS[stamp] = recipe
    files = {k: f"/blender_out/{result[k]}" for k in ("glb", "png", "window") if result.get(k)}
    print(f"✓ {stamp}：{label}，{len(arts)} 篇 → {len(recipe['layers'])} 层，Blender {result.get('seconds')}s，总 {time.time() - t0:.1f}s")
    return jsonify(ok=True, stamp=stamp, label=label, n=len(arts), method=method, files=files, blender=result,
                   layers=[{k: v for k, v in L.items() if k != "ids"} for L in recipe["layers"]])

def find_layer(stamp, topic):
    recipe = ORDERS.get(stamp)
    if recipe is None:                                           # 后端重启过：从存盘的配方里读回来
        f = OUT / f"{Path(stamp).name}_recipe.json"
        if f.exists():
            recipe = ORDERS[stamp] = json.loads(f.read_text(encoding="utf-8"))
    layer = next((L for L in (recipe or {}).get("layers", []) if L["topic"] == topic), None)
    return recipe, layer

@app.get("/api/topic")
def api_topic():
    recipe, layer = find_layer(request.args.get("stamp", ""), request.args.get("topic", ""))
    if not layer:
        return jsonify(ok=False, error="unknown order or topic"), 404
    arts = sorted((BY_ID[str(i)] for i in layer["ids"] if str(i) in BY_ID), key=lambda a: a["date"], reverse=True)
    poster = f"/api/poster?stamp={request.args.get('stamp', '')}&topic={layer['topic'].replace(' ', '%20')}"
    return jsonify(ok=True, topic=layer["topic"], group=layer["group"], count=len(arts), ratio=layer["ratio"],
                   keywords=layer.get("keywords", []), label=recipe["label"], poster=poster,
                   articles=[{"id": a["id"], "title": a["title"], "date": a["date"], "link": a["link"], "excerpt": a["excerpt"],
                              "image": f"/data/images/{a['image_file']}" if a.get("image_file") else None} for a in arts])

@app.get("/api/poster")
def api_poster():
    """海报图片本身。第一次请求时现做（抠图 + CLIP，十几秒到几十秒），之后直接读缓存"""
    recipe, layer = find_layer(request.args.get("stamp", ""), request.args.get("topic", ""))
    if not layer:
        return "unknown order or topic", 404
    name = f"{ids_key(layer['ids'])}_{layer['topic'].replace(' ', '_')}.jpg"
    if not (POSTERS / name).exists():
        arts = [BY_ID[str(i)] for i in layer["ids"] if str(i) in BY_ID]
        try:
            with POSTER_LOCK:
                info = P.make_poster([IMAGES / a["image_file"] for a in arts if a.get("image_file")], POSTERS / name,
                                     layer["topic"], layer["group"], recipe["label"], len(arts))
            print("✓ 海报", name, {k: v for k, v in info.items() if k != "path"})
        except Exception as e:
            report("海报", e); return "poster failed", 500
    return send_from_directory(POSTERS, name)

@app.get("/api/summary")
def api_summary():
    recipe, layer = find_layer(request.args.get("stamp", ""), request.args.get("topic", ""))
    if not layer:
        return jsonify(ok=False, error="unknown order or topic"), 404
    cache = json.loads(SUMMARIES.read_text(encoding="utf-8")) if SUMMARIES.exists() else {}
    key = f"{ids_key(layer['ids'])}_{layer['topic']}"
    if key not in cache:
        arts = [BY_ID[str(i)] for i in layer["ids"] if str(i) in BY_ID]
        try:
            cache[key] = summarise(layer["topic"], recipe["label"], arts)
        except Exception as e:
            return jsonify(ok=False, error="Ollama is not running — " + explain(e))
        SUMMARIES.write_text(json.dumps(cache, ensure_ascii=False, indent=1), encoding="utf-8")
    return jsonify(ok=True, text=cache[key], model=OLLAMA_MODEL)

@app.get("/api/status")
def api_status():
    out = {"ok": True, "fake_blender": FAKE_BLENDER}
    if not FAKE_BLENDER:
        async def ping():
            from mcp import ClientSession, StdioServerParameters
            from mcp.client.stdio import stdio_client
            async with stdio_client(StdioServerParameters(command=UV, args=["--directory", str(MCP_DIR), "run", "blender-mcp"])) as (r, w):
                async with ClientSession(r, w) as s:
                    await s.initialize()
                    res = await s.call_tool("execute_blender_code", {"code": "import bpy\nresult = {'version': bpy.app.version_string}"})
                    return payload(res).get("result", {})
        try:
            out["blender"] = asyncio.run(ping())
        except Exception as e:
            out["ok"] = False; out["error"] = explain(e)
    return jsonify(out)

@app.get("/blender_out/<path:name>")
def blender_out(name):
    return send_from_directory(OUT, name)

@app.get("/data/images/<path:name>")
def data_images(name):
    return send_from_directory(IMAGES, name)

@app.get("/posters/<path:name>")
def posters(name):
    return send_from_directory(POSTERS, name)

@app.get("/")
def index():
    return send_from_directory(WEB, "index.html")

@app.get("/<path:name>")
def web_files(name):
    return send_from_directory(WEB, name)


if __name__ == "__main__":
    print("Overload Diner：浏览器打开 http://localhost:5050  （Ctrl+C 停止）")
    if not FAKE_BLENDER:
        print("uv 路径：", UV, "| 存在" if Path(UV).exists() else "| ✗ 找不到")
        print("MCP server 目录：", MCP_DIR, "| 存在" if MCP_DIR.exists() else "| ✗ 找不到")
    app.run(host="127.0.0.1", port=5050, debug=False, threaded=True)
