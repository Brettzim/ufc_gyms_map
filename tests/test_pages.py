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
    assert write_pages(atlas(), tmp_path, research={}) == 2 + 2 + 2   # 2 directories, 2 gyms, 2 fighters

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
    write_pages(atlas(), tmp_path, research={})
    write_pages(atlas(gyms=("g1",)), tmp_path, research={})
    assert not (tmp_path / "gyms/g2").exists()
    assert "/gyms/g2/" not in (tmp_path / "sitemap.xml").read_text()


def test_pages_explain_the_research_and_only_content_pages_load_ads(tmp_path):
    research = {"a": {"status": "found", "method": "ai", "confidence": "medium", "researched_at": "2026-12-05",
                      "evidence": "UFC.com lists Gym g1. A camp report <confirms> it.",
                      "sources": [{"title": "UFC.com", "url": "https://www.ufc.com/athlete/a"}, {"title": "bad", "url": "javascript:x"}]},
                "b": {"status": "found", "method": "legacy", "evidence": "Imported from the original Grok dataset (no web search)."}}
    data = atlas()
    write_pages(data, tmp_path, research=research)

    fighter = (tmp_path / "fighters/a/index.html").read_text()
    assert "<summary>Sources</summary>" in fighter
    assert "A camp report &lt;confirms&gt; it." in fighter
    assert "Last checked December 2026 · Confidence: Medium" in fighter
    assert 'href="https://www.ufc.com/athlete/a" target="_blank" rel="nofollow noopener"' in fighter and "javascript:" not in fighter
    assert "adsbygoogle.js" in fighter

    legacy = (tmp_path / "fighters/b/index.html").read_text()
    assert "Grok" not in legacy and "hasn't yet been re-checked" in legacy

    gym = (tmp_path / "gyms/g1/index.html").read_text()
    assert 'href="/gyms/g2/"' in gym   # other gyms in the same country

    for directory in ("gyms/index.html", "fighters/index.html"):
        html = (tmp_path / directory).read_text()
        assert "adsbygoogle.js" not in html and 'name="google-adsense-account"' in html


def test_the_map_gets_each_fighters_sources(tmp_path):
    research = {"a": {"status": "found", "method": "ai", "sources": [{"title": "UFC.com", "url": "https://www.ufc.com/athlete/a"},
                                                                      {"title": "bad", "url": "javascript:x"}]},
                "b": {"status": "found", "method": "legacy", "sources": [{"url": "https://example.com"}]}}
    write_pages(atlas(), tmp_path, research=research)
    assert json.loads((tmp_path / "data/sources.json").read_text()) == {"a": [["UFC.com", "https://www.ufc.com/athlete/a"]]}


def test_fighter_pages_show_the_fight_record(tmp_path):
    fights = {"fights": {"a": [["W", "b", "TKO (punches)", "UFC 300", "2026-04-13"],
                               ["W", "~zed", "Submission (rear-naked choke)", "UFC 290", "2025-07-08"],
                               ["L", "~zed", "Decision (split)", "UFC 280", ""]]},
              "others": {"~zed": "Zed <Z>"}}
    write_pages(atlas(), tmp_path, research={}, fights=fights, wiki={"a": "https://en.wikipedia.org/wiki/Ann"})
    page = (tmp_path / "fighters/a/index.html").read_text()
    assert "<h2>Fight record</h2>" in page and "3 pro fights" in page
    assert "<b>1</b> by KO/TKO, <b>1</b> by submission, <b>0</b> by decision" in page
    assert "Against fighters ranked now: <b>1–0</b>" in page
    assert '<b><a href="/fighters/b/">Bo</a></b>' in page and "<b>Zed &lt;Z&gt;</b>" in page   # ranked opponents link
    assert "TKO (punches) · UFC 300 · Apr 2026" in page and "Decision (split) · UFC 280</span>" in page
    assert 'href="https://en.wikipedia.org/wiki/Ann"' in page and 'href="/fight-web/#f=a"' in page
    assert "Fight record" not in (tmp_path / "fighters/b/index.html").read_text()   # no record, no section
