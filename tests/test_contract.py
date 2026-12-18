"""The site's data files keep the shape app.js and web.js read, and data/overrides.json is checked."""

import json
import re
from pathlib import Path

from pipeline.build import build_atlas, check_overrides
from pipeline.common import DIVISIONS
from pipeline.contract import check_atlas, check_fights

ROOT = Path(__file__).resolve().parents[1]


def load(rel):
    return json.loads((ROOT / rel).read_text(encoding="utf-8"))


def test_committed_site_data_has_the_shape_the_site_reads():
    assert check_atlas(load("site/data/atlas.json")) == []
    assert check_fights(load("site/data/fights.json")) == []


def test_atlas_built_from_stored_data_has_the_shape_the_site_reads():
    atlas = build_atlas(load("data/rankings/latest.json"), load("data/fighters.json"),
                        load("data/gyms.json"), load("data/overrides.json"))
    assert check_atlas(atlas) == []


def test_contract_catches_a_renamed_key():
    atlas = load("site/data/atlas.json")
    gid = next(iter(atlas["gyms"]))
    atlas["gyms"][gid]["latitude"] = atlas["gyms"][gid].pop("lat")
    assert any("missing lat" in p for p in check_atlas(atlas))
    del atlas["divisions"][0]["color"]
    assert any("missing color" in p for p in check_atlas(atlas))


def test_fight_web_keeps_no_division_list_of_its_own():
    web = (ROOT / "site/assets/web.js").read_text(encoding="utf-8")
    for d in DIVISIONS:
        assert f'"{d["id"]}"' not in web, f"{d['id']} is hard-coded in web.js; read it from atlas.json"
        assert d["color"].lower() not in web.lower()
    assert all(re.fullmatch(r"#[0-9a-f]{6}", d["color"]) for d in DIVISIONS)


def test_stored_overrides_pass_the_check():
    assert check_overrides(load("data/overrides.json"), load("data/gyms.json")) == []


def test_overrides_check_catches_typos_and_bad_values():
    gyms = {"kings": {"name": "Kings MMA", "city": "Huntington Beach", "lat": 33.7, "lon": -118.0}}
    bad = {
        "fihgters": {},
        "fighters": {
            "a": {"gym": "kings", "sorce": "x"},
            "b": {"gym": "nowhere"},
            "c": {"gym": "kings", "sources": [{"url": "javascript:alert(1)"}], "confidence": "sure"},
        },
        "gyms": {
            "kings": {"lat": "34.1"},
            "new-gym": {"name": "New", "lon": 200},
            "_note": {"anything": True},
        },
    }
    problems = "\n".join(check_overrides(bad, gyms))
    for expected in ("fihgters", "'sorce'", "no gym 'nowhere'", "http(s) url", "high, medium or low",
                     "gyms.kings.lat: wrong type", "new gym needs city", "lon: out of range"):
        assert expected in problems, expected
    assert "_note" not in problems
