"""Fight records read from Wikipedia for the Fight Web."""

from pipeline.fights import _due, _record_key, parse_record, site_fights

HEAD = "<tr><th>Res.</th><th>Record</th><th>Opponent</th><th>Method</th><th>Event</th><th>Date</th><th>Round</th><th>Time</th></tr>"
PAGE = f"""
<div class="mw-heading"><h2 id="Mixed_martial_arts_record">Mixed martial arts record</h2></div>
<h3>Professional record</h3>
<table class="wikitable">{HEAD}
<tr><td>Win</td><td>2–1</td><td><a href="https://en.wikipedia.org/wiki/Bo_Bee">Bo Bee</a></td><td>KO (punch)</td>
    <td rowspan="2">UFC 1</td><td><span data-sort-value="000000002026-10-24-0000">October 24, 2026</span></td><td>1</td><td>0:30</td></tr>
<tr><td>Loss</td><td>1–1</td><td>Cy Sea [a]</td><td>Decision (split)</td>
    <td>March 2, 2025</td><td>3</td><td>5:00</td></tr>
<tr><td>NC</td><td>1–0 (1)</td><td>Di Dee</td><td>Overturned</td><td>UFC 0</td><td>June 1, 2024</td><td>1</td><td>1:00</td></tr>
</table>
<h3>Amateur record</h3>
<table class="wikitable">{HEAD}<tr><td>Win</td><td>1–0</td><td>Amy Ammo</td><td>KO</td><td>Local</td><td>May 1, 2019</td><td>1</td><td>1:00</td></tr></table>
"""


def test_parses_the_professional_record_only():
    fights = parse_record(PAGE)
    assert [f["opp"] for f in fights] == ["Bo Bee", "Cy Sea", "Di Dee"]
    assert [f["res"] for f in fights] == ["W", "L", "NC"]
    assert fights[0]["opp_wiki"] == "https://en.wikipedia.org/wiki/Bo_Bee" and fights[0]["date"] == "2026-10-24"
    assert fights[1]["event"] == "UFC 1" and fights[1]["date"] == "2025-03-02"   # event spans two rows


def test_records_written_differently_compare_equal():
    assert _record_key("20–3 (1 NC)") == (20, 3, 0, 1)
    assert _record_key("24–10–2") == (24, 10, 2, 0)
    entry = {"checked": "2999-01-01", "fights": parse_record(PAGE)}
    assert not _due(entry, {"record": "1–1 (1 NC)"}) and _due(entry, {"record": "2–1 (1 NC)"})


def test_opponents_become_ranked_ids_or_named_others():
    ranked = [{"id": "ann", "name": "Ann", "wiki": "https://en.wikipedia.org/wiki/Ann"},
              {"id": "bo-bee", "name": "Bo Bee", "wiki": "https://en.wikipedia.org/wiki/Bo_Bee"}]
    data = site_fights(ranked, {"ann": {"checked": "2026-12-01", "fights": parse_record(PAGE)}})
    assert data["fights"]["ann"][0][:2] == ["W", "bo-bee"]
    assert data["fights"]["ann"][1][1] == "~cy-sea" and data["others"]["~cy-sea"] == "Cy Sea"
