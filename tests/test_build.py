import copy

from pipeline.build import build_atlas, diff_rankings
from pipeline.session import ranked_entries
from pipeline.update import accept_snapshot


def snap(divs, source="wikipedia", released="2026-11-24", fp="a"):
    return {"source": source, "released": released, "fingerprint": fp, "fetched_at": "x",
            "divisions": {"flyweight": [{"rank": r, "id": i, "name": i.title()} for r, i in divs]}}


def test_diff_detects_champion_new_moves_and_exits():
    prev = snap([("C", "a"), ("1", "b"), ("2", "c"), ("3", "d")])
    new = snap([("C", "b"), ("1", "a"), ("2", "d"), ("3", "e")])
    items = diff_rankings(prev, new)
    kinds = {(i["type"], i["fighter"]) for i in items}
    assert ("champion", "b") in kinds
    assert ("new", "e") in kinds
    assert ("up", "d") in kinds
    assert ("out", "c") in kinds
    assert new["divisions"]["flyweight"][2]["movement"] == 1


def test_accept_snapshot_ignores_lagging_wikipedia_after_ufc():
    prev = snap([("C", "a")], source="ufc.com", fp="new")
    lagging = snap([("C", "z")], source="wikipedia", released="2026-11-24", fp="old")
    caught_up = snap([("C", "a"), ("1", "q")], source="wikipedia", released="2026-12-01", fp="newer")
    assert not accept_snapshot(prev, lagging)
    assert accept_snapshot(prev, caught_up)
    assert not accept_snapshot(prev, copy.deepcopy(prev))


def test_brief_lists_every_ranked_fighter_once_with_previous_gym():
    s = snap([("C", "champ"), ("1", "manual"), ("2", "newbie")])
    s["divisions"]["mens-p4p"] = [{"rank": "1", "id": "champ", "name": "Champ"}]
    gyms = {"g": {"name": "G", "city": "X"}}
    fighters = {"champ": {"gym": "g", "as_of": "2026-11"}}
    q = ranked_entries(s, fighters, gyms)
    assert [f["id"] for f in q] == ["champ", "manual", "newbie"]
    assert q[0]["previous_gym"] == "G, X" and len(q[0]["ranked_as"]) == 2
    assert [f["id"] for f in ranked_entries(s, fighters, gyms, ["Newbie"])] == ["newbie"]


def test_build_atlas_applies_overrides_and_counts_unique_fighters():
    s = snap([("C", "a"), ("1", "b")])
    s["divisions"]["mens-p4p"] = [{"rank": "1", "id": "a", "name": "A"}]
    fighters = {"a": {"gym": "g1", "status": "found", "method": "ai", "confidence": "high"}}
    gyms = {"g1": {"name": "Gym One", "city": "X", "cc": "US", "lat": 1, "lon": 2, "precision": "exact"}}
    overrides = {"gyms": {"g2": {"name": "Gym Two", "city": "Y", "cc": "BR", "lat": 3, "lon": 4}},
                 "fighters": {"b": {"gym": "g2"}}}
    atlas = build_atlas(s, fighters, gyms, overrides)
    assert atlas["meta"]["counts"]["fighters"] == 2
    assert atlas["fighters"]["b"]["gym"] == "g2"
    assert atlas["gyms"]["g2"]["name"] == "Gym Two" and "precision" not in atlas["gyms"]["g2"]
    assert atlas["p4p"][0]["ranks"] == [{"f": "a", "r": "1"}]


def test_also_trains_at_links_only_clear_matches_on_the_map():
    from pipeline.build import _also_gyms
    gyms = {
        "att": {"name": "American Top Team", "city": "Coconut Creek"},
        "ng-frisco": {"name": "Next Generation MMA", "city": "Frisco"},
        "ng-liverpool": {"name": "Next Generation MMA", "city": "Liverpool"},
        "fortis": {"name": "Fortis MMA", "city": "Dallas"},
        "freestyle": {"name": "Freestyle Fighting Gym (Freestyle MMA Performance Centre)", "city": "Port Kembla"},
        "off-map": {"name": "Team Kaobon", "city": "Liverpool"},
    }
    on_map = set(gyms) - {"off-map"}
    out = _also_gyms(["American Top Team (Florida)", "American Top Team Zagreb", "Fortis MMA, Dallas",
                      "Next Generation MMA (Liverpool)", "Next Generation MMA", "Team Kaobon (Liverpool)",
                      "Freestyle MMA Performance Centre (Sydney)", "Fortis MMA"], "fortis", gyms, on_map)
    assert [o.get("gym") for o in out] == ["att", None, None, "ng-liverpool", None, None, "freestyle", None]
    assert out[0]["name"] == "American Top Team (Florida)"
