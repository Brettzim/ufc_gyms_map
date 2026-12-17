# Gym research

Everything about researching where the UFC's ranked fighters train lives in this file. A Claude Code
session on the owner's Claude subscription does the research with web search. Nothing here uses the
Claude API, and there is no per-call bill.

The weekly scheduled task runs this file as is. The owner can also ask a session for a full re-run
or for specific fighters (see **Which fighters**).

## Who may do what

- The weekly run may push **data-only** commits (files under `data/` and `site/data/`, made through
  the commands below) straight to `main`. The push redeploys fightcampfinder.org. The owner set this
  up and authorized it.
- A full re-run, or any run the owner asked to review first, pushes to a working branch instead and
  waits for the owner's go-ahead before anything reaches `main`.
- Never edit code, the GitHub workflow or `data/overrides.json`. The owner's manual corrections in
  `data/overrides.json` always win over research.
- If something goes wrong partway, or the tests fail, push nothing to `main` and report what happened.

## Steps

1. **Get the repository** (`Brettzim/ufc_gyms_map`) on the latest `main`:
   `git checkout main && git pull origin main`, then `pip install -r requirements.txt`.
2. **Make the brief**, choosing the fighters (see **Which fighters**):
   `python -m pipeline.session queue` (weekly), `queue --all` (full re-run) or `queue --only "Name" ...`.
   It writes `research/brief.md` (each fighter, the gym recorded before, and the list of known gyms),
   `research/queue.json` and `research/before.json`. Run it once per run: running it again resets the
   before-and-after comparison. If it says 0 fighters, there is nothing to do: report that and stop.
3. **Research** each fighter in the brief following **Research rules**, and write the answers to
   `research/findings.json` in the **Answer format**. With more than 15 fighters, work in batches of
   15: write each batch's answers, store them (step 4), and on a working branch commit `data/` after
   each batch, so nothing is lost if the session stops.
4. **Store them:** `python -m pipeline.session apply research/findings.json`. It checks each answer
   (fields, coordinates near the named city, matching known gyms, keeping an existing pin when a check
   is inconclusive). If it rejects an entry, fix that entry and run it again.
5. **Rebuild the site data:** `python -m pipeline.update --skip-fetch`
6. **Test:** `python -m pytest -q`. If anything fails, do not push; report the failure.
7. **Review file:** `python -m pipeline.session review` writes `research/review.csv`: every
   researched fighter's gym now next to the gym before, confidence, evidence and sources, with the
   fighters who moved gym first. For a run that waits for review, send this file to the owner.
8. **Push:**
   - Weekly run: `git add data site/data`, commit as "Weekly gym research", then
     `git pull --rebase origin main` and `git push origin HEAD:main`.
   - Run that waits for review: commit the same files to the working branch and push that branch.
     Publish to `main` only after the owner says so.
9. **Report:** each fighter researched, the gym recorded and its confidence, who moved gym, and
   anything that needs the owner's attention (conflicting sources, a fighter with no gym found).

## Which fighters

- **Weekly** (`queue`): at most 15 a run, to stay within the plan's limits; the rest wait for the
  next week. In priority order: fighters new to the rankings, fighters who couldn't be placed last
  time, old unverified data, then findings older than 120 days. Fighters with a manual correction in
  `data/overrides.json` are skipped.
- **Full re-run** (`queue --all`): every ranked fighter, about 176, none skipped. Fighters with a
  manual correction are researched too; the site keeps showing the correction, and the review file
  shows both.
- **Specific fighters** (`queue --only "Name" ...`): just those, whatever their state.

## Research rules

Find each fighter's current primary training gym, for a public map of the gyms behind the UFC's
ranked fighters.

- Use web search (and open pages where useful), up to about 6 searches per fighter. Prefer recent
  sources: fight-week interviews, UFC.com athlete pages, Tapology/Sherdog team listings, reputable
  MMA news, gym and fighter social posts. Wikipedia is a useful lead but often stale.
- Fighters switch teams. Look for the most recent camp, and note the date of the newest source that
  confirms it. Recent fight-camp coverage outweighs an older team listing (Wikipedia, UFC.com,
  Tapology), which can lag behind a move.
- "Primary gym" means where they run their fight camps now. If they split time, pick the one most
  associated with their recent fights and list the others in `also_trains_at`.
- A camp held somewhere that isn't a gym (an Olympic training base, a rented facility, a trip
  abroad) doesn't replace the fighter's team: record the gym or team they fight out of, and put the
  camp location in `also_trains_at`. If no gym or team is named at all, record the camp facility.
- If sources name only a coach, record the gym where that coach works, if a source names it.
- Many gyms share a name or are affiliates (American Top Team has many locations). Identify the
  specific location (city) they train at.
- When sources disagree or none is fully conclusive, pick the gym the evidence supports best and
  record it, with confidence to match (low if it is a judgement call). Use `not_found` only if no
  source names any gym.
- Coordinates: the gym building's position only if you found its street address; otherwise the city
  centre with `coordinate_precision` "city". Never guess an address.
- If the gym is in the brief's known-gyms list (same gym AND same location), set `known_gym_id` to
  its id and reuse that exact name. Otherwise leave `known_gym_id` empty.
- Cite only URLs that appeared in your search results or that you opened. Never invent a URL.
- If the brief gives a previously recorded gym, say what happened to it in `previous_gym_status`.
  Use "left" only when a source shows the move; if you simply found nothing, use "unclear".

## Answer format

`research/findings.json` is a JSON list with one object per fighter. Every field is required:

| Field | Value |
|---|---|
| `fighter_id` | The id given in the brief |
| `status` | `"found"`, or `"not_found"` only if no source names any gym |
| `gym_name` | Primary current gym or team, official name. Empty if not_found |
| `known_gym_id` | Id from the known-gyms list if it is the same gym and location, else `""` |
| `city`, `region`, `country` | The gym's city, state or province (or `""`), and country (of the gym, not the fighter) |
| `latitude`, `longitude` | The gym building's position; `0` if unknown |
| `coordinate_precision` | `"exact"` (from its street address), `"approximate"` or `"city"` (city centre) |
| `also_trains_at` | Other gyms or camp locations they regularly use (may be `[]`) |
| `confidence` | `"high"`, `"medium"` or `"low"` |
| `as_of` | Date (YYYY-MM or YYYY-MM-DD) of the most recent source confirming it |
| `evidence` | One or two sentences: what the sources say |
| `sources` | `[{"url": "...", "title": "..."}]`: pages you saw that support the answer |
| `previous_gym_status` | `"no_previous"`, `"still_current"`, `"left"` or `"unclear"` |
| `tapology_url` | The fighter's Tapology profile (tapology.com/fightcenter/fighters/...) if it appeared in your results, else `""`. Don't search just for this |

One entry:

```json
{
  "fighter_id": "jane-doe",
  "status": "found",
  "gym_name": "Kings MMA",
  "known_gym_id": "kings-mma-huntington-beach",
  "city": "Huntington Beach",
  "region": "California",
  "country": "United States",
  "latitude": 0,
  "longitude": 0,
  "coordinate_precision": "city",
  "also_trains_at": [],
  "confidence": "high",
  "as_of": "2026-11",
  "evidence": "A November fight-week interview says she ran her camp at Kings MMA.",
  "sources": [{"url": "https://example.com/jane-doe-interview", "title": "Jane Doe fight-week interview"}],
  "previous_gym_status": "still_current",
  "tapology_url": ""
}
```
