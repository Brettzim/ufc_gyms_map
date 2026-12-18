# Gym research

This file describes the instructions on how to handle the research required to get accurate data points for the ranked ufc athletes' most current gym they primarily train at.

## Who may do what

- The monthly run may push **data-only** commits (files under `data/` and `site/data/`, and
  `research/fighter_gyms_*.csv`, made through the commands below) to its working branch after each
  batch, and once, at the end, to `main`. That push redeploys fightcampfinder.org. The owner set this
  up and authorized it.
- A run the owner asked to review first pushes to a working branch instead and waits for the owner's
  go-ahead before anything reaches `main`.
- Never edit code, the GitHub workflow or `data/overrides.json`. The owner's manual corrections in
  `data/overrides.json` always win over research.
- If something goes wrong partway, or the tests fail, push nothing to `main` and report what
  happened. Batches already pushed to the working branch stay there for the next run or the owner.

## Workflow

1. **Setup:** get the repository (`Brettzim/ufc_gyms_map`) on the latest `main`:
   `git checkout main && git pull origin main`, then `pip install -r requirements.txt`. Then switch
   to the run's working branch: the branch the session's own instructions name, or else
   `git checkout -b gym-research-{YYYYMM}`. Never work on `main` itself.
2. Use ufc.com/rankings to get the current list of ranked athletes: `python -m pipeline.session brief`
   fetches it and writes `research/brief.md`, which lists every ranked athlete (name, id and the gym
   recorded before) and the known gyms. Run it once per run: running it again resets the
   before-and-after comparison in the review file.
3. For each athlete, find the gym they currently primarily associate with using the research rules.
4. Write the results in a new iteration of the fighter gyms file, `research/fighter_gyms_{YYYYMM}.csv`
   (see **Answer format**).
   **Work in batches of 15 athletes**, in the order of the brief, so nothing is lost if the session
   stops: research a batch, add its rows to the CSV, run steps 5 and 6, then
   `git add data site/data research/fighter_gyms_*.csv`, commit as "Monthly gym research: batch 3 of 12"
   (the batch number) and push to the session's working branch (`git push -u origin HEAD`), never to
   `main`. Then start the next batch. The site changes only once, in step 8, when every batch is done.
5. **Rebuild the site data:** `python -m pipeline.update --skip-fetch`. It stores the rows of the newest
   `research/fighter_gyms_{YYYYMM}.csv`; if it reports a rejected row, fix that row and run it again.
6. **Test:** `python -m pytest -q`. If anything fails, do not push; report the failure.
7. **Review file:** once every batch is done, `python -m pipeline.session review` writes `research/review.csv`: every
   researched fighter's gym now next to the gym before, confidence, evidence and sources, with the fighters who moved gyms first. For a run that waits for review, send this file to the owner.
8. **Push:**
   - Monthly run: once every batch is committed, `git pull --rebase origin main` and
     `git push origin HEAD:main`. This one push publishes all the batches together and redeploys the
     site once.
   - Run that waits for review: the batches stay on the working branch. Publish to `main` only after
     the owner says so.
9. **Report:** each fighter researched, the gym recorded and its confidence, who moved gym, and anything that needs the owner's attention (conflicting sources, a fighter with no gym found).

## Research rules

Find each fighter's current primary training gym, for a public map of the gyms behind the UFC's
ranked fighters.

- Use web search (and open pages where useful), up to about 6 searches per fighter. 
- Useful sources include but are not limited to: fight-week interviews, UFC.com athlete pages, Tapology, Sherdog, Wikipedia, MMA media social media posts.
- Fighters switch teams. Look for the most recent gym, and note the date of the newest source that confirms it. Recent fight-camp coverage outweighs an older team listing, which can lag behind a move.
- Weigh recent interviews most. In order: the fighter's or coach's own words in a recent interview
  (fight week, camp, post-fight) or their social posts; recent camp coverage in MMA media; the gym's
  own posts. Team listings on UFC.com, Sherdog, Tapology, ESPN and Wikipedia come last: they often
  stay unchanged for years after a move. Search for recent interviews before settling on a listing,
  and if listings are the only sources, use confidence "low" (the pipeline lowers it anyway).
- "Primary gym" means where they run their fight camps now. If they split time, pick the one most associated with their recent fights and list the others in `also_trains_at`.
- A camp held somewhere that isn't a gym (an Olympic training base, a rented facility, a trip
  abroad) doesn't replace the fighter's team: record the gym or team they fight out of, and put the camp location in `also_trains_at`. If no gym or team is named at all, record the camp facility.
- If sources name only a coach, record the gym where that coach works, if a source names it.
- Many gyms share a name or are affiliates (American Top Team has many locations). Identify the specific location (city) they train at.
- When sources disagree or none is fully conclusive, pick the gym the evidence supports best and record it, with confidence to match (low if it is a judgement call). Use `not_found` only if no source names any gym.
- Coordinates: the gym building's position only if you found its street address; otherwise the city centre with `coordinate_precision` "city". Never guess an address.
- If the gym is in the brief's known-gyms list (same gym AND same location), set `known_gym_id` to its id and reuse that exact name. Otherwise leave `known_gym_id` empty.
- Cite only URLs that appeared in your search results or that you opened. Never invent a URL.
- If the brief gives a previously recorded gym, say what happened to it in `previous_gym_status`.   Use "left" only when a source shows the move; if you simply found nothing, use "unclear".

## Answer format

`research/fighter_gyms_{YYYYMM}.csv` is a csv file of ranked athletes gym at the time of research. Each record is one ranked athlete:

| Field                   | Value                                                                                                                                        |
| ----------------------- | -------------------------------------------------------------------------------------------------------------------------------------------- |
| `fighter_name`          | The fighter's name as given in the brief                                                                                                     |
| `fighter_id`            | The id given in the brief                                                                                                                    |
| `status`                | `"found"`, or `"not_found"` only if no source names any gym                                                                                  |
| `gym_name`              | Primary current gym or team, official name. Empty if not_found                                                                               |
| `known_gym_id`          | Id from the known-gyms list if it is the same gym and location, else `""`                                                                    |
| `address`               | The gym's physical address, `""` if not found                                                                                                |
| `city`                  | The gym's city                                                                                                                               |
| `region`                | The gym's state or province                                                                                                                  |
| `country`               | The gym's country                                                                                                                            |
| `latitude`, `longitude` | The gym building's position; `0` if unknown                                                                                                  |
| `coordinate_precision`  | `"exact"` (from its street address), `"approximate"` or `"city"` (city centre)                                                               |
| `also_trains_at`        | Other gyms or camp locations they regularly use (may be `[]`)                                                                                |
| `confidence`            | `"high"`, `"medium"` or `"low"`                                                                                                              |
| `as_of`                 | Date (YYYY-MM or YYYY-MM-DD) of the most recent source confirming it                                                                         |
| `evidence`              | One or two sentences: what the sources say                                                                                                   |
| `sources`               | `[{"url": "...", "title": "..."}]`: pages you saw that support the answer                                                                    |
| `previous_gym_status`   | `"no_previous"`, `"still_current"`, `"left"` or `"unclear"`                                                                                  |
| `tapology_url`          | The fighter's Tapology profile (tapology.com/fightcenter/fighters/...) if it appeared in your results, else `""`. Don't search just for this |

The first line of the file is the header (the field names in this order). `also_trains_at` and `sources` are written as JSON in their cell.
