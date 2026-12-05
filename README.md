# Dfpi Coding · This term's coding projects

Six projects from this term, numbered in course order. The first two are workshop exercises: scraping data, and analysing data with vision models. The other four all work with the same set of TechCrunch AI news stories. Each one translates the news into something else: a burger, a drawing, a dance, and finally a small town that puts these translations side by side.

| No. | Folder | In one sentence | Form |
|---|---|---|---|
| 1 | [`1_Scraping_Dataset`](1_Scraping_Dataset) | Scrape TechCrunch AI coverage of OpenAI with Selenium (headline, link, image) | Jupyter Notebook |
| 2 | [`2_Data_Analysis`](2_Data_Analysis) | Collect two sets of collection images through museum APIs (still lifes from the Art Institute of Chicago, dance-themed works from The Met), then run semantic search, object detection and segmentation with CLIP / YOLO / YOLOE / SAM 2.1 | Jupyter Notebook |
| 3 | [`3_News_Kitchen`](3_News_Kitchen) | **Overload Diner**: order a few AI stories and Blender cooks them into a burger made of each article's own words. The mix of red words (named entities) and white words (hedges and boosters) in the patty shows at a glance | Python + Flask + Blender MCP + three.js web page |
| 4 | [`4_News_Drawing`](4_News_Drawing) | News text turned into drawings: four experiments, including word lifelines and sentence handwriting | Python script, PNG + CSV output |
| 5 | [`5_News_Dance`](5_News_Dance) | **News Ball**: what a story is about becomes a note, how it is written becomes a dancer; up to eight stories dance together on one stage, rendered by Blender | Python + Flask + Blender MCP + three.js web page |
| 6 | [`6_News_Town`](6_News_Town) | **News Town**: a walkable 3D town. Pick a bag of 2–8 stories at the kiosk, then walk into a restaurant, a boutique and a theatre; each one translates the same bag into real food, historical garments, or a dance | Python + Flask + Blender MCP + three.js web page |

Projects 3, 5 and 6 each have their own README with the full pipeline and a file guide.

## Environment

| Item | Version / notes |
|---|---|
| Python | 3.11, conda environment `dfpi` |
| Blender | 5.2 LTS, used by projects 3, 5 and 6; needs the Blender MCP add-on |
| Blender MCP | `tools/blender_mcp/`, **not in this repo**. Clone it yourself: `git clone https://projects.blender.org/lab/blender_mcp.git tools/blender_mcp` |
| uv | Starts the Blender MCP server (each project's `server.py` calls it automatically) |
| Ollama (optional) | Project 3 uses it to write the nutrition-label text and project 6 uses it for the TV news script, both with `qwen3:4b`. Project 3 can switch model with the `DINER_MODEL` environment variable |
| Browser | The web pages of projects 3, 5 and 6 use three.js; the library files are already in each project's `web/` folder, so no internet connection is needed |

Main Python libraries:

```bash
pip install pandas numpy matplotlib pillow requests tqdm scikit-learn   # general
pip install selenium                                                   # project 1
pip install torch transformers huggingface_hub ultralytics             # projects 2, 3, 6 (CLIP / YOLO / SAM)
pip install flask mcp                                                  # projects 3, 5, 6 (web back end, calling Blender)
pip install spacy spacy-transformers rembg                             # projects 3, 6
python -m spacy download en_core_web_trf
python -m spacy download en_core_web_sm                                # projects 5, 6 (sentence splitting)
```

Run every command **from the repo root, after changing into the project folder**, for example `cd 3_News_Kitchen && python server.py`. All paths in the code are relative to the script's own location, so the repo works wherever it is cloned. Open each notebook from its own folder (Jupyter does this by default).

## Models

Model weights are large and are not in the repo. They download automatically on first run, or you can download them yourself and put them where the table says.

| Model | Used in | Where it goes / how to get it |
|---|---|---|
| CLIP `openai/clip-vit-base-patch32` | Projects 2, 6 (filtering garment photos) | `2_Data_Analysis/workshop2_data/checkpoints/`, downloaded from Hugging Face by the notebook |
| CLIP `openai/clip-vit-large-patch14` | Project 3 (news text vectors, semantic search) | Same folder; `main.py` downloads it on first run (about 1.7 GB) |
| YOLO `yolo26n.pt`, YOLOE `yoloe-26s-seg.pt` | Project 2 | `2_Data_Analysis/`, downloaded automatically by ultralytics |
| SAM 2.1 `sam2.1_b.pt` | Projects 2, 6 (garment silhouettes) | `2_Data_Analysis/`, downloaded automatically by ultralytics |
| MobileCLIP 2 `mobileclip2_b.ts` | Project 2 (YOLOE's text encoder) | `2_Data_Analysis/`, downloaded automatically by ultralytics |
| spaCy `en_core_web_trf` | Projects 3, 6 (named entity recognition) | `python -m spacy download en_core_web_trf` |
| spaCy `en_core_web_sm` | Projects 5, 6 (sentence splitting) | `python -m spacy download en_core_web_sm` |
| rembg (U²-Net) | Project 3 (cutting out poster images) | Downloaded on first call |
| bge-small `BAAI/bge-small-en-v1.5` | Project 6 (topic classifier) | Downloaded from Hugging Face on first run |
| Depth Anything V2 Small | Project 6 (garment relief) | Downloaded from Hugging Face on first run |
| SMPL body model v1.1.0 | Projects 5, 6 (dancers' bodies) | Register at [smpl.is.tue.mpg.de](https://smpl.is.tue.mpg.de) and download, then put it in `5_News_Dance/raw/SMPL_python_v.1.1.0/`. **The licence does not allow redistribution** |

## Data not in the repo

These were left out for size, copyright or licence reasons (see [`.gitignore`](.gitignore)). Generate or download them before running locally:

| Data | How to get it |
|---|---|
| Project 1 images `1_Scraping_Dataset/images/` | Run `Scraping_scripts.ipynb` |
| Project 2 collection images `workshop2_data/*/images/` | Run the API download part of `aic.ipynb` / `met.ipynb` (public-domain works) |
| TechCrunch article text and lead images `3_News_Kitchen/data/` | `cd 3_News_Kitchen && python collect_news.py && python main.py`. **Projects 4, 5 (`6_stage_prep.py`) and 6 also read this data, so run this step first** |
| Project 5 article text `5_News_Dance/source/articles.jsonl` | Copy it from `3_News_Kitchen/data/articles.jsonl` |
| AIST++ dance data `5_News_Dance/raw/aistpp/` | Download from the [AIST++ website](https://google.github.io/aistplusplus_dataset/) |
| Project 6 raw data `6_News_Town/raw/` (today's news, news cards, NutritionVerse-3D, Met garment photos) | See [`6_News_Town/README.md`](6_News_Town/README.md) |
| Blender output (`blender_out/`, `web/shows/`, `.blend`, results under `6_News_Town/raw/`) | Generated automatically when the projects run |

## Data sources and licences

- News: TechCrunch's public WordPress REST API and web pages, used for coursework only; article text is not distributed with this repo
- Collection images: Art Institute of Chicago API and The Met Collection API (public-domain works)
- 3D food: NutritionVerse-3D (CC BY-NC-SA 4.0), not distributed with this repo
- Dance motion: AIST++ Dance Motion Dataset (Google / AIST)
- Body model: SMPL (Max Planck Institute for Intelligent Systems), non-commercial use only
