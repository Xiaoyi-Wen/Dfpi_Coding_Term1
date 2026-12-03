# Dfpi Coding · 本学期 coding 项目合集

本学期的五个项目，按课程顺序编号。前两个是 Workshop 练习（抓取数据、用视觉模型分析数据），后三个用同一批 TechCrunch AI 新闻，各做了一件作品：做成汉堡、画成画、编成舞。

| 编号 | 文件夹 | 一句话介绍 | 形式 |
|---|---|---|---|
| 1 | [`1_Scraping_Dataset`](1_Scraping_Dataset) | 用 Selenium 抓取 TechCrunch AI 频道里关于 OpenAI 的报道（标题、链接、配图） | Jupyter Notebook |
| 2 | [`2_Data_Analysis`](2_Data_Analysis) | 通过博物馆 API 收集两组藏品图片（芝加哥艺术博物馆的静物画、大都会博物馆的舞蹈主题作品），再用 CLIP / YOLO / YOLOE / SAM 2.1 做语义检索、目标检测和分割 | Jupyter Notebook |
| 3 | [`3_News_Kitchen`](3_News_Kitchen) | **Overload Diner · 新闻食堂**：挑几条 AI 新闻下单，Blender 把它们用文章自己的词做成一个汉堡，肉饼里红字（实体词）和白字（模糊与强化词）的比例一眼可见 | Python + Flask + Blender MCP + three.js 网页 |
| 4 | [`4_News_Drawing`](4_News_Drawing) | 新闻文本变成画：词的生命线、句子的笔迹等四个实验 | Python 脚本，输出 PNG + CSV |
| 5 | [`5_News_Dance`](5_News_Dance) | **News Ball · 新闻的舞会**：新闻讲什么变成音符，新闻怎么写变成舞者，最多八篇新闻同台跳一场，由 Blender 渲染 | Python + Flask + Blender MCP + three.js 网页 |

项目 3、5 各有自己的 README，里面有完整流程和文件说明。

## 运行环境

| 项目 | 版本 / 说明 |
|---|---|
| Python | 3.11，conda 环境 `dfpi` |
| Blender | 5.2 LTS，项目 3、5 用到；需要装好 Blender MCP 插件 |
| Blender MCP | `tools/blender_mcp/`，**不在仓库里**，需要自己克隆：`git clone https://projects.blender.org/lab/blender_mcp.git tools/blender_mcp` |
| uv | 用来启动 Blender MCP server（`server.py` 会自动调用） |
| Ollama（可选） | 项目 3 用它生成营养标签上的文字，默认模型 `qwen3-coder:30b`，可以用环境变量 `DINER_MODEL` 换成别的模型 |
| 浏览器 | 项目 3、5 的网页用 three.js，相关文件已放在各自的 `web/` 里，不需要联网 |

主要的 Python 库：

```bash
pip install pandas numpy matplotlib pillow requests tqdm scikit-learn   # 通用
pip install selenium                                                   # 项目 1
pip install torch transformers huggingface_hub ultralytics             # 项目 2、3（CLIP / YOLO / SAM）
pip install flask mcp                                                  # 项目 3、5（网页后端、调用 Blender）
pip install spacy spacy-transformers rembg                             # 项目 3
python -m spacy download en_core_web_trf
```

所有命令都**从仓库根目录进入对应文件夹再运行**，例如 `cd 3_News_Kitchen && python server.py`。代码里的路径都是相对于脚本所在位置的，仓库克隆到哪里都能用。Notebook 需要在它自己所在的文件夹里打开（Jupyter 默认就是这样）。

## 用到的模型

模型权重体积大，没有放进仓库，第一次运行时会自动下载；也可以手动下载后放到下面写的位置。

| 模型 | 用在 | 放在哪里 / 怎么获取 |
|---|---|---|
| CLIP `openai/clip-vit-base-patch32` | 项目 2 | `2_Data_Analysis/workshop2_data/checkpoints/`，Notebook 会从 Hugging Face 下载 |
| CLIP `openai/clip-vit-large-patch14` | 项目 3（新闻文本向量、语义搜索） | 同上，`main.py` 第一次运行时下载（约 1.7 GB） |
| YOLO `yolo26n.pt`、YOLOE `yoloe-26s-seg.pt` | 项目 2 | `2_Data_Analysis/`，由 ultralytics 自动下载 |
| SAM 2.1 `sam2.1_b.pt` | 项目 2 | `2_Data_Analysis/`，由 ultralytics 自动下载 |
| MobileCLIP 2 `mobileclip2_b.ts` | 项目 2（YOLOE 的文本编码器） | `2_Data_Analysis/`，由 ultralytics 自动下载 |
| spaCy `en_core_web_trf` | 项目 3（命名实体识别、分句；项目 5 直接沿用它的分句结果 `source/sentences_spacy.json`） | `python -m spacy download en_core_web_trf` |
| rembg（U²-Net） | 项目 3（海报抠图） | 第一次调用时自动下载 |
| SMPL 人体模型 v1.1.0 | 项目 5（舞者身体） | 需要在 [smpl.is.tue.mpg.de](https://smpl.is.tue.mpg.de) 注册后下载，放到 `5_News_Dance/raw/SMPL_python_v.1.1.0/`。**许可证不允许再分发** |

## 不在仓库里的数据

下面这些是因为体积、版权或许可原因没有上传的数据（见 [`.gitignore`](.gitignore)），本地运行前需要先生成或下载：

| 数据 | 怎么得到 |
|---|---|
| 项目 1 的配图 `1_Scraping_Dataset/images/` | 运行 `Scraping_scripts.ipynb` |
| 项目 2 的藏品图片 `workshop2_data/*/images/` | 运行 `aic.ipynb` / `met.ipynb` 里的 API 下载部分（藏品为公有领域图片） |
| TechCrunch 新闻正文和首页图 `3_News_Kitchen/data/` | `cd 3_News_Kitchen && python collect_news.py && python main.py`。**项目 4 和项目 5 的 `6_stage_prep.py` 也读取这里的数据，所以要先跑这一步** |
| 项目 5 的新闻原文 `5_News_Dance/source/articles.jsonl` | 从 `3_News_Kitchen/data/articles.jsonl` 复制过来 |
| AIST++ 舞蹈数据 `5_News_Dance/raw/aistpp/` | 从 [AIST++ 官网](https://google.github.io/aistplusplus_dataset/) 下载 |
| Blender 生成的结果（`blender_out/`、`web/shows/`、`.blend`） | 运行项目时自动生成 |

## 数据来源与许可

- 新闻：TechCrunch 公开的 WordPress REST API 和网页，仅用于课程学习，原文不随仓库分发
- 藏品图片：Art Institute of Chicago API、The Met Collection API（公有领域作品）
- 舞蹈动作：AIST++ Dance Motion Dataset（Google / AIST）
- 人体模型：SMPL（Max Planck Institute for Intelligent Systems），仅限非商业用途
