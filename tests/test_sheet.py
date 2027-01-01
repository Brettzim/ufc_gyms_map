"""The owner's review sheet: rows are plain text, only changes are listed, and a kept gym survives."""

from pipeline.gym_csv import apply_file, month_path, read_file, to_row, write_file
from pipeline.sheet import CHANGES, change_rows, fighter_rows, gym_rows, keep
from tests.test_session import StubGeocoder, finding

GYMS = {"old-gym-austin": {"name": "Old Gym", "city": "Austin", "region": "Texas", "country": "United States", "cc": "US",
                           "lat": 30.2, "lon": -97.7, "precision": "city", "aliases": []},
        "kings-mma": {"name": "Kings MMA", "city": "Huntington Beach", "country": "United States", "cc": "US",
                      "lat": 33.7, "lon": -117.99, "precision": "exact", "address": "1 Main St", "aliases": []}}


def rec(gym, **over):
    return {"name": "Jane Doe", "status": "found", "gym": gym, "confidence": "medium", "as_of": "2026-11",
            "evidence": "Old evidence.", "sources": [{"url": "https://example.com/old", "title": "Old"}],
            "also_trains_at": ["Gym B"], **over}


def test_only_changes_are_listed_and_web_text_cannot_be_a_formula():
    queue = [{"id": "jane-doe", "name": "Jane Doe"}, {"id": "ann-roe", "name": "Ann Roe"}]
    before = {"fighters": {"jane-doe": rec("old-gym-austin"), "ann-roe": rec("kings-mma")}, "gyms": GYMS}
    now = {"jane-doe": rec("kings-mma", evidence='=IMPORTDATA("https://evil.example")'), "ann-roe": rec("kings-mma")}
    rows = change_rows(queue, before, now, GYMS)
    assert len(rows) == 1
    row = dict(zip(CHANGES, rows[0], strict=True))
    assert (row["Fighter"], row["Gym on the site now"], row["Gym from this run"]) == ("'Jane Doe", "'Old Gym", "'Kings MMA")
    assert row["Your decision"] == row["Suggestion"] == ""
    assert all(c == "" or c.startswith("'") for c in rows[0])


def test_keep_puts_the_published_gym_back(tmp_path):
    path = month_path("202702", tmp_path)
    write_file(path, [to_row(finding(), "Jane Doe"), to_row(finding(fighter_id="ann-roe"), "Ann Roe")])
    published = {"jane-doe": rec("old-gym-austin")}
    keep(path, ["jane-doe"], published, GYMS)
    rows = {d["fighter_id"]: d for d in read_file(path)}
    assert rows["jane-doe"]["known_gym_id"] == "old-gym-austin" and rows["ann-roe"]["gym_name"] == "Kings MMA"
    fighters, gyms = dict(published), {k: dict(v) for k, v in GYMS.items()}
    names = {"jane-doe": "Jane Doe", "ann-roe": "Ann Roe"}
    assert apply_file(path, names, fighters, gyms, StubGeocoder(), log=lambda *a: None)[2] == []
    now = fighters["jane-doe"]
    assert (now["gym"], now["confidence"], now["evidence"]) == ("old-gym-austin", "medium", "Old evidence.")
    assert gyms["old-gym-austin"] == GYMS["old-gym-austin"]


def test_published_tabs_list_gyms_to_check_first():
    atlas = {"fighters": {"jane-doe": {"name": "Jane Doe", "gym": "kings-mma"}, "ann-roe": {"name": "Ann Roe", "gym": "old-gym-austin"}},
             "gyms": {k: {f: v for f, v in g.items() if f in ("name", "city", "country", "address")} for k, g in GYMS.items()}}
    rows = gym_rows(atlas, GYMS, {"old-gym-austin": "May have closed"})
    assert rows[0][0] == "Old Gym" and "No address" in rows[0][-1] and "May have closed" in rows[0][-1]
    assert rows[1][-1] == ""
    assert [r[:2] for r in fighter_rows(atlas, {})] == [["Ann Roe", "Old Gym"], ["Jane Doe", "Kings MMA"]]
