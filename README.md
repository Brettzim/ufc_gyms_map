# MMA Gym Atlas

An interactive map of where the UFC's champions and top-15 ranked fighters train. It updates itself when the UFC publishes new rankings, and it uses AI to research each new fighter's gym.

**Live site:** https://fightcampfinder.org

![MMA Gym Atlas](site/og-image.png)

## Features

- 3D globe with clustered gym pins. Pins with a gold ring train a current champion.
- A nationality layer that shades countries by how many ranked fighters they produced.
- Filters for all 11 divisions, search across fighters and gyms, and the pound-for-pound lists.
- Two tabs, **Gyms** and **Rankings**. The rankings show each fighter's movement since the last release (▲ ▼ NEW).
- Past months: the map is saved with the first update of each month, and the clock button on the map lists the saved months (MM/YYYY). Picking one shows that month's map, gyms and rankings.
- Fighter cards link the fighter's name to their UFC.com profile and their record to their Tapology page. A "Suggest a correction" link opens a prefilled GitHub issue.
- **The Fight Web** (`/fight-web/`): every fight between the ranked fighters as a glowing network, clustered by weight class, with sparks running from winner to loser. Tap a fighter for their fights, drag fighters around, and press and hold a second fighter for a second for **MMA Math**: the shortest chain of wins from the first to the second (through unranked opponents too). A dice button picks a random matchup. Records come from each fighter's Wikipedia page, since UFC.com refuses automated requests for athlete pages.
- Shareable links: the URL tracks the selected gym, fighter, division, tab and month.
- Works on phones with a draggable bottom sheet, and on desktop with a sidebar.
- A static site with no build step and no API keys in the browser.
- Search-friendly: a plain HTML page for every gym (`/gyms/<id>/`) and ranked fighter (`/fighters/<id>/`, with their full fight record: wins by method, record against fighters ranked now, and every pro fight linked to the opponent's page), each linking back to the map, plus directory pages, `sitemap.xml`, `robots.txt`, structured data (schema.org `ExerciseGym`, `Person`, `BreadcrumbList`) and share previews.

## How it works

```
GitHub Actions (weekly, Tuesdays)
  └─ python -m pipeline.update
       1. Rankings   ufc.com/rankings  ── fallback ──▶ Wikipedia "UFC rankings"
                     merged with Wikipedia for nationality, record, next fight
       2. Diff       new release? → record movers in data/rankings/changes.json
       3. Build      site/data/atlas.json  (the one file the site loads)
                     + site/data/history/<YYYY-MM>.json  (the month's first map, for the clock button)
                     + site/gyms/, site/fighters/, site/sitemap.xml  (pages for search engines, not committed)
  └─ commit data changes → deploy site/ to GitHub Pages

Claude Code scheduled session (monthly, on the owner's subscription)
  └─ follows gym-research.md: every ranked fighter, researched with live web search
     → research/fighter_gyms_<YYYYMM>.csv (one row per fighter, kept in the repo),
       saved to a working branch 15 fighters at a time
  └─ python -m pipeline.update stores the newest monthly file, checked and geocoded
     → data/fighters.json, data/gyms.json
  └─ one push to main when every batch is done → the workflow redeploys the site once
```

### Gym research ([`gym-research.md`](gym-research.md))

Training camps aren't published anywhere official, so this is the step that needs AI. It runs as a
Claude Code session on the owner's Claude plan, not through the API, so there is no per-call bill.
Everything about it is in one file, [`gym-research.md`](gym-research.md): the steps, the research
rules and the answer format. The monthly scheduled task only says to follow that file. Each run
researches every ranked fighter and writes that month's `research/fighter_gyms_<YYYYMM>.csv`, so the
monthly files are a history of where the ranked fighters trained. A run that waits for the owner's
review sends `research/review.csv` (each fighter's gym now next to the one before) first.

Every row is checked before it's used (`pipeline/gym_csv.py`, `pipeline/research.py`), and a row
is stored once (editing a row stores it again):

| Check | What happens when it fails |
|---|---|
| Each source must have a URL | Sources without one are dropped. If no sources remain, confidence becomes low |
| Coordinates must be within 40 km of the named city (checked against OpenStreetMap Nominatim) | The pin moves to the city centre and is shown as "Approximate location" |
| Gym names are matched to existing gyms by alias, initials (ATT, AKA) and core name | The fighter is attached to the existing gym instead of a duplicate |

## Setup (hosting your own copy)

1. **Enable GitHub Pages:** Settings → Pages → Build and deployment → Source: **GitHub Actions**.
2. **Run it:** Actions → *Update data & deploy site* → Run workflow. After that it runs every Tuesday on its own.
3. **Gym research:** set up a monthly Claude Code scheduled task on the repository whose prompt is
   "Follow gym-research.md".

You can also run the workflow by hand at any time, for example if the UFC publishes rankings on a day other than Tuesday. It makes no AI calls.

## Corrections

AI research can be wrong. To fix a fighter's gym, edit [`data/overrides.json`](data/overrides.json) and push. Manual entries always win over research, and the push rebuilds the site.

```json
{
  "fighters": {
    "islam-makhachev": {
      "gym": "aka-american-kickboxing-academy-san-jose",
      "sources": [{"url": "https://…", "title": "…"}],
      "evidence": "Named AKA as his camp in fight-week interviews.",
      "as_of": "2026-11-01"
    }
  },
  "gyms": {}
}
```

Fighter IDs are the keys in `data/fighters.json`, and gym IDs are the keys in `data/gyms.json`. You can also add a new gym under `"gyms"` with `name`, `city`, `country`, `cc`, `lat` and `lon`.

## Ads

The site has two ad spaces, and both stay hidden until you configure them:

- **Map panel:** a 320×100 unit. Leave it empty: AdSense turned the site down once for "ads on screens without publisher-content", and the map is such a screen.
- **About page:** a responsive unit.

The ad script loads only on pages with content of their own (the About page and the gym and fighter pages). The map, the Fight Web, the privacy page and the directories carry only the account tag (`google-adsense-account`).

To preview where the ads will go, add `?ads=preview` to the URL, for example `…/?ads=preview` or `…/about.html?ads=preview`.

Before you apply to AdSense, the site already meets the two basic requirements:

1. It is served from a domain you own (fightcampfinder.org). Google won't approve a `github.io` address, and `ads.txt` has to be at the root of the domain.
2. It has a privacy policy, [`site/privacy.html`](site/privacy.html), with the disclosures AdSense requires about advertising cookies. It is linked from the panel footer (on phones, the end of the list) and the About page.

The AdSense account tag (publisher `ca-pub-3050085117145274`) is in the `<head>` of every page, the publisher ID is set in [`site/assets/ads.js`](site/assets/ads.js), and [`site/ads.txt`](site/ads.txt) is in place.

Once AdSense approves the site:

1. Create two display ad units in AdSense (**Ads → By ad unit**) and put their IDs in `slots` at the top of [`site/assets/ads.js`](site/assets/ads.js). Prefer these over Auto ads: Auto ads place ads anywhere on the page, including over the map.
2. In AdSense, go to **Privacy & messaging** and turn on a consent message for visitors from Europe. Google requires one for the EEA, the UK and Switzerland, and its own message works without any code changes here.

## Running locally

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt

python -m pytest -q                                  # offline tests (saved pages)
python -m pipeline.update                            # rankings, fight records, addresses + site data
python -m pipeline.session brief                     # rankings + research brief (gym-research.md)
python -m pipeline.session brief --only "Ilia Topuria"   # brief for specific fighters

python -m pipeline.pages                             # the gym and fighter pages (update also builds them)
python -m pipeline.fights                            # fight records for the Fight Web (update also does)
cd site && python -m http.server 8000                # http://localhost:8000
```

## Project layout

```
pipeline/   rankings.py (scrape + merge) · research.py (checks findings) · session.py (research brief, apply, review) · address.py · tapology.py · fights.py · geo.py
            build.py · history.py (monthly maps) · pages.py (gym and fighter pages) · update.py (CLI)
data/       fighters.json · gyms.json · overrides.json · fights.json · rankings/ (latest, changes, history)
site/       index.html · fight-web/ · about.html · privacy.html · assets/ · data/ (atlas, fights, sources) · vendor/
            robots.txt · manifest.webmanifest · icons · og-image.png (the share preview)
            (vendor/maplibre-gl has one local change: a longer pinch-zoom glide. After upgrading MapLibre,
             find "{deceleration:20,maxSpeed:1400" in maplibre-gl.mjs and change 20 to 14 again.)
tests/      offline tests with saved copies of both rankings pages
```

## Credits

Map data © OpenStreetMap contributors. Map tiles come from [OpenFreeMap](https://openfreemap.org) (© OpenMapTiles), which is free and allows commercial use. Maps are rendered with MapLibre GL, and country shapes come from Natural Earth / world-atlas.

This is an independent fan project. It is not affiliated with or endorsed by the UFC.
