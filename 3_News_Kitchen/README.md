# Overload Diner · 新闻食堂

**主题**：AI 新闻多到读不完，其中不少充满推测、夸张和含糊的说法。用户在货架上挑几条新闻下单，
Blender 厨房把它们**用文章自己的词**做成一个汉堡：肉饼里红字和白字的比例，就是这几篇新闻里具体信息（实体词）和推测、夸张、含糊说法（模糊与强化词）的比例；
看肉饼的层数，就知道有多少条新闻其实在讲同一件事。

## 汉堡的三个元素

| 元素 | 数据 | 形态 |
|---|---|---|
| **文字肉饼** | 每篇文章的正文 | 肉饼由这篇文章的 3D 文字压成。**红字 = 实体词**（spaCy 识别出的人名、公司、地点、产品、金额、百分比、数字、日期）；**白字 = 模糊与强化词**（could / might / reportedly 等推测，groundbreaking / powerful 等强化，some / many 等模糊数量）。语法词不进肉饼。字越大，这个词在文章里出现越多。肉饼芯的颜色 = 实体占比在全部新闻里的排名（越高越深褐，越低越浅粉） |
| **融合肉饼** | CLIP 文本向量（标题 + 摘要） | 购物车里讲同一件事的新闻，融成一块双层 / 三层肉饼，层间有深色接缝 |
| **包装纸** | 这几篇新闻的首页图 | 拼贴印在一张纸上，垫在汉堡下面 |

**两个指标**：实体占比 = 实体词 ÷（实体词 + 模糊与强化词）；模糊/强化词密度 = 每 100 个词里有几个模糊与强化词。
代码和数据里沿用早期的字段名：`lean_*` 指实体词，`fat_*` 指模糊与强化词（例如 `lean_share` 是实体占比，`fat_per100` 是模糊/强化词密度）。

## 流程

```
collect_news.py   TechCrunch WordPress API → data/articles.jsonl（正文）+ data/images/（首页图）
       ↓
main.py           过滤宣传稿 → spaCy 分出实体词 / 模糊与强化词 → CLIP 文本向量 → 校准用的相似新闻对
                  → data/kitchen.json、data/embeddings.npy、data/similar_pairs.txt、web/data.js
       ↓
server.py         本地后端（Flask）
                  · /search  CLIP 语义搜索
                  · /cook    按 CLIP 相似度把购物车里的新闻分组 → 组装菜谱
                             → 作为 MCP client 调用 Blender MCP 的 execute_blender_code
                             → 再调用截图工具拍一张 Blender 窗口
       ↓
blender_cook.py   在 Blender 的 “News Kitchen” 场景里做菜：3D 文字肉饼、融合、包装纸、掉落动画
                  → 导出 glb、EEVEE 渲染 png（存到 blender_out/）
       ↓
web/index.html    货架（标签筛选、语义搜索、按实体占比排序）→ 下单 → 显示 Blender 做好的 glb
                  （可旋转、可爆炸视图）、渲染图、Blender 窗口截图、营养标签、每块肉饼由哪几条新闻组成
```

链路：**网页 →（HTTP）→ server.py →（MCP）→ Blender MCP server →（TCP）→ Blender 插件 →（bpy）→ Blender**

server.py 直接作为 MCP client 调用 Blender，中间不经过 AI。

## 用到的模型

| 模型 | 作用 |
|---|---|
| spaCy `en_core_web_trf`（transformer 版命名实体识别，最准） | 找出正文里的人名、公司、地点、金额、数字、日期 → 实体词 |
| CLIP `clip-vit-large-patch14` 文本编码器（OpenAI 最大的 CLIP） | 每篇新闻 → 向量；判断“是不是同一件事”；语义搜索 |
| 层次聚类（平均连接） | 按相似度阈值把购物车里的新闻分组 → 融合肉饼 |

## 运行

```bash
# 第一次
conda activate dfpi
pip install -U mcp flask spacy spacy-transformers transformers torch
python -m spacy download en_core_web_trf

cd 3_News_Kitchen
python collect_news.py        # 抓 500 篇（已经抓过就不用再跑）
python main.py                # 生成食材数据，第一次会下载 CLIP large（约 1.7 GB），transformer 版 spaCy 要跑几分钟

# 每次使用
# 1. 打开 Blender，确认 MCP 插件显示 Server is running
python server.py
# 2. 浏览器打开 http://localhost:5050
```

## 文件

| 文件 / 文件夹 | 内容 |
|---|---|
| `collect_news.py` | 采集 TechCrunch AI 分类最新 500 篇 |
| `main.py` | 数据处理 |
| `server.py` | 本地后端；融合阈值在 `SAME_STORY` 里调 |
| `blender_cook.py` | Blender 做菜脚本（也可以在 Blender 的 Scripting 里手动运行，读取本文件夹的 `recipe.json`） |
| `web/` | 网页；`lib/` 里是 three.js 和它的加载器，不用联网 |
| `data/` | 新闻数据、向量、首页图 |
| `blender_out/` | 每次做菜的结果：`.glb`、`.png`、包装纸、Blender 窗口截图、菜谱 |

## 数据与版权

- 数据来自 TechCrunch 公开的 WordPress REST API（AI 分类，2026-09-11 到 11-02，500 篇，过滤 TechCrunch 自己的活动宣传稿 67 篇后 433 篇）
- 正文和图片是 TechCrunch 的版权内容，**只在本地分析**。网页只显示标题并链接原文
- **不要把 `data/` 上传到 GitHub**

## 已知限制

- 实体占比只按词的类型判断：数字和公司名多不等于有价值（融资新闻的实体占比往往最高，但也常是公关稿改写）
- 模糊与强化词表是手动列的，可能漏掉或误伤（比如 agentic 在 AI 新闻里常是正常术语）
- CLIP 只读标题和摘要的前 77 个 token，判断“同一件事”主要靠这部分
- 融合阈值需要用 `data/similar_pairs.txt` 校准
- 每道菜有几百个 3D 文字物体，做一次要几秒到一两分钟
