"""
假的店铺后端：只用来测试 server.py 的队列、进度和路由，也是各店 <店>_backend.py 的样板。

各店照这个格式写三个函数（server.py 只调用它们，不改店里的逻辑）：

  start(ids)       → key（字符串）。做卡片、准备任务；同一袋新闻做过就返回同一个 key。
                     要快（几秒内），慢的活交给 Blender。
  blender_job(key) → None（不用跑 Blender，比如已经做好了）
                     或 {"script": 脚本路径, "args": [字符串参数...]}
                     server.py 把它排进唯一的 Blender 队列，经 MCP 发给开着的 Blender 执行，
                     效果等于  Blender -b -P <script> -- <args...>
  status(key)      → {"state": "new" / "done" / "error", "progress": 0–1, "files": [...], 其他随意}
                     只说"做好了没有"：排队中 / 运行中由 server.py 自己补上。
                     files 写结果文件夹里的文件名（server.py 会换成网页能打开的地址）。

结果一律放在 raw/<店>/<key>/。Blender 脚本运行时可以往这个文件夹写 progress.json：
  {"progress": 0.4, "step": "摆盘"}      ← server.py 运行中会读它，转给网页显示进度。
"""

import hashlib, json
from pathlib import Path

HERE = Path(__file__).resolve().parent              # 6_News_Town/scripts
OUT = HERE.parent / "raw" / "dummy"


def key_of(ids):
    return hashlib.md5(",".join(sorted(map(str, ids))).encode()).hexdigest()[:10]


def start(ids):
    key = key_of(ids)
    d = OUT / key
    d.mkdir(parents=True, exist_ok=True)
    (d / "bag.json").write_text(json.dumps({"ids": [str(i) for i in ids]}), encoding="utf-8")
    return key


def blender_job(key):
    d = OUT / key
    if (d / "result.png").exists():
        return None
    return {"script": HERE / "dummy_blender.py", "args": [str(d)]}


def status(key):
    d = OUT / key
    if not d.exists():
        return {"state": "error", "progress": 0, "files": [], "error": "没有这个 key"}
    if (d / "result.png").exists():
        return {"state": "done", "progress": 1, "files": ["result.png"]}
    return {"state": "new", "progress": 0, "files": []}
