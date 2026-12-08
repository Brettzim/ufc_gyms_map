"""The static gym and fighter pages built for search engines."""

import json
import re

from pipeline.pages import write_pages


def atlas(gyms=("g1", "g2")):
    return {
        "meta": {"generated_at": "2026-12-08T10:00:00+00:00"},
        "divisions": [{"id": "lightweight", "name": "Lightweight", "ranks": [{"f": "a", "r": "C"}, {"f": "b", "r": "1"}]}],
        "p4p": [{"id": "mens-p4p", "name": "Men's Pound-for-Pound", "ranks": [{"f": "a", "r": "2"}]}],
        "fighters": {"a": {"name": "Ann <A>", "cc": "BR", "gym": "g1", "ufc": "https://www.ufc.com/athlete/a"},
                     "b": {"name": "Bo", "cc": "US", "gym": "g1" if "g2" not in gyms else "g2"}},
        "gyms": {g: {"name": f"Gym {g}", "city": "Town", "country": "Brazil", "cc": "BR", "lat": 1, "lon": 2,
                     **({"address": "1 Main St"} if g == "g1" else {})} for g in gyms},
    }


def ld(html):
    return [json.loads(m) for m in re.findall(r'<script type="application/ld\+json">\n(.*?)\n</script>', html, re.S)]


def test_every_gym_and_fighter_gets_a_page_and_a_sitemap_entry(tmp_path):
    assert write_pages(atlas(), tmp_path) == 2 + 2 + 2   # 2 directories, 2 gyms, 2 fighters

    fighter = (tmp_path / "fighters/a/index.html").read_text()
    assert "<title>Where Ann &lt;A&gt; trains: Gym g1 — MMA Gym Atlas</title>" in fighter
    assert '<link rel="canonical" href="https://fightcampfinder.org/fighters/a/">' in fighter
    assert "Lightweight Champion · Men&#x27;s Pound-for-Pound #2" in fighter
    person = ld(fighter)[0][0]
    assert person["@type"] == "Person" and person["affiliation"]["address"]["streetAddress"] == "1 Main St"

    gym = (tmp_path / "gyms/g1/index.html").read_text()
    assert ld(gym)[0][0]["@type"] == "ExerciseGym" and 'href="/fighters/a/"' in gym and 'href="/#gym=g1"' in gym

    sitemap = (tmp_path / "sitemap.xml").read_text()
    for path in ("/", "/gyms/", "/fighters/", "/gyms/g1/", "/gyms/g2/", "/fighters/a/", "/fighters/b/"):
        assert f"<loc>https://fightcampfinder.org{path}</loc><lastmod>2026-12-08</lastmod>" in sitemap


def test_a_gym_that_leaves_the_map_loses_its_page(tmp_path):
    write_pages(atlas(), tmp_path)
    write_pages(atlas(gyms=("g1",)), tmp_path)
    assert not (tmp_path / "gyms/g2").exists()
    assert "/gyms/g2/" not in (tmp_path / "sitemap.xml").read_text()
