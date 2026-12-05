"""Weekly map snapshots for the History tab."""

from datetime import date

from pipeline.common import read_json
from pipeline.history import save_week, week_of


def atlas(gym_of_a="g1", released="2026-11-24"):
    return {
        "meta": {"released": released, "counts": {"fighters": 2, "placed": 1, "gyms": 1, "countries": 1}},
        "divisions": [{"id": "lightweight", "ranks": [{"f": "a", "r": "C"}, {"f": "b", "r": "1"}]}],
        "fighters": {"a": {"name": "A", "cc": "BR", "gym": gym_of_a}, "b": {"name": "B", "cc": "US"}},
        "gyms": {"g1": {"name": "Gym One", "city": "X", "cc": "US", "lat": 1, "lon": 2, "precision": "exact"},
                 "g2": {"name": "Gym Two", "city": "Y", "cc": "US", "lat": 3, "lon": 4}},
        "nationalities": {"BR": {"n": 1, "iso": "076"}, "US": {"n": 1, "iso": "840"}},
    }


def test_week_starts_on_monday():
    assert week_of(date(2026, 12, 1)) == "2026-11-30"   # a Tuesday run
    assert week_of(date(2026, 11, 30)) == "2026-11-30"


def test_one_file_per_week_and_an_index(tmp_path):
    assert save_week(atlas(), date(2026, 12, 1), tmp_path)
    assert not save_week(atlas(), date(2026, 12, 3), tmp_path)          # same week, same map: nothing to do
    assert save_week(atlas(gym_of_a="g2"), date(2026, 12, 4), tmp_path)  # same week, new data: replaced
    assert save_week(atlas(), date(2026, 12, 8), tmp_path)               # next week: a new file

    week = read_json(tmp_path / "2026-11-30.json", None)
    assert week["gyms"]["g2"]["f"] == ["a"] and week["gyms"]["g1"]["f"] == []
    assert week["fighters"]["a"] == {"name": "A", "cc": "BR", "d": [["lightweight", "C"]]}
    assert week["nat"] == {"076": 1, "840": 1}
    assert [w["week"] for w in read_json(tmp_path / "index.json", None)] == ["2026-11-30", "2026-12-07"]
