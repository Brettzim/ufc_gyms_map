"""Monthly map snapshots for the history picker."""

from datetime import date

from pipeline.common import read_json
from pipeline.history import save_month


def atlas(gym_of_a="g1", released="2026-11-24"):
    return {
        "meta": {"released": released, "counts": {"fighters": 2, "placed": 1, "gyms": 1, "countries": 1}},
        "divisions": [{"id": "lightweight", "ranks": [{"f": "a", "r": "C"}, {"f": "b", "r": "1"}]}],
        "fighters": {"a": {"name": "A", "cc": "BR", "gym": gym_of_a}, "b": {"name": "B", "cc": "US"}},
        "gyms": {"g1": {"name": "Gym One", "address": "1 Main St", "city": "X", "cc": "US", "lat": 1, "lon": 2, "precision": "exact"},
                 "g2": {"name": "Gym Two", "city": "Y", "cc": "US", "lat": 3, "lon": 4}},
        "nationalities": {"BR": {"n": 1, "iso": "076"}, "US": {"n": 1, "iso": "840"}},
    }


def test_the_first_update_of_each_month_is_kept(tmp_path):
    assert save_month(atlas(), date(2026, 12, 1), tmp_path)
    assert not save_month(atlas(gym_of_a="g2"), date(2026, 12, 8), tmp_path)  # same month: the first update stays
    assert save_month(atlas(gym_of_a="g2"), date(2027, 1, 5), tmp_path)       # next month: a new file

    dec = read_json(tmp_path / "2026-12.json", None)
    assert dec["month"] == "2026-12"
    assert dec["gyms"]["g1"]["f"] == ["a"] and dec["gyms"]["g2"]["f"] == []
    assert dec["gyms"]["g1"]["address"] == "1 Main St" and "precision" not in dec["gyms"]["g1"]
    assert dec["fighters"]["a"] == {"name": "A", "cc": "BR", "d": [["lightweight", "C"]]}
    assert dec["nat"] == {"076": 1, "840": 1}
    assert read_json(tmp_path / "2027-01.json", None)["gyms"]["g2"]["f"] == ["a"]
    assert [m["month"] for m in read_json(tmp_path / "index.json", None)] == ["2026-12", "2027-01"]

