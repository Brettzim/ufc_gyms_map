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

Claude Code scheduled session (weekly, Tuesday evening US time, on the owner's subscription)
  └─ python -m pipeline.session queue   → research/brief.md: new or stale fighters (max 15)
     research each with live web search → research/findings.json
     python -m pipeline.session apply   → checked and geocoded → data/fighters.json, data/gyms.json
  └─ push to main → the workflow redeploys the site
```

The weekly research runs in a scheduled Claude Code session instead of through the API, so it uses
the owner's Claude plan rather than per-call billing. Its instructions are in
[`docs/weekly-research.md`](docs/weekly-research.md). A manual workflow run with `max_research` above
0 still researches through the API, described next.

### AI research (`pipeline/research.py`)

Training camps aren't published anywhere official, so this is the step that needs AI. For each fighter in the queue, Claude:

- searches the web live (up to 6 searches and 3 page fetches),
- reports the fighter's current primary gym through a strict schema: gym, city, coordinates, confidence, a date, a sentence of evidence, and sources,
- is shown the list of known gyms, so it reuses existing gym IDs instead of creating duplicates.

Every answer is checked before it's used:

| Check | What happens when it fails |
|---|---|
| Each source URL must be a page the model actually retrieved in this run | The URL is dropped. If no sources remain, confidence becomes low |
| Coordinates must be within 40 km of the named city (checked against OpenStreetMap Nominatim) | The pin moves to the city centre and is shown as "Approximate location" |
| Gym names are matched to existing gyms by alias, initials (ATT, AKA) and core name | The fighter is attached to the existing gym instead of a duplicate |

**Who gets researched, in priority order:**

1. Fighters new to the rankings.
2. Fighters the AI couldn't place last time.
3. Unverified data carried over from the original version of this project.
4. Findings older than 120 days (`GYM_REFRESH_DAYS`), because fighters change teams.

Each run researches at most 25 fighters (`MAX_RESEARCH`) so costs stay predictable.

## Setup (hosting your own copy)

1. **Enable GitHub Pages:** Settings → Pages → Build and deployment → Source: **GitHub Actions**.
2. **Connect the Claude API.** Option A is recommended because it stores no key anywhere.
   - **A. Workload Identity Federation.** GitHub vouches for the workflow, and the Claude API gives it short-lived access.
     1. In the Claude Console, open **Workload identity**: https://platform.claude.com/keys/workload-identity. Choose **Connect workload → GitHub Actions** and follow the wizard. When it asks for the subject, use `repo:Brettzim/ufc_gyms_map:ref:refs/heads/main`. Keep the audience at `https://api.anthropic.com`.
     2. In GitHub, go to Settings → Secrets and variables → Actions → **Variables**. Add `ANTHROPIC_FEDERATION_RULE_ID` (the `fdrl_…` ID the wizard shows) and `ANTHROPIC_ORGANIZATION_ID` (from https://platform.claude.com/settings/organization). These two IDs aren't secrets.
     3. If the wizard's rule covers more than one workspace, also add `ANTHROPIC_WORKSPACE_ID`. Adding `ANTHROPIC_SERVICE_ACCOUNT_ID` is optional.
   - **B. API key.** Create a key at https://platform.claude.com/settings/keys. Add it under Settings → Secrets and variables → Actions → **Secrets** as `ANTHROPIC_API_KEY`.

   If both are set, the workflow uses Workload Identity Federation.
3. **Run it:** Actions → *Update data & deploy site* → Run workflow. Set **Most fighters to research with AI this run** to `200` for this first run so every fighter gets checked at once. After that it runs every Tuesday on its own.

Without either option, the site still updates rankings every week. Research is skipped and newly ranked fighters show up as "not yet placed".

### Optional repository variables

Set these under Settings → Secrets and variables → Actions → Variables.

| Variable | Default | Purpose |
|---|---|---|
| `MAX_RESEARCH` | `25` | Most fighters researched per run |
| `GYM_RESEARCH_MODEL` | `claude-sonnet-5-5` | Model used for research. `claude-opus-5-5` costs twice as much per token and is stronger when sources conflict |
| `GYM_RESEARCH_EFFORT` | `medium` | `low`, `medium` or `high`: how hard the model works on each fighter |

When you run the workflow by hand you can also set a different cap for that run, or list fighters to re-research right away.

### Cost

With the default model (Claude Sonnet 5.5), each fighter costs roughly **$0.10–0.25**: tokens plus $10 per 1,000 web searches. The first full pass over about 176 fighters costs about $20–40. After that, a typical rankings release adds a handful of new fighters, and findings older than 120 days are re-checked, about 10 fighters a week. That comes to roughly $5–10 a month. With Opus 5.5 the token part roughly doubles. Each run prints its estimated cost in the Actions summary.

You can also run the workflow by hand at any time, for example if the UFC publishes rankings on a day other than Tuesday.

If a request is declined by a safety classifier, the request retries on a fallback model server-side (`fallbacks="default"` in `pipeline/research.py`). Delete the `kwargs.update(...)` line there to turn this off.

## Corrections

AI research can be wrong. To fix a fighter's gym, edit [`data/overrides.json`](data/overrides.json) and push. Manual entries always win over research, and the push rebuilds the site without any paid research.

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

python -m pytest -q                                  # offline tests (saved pages, fake Claude client)
python -m pipeline.update --max-research 0           # rankings + site data, no AI
ANTHROPIC_API_KEY=… python -m pipeline.update --max-research 5
python -m pipeline.update --only "Ilia Topuria"      # re-research specific fighters

python -m pipeline.pages                             # the gym and fighter pages (update also builds them)
python -m pipeline.fights                            # fight records for the Fight Web (update also does)
cd site && python -m http.server 8000                # http://localhost:8000
```

## Project layout

```
pipeline/   rankings.py (scrape + merge) · research.py (Claude) · address.py · tapology.py · fights.py · geo.py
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
