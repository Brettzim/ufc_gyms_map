# Weekly gym research (Claude Code session)

Every Tuesday evening (US time), after the GitHub workflow has fetched the new rankings, a scheduled
Claude Code session on the owner's subscription researches the fighters that are due: those new to
the rankings, and older findings due for a re-check. It stores what it finds and pushes the data to
`main`, which redeploys the site. The site owner set this up and authorized the session to push
**data-only** commits to `main`.

The GitHub workflow's own Tuesday run does no paid research any more (`MAX_RESEARCH=0` on schedule);
a manual run with `max_research` above 0 still uses the API.

## Steps

1. **Get the repository** (`Brettzim/ufc_gyms_map`) on the latest `main`:
   `git checkout main && git pull origin main`, then `pip install -r requirements.txt`.
2. **Make the brief:** `python -m pipeline.session queue`
   (at most 15 fighters a run, to stay within the plan's limits; the rest wait for next week).
   If it says 0 fighters, there is nothing to do: report that and stop.
3. **Research** each fighter in `research/brief.md`, following its Rules section:
   - Use web search (and page fetches where useful), up to about 6 searches per fighter.
   - Cite only URLs that appeared in your search results or that you opened. Never invent a URL.
   - Coordinates: the building's position only if you found its street address; otherwise the city
     centre with `coordinate_precision` "city".
   - Write all answers to `research/findings.json` in the brief's Answer format, one entry per fighter.
4. **Store them:** `python -m pipeline.session apply research/findings.json`.
   It runs the same checks as the API pipeline (coordinates near the named city, matching known
   gyms, keeping a pin when a check is inconclusive). If it rejects an entry, fix that entry and run
   it again.
5. **Rebuild the site data:** `python -m pipeline.update --skip-fetch --max-research 0 --max-addresses -1`
6. **Test:** `python -m pytest -q`. If anything fails, do not push; report the failure.
7. **Push:** `git add data site/data`, commit as "Weekly gym research", then
   `git pull --rebase origin main` and `git push origin HEAD:main`. The push redeploys the site.
8. **Report:** each fighter researched, the gym recorded, the confidence, and any that moved gym.

## Limits

- Change only `data/` and `site/data/` (through the commands above). Don't edit code, the workflow,
  or `data/overrides.json`: the owner's manual corrections always win and are never researched.
- Do not edit `site/data/monetization.json`. That file is the owner's ad and affiliate configuration.
- If something goes wrong partway, push nothing and say what happened.
