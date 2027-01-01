# Publishing a reviewed gym run

For a Claude session the owner is talking to, when they say a run's results can go live. The monthly run
itself follows [`gym-research.md`](gym-research.md) and never does any of this.

1. **Read the decisions** in the review sheet's "Gym changes" tab (the owner has the link). "Accept" publishes
   the new gym, "Keep current" leaves the published one, "Research again" leaves the published one for
   now. For an empty decision, ask; don't assume the suggestion. What the owner says in the chat
   wins over the sheet.
2. **Get the results:** copy `research/fighter_gyms_{YYYYMM}.csv`, and only that file, from the run's branch.
   Then `python -m pipeline.sheet keep <fighter-id> …` for every fighter who keeps their published gym.
3. **Apply corrections from "My notes"** that a run can't make (a gym's address or name, two gyms that are
   one): in `data/gyms.json`. When merging, keep the old name in `aliases`, so later research matches it.
4. **Check:** `python -m pipeline.update --skip-fetch`, `python -m pytest -q`, and compare every fighter's gym
   in `site/data/atlas.json` with the version on `main`. Only the accepted fighters may have moved.
5. **Publish** to `main` once the owner has said so, wait for "Update data & deploy site", and check the live site.
6. **Update the sheet** to match what is live:
   - Add each decided row to "History" (date, fighter, old gym, new gym, decision, why, sources), then clear it
     from "Gym changes". Leave "Research again" rows for the next run.
   - Rebuild "All fighters" and "Gyms": `python -m pipeline.sheet build <file>.xlsx` (needs `openpyxl`; pass what
     still needs checking with `--to-check`), upload it to Google Drive as a new Sheet, copy the two tabs
     into the review sheet, check them, then replace the old tabs and trash the upload. Read the old
     "To check" column first, so nothing in it is lost.
   - Never change the owner's columns in "My notes".

The sheet is private and this repository is public: never commit the sheet's link or the owner's notes.
