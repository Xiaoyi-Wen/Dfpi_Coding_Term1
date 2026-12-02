# 5_News_Dance · News Ball（新闻的舞会）

What a news story is **about** becomes a note; how it is **written** becomes a dancer.
432 TechCrunch AI stories (11 Sep – 2 Nov 2026). Search the news, cast up to eight dancers, and watch them perform together.

## 运行网页（完整版：演出由 Blender 渲染）

1. 打开 Blender，确认 MCP 插件显示 Server is running（和第三周一样）
2. 终端里：
```
conda activate dfpi
cd 5_News_Dance
python server.py
```
3. 浏览器打开 http://localhost:5070 。挑 2–8 篇新闻 → Start the show → 等 Blender 渲染（8 人约 1.5 分钟）→ 播放。
   同一组演员渲染过就存在 `web/shows/`，再点直接播放。

链路：网页 → server.py →（MCP）→ Blender 搭舞台、存 show.blend → 后台 Blender 渲染 show.mp4 → 网页播放。

## 文件夹

| 文件夹 | 放什么 |
|---|---|
| `source/` | 新闻原文、话题、spaCy 分句（从 `3_News_Kitchen` 复制来，原文件没动） |
| `raw/` | AIST++ 舞蹈数据、SMPL 人体模型、匹配缓存。**不上传 GitHub**（许可不允许再分发，体积也大） |
| `scripts/` | 所有处理脚本，在本文件夹里用 `python3 scripts/<名字>.py` 运行 |
| `data/` | `score.json`：每天每个话题的篇数和音高 |
| `web/` | 网页 `index.html` + `data/`（网页读取的数据）+ `shows/`（Blender 渲染好的演出，不上传）+ `demo/`（示例演出：没有启动 `server.py` 时，点开演会播放这一场）+ `stage_test/`（旧的舞台测试页） |
| `server.py` | 本地后端：网页和 Blender（MCP）之间的桥 |

## 设计规则

整个项目只有一条映射：新闻**说了什么**决定音乐，新闻**怎么写的**决定舞者。

### 音乐：新闻说了什么

- **话题 → 音高**：19 个主话题按总篇数排序，篇数最多的音最低；只用五声音阶，从 C3（Agents）到 G6（China）。
- **篇数 → 一小节敲几下**：一天 = 一小节，16 格；当天有 k 篇，就把 k 下尽量均匀地放进 16 格（欧几里得节奏），都从第 1 格开始。
- 音色为锯齿波（起音 30 毫秒内从 3 倍音高滑落），一小节 1.5 秒。
- 演出时，统计范围换成用户挑的这几篇，规则不变。

### 舞者：新闻怎么写的

1. **句子笔迹**（沿用 `4_News_Drawing` 的 E4 实验）：一句一段；带引号的句子右转 70°，其他句子左转 20°；每段长度 = 词数 × 0.07。分句用 spaCy。
2. **笔迹 → 舞姿**：笔迹沿线取 56 个点；舞姿库中每段舞蹈每 0.5 秒取一帧，绕竖直轴转 8 个角度投影成 2D，沿 14 根骨头各取 4 个点；都居中、缩放到同一大小后，用 chamfer 距离（双向最近点平均距离）找最像的姿势。
3. **舞姿库**：只用 AIST++ 中有 SMPL 动作的 411 段（共 74,728 个 2D 姿势），保证每个匹配结果都能渲染成人体。
4. **一小节动作**：从原舞蹈中匹配帧稍前的位置截取 1.5 秒，起点选在首尾姿势最接近处，每小节循环一次。
5. **不重复**：每篇新闻存一个最佳匹配和一个来自不同舞蹈的备选；同一场演出里撞了就用备选。
6. **人体**：SMPL 模型（6890 个顶点、24 个关节）。检索阶段是白模，上台后换上服装色。
7. **服装颜色**：把新闻配图的颜色聚成 6 类，只保留占比 5% 以上的，按饱和度 × 亮度取最鲜艳的 4 种，依次给上身、下身、手臂、腿。

### 演出结构

按发布日期，每位舞者上台独舞 2 小节（镜头给近景）→ 全员合跳 6 小节 → 谢幕 1 小节 → 结尾 1 小节。8 人共 24 小节、36 秒。

## 与第四周作业要求的对应

| 要求 | 本项目 |
|---|---|
| 2–3 个不同模态的数据集 + 机器学习分析 | 文本（新闻；Ollama 话题分类、spaCy 分句）、3D 动作（AIST++）、图像（新闻配图取色） |
| 词搜索 | 网页里按标题和正文搜索，命中高亮 |
| 自己的转译脚本、跨模态 | 文本 → 声音（`3c_rhythm.py`）；文本 → 笔迹 → 3D 动作（`4_match_test.py`、`4b_match_body.py`）；网页实时合成声音 |
| 界面通过 MCP 连接软件 | 网页 → `server.py` → Blender MCP → Blender 搭舞台并渲染整场演出 |
| 使用 Ollama | `qwen3-coder:30b` 为每篇新闻标注话题 |

## 脚本

| 脚本 | 作用 |
|---|---|
| `3_score_sound.py` | 每天每个话题的篇数 → `data/score.json`，定音高 |
| `3b_single_day.py` | 单独听某一天的声音 |
| `3c_rhythm.py` | 节奏版音乐试听 |
| `4_match_test.py` | 笔迹取点、匹配方法对比（火柴人展示） |
| `4b_match_body.py` | 在 411 段 SMPL 动作里匹配，人体展示 |
| `5_av_test.py` | 音乐 + 舞者合成视频（按天） |
| `6_stage_prep.py` | 舞台测试数据、节目单、服装取色 |
| `7_build_web_data.py` | 生成网页需要的全部数据 → `web/data/` |
| `smpl_convert.py` / `smpl_np.py` / `render_body.py` | SMPL 模型转换、计算、渲染 |
| `show_plan.py` | 一场演出的剧本：出场、动作去重、走位、敲击、声音 |
| `8_blender_stage.py` | 在 Blender 里搭舞台、渲染整场视频 |

## 重新生成网页数据

改了笔迹规则或匹配方法后：

```
python3 scripts/7_build_web_data.py
```
每次最多算约 2 分钟，看到「请再运行一次」就再运行，直到显示「已导出 web/data/」。
如果改的是笔迹，先删掉（或改名）`raw/cache/match_top40.json`，舞姿库缓存 `raw/cache/lib_411.npz` 不用动。

## 数据来源和许可

- 新闻：TechCrunch 公开的 WordPress REST API
- 舞蹈：AIST++ Dance Motion Dataset（Google / AIST）
- 人体：SMPL（Max Planck Institute for Intelligent Systems），非商业用途
