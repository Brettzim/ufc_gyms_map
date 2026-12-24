"""Config handling for affiliate links and AdSense units.

The map applies the same rules in site/assets/monetization.js. One test runs that
file under Node and checks it against this module.
"""

import json
import os
import subprocess

from pipeline.monetization import ad_unit_html, link_for, load_monetization, normalize, offers_html, slot_id
from pipeline.pages import write_pages

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CLIENT = "ca-pub-3050085117145274"


def atlas():
    return {
        "meta": {"generated_at": "2026-12-08T10:00:00+00:00"},
        "divisions": [{"id": "lightweight", "name": "Lightweight", "ranks": [
            {"f": "a", "r": "C"}, {"f": "b", "r": "1"}]}],
        "p4p": [],
        "fighters": {
            "a": {"name": "Ann", "cc": "BR", "gym": "g1", "next": {"event": "UFC 300", "opponent": "Bo O'Malley"}},
            "b": {"name": "Bo", "cc": "US", "gym": "g1"},
        },
        "gyms": {"g1": {"name": "Gym g1", "city": "Town", "country": "Brazil", "cc": "BR",
                        "lat": 1, "lon": 2, "address": "1 Main St"}},
    }


def test_blank_config_uses_plain_links_and_no_ad_units():
    cfg = normalize({})
    watch = link_for("watch", cfg, event="UFC 300", opponent="Bo")
    tickets = link_for("tickets", cfg, event="UFC 300", opponent="Bo O'Malley")
    gear = link_for("gear", cfg, gym="American Top Team")
    assert watch == {"href": "https://www.ufc.com/events", "label": "Watch their next fight", "sponsored": False}
    assert tickets["sponsored"] is False and tickets["href"] == (
        "https://www.ticketmaster.com/search?q=UFC%20300%20Bo%20O%27Malley")
    assert gear["sponsored"] is False and gear["href"] == "https://www.amazon.com/s?k=MMA%20training%20gear"
    assert "tag=" not in gear["href"] and "tag=" not in tickets["href"]
    assert link_for("watch", cfg) is None
    assert link_for("watch", cfg, event="(June 17, 2026) – Dizziness") is None
    assert link_for("tickets", cfg, event="   ") is None
    assert slot_id("page", cfg) is None
    assert ad_unit_html("page", cfg) == ""


def test_affiliate_ids_are_marked_and_blank_ids_never_produce_a_tagged_url():
    tagged = normalize({"affiliates": {"amazon_tag": "atlas-20"}})
    gear = link_for("gear", tagged, gym="Gym")
    assert gear["sponsored"] is True
    assert gear["href"] == "https://www.amazon.com/s?k=MMA%20training%20gear&tag=atlas-20"

    broken_tag = normalize({"affiliates": {
        "amazon_tag": "",
        "watch_url": "https://watch.example/go?tag={tag}&q={query}",
    }})
    watch = link_for("watch", broken_tag, event="UFC 300", opponent="Bo")
    assert watch["href"] == "https://www.ufc.com/events" and watch["sponsored"] is False
    assert "tag=" not in watch["href"] and "watch.example" not in watch["href"]

    sample = normalize({"affiliates": {
        "amazon_tag": "atlas-20",
        "watch_url": "https://watch.example/go?q={query}&tag={tag}",
        "tickets_url": "https://tickets.example/go?e={event}&vs={opponent}",
        "gear_url": "https://www.amazon.com/s?k={gym}",
    }})
    watch = link_for("watch", sample, event="UFC 300", opponent="Bo")
    tickets = link_for("tickets", sample, event="UFC 300", opponent="Bo")
    gear = link_for("gear", sample, gym="Tiger Muay Thai")
    assert watch["sponsored"] and watch["href"] == "https://watch.example/go?q=UFC%20300%20Bo&tag=atlas-20"
    assert tickets["sponsored"] and tickets["href"] == "https://tickets.example/go?e=UFC%20300&vs=Bo"
    assert gear["sponsored"] and gear["href"] == "https://www.amazon.com/s?k=Tiger%20Muay%20Thai&tag=atlas-20"
    assert gear["href"].count("tag=") == 1


def test_unsafe_or_unfinished_urls_are_dropped():
    cfg = normalize({"affiliates": {
        "watch_url": "javascript:alert(1)",
        "tickets_url": "https://tickets.example/go?q={not-a-placeholder}",
        "gear_url": "https://shop.example/gear?tag=",
        "amazon_tag": "bad tag",
    }})
    assert link_for("watch", cfg, event="UFC 300", opponent="Bo")["href"] == "https://www.ufc.com/events"
    assert link_for("tickets", cfg, event="UFC 300", opponent="Bo")["href"].startswith("https://www.ticketmaster.com/")
    gear = link_for("gear", cfg)
    assert gear["href"] == "https://www.amazon.com/s?k=MMA%20training%20gear" and gear["sponsored"] is False
    assert "javascript:" not in gear["href"]

    html = offers_html([
        link_for("watch", cfg, event="UFC 300", opponent="Bo"),
        {"href": "https://watch.example/a?b=1&c=2", "label": "A & B", "sponsored": True},
    ])
    assert 'rel="noopener"' in html and 'rel="sponsored nofollow noopener"' in html
    assert "Affiliate" in html and "A &amp; B" in html and "b=1&amp;c=2" in html


def test_ad_units_stay_off_until_enabled_with_a_real_slot_id():
    off = {"adsense": {"enabled": True, "client": CLIENT, "slots": {"page": "", "panel": "nope"}}}
    assert slot_id("page", off) is None and slot_id("panel", off) is None
    assert slot_id("page", {"adsense": {"enabled": False, "client": CLIENT, "slots": {"page": "1234567890"}}}) is None
    assert slot_id("page", {"adsense": {"enabled": True, "client": "pub-1", "slots": {"page": "1234567890"}}}) is None

    on = {"adsense": {"enabled": "true", "client": CLIENT, "slots": {"page": 1234567890}}}
    assert slot_id("page", on) == "1234567890"
    html = ad_unit_html("page", on)
    assert 'data-ad-slot="1234567890"' in html and f'data-ad-client="{CLIENT}"' in html
    assert "Advertisement" in html


def test_a_missing_or_broken_file_stays_off_and_the_shipped_file_parses(tmp_path):
    assert load_monetization(tmp_path / "missing.json")["adsense"]["enabled"] is False
    (tmp_path / "bad.json").write_text("{", encoding="utf-8")
    assert load_monetization(tmp_path / "bad.json")["affiliates"]["amazon_tag"] == ""

    # The owner will paste IDs into the shipped file later. Parsing must keep working,
    # and the weekly test run must not require those IDs to stay blank.
    committed = load_monetization()
    assert set(committed) == {"adsense", "affiliates"}
    assert set(committed["adsense"]["slots"]) == {"panel", "rankings", "about", "page"}


def test_generated_pages_with_an_empty_config_and_with_sample_ids(tmp_path):
    empty_dir = tmp_path / "empty"
    write_pages(atlas(), empty_dir, research={}, monetization={})
    fighter = (empty_dir / "fighters/a/index.html").read_text()
    other = (empty_dir / "fighters/b/index.html").read_text()
    gym = (empty_dir / "gyms/g1/index.html").read_text()
    directory = (empty_dir / "gyms/index.html").read_text()

    assert "Watch their next fight" in fighter and "Fight tickets" in fighter
    assert 'rel="sponsored' not in fighter and "tag=" not in fighter and "data-ad-slot" not in fighter
    assert "adsbygoogle.js" in fighter  # content pages still load the ad script
    assert "Next: UFC 300 vs Bo O&#x27;Malley." in fighter
    assert 'href="/fighters/#lightweight"' in fighter
    assert "Watch their next fight" not in other and "Fight tickets" not in other
    assert "Training gear" in gym and "tag=" not in gym and "sponsored" not in gym
    assert "adsbygoogle.js" not in directory and 'name="google-adsense-account"' in directory

    sample = {
        "adsense": {"enabled": True, "client": CLIENT, "slots": {"page": "1234567890"}},
        "affiliates": {
            "amazon_tag": "atlas-20",
            "watch_url": "https://watch.example/go?q={query}&tag={tag}",
            "tickets_url": "https://tickets.example/go?e={event}",
        },
    }
    sample_dir = tmp_path / "sample"
    write_pages(atlas(), sample_dir, research={}, monetization=sample)
    page = (sample_dir / "fighters/a/index.html").read_text()
    gym = (sample_dir / "gyms/g1/index.html").read_text()
    assert 'rel="sponsored nofollow noopener"' in page
    assert "https://watch.example/go?q=UFC%20300%20Bo%20O%27Malley&amp;tag=atlas-20" in page
    assert "https://tickets.example/go?e=UFC%20300" in page
    assert 'data-ad-slot="1234567890"' in page and "Affiliate" in page
    assert "tag=atlas-20" in gym and "Training gear" in gym and 'data-ad-slot="1234567890"' in gym
    directory = (sample_dir / "fighters/index.html").read_text()
    assert "data-ad-slot" not in directory and "adsbygoogle.js" not in directory


def test_browser_helper_matches_python():
    cases = [
        {"kind": "watch", "ctx": {"event": "UFC 300", "opponent": "Bo O'Malley"}, "config": {}, "slot": "page"},
        {"kind": "watch", "ctx": {}, "config": {}, "slot": None},
        {"kind": "tickets", "ctx": {"event": "UFC 300", "opponent": "Bo"}, "config": {"affiliates": {"tickets_url": "javascript:alert(1)"}}, "slot": None},
        {"kind": "watch", "ctx": {"event": "UFC 300", "opponent": "Bo"}, "config": {"affiliates": {"watch_url": "https://watch.example/go?tag={tag}"}}, "slot": None},
        {"kind": "gear", "ctx": {"gym": "AKA"}, "config": {"affiliates": {"amazon_tag": "atlas-20"}}, "slot": "panel"},
        {"kind": "gear", "ctx": {"gym": "AKA"}, "config": {
            "adsense": {"enabled": True, "client": CLIENT, "slots": {"page": 1234567890, "panel": "12"}},
            "affiliates": {"amazon_tag": "bad tag", "gear_url": "https://www.amazon.com/s?k={gym}&tag={tag}"},
        }, "slot": "page"},
        {"kind": "tickets", "ctx": {"event": "UFC 300", "opponent": "A & B"}, "config": {
            "adsense": {"enabled": False, "client": CLIENT, "slots": {"rankings": "1234567890"}},
            "affiliates": {"tickets_url": "https://tickets.example/go?q={query}"},
        }, "slot": "rankings"},
        {"kind": "gear", "ctx": {}, "config": {"affiliates": {"gear_url": "not a url"}}, "slot": "missing"},
    ]
    script = """
import { linkFor, slotId } from './site/assets/monetization.js';
const cases = JSON.parse(process.env.CASES);
const out = cases.map((c) => ({
  link: linkFor(c.kind, c.ctx, c.config),
  slot: c.slot == null ? null : slotId(c.slot, c.config),
}));
process.stdout.write(JSON.stringify(out));
"""
    env = os.environ.copy()
    env["CASES"] = json.dumps(cases)
    proc = subprocess.run(
        ["node", "--input-type=module", "-e", script],
        cwd=ROOT, env=env, capture_output=True, text=True, check=False,
    )
    assert proc.returncode == 0, proc.stderr
    browser = json.loads(proc.stdout)
    expected = []
    for case in cases:
        expected.append({
            "link": link_for(case["kind"], case["config"], **case["ctx"]),
            "slot": None if case["slot"] is None else slot_id(case["slot"], case["config"]),
        })
    assert browser == expected
