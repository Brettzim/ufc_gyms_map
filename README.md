# MMA Gym Atlas

An interactive map of where the UFC's champions and top-15 ranked fighters train. It updates itself when the UFC publishes new rankings, and every ranked fighter's gym is researched again each month with AI.

**Live site:** https://fightcampfinder.org

![MMA Gym Atlas](site/og-image.png)

## Features

- 3D globe with a pin for every gym; tapping pins that overlap zooms in until they separate and show their names. Pins with a gold ring train a current champion.
- A nationality layer that shades countries by how many ranked fighters they produced.
- Filters for all 11 divisions, search across fighters and gyms, and the pound-for-pound lists.
- Two tabs, **Gyms** and **Rankings**. The rankings show each fighter's movement since the last release (▲ ▼ NEW).
- Past months: the map is saved with the first update of each month, and the clock button on the map lists the saved months (MM/YYYY). Picking one shows that month's map, gyms and rankings.
- Fighter cards link the fighter's name to their UFC.com profile and their record to their Tapology page. A **Sources** dropdown lists the articles behind the fighter's gym, and "Spot a mistake? Suggest a correction" opens a prefilled GitHub issue.
- Gym pins sit on the building when its street address is known (from OpenStreetMap or the research), and at the city centre otherwise. A known address shows on the gym card as a Google Maps link.
- **The Fight Web** (`/fight-web/`): every fight between the ranked fighters as a glowing network, clustered by weight class, with sparks running from winner to loser. Tap a fighter for their fights, drag fighters around, and press and hold a second fighter for a second for **MMA Math** ("Can X beat Y?"): the shortest chain of wins from the first to the second (through unranked opponents too). Panning and zooming glide like the map. A dice button picks a random matchup. Records come from each fighter's Wikipedia page, since UFC.com refuses automated requests for athlete pages.
- Shareable links: the URL tracks the selected gym, fighter, division, tab and month.
- Works on phones with a draggable bottom sheet, and on desktop with a sidebar.
- A static site with no build step and no API keys in the browser.
- Search-friendly: a plain HTML page for every gym (`/gyms/<id>/`) and ranked fighter (`/fighters/<id>/`, with their full fight record: wins by method, record against fighters ranked now, and every pro fight linked to the opponent's page), each linking back to the map, plus directory pages, `sitemap.xml`, `robots.txt`, structured data (schema.org `ExerciseGym`, `Person`, `BreadcrumbList`) and share previews.

## How it works

```
GitHub Actions (weekly, Tuesdays; also on every push to main that changes the site, pipeline or overrides)
  └─ python -m pytest -q
  └─ python -m pipeline.update
       1. Rankings   ufc.com/rankings  ── fallback ──▶ Wikipedia "UFC rankings"
                     merged with Wikipedia for nationality, record, next fight
       2. Diff       new release? → record movers in data/rankings/changes.json
          Links      Tapology profile links (Wikidata, then Wikipedia pages in any language)
          Fights     each ranked fighter's Wikipedia record table → data/fights.json
          Research   stores the newest research/fighter_gyms_<YYYYMM>.csv (no AI in this step)
          Addresses  street address and exact position of each gym (OpenStreetMap Nominatim)
       3. Build      site/data/atlas.json  (the one file the map loads)
                     + site/data/fights.json, site/data/sources.json
                     + site/data/history/<YYYY-MM>.json  (the month's first map, for the clock button)
                     + site/gyms/, site/fighters/, site/sitemap.xml  (pages for search engines, not committed)
                     + site/data/sheet/*.csv  (fighters, gyms and gym changes, loaded by the owner's Google Sheet)
  └─ commit data changes → deploy site/ to GitHub Pages

Claude Code scheduled task (monthly, on the 2nd; runs on the owner's Claude plan, in a cloud container)
  └─ follows gym-research.md: reads the owner's notes (a private Google Sheet), then
     researches every ranked fighter with live web search
     → research/fighter_gyms_<YYYYMM>.csv, the only file it commits,
       pushed to its own branch 15 fighters at a time (never to main)

GitHub Actions: Publish monthly gym research (hourly on the 2nd–6th, daily otherwise)
  └─ python -m pipeline.publish, with the code on main
       copies that one file to main once it has a row for every ranked fighter
  └─ starts "Update data & deploy site", which stores the rows (checked and geocoded)
     → data/fighters.json, data/gyms.json → the site updates once
```

### Gym research ([`gym-research.md`](gym-research.md))

Training camps aren't published anywhere official, so this is the step that needs AI. It runs as a
Claude Code session on the owner's Claude plan, not through the API, so there is no per-call bill.
Everything about it is in one file, [`gym-research.md`](gym-research.md): the steps, the research
rules and the answer format. The monthly scheduled task only says to follow that file, and the
session may change data and research files only, never code, the workflow or `data/overrides.json`.
Recent interviews with the fighter or coach count most, then camp coverage and gym posts; profile
listings (UFC.com, Sherdog, Tapology, ESPN, Wikipedia) count least, since they often lag a move. Each run
researches every ranked fighter and writes that month's `research/fighter_gyms_<YYYYMM>.csv`, so the
monthly files are a history of where the ranked fighters trained. A run that waits for the owner's
review sends `research/review.csv` (each fighter's gym now next to the one before) first; it commits
with a different message, so the publish workflow leaves it for the owner.

Every row is checked before it's used (`pipeline/gym_csv.py`, `pipeline/research.py`), and a row
is stored once (editing a row stores it again):

| Check | What happens when it fails |
|---|---|
| Each source must have a URL | Sources without one are dropped. If no sources remain, confidence becomes low |
| Coordinates must be within 40 km of the named city (checked against OpenStreetMap Nominatim) | The pin moves to the city centre. If Nominatim can't find the city, the pin stays but is marked `unverified` in `data/gyms.json` (not shown on the site). An empty Nominatim answer is asked again after 30 days |
| Text fields have length limits (evidence 600 characters, gym name 80, source title 160, …) | The row is rejected and printed with `!` |
| Gym names are matched to existing gyms by alias, initials (ATT, AKA) and core name | The fighter is attached to the existing gym instead of a duplicate |
| At least one source must be more than a profile listing | If every source is a listing (UFC.com, Sherdog, Tapology, ESPN, Wikipedia), confidence becomes low |
| The row's fighter must be ranked, and its coordinates must be numbers | The row is rejected and printed with `!` |

### Security

The research session reads the open web, so anything it reads could try to give it instructions.
The setup assumes that may one day work, and limits what it could do:

- **Only one file gets through.** The session pushes to its own branch. `research.yml` runs on a
  schedule, so it always uses the workflow and code on `main`, never anything pushed to a branch,
  and copies just `research/fighter_gyms_YYYYMM.csv` to `main`. The rows then pass the checks above,
  and everything shown on the site is escaped.
- **Scraped text is cleaned.** Names, records and links from Wikipedia and UFC.com are reduced to
  plain characters and checked links (`rankings.sanitize`), and a name cell that holds a sentence
  makes that source count as broken. The brief marks all of it as data, and `gym-research.md` tells
  the session never to follow instructions found in web content.
- **Locked dependencies and actions.** `requirements.txt` pins every package with hashes (edit
  `requirements.in`, then regenerate), and the workflows pin each action to a commit.
- **Browser side.** Pages carry a Content-Security-Policy (the map and the Fight Web run only the
  site's own scripts), and only `http(s)` links are rendered.

Two settings outside the repository matter as well. In GitHub, a ruleset on `main` that blocks
direct pushes (Settings → Rules → Rulesets, with GitHub Actions allowed to bypass) would stop any
session that acts as the owner from pushing to `main`; owner changes would then go through pull
requests. The scheduled task runs in a Claude Code cloud container with no access to the owner's
computer, and its network allowlist is set in the task's environment.

## Setup (hosting your own copy)

1. **Enable GitHub Pages:** Settings → Pages → Build and deployment → Source: **GitHub Actions**.
2. **Run it:** Actions → *Update data & deploy site* → Run workflow. After that it runs every Tuesday on its own.
3. **Gym research:** set up a monthly Claude Code scheduled task with this repository added to it
   (it needs to push), whose prompt is "Follow gym-research.md in the <owner>/<repo> repository".
   For the owner's notes, add the sheet's link to the prompt and give the task the Google Sheets connector
   (and no other). Nothing else goes in the prompt; changes to the research belong in `gym-research.md`.

You can also run the workflow by hand at any time, for example if the UFC publishes rankings on a day other than Tuesday. It makes no AI calls.

## Corrections

AI research can be wrong. To fix a fighter's gym, edit [`data/overrides.json`](data/overrides.json) and push. Manual entries always win over research, and the push rebuilds the site.
The update checks the file first and stops with a clear message on an unknown key, a wrong type
(`"lat": "34.1"`), a bad link or a fighter pointed at a gym that doesn't exist.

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

The monthly research never touches this file. Fighter IDs are the keys in `data/fighters.json`, and gym IDs are the keys in `data/gyms.json`. You can also add a new gym under `"gyms"` with `name`, `city`, `country`, `cc`, `lat` and `lon`.

## Monetization

Affiliate links and the extra ad units are both controlled by [`site/data/monetization.json`](site/data/monetization.json). Nothing in that file is secret: the browser loads it. Leave a value blank and the site will not invent one. The weekly update and the monthly research do not edit this file. Push the change to `main` and the site rebuilds.

The privacy and affiliate disclosure is [`site/privacy.html`](site/privacy.html), linked from the footer (on phones, the end of the list) and the About page.

### Affiliate links

| Field | Where it shows | If you leave it blank |
|---|---|---|
| `affiliates.amazon_tag` | Gym pages and gym cards: **Training gear**, an Amazon search. A tag looks like `yoursite-20` | Ordinary Amazon search, no `tag=`, not marked as an affiliate link |
| `affiliates.watch_url` | Fighter pages and fighter cards, when a next fight names an opponent: **Watch their next fight** | Ordinary link to the [UFC events calendar](https://www.ufc.com/events) |
| `affiliates.tickets_url` | The same fighter pages and cards: **Fight tickets** | Ordinary Ticketmaster search for that event |
| `affiliates.gear_url` | Optional. Replaces the Amazon gear link with your own URL | The Amazon search above is used |

A URL can include `{query}`, `{event}`, `{opponent}`, `{fighter}`, `{gym}` and `{tag}` (`{tag}` is the Amazon tag). Paste the URL your program gives you, for example:

```json
"watch_url": "https://partner.example/watch?q={query}&id=YOUR_ID"
```

If `{tag}` is in a URL and `amazon_tag` is empty, that URL is skipped, so the site never publishes `tag=` with nothing after it. Anything that is not an `http` or `https` link is ignored. Affiliate links use `rel="sponsored nofollow"` and a visible **Affiliate** label. Ordinary links do not.

### Ads

The ad script loads only on pages with content of their own: the About page and the gym and fighter pages. The map, the Fight Web, the privacy page and the directories carry only the account tag (`google-adsense-account`). Keep **Auto ads** off. Auto ads would place ads anywhere, including over the map and the Fight Web, which is what got the site turned down before. [`site/ads.txt`](site/ads.txt) is already at the root of the domain.

Explicit units stay off until you opt in:

1. In AdSense, open **Ads → By ad unit** and create display units.
2. In `monetization.json`, set `adsense.enabled` to `true` and paste the numeric slot ID for `page` (bottom of each gym page and fighter page) and `about` (the About page). Leave `panel` and `rankings` blank. Those sit on the map, and AdSense turns sites down for ads on screens without publisher content. `adsense.client` should stay `ca-pub-3050085117145274`.
3. In AdSense, open **Privacy & messaging → European regulations** and publish a consent message for the EEA, the UK and Switzerland. Google requires one. The site does not include its own banner; Google's message works with the ad script on the content pages.

Add `?ads=preview` to the About page (`/about.html?ads=preview`) to see that space before the slot ID is filled in. Preview does not invent a slot ID.

## Running locally

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt                      # exact versions with hashes (from requirements.in)

python -m pytest -q                                  # offline tests (saved pages)
python -m pipeline.update                            # rankings, fight records, addresses + site data
python -m pipeline.session brief                     # rankings + research brief (gym-research.md)
python -m pipeline.session brief --only "Ilia Topuria"   # brief for specific fighters
python -m pipeline.update --skip-fetch               # store the newest research CSV without fetching anything
python -m pipeline.session review                    # research/review.csv: each fighter's gym now vs before

python -m pipeline.pages                             # the gym and fighter pages (update also builds them)
python -m pipeline.fights                            # fight records for the Fight Web (update also does)
cd site && python -m http.server 8000                # http://localhost:8000
```

## Project layout

```
gym-research.md  the monthly gym research: steps, rules, answer format (the scheduled task follows it)
pipeline/   update.py (CLI: the whole update) · rankings.py (scrape + merge) · tapology.py · fights.py
            gym_csv.py (reads and stores the monthly research CSV) · research.py (checks each finding)
            session.py (research brief and review) · publish.py (takes finished research from its branch)
            sheet.py (tables for the owner's Google Sheet)
            address.py · geo.py
            build.py · contract.py (the shape the site reads) · history.py (monthly maps)
            pages.py (gym and fighter pages) · common.py (divisions: names, order, colours)
data/       fighters.json · gyms.json · overrides.json (manual fixes) · fights.json · tapology.json
            gym_changes.json (every gym change, with its evidence)
            geocode_cache.json · rankings/ (latest, changes, history)
research/   fighter_gyms_<YYYYMM>.csv (one per month, kept); the session's working files (brief.md,
            queue.json, review.csv …) are not committed
site/       index.html (the map) · fight-web/ · about.html · privacy.html · ads.txt · assets/
            data/ (atlas, fights, sources, history) · vendor/
            robots.txt · manifest.webmanifest · icons · og-image.png (the share preview)
            (vendor/maplibre-gl has one local change: a longer pinch-zoom glide. After upgrading MapLibre,
             find "{deceleration:20,maxSpeed:1400" in maplibre-gl.mjs and change 20 to 14 again.)
tests/      offline tests with saved copies of both rankings pages
```

## Credits

Map data © OpenStreetMap contributors. Map tiles come from [OpenFreeMap](https://openfreemap.org) (© OpenMapTiles), which is free and allows commercial use. Maps are rendered with MapLibre GL, and country shapes come from Natural Earth / world-atlas.

This is an independent fan project. It is not affiliated with or endorsed by the UFC.
