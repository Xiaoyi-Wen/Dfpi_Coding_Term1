# Overload Diner · News Kitchen

**Theme**: there is more AI news than anyone can read, and much of it is full of speculation, hype and vague claims. Visitors pick a few stories off the shelf and place an order. The Blender kitchen then cooks them into a burger **made of each article's own words**. In the patties, the ratio of red words to white words is the ratio of specific information (named entities) to speculative, inflated or vague wording (hedges and boosters) in those stories. The number of layers in a patty shows how many of the stories are really about the same event.

## The three parts of the burger

| Part | Data | Form |
|---|---|---|
| **Word patty** | The body text of each article | Each patty is pressed from 3D text of that article. **Red words = named entities** (people, companies, places, products, money, percentages, numbers and dates found by spaCy). **White words = hedges and boosters**: speculation such as could / might / reportedly, boosters such as groundbreaking / powerful, and vague quantities such as some / many. Function words stay out. The more often a word appears in the article, the bigger it is. The colour of the patty's core is the story's rank in entity share among all stories (higher = darker brown, lower = paler pink) |
| **Merged patty** | CLIP text vectors (headline + summary) | Stories in the basket that cover the same event melt into a double or triple patty, with dark seams between the layers |
| **Wrapper** | The lead images of the stories | Printed as a collage on one sheet of paper, laid under the burger |

**Two measures**: entity share = named entities ÷ (named entities + hedges and boosters); hedge/booster density = hedges and boosters per 100 words.
The code and data keep the early field names: `lean_*` means named entities and `fat_*` means hedges and boosters (for example `lean_share` is entity share and `fat_per100` is hedge/booster density).

## Pipeline

```
collect_news.py   TechCrunch WordPress API → data/articles.jsonl (body text) + data/images/ (lead images)
       ↓
main.py           drop promotional posts → spaCy splits named entities / hedges and boosters → CLIP text vectors
                  → similar story pairs for calibration
                  → data/kitchen.json, data/embeddings.npy, data/similar_pairs.txt, web/data.js
       ↓
server.py         local back end (Flask)
                  · /search  CLIP semantic search
                  · /cook    group the basket's stories by CLIP similarity → build the recipe
                             → call Blender MCP's execute_blender_code as an MCP client
                             → then call the screenshot tool to capture the Blender window
       ↓
blender_cook.py   cooks in Blender's "News Kitchen" scene: 3D word patties, merging, wrapper, drop animation
                  → exports glb and an EEVEE-rendered png (saved in blender_out/)
       ↓
web/index.html    shelf (tag filters, semantic search, sort by entity share) → order → shows the glb Blender made
                  (rotatable, exploded view), the render, a Blender window screenshot, the nutrition label,
                  and which stories make up each patty
```

Chain: **web page → (HTTP) → server.py → (MCP) → Blender MCP server → (TCP) → Blender add-on → (bpy) → Blender**

server.py calls Blender directly as an MCP client; there is no AI in between.

## Models

| Model | Role |
|---|---|
| spaCy `en_core_web_trf` (transformer named entity recognition, the most accurate version) | Finds people, companies, places, money, numbers and dates in the body text → named entities |
| CLIP `clip-vit-large-patch14` text encoder (OpenAI's largest CLIP) | Turns each story into a vector; decides whether two stories cover the same event; semantic search |
| Hierarchical clustering (average linkage) | Groups the basket's stories by a similarity threshold → merged patties |
| Ollama `qwen3:4b` (optional) | Writes a short summary for the nutrition label; can be changed with the `DINER_MODEL` environment variable |

## Running it

```bash
# first time
conda activate dfpi
pip install -U mcp flask spacy spacy-transformers transformers torch
python -m spacy download en_core_web_trf

cd 3_News_Kitchen
python collect_news.py        # fetch 500 stories (skip if already done)
python main.py                # build the ingredient data; first run downloads CLIP large (about 1.7 GB), and transformer spaCy takes a few minutes

# every time
# 1. open Blender and check that the MCP add-on says "Server is running"
python server.py
# 2. open http://localhost:5050 in a browser
```

## Files

| File / folder | Contents |
|---|---|
| `collect_news.py` | Fetches the latest 500 stories in TechCrunch's AI category |
| `main.py` | Data processing |
| `server.py` | Local back end; the merging threshold is set in `SAME_STORY` |
| `blender_cook.py` | Blender cooking script (can also be run by hand in Blender's Scripting tab; it reads `recipe.json` in this folder) |
| `web/` | Web page; `lib/` holds three.js and its loaders, so no internet connection is needed |
| `data/` | News data, vectors, lead images |
| `blender_out/` | Results of each order: `.glb`, `.png`, wrapper, Blender window screenshot, recipe |

## Data and copyright

- Data comes from TechCrunch's public WordPress REST API (AI category, 11 September to 2 November 2026, 500 stories; 433 after removing 67 of TechCrunch's own event promotions)
- Article text and images are TechCrunch's copyright and are **analysed locally only**. The web page shows only headlines, linked to the originals
- **Do not upload `data/` to GitHub**

## Known limits

- Entity share only looks at the type of word: lots of figures and company names does not make a story valuable (funding news usually has the highest entity share, yet is often a rewritten press release)
- The hedge and booster lists are hand-made and may miss words or catch them wrongly (in AI news, "agentic" is often just a normal technical term)
- CLIP only reads the first 77 tokens of headline and summary, so "same event" is judged mostly from that part
- The merging threshold needs calibrating with `data/similar_pairs.txt`
- Each dish has hundreds of 3D text objects, so one order takes from a few seconds to a minute or two
