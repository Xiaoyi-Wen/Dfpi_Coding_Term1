# 6_News_Town · News Town

One bag of news, three forms: a plate of food, a dance, and a rack of garments.

A 3D town you can walk into. At the top of the street the visitor picks a few AI stories and puts them in a shopping bag, then walks into three shops: a restaurant, a theatre and a boutique. Each shop translates **the same bag of news** in its own way.

This project continues [`3_News_Kitchen`](../3_News_Kitchen) (news as food) and [`5_News_Dance`](../5_News_Dance) (news as dance), and adds a new boutique. The idea came from my tutor's suggestion on 24 November: add more translations (fashion, for example), treat them as different "modes" of reading the same news, and perhaps build an interactive world that links these modes together.

The street, the news kiosk, the TV window and the three shops are all connected in the entry page [`web/town.html`](web/town.html).

## The route through town

One straight, symmetrical street that tells one story: **news comes in → news is translated → news goes on stage together**.

```
                [ Theatre: News Ball ]                 ← Theatre: the whole bag goes on stage and dances
                          |
[ Restaurant ] -----------+----------- [ Boutique ]    ← Restaurant / boutique: walk in; one plate / one garment per story
                          |
[ News kiosk ] -----------+----------- [ TV window ]    ← Kiosk / TV shop window: news comes in (no entering)
                          |
                     Entrance arch                     ← Entrance arch: third person, you steer a wooden doll girl
```

| Place | What happens | Comes from |
|---|---|---|
| News kiosk | An old-fashioned kiosk. Papers stand on a three-tier rack with 12 slots, one per topic. A classifier assigns the topics; its main topic agrees with the reference labels about 61% of the time, so a paper is sometimes in the wrong slot. Each front page carries the real headline, and today's papers have a TODAY corner. Click a slot to see all of that topic's stories and put 2–8 of them in the bag. The bag hangs on the doll, and the number on it is the story count | Today's paper (`scripts/today_news.py`) + topic classifier (`scripts/2_topic_classifier.py`) |
| TV shop window | Through the glass, three retro TVs show today's news in sync. A local model writes the script, the browser reads it aloud, and the subtitles light up word by word. You don't go inside | `scripts/tv_broadcast.py` |
| Restaurant | See "Restaurant rules" below | Project 3's analysis + NutritionVerse-3D |
| Theatre | What a story is about sets the music; how it is written sets the dancer. You first see the dancers lined up, each with a label overhead (topic, pitch, dance style, date, headline, the story's own handwriting line, sentence count). While the show renders you can leaf through the dancers' résumés | Project 5's dance library and stage, called from `scripts/theatre_backend.py` and `scripts/theatre_blender.py` |
| Boutique | See "Boutique rules" below | The Met's costume collection |

Both new shops use the same idea: **the news has a set of numbers, the real objects have a set of numbers, and the two are matched by rank**.

## Two numbers for each story: entity density and hedge/booster density

The restaurant uses both numbers to choose food; the boutique uses only the hedge/booster density. The word rules are in [`3_News_Kitchen/main.py`](../3_News_Kitchen/main.py):

- **Named entities**: specific information that spaCy finds, such as people, companies, places, products, money, percentages, numbers and dates.
- **Hedges and boosters**: words from three hand-written lists.
  - Hedges: could, might, reportedly, expected…
  - Boosters: revolutionary, groundbreaking, powerful…
  - Vague quantities: some, many, several…
- **Entity density** = named entities per 100 words. This is project 3's `lean_per100`, and the news cards use the same name.
- **Hedge/booster density** = hedges and boosters per 100 words.

Limits: these numbers only look at the type of word, not at whether the content is any good (lots of figures and company names does not make a story valuable). The word lists are hand-written, so they miss some words and catch others wrongly (in AI news, "agentic" is often just a normal technical term). Field names in the code and data follow project 3: `lean` means named entities, `fat` means hedges and boosters.

## Restaurant rules

Each story is matched to the real food whose **nutrition looks most like it**:

| Story | Food (nutrition table) |
|---|---|
| Entity density | Share of calories from protein |
| Hedge/booster density | Calories per gram |
| Word count | Which piece of that food (size) |

1. **Which food**: the first two pairs are turned into ranks (0–100%) and compared; the closest food wins. Entity density is divided by the total word count and no longer has hedges in its denominator, so it does not move together with hedge/booster density. Among the 433 stories, the highest entity density (a Flow Engineering funding story, 30.2 entities per 100 words) is matched to an egg; the lowest (Pinterest, 2.1) to French fries.
2. **Which piece**: the dataset often has several independently scanned models of the same food (8 chicken legs, 25–133 g; 6 meatloaves, 86–678 g). They are sorted from lightest to heaviest, and the story takes the piece at the same position as its word-count rank among past stories: longer story → bigger piece.
3. **Two stories in one bag can get the same food** and are told apart by size. If they would also get the same piece, the second one takes the closest weight not yet used. Foods with only one model (lobster, lasagne and so on) simply repeat it.

Script: [`scripts/food_match.py`](scripts/food_match.py).

**3D food**: [NutritionVerse-3D](https://www.kaggle.com/datasets/amytai/nutritionverse-3d), 105 real scanned food models, each with a nutrition table (weight, calories, protein, fat, carbohydrate and so on). Licence CC BY-NC-SA 4.0 (non-commercial use). About 1.9 GB, kept locally in `raw/nutritionverse-3d-dataset/` and not uploaded.

## Boutique rules

Each story is matched to a real historical garment, which is then re-dyed and printed with that story's colours and pattern.

| Side of the story | Part of the garment | Method |
|---|---|---|
| **Hedge/booster density** | Silhouette (which garment) | Rank to rank, see below |
| **How it is written** | Print | Sentence handwriting ([`4_News_Drawing`](../4_News_Drawing) experiment E4: sentences with quotes turn right 70°, other sentences turn left 20°) |
| **Lead image** | Colour | Project 5's costume colours: cluster the image's colours into 6 groups and keep the 4 most vivid |

**How the silhouette is chosen**:
1. **Reference**: public-domain pieces from The Met's Costume Institute, through the same Met API used in project 2. Only whole garments (dresses, gowns, coats), no accessories such as necklaces or hats.
2. **Filtering photos**: the collection has front views on a mannequin, but also garments laid flat, side views and two pieces in one photo. Only "mannequin, front view" is kept, in two passes:
   - CLIP (used in project 2) compares each photo with 4 descriptions ("mannequin front / laid flat / side view / two pieces") and keeps it only if "mannequin front" is the best match;
   - then the SAM silhouette is checked for a narrow mannequin neck at the top (width of the top 6% ÷ silhouette height ≤ 0.15). Flat garments start straight away with broad shoulders and are dropped.
3. **Measuring flare** = widest point of the hem ÷ silhouette height. The mannequins stand at roughly the same height, so this only measures how wide the skirt opens: a straight high-waisted dress is about 0.3, a long flared skirt about 0.7, a gown over a big crinoline higher still. Each row only counts the continuous run of silhouette that crosses the centre line, so arms that stand away from the skirt are ignored. (The first attempt was "widest point ÷ waist width", but sleeves often touch the waist and spoil the measurement, so it was replaced.)
4. **Matching**: stories are ranked by hedge/booster density and paired with the garment of **the same rank** in flare. The story with the most hedges and boosters wears the fullest skirt; the one with the fewest wears the closest-fitting garment.
5. **3D**: depth estimation (Depth Anything V2) recovers the folds and sleeves from the photo, and the silhouette is puffed up into a relief with real thickness. All 79 garments are prepared in advance ([`scripts/5_costume_library.py`](scripts/5_costume_library.py)). Inside the shop, each one only needs re-dyeing in the story's colours and printing with its handwriting. An earlier attempt spun the silhouette round the centre line, but that lost all the folds on the front, so it was replaced by the relief.

**Pilot sample** ([`scripts/1_met_costume_sample.py`](scripts/1_met_costume_sample.py), numbers in [`samples/costume_sample.csv`](samples/costume_sample.csv)): 30 pieces were fetched and 15 kept, with flare from 0.31 to 0.74 in a sensible order from plain to extravagant. Of the 15 dropped, 9 were children's clothes laid flat, 4 side views, 1 had two pieces in one photo and 1 had a broken cut-out; 2 were dropped by mistake. The full garment library was extended with the same filters and checked piece by piece, which removed 6 more (bad cut-outs, or side views with long trains), leaving **79 garments**. Most gowns with big crinolines are still side views and did not get in.

## How it is built

- **Web page**: three.js (r170), entry page [`web/town.html`](web/town.html).
  - **Third person**: you steer a wooden doll girl built from simple shapes (not SMPL). The camera follows from behind and slightly above; WASD to walk, mouse to turn.
  - **Stations**: near the kiosk, the TV window or a shop door a "press E" prompt appears. E eases the camera to a fixed view facing the target (inside, a shop looks like a dolls' house with the front cut away); Esc goes back to the street.
  - **Style, "pastel symmetrical town"**: a symmetrical street, pastel façades, retro serif signs (DM Serif Display, OFL licence), striped awnings, everything matte under soft, even light, one theme colour per shop. Colours, lights and materials live in one file, [`web/lib/town_style.js`](web/lib/town_style.js), and every shop takes them from there.
  - The town is one straight street and every shop has a large sign, so there is no minimap.
- **Making things**: once you are inside a shop, Blender builds the result live through MCP. You can walk round the town with just the browser, but plating food, dancing and making garments need Blender and `server.py` running. A bag of news is only made once; next time the shop shows the saved result.
- **Back end**: `server.py`, port 5080. It calls the code of projects 3 and 5 directly rather than copying it. There is only one Blender, so the three shops' jobs share one queue and the page shows progress.

## How to open it

1. Open Blender and check that the MCP add-on says "Server is running". You can walk the street without Blender, but you need it to see food, garments or the dance inside the shops.
2. In a terminal, go into this folder and run `python server.py` in the conda environment `dfpi`.
3. Open http://localhost:5080 in a browser. WASD to walk, mouse to turn, E at a shop door to go in, Esc to go back to the street.

## Settled decisions

1. **Both projects use the same news**: project 3 fetched 500 stories; removing 67 event promotions leaves 433. Project 5 uses the same 433 (432 for the dance, after dropping 1 story whose topic is "Other"). These 433 are the reference for every rank in the shops (`data/rank_reference.json`).
2. **The garment library has 79 pieces**: among public-domain pieces with photos, mostly 19th-century dresses. About half of the pilot sample passed the filters; after extending and checking piece by piece, 79 remained, fewer than the roughly 150 first estimated.
3. **Food is cleaned**: NutritionVerse-3D's 105 models merge into 42 foods. "Whole chicken" has exactly the same nutrition data as a granola bar (a copying error in the original data) and is excluded, leaving 41. Plates are scaled by the weight in the nutrition table, so model size follows real weight.
4. **Blender queue**: Blender works for one shop at a time. A dance takes a little over a minute to render, and the shop shows progress. Each bag is made once and saved in `raw/<shop>/`; next time the shop shows it straight away.

## Stages (deadline 7 December)

1. ✅ Write down the idea (this file)
2. ✅ Pilot samples: 30 Met garments; NutritionVerse matched to a few stories. Later the garment library grew to 79 pieces and the food list settled at 41
3. ✅ Town: the whole street, the third-person doll, the kiosk and shopping bag, the TV shop window; restaurant, boutique and theatre all connected in `web/town.html`
4. ✅ Restaurant: one food per story, then plated together on one dish by weight
5. ✅ Boutique: relief garment library, re-dyed and printed with handwriting in the shop, connected to the town
6. Polish, record a 3-minute film

The original plan also had a picture in the theatre foyer with every dancer's handwriting overlaid, and labels showing both sentence count and quote count. Now each dancer's label and résumé show the story's own handwriting and the label shows the sentence count; the quote count and the overlay picture are not done.

## Data sources and licences

- Garments: The Met Collection API, public-domain pieces only
- 3D food: NutritionVerse-3D (University of Waterloo and others, CC BY-NC-SA 4.0), not distributed with this repo
- News, dance, body model: as in projects 3 and 5
