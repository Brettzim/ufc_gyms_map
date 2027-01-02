"""Affiliate links and AdSense units, both driven by site/data/monetization.json.

The browser copy of these rules is site/assets/monetization.js. Tests check that the
two stay in step. A missing or blank ID never becomes a tagged or invented URL:
the link is either a plain http(s) URL or it is left out.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from urllib.parse import quote, urlparse

from .common import SITE_DATA_DIR, read_json

MONETIZATION_PATH = SITE_DATA_DIR / "monetization.json"

# Plain destinations used when the owner has not pasted an affiliate URL.
# {query} is filled in; none of these carry a partner tag.
PLAIN_URLS = {
    "watch": "https://www.ufc.com/events",
    "tickets": "https://www.ticketmaster.com/search?q={query}",
    "gear": "https://www.amazon.com/s?k={query}",
}
LABELS = {
    "watch": "Watch their next fight",
    "tickets": "Fight tickets",
    "gear": "Training gear",
}
GEAR_QUERY = "MMA training gear"
SLOTS = ("panel", "rankings", "about", "page")
_PLACEHOLDER = re.compile(r"\{(query|event|opponent|fighter|gym|tag)\}")
_CLIENT = re.compile(r"ca-pub-\d{10,20}\Z")
_SLOT = re.compile(r"\d{6,20}\Z")
_TAG = re.compile(r"[A-Za-z0-9_-]{1,64}\Z")
_EMPTY_TAG = re.compile(r"[?&]tag=(&|$)")


def _enabled(value: object) -> bool:
    if isinstance(value, bool):
        return value
    return isinstance(value, str) and value.strip().lower() in {"1", "true", "yes", "on"}


def _text(value: object) -> str:
    if isinstance(value, str):
        return value.strip()
    if isinstance(value, int) and not isinstance(value, bool):
        return str(value)
    return ""


def _tag(value: object) -> str:
    text = _text(value)
    return text if _TAG.fullmatch(text) else ""


def normalize(raw: object) -> dict:
    """A complete config. Unknown or mistyped values become the safe default (off / blank)."""
    src = raw if isinstance(raw, dict) else {}
    ads = src.get("adsense") if isinstance(src.get("adsense"), dict) else {}
    slots_in = ads.get("slots") if isinstance(ads.get("slots"), dict) else {}
    aff = src.get("affiliates") if isinstance(src.get("affiliates"), dict) else {}
    return {
        "adsense": {
            "enabled": _enabled(ads.get("enabled")),
            "client": _text(ads.get("client")),
            "slots": {name: _text(slots_in.get(name)) for name in SLOTS},
        },
        "affiliates": {
            "amazon_tag": _tag(aff.get("amazon_tag")),
            "watch_url": _text(aff.get("watch_url")),
            "tickets_url": _text(aff.get("tickets_url")),
            "gear_url": _text(aff.get("gear_url")),
        },
    }


def load_monetization(path: Path | None = None) -> dict:
    """Read the config file. A missing or unreadable file means ads off and no affiliate IDs."""
    file = path or MONETIZATION_PATH
    try:
        raw = read_json(file, {})
    except (OSError, json.JSONDecodeError, UnicodeError):
        raw = {}
    return normalize(raw)


def _fill(template: str, ctx: dict[str, str]) -> str | None:
    if "{tag}" in template and not ctx.get("tag"):
        return None

    def repl(match: re.Match[str]) -> str:
        return quote(ctx.get(match.group(1), ""), safe="")

    filled = _PLACEHOLDER.sub(repl, template)
    if "{" in filled or "}" in filled:
        return None
    return filled


def _valid_url(url: str | None) -> bool:
    if not url or not url.startswith(("https://", "http://")):
        return False
    if any(ch.isspace() for ch in url) or "{" in url or "}" in url:
        return False
    if _EMPTY_TAG.search(url):
        return False
    parsed = urlparse(url)
    return parsed.scheme in {"http", "https"} and bool(parsed.netloc)


def _amazon_host(url: str) -> bool:
    """True for amazon.* storefronts. Short amzn.to links are left untouched."""
    host = (urlparse(url).hostname or "").lower()
    return "amazon." in host


def _with_amazon_tag(url: str, tag: str) -> tuple[str, bool]:
    """Append an Associates tag only to an Amazon URL that does not already have one."""
    if not tag or not _amazon_host(url) or re.search(r"[?&]tag=", url):
        return url, bool(tag and _amazon_host(url) and re.search(r"[?&]tag=", url))
    joiner = "&" if "?" in url else "?"
    return f"{url}{joiner}tag={quote(tag, safe='')}", True


def link_for(kind: str, config: object, *, event: str = "", opponent: str = "",
             fighter: str = "", gym: str = "") -> dict | None:
    """One outbound link, or None when there is nothing honest to show.

    `sponsored` is true only when the URL actually carries the owner's affiliate URL or Amazon tag.
    """
    if kind not in PLAIN_URLS:
        return None
    cfg = normalize(config)
    aff = cfg["affiliates"]
    event, opponent = event.strip(), opponent.strip()
    fighter, gym = fighter.strip(), gym.strip()
    # A rankings "next fight" with no opponent is a note such as an injury, not a bout.
    if kind in {"watch", "tickets"} and (not event or not opponent):
        return None
    query = GEAR_QUERY if kind == "gear" else " ".join(part for part in (event, opponent) if part)
    ctx = {"query": query, "event": event, "opponent": opponent, "fighter": fighter, "gym": gym,
           "tag": aff["amazon_tag"]}

    custom = aff[f"{kind}_url"]
    href: str | None = None
    sponsored = False
    if custom:
        filled = _fill(custom, ctx)
        if _valid_url(filled):
            href, sponsored = filled, True
    if href is None:
        filled = _fill(PLAIN_URLS[kind], ctx)
        if not _valid_url(filled):
            return None
        href, sponsored = filled, False

    if aff["amazon_tag"]:
        tagged, did = _with_amazon_tag(href, aff["amazon_tag"])
        if did and _valid_url(tagged):
            href, sponsored = tagged, True
    if not _valid_url(href):
        return None
    return {"href": href, "label": LABELS[kind], "sponsored": sponsored}


def slot_id(name: str, config: object) -> str | None:
    """The numeric ad-unit ID when this placement is allowed to render, else None."""
    if name not in SLOTS:
        return None
    cfg = normalize(config)
    ads = cfg["adsense"]
    if not ads["enabled"] or not _CLIENT.fullmatch(ads["client"]):
        return None
    slot = ads["slots"].get(name, "")
    return slot if _SLOT.fullmatch(slot) else None


def offers_html(links: list[dict | None]) -> str:
    """A row of links. Affiliate ones are labeled and use rel=sponsored nofollow."""
    from html import escape

    items = []
    for link in links:
        if not link:
            continue
        rel = "sponsored nofollow noopener" if link["sponsored"] else "noopener"
        mark = ' <span class="aff">Affiliate</span>' if link["sponsored"] else ""
        items.append(f'<a href="{escape(link["href"], quote=True)}" target="_blank" rel="{rel}">'
                     f'{escape(link["label"])}</a>{mark}')
    if not items:
        return ""
    return '<p class="offers">' + ' <span class="offer-sep" aria-hidden="true">·</span> '.join(items) + "</p>"


def ad_unit_html(name: str, config: object) -> str:
    """A display unit for a generated page, or "" when the slot is off."""
    from html import escape

    slot = slot_id(name, config)
    if not slot:
        return ""
    client = normalize(config)["adsense"]["client"]
    return (
        f'<aside class="ad ad-{escape(name)}" aria-label="Advertisement">'
        f'<span class="ad-label">Advertisement</span>'
        f'<ins class="adsbygoogle" style="display:block" data-ad-client="{escape(client)}" '
        f'data-ad-slot="{escape(slot)}" data-ad-format="auto" data-full-width-responsive="true"></ins>'
        f"</aside><script>(adsbygoogle=window.adsbygoogle||[]).push({{}});</script>"
    )
