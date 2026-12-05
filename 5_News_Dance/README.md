# 5_News_Dance · News Ball

What a news story is **about** becomes a note; how it is **written** becomes a dancer.
432 TechCrunch AI stories (11 Sep – 2 Nov 2026). Search the news, cast up to eight dancers, and watch them perform together.

## Running the web page (full version: the show is rendered by Blender)

1. Open Blender and check that the MCP add-on says "Server is running" (as in week 3)
2. In a terminal:
```
conda activate dfpi
cd 5_News_Dance
python server.py
```
3. Open http://localhost:5070 in a browser. Pick 2–8 stories → Start the show → wait for Blender to render (about 1.5 minutes for 8 dancers) → play.
   A cast that has been rendered once is saved in `web/shows/`, so clicking again plays it straight away.

Chain: web page → server.py → (MCP) → Blender builds the stage and saves show.blend → Blender renders show.mp4 in the background → the web page plays it.

## Folders

| Folder | Contents |
|---|---|
| `source/` | Article text, topics and spaCy sentence splits (copied from `3_News_Kitchen`; the originals are untouched) |
| `raw/` | AIST++ dance data, the SMPL body model and matching caches. **Not uploaded to GitHub** (the licences forbid redistribution, and the files are large) |
| `scripts/` | All processing scripts; run them from this folder with `python3 scripts/<name>.py` |
| `data/` | `score.json`: story count and pitch for each topic on each day |
| `web/` | The page `index.html` + `data/` (data the page reads) + `shows/` (shows rendered by Blender, not uploaded) + `demo/` (a sample show, played when `server.py` is not running) + `stage_test/` (an old stage test page) |
| `server.py` | Local back end: the bridge between the web page and Blender (MCP) |

## Design rules

The whole project rests on one mapping: what a story **says** decides the music; how it is **written** decides the dancer.

### Music: what the story says

- **Topic → pitch**: the 19 main topics are sorted by total story count, and the most common topic gets the lowest note. Only a pentatonic scale is used, from C3 (Agents) to G6 (China).
- **Story count → hits per bar**: one day = one bar of 16 steps. If a day has k stories, the k hits are spread as evenly as possible over the 16 steps (a Euclidean rhythm), always starting on step 1.
- The sound is a sawtooth wave whose pitch drops from 3× within the first 30 ms; one bar lasts 1.5 seconds.
- During a show, the counts come only from the stories the visitor picked; the rules stay the same.

### Dancers: how the story is written

1. **Sentence handwriting** (from experiment E4 in `4_News_Drawing`): one segment per sentence. Sentences with quotes turn right 70°, other sentences turn left 20°, and each segment is word count × 0.07 long. Sentences are split with spaCy.
2. **Handwriting → pose**: 56 points are taken along the handwriting line. In the pose library, every dance is sampled every 0.5 seconds, each frame is rotated to 8 angles around the vertical axis and projected to 2D, and 4 points are taken along each of 14 bones. Both sides are centred and scaled to the same size, and chamfer distance (the mean nearest-point distance in both directions) finds the closest pose.
3. **Pose library**: only the 411 AIST++ sequences that have SMPL motion (74,728 2D poses in all), so every match can be rendered as a body.
4. **One bar of movement**: a 1.5-second clip is cut from the original dance just before the matched frame, starting where the first and last poses are closest, and loops once per bar.
5. **No repeats**: each story keeps a best match and a backup from a different dance; if two dancers in one show collide, the backup is used.
6. **Body**: the SMPL model (6,890 vertices, 24 joints). During search it is a plain white model; on stage it wears the costume colours.
7. **Costume colours**: the lead image's colours are clustered into 6 groups, groups under 5% are dropped, and the 4 most vivid by saturation × brightness are kept, assigned in order to upper body, lower body, arms and legs.

### Show structure

In order of publication date, each dancer comes on for a 2-bar solo (camera close-up) → everyone dances together for 6 bars → 1 bar of bows → 1 closing bar. With 8 dancers that is 24 bars, 36 seconds.

## How this meets the week 4 brief

| Requirement | This project |
|---|---|
| 2–3 datasets in different modalities + machine learning analysis | Text (news; Ollama topic labelling, spaCy sentence splitting), 3D motion (AIST++), images (colours from lead images) |
| Word search | The page searches headlines and body text and highlights matches |
| Own translation scripts, across modalities | Text → sound (`3c_rhythm.py`); text → handwriting → 3D motion (`4_match_test.py`, `4b_match_body.py`); live sound synthesis in the page |
| Interface connected to software through MCP | Web page → `server.py` → Blender MCP → Blender builds the stage and renders the whole show |
| Use of Ollama | `qwen3-coder:30b` labels each story's topic |

## Scripts

| Script | Role |
|---|---|
| `3_score_sound.py` | Story count per topic per day → `data/score.json`; sets the pitches |
| `3b_single_day.py` | Listen to a single day |
| `3c_rhythm.py` | Preview the rhythmic version of the music |
| `4_match_test.py` | Handwriting sampling and a comparison of matching methods (shown with stick figures) |
| `4b_match_body.py` | Matching against the 411 SMPL sequences, shown with bodies |
| `5_av_test.py` | Music + dancers combined into a video (by day) |
| `6_stage_prep.py` | Stage test data, programme and costume colours |
| `7_build_web_data.py` | Builds all the data the web page needs → `web/data/` |
| `smpl_convert.py` / `smpl_np.py` / `render_body.py` | SMPL model conversion, computation and rendering |
| `show_plan.py` | The script of one show: entrances, avoiding repeated moves, stage paths, hits, sound |
| `8_blender_stage.py` | Builds the stage in Blender and renders the whole show |

## Rebuilding the web data

After changing the handwriting rule or the matching method:

```
python3 scripts/7_build_web_data.py
```
Each run computes for up to about 2 minutes. If it says to run again, run it again until it says the data has been exported to `web/data/`.
If you changed the handwriting rule, first delete (or rename) `raw/cache/match_top40.json`; the pose library cache `raw/cache/lib_411.npz` can stay.

## Data sources and licences

- News: TechCrunch's public WordPress REST API
- Dance: AIST++ Dance Motion Dataset (Google / AIST)
- Body: SMPL (Max Planck Institute for Intelligent Systems), non-commercial use
