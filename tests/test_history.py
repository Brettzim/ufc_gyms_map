"""Monthly map snapshots for the history picker."""

from datetime import date

from pipeline.common import read_json
from pipeline.history import month_of, save_month


def atlas(gym_of_a="g1", released="2026-11-24"):
    return {
        "meta": {"released": released, "counts": {"fighters": 2, "placed": 1, "gyms": 1, "countries": 1}},
        "divisions": [{"id": "lightweight", "ranks": [{"f": "a", "r": "C"}, {"f": "b", "r": "1"}]}],
        "fighters": {"a": {"name": "A", "cc": "BR", "gym": gym_of_a}, "b": {"name": "B", "cc": "US"}},
        "gyms": {"g1": {"name": "Gym One", "city": "X", "cc": "US", "lat": 1, "lon": 2, "precision": "exact"},
                 "g2": {"name": "Gym Two", "city": "Y", "cc": "US", "lat": 3, "lon": 4}},
        "nationalities": {"BR": {"n": 1, "iso": "076"}, "US": {"n": 1, "iso": "840"}},
    }


def test_month_of():
    assert month_of(date(2026, 12, 1)) == "2026-12"
    assert month_of(date(2027, 1, 31)) == "2027-01"


def test_the_first_update_of_each_month_is_kept(tmp_path):
    assert save_month(atlas(), date(2026, 12, 1), tmp_path)
    assert not save_month(atlas(gym_of_a="g2"), date(2026, 12, 8), tmp_path)  # same month: the first update stays
    assert save_month(atlas(gym_of_a="g2"), date(2027, 1, 5), tmp_path)       # next month: a new file

    dec = read_json(tmp_path / "2026-12.json", None)
    assert dec["month"] == "2026-12"
    assert dec["gyms"]["g1"]["f"] == ["a"] and dec["gyms"]["g2"]["f"] == []
    assert dec["fighters"]["a"] == {"name": "A", "cc": "BR", "d": [["lightweight", "C"]]}
    assert dec["nat"] == {"076": 1, "840": 1}
    assert read_json(tmp_path / "2027-01.json", None)["gyms"]["g2"]["f"] == ["a"]
    assert [m["month"] for m in read_json(tmp_path / "index.json", None)] == ["2026-12", "2027-01"]


def test_index_ignores_other_files(tmp_path):
    (tmp_path / "2026-11-30.json").write_text("{}")
    save_month(atlas(), date(2026, 12, 1), tmp_path)
    assert [m["month"] for m in read_json(tmp_path / "index.json", None)] == ["2026-12"]
