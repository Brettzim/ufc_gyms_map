"""Turn rankings + research registries into what the website needs.

* `diff_rankings` — what changed between two rankings releases (for the "Movers" tab)
* `build_atlas`  — the single JSON file the site loads (site/data/atlas.json)
"""

from __future__ import annotations

import re
import unicodedata
from collections import Counter
from typing import Any

from .common import DIVISIONS, P4P_IDS, country_name, country_numeric, now_iso
from .rankings import rank_num

MAX_RELEASES_KEPT = 12


# ══════════════════════════════════════════════════════════════════════════════
# Ranking changes
# ══════════════════════════════════════════════════════════════════════════════

def diff_rankings(prev: dict | None, new: dict) -> list[dict]:
    """List of changes per division. Also stamps `movement` onto `new`'s entries."""
    items: list[dict] = []
    for d in DIVISIONS:
        div = d["id"]
        now = new["divisions"].get(div, [])
        if prev is None:
            # First snapshot: fall back to the movement column the source provided.
            for f in now:
                mv = f.get("movement")
                if mv == "new":
                    items.append({"type": "new", "division": div, "fighter": f["id"], "to": f["rank"]})
                elif isinstance(mv, int) and mv:
                    items.append({"type": "up" if mv > 0 else "down", "division": div, "fighter": f["id"],
                                  "from": str(int(f["rank"]) + mv) if f["rank"].isdigit() else None, "to": f["rank"]})
            continue
        before = {f["id"]: f for f in prev["divisions"].get(div, [])}
        after_ids = {f["id"] for f in now}
        old_champ = next((f for f in before.values() if f["rank"] == "C"), None)
        for f in now:
            old = before.get(f["id"])
            if f["rank"] == "C" and (old_champ is None or old_champ["id"] != f["id"]):
                items.append({"type": "champion", "division": div, "fighter": f["id"],
                              "previous": old_champ["id"] if old_champ else None})
                f["movement"] = "champion"
            elif old is None:
                items.append({"type": "new", "division": div, "fighter": f["id"], "to": f["rank"]})
                f["movement"] = "new"
            else:
                delta = rank_num(old["rank"]) - rank_num(f["rank"])
                f["movement"] = delta
                if delta:
                    items.append({"type": "up" if delta > 0 else "down", "division": div,
                                  "fighter": f["id"], "from": old["rank"], "to": f["rank"]})
        for fid, old in before.items():
            if fid not in after_ids:
                items.append({"type": "out", "division": div, "fighter": fid, "from": old["rank"],
                              "name": old["name"]})
    order = {"champion": 0, "new": 1, "up": 2, "down": 3, "out": 4}
    items.sort(key=lambda x: (order[x["type"]], [d["id"] for d in DIVISIONS].index(x["division"])))
    return items


def record_release(changes: list[dict], snapshot: dict, items: list[dict], bootstrap: bool) -> list[dict]:
    entry = {"released": snapshot.get("released"), "note": snapshot.get("released_note"),
             "detected_at": snapshot["fetched_at"], "source": snapshot["source"],
             "bootstrap": bootstrap, "items": items}
    return [entry] + changes[: MAX_RELEASES_KEPT - 1]


# ══════════════════════════════════════════════════════════════════════════════
# Atlas (site data)
# ══════════════════════════════════════════════════════════════════════════════

def _apply_overrides(fighters: dict, gyms: dict, overrides: dict) -> tuple[dict, dict]:
    fighters = {k: dict(v) for k, v in fighters.items()}
    gyms = {k: dict(v) for k, v in gyms.items()}
    for gid, patch in (overrides.get("gyms") or {}).items():
        if gid.startswith("_"):
            continue
        gyms[gid] = {**gyms.get(gid, {"aliases": []}), **patch, "precision": patch.get("precision", "manual")}
    for fid, patch in (overrides.get("fighters") or {}).items():
        if fid.startswith("_"):
            continue
        base = fighters.get(fid, {"sources": [], "also_trains_at": []})
        fighters[fid] = {**base, **patch, "status": "found", "method": "manual",
                         "confidence": patch.get("confidence", "high")}
    return fighters, gyms


def _norm(text: str) -> str:
    text = unicodedata.normalize("NFKD", text or "").encode("ascii", "ignore").decode().lower()
    return " ".join(re.findall(r"[a-z0-9]+", text))


def _also_gyms(names: list[str], own: str | None, gyms: dict, on_map: set[str]) -> list[dict]:
    """Link each "also trains at" name to a gym on the map when the name clearly is that gym.

    Research writes these freely ("Tiger Muay Thai (Phuket)", "Fortis MMA, Dallas"): the part before
    the place must equal a gym's name, a name in its parentheses, or an alias. When several gyms on
    the map share that name, the place picks one; if it can't, the name stays unlinked."""
    index: dict[str, list[str]] = {}
    for gid in on_map:
        g = gyms[gid]
        variants = [re.sub(r"\s*\(.*?\)", "", g.get("name", "")), *re.findall(r"\((.*?)\)", g.get("name", "")),
                    *(g.get("aliases") or [])]
        for v in {_norm(v) for v in variants if v}:
            index.setdefault(v, []).append(gid)
    out = []
    for name in names:
        core = re.split(r"\s*[(,]", name, maxsplit=1)[0]
        place = _norm(name[len(core):])
        hits = [gid for gid in index.get(_norm(core), []) if gid != own]
        if len(hits) > 1:
            hits = [gid for gid in hits if place and any(
                _norm(gyms[gid].get(k)) and _norm(gyms[gid].get(k)) in place for k in ("city", "region"))]
        out.append({"name": name, **({"gym": hits[0]} if len(hits) == 1 else {})})
    return out


def build_atlas(snapshot: dict, fighters: dict, gyms: dict, overrides: dict, changes: list[dict],
                model: str | None = None, tapology: dict | None = None) -> dict[str, Any]:
    fighters, gyms = _apply_overrides(fighters, gyms, overrides)
    manual_tap = {fid: p["tapology"] for fid, p in (overrides.get("fighters") or {}).items()
                  if isinstance(p, dict) and p.get("tapology")}

    # Every ranked fighter (some are ranked in two divisions and/or P4P).
    ranked: dict[str, dict] = {}
    for div, entries in snapshot["divisions"].items():
        for e in entries:
            ranked.setdefault(e["id"], e)

    out_fighters: dict[str, dict] = {}
    used_gyms: set[str] = set()
    for fid, e in ranked.items():
        r = fighters.get(fid, {})
        gid = r.get("gym") if r.get("gym") in gyms else None
        if gid:
            used_gyms.add(gid)
        out_fighters[fid] = {
            k: v for k, v in {
                "name": e["name"],
                "cc": e.get("cc"),
                "nat": country_name(e.get("cc")) or e.get("nationality"),
                "record": e.get("record"),
                "wiki": e.get("wiki"),
                "ufc": e.get("ufc_url"),
                "tap": manual_tap.get(fid) or (tapology or {}).get(fid, {}).get("url") or r.get("tapology"),
                "last": e.get("last_fight"),
                "next": e.get("next_fight"),
                "gym": gid,
                "also": r.get("also_trains_at") or None,
            }.items() if v not in (None, [], "")
        }

    for fid, f in out_fighters.items():
        if f.get("also"):
            f["also"] = _also_gyms(f["also"], f.get("gym"), gyms, used_gyms)

    out_gyms = {
        gid: {k: v for k in ("name", "city", "region", "country", "cc", "lat", "lon", "precision", "address")
              if (v := gyms[gid].get(k)) is not None}
        for gid in sorted(used_gyms)
    }

    divisions = []
    for d in DIVISIONS:
        divisions.append({**d, "ranks": [
            {"f": e["id"], "r": e["rank"], **({"t": True} if e.get("tied") else {}),
             **({"m": e["movement"]} if e.get("movement") not in (None, 0) else {})}
            for e in snapshot["divisions"].get(d["id"], [])
        ]})
    p4p = [{"id": pid, "name": name, "ranks": [
        {"f": e["id"], "r": e["rank"]} for e in snapshot["divisions"].get(pid, [])
    ]} for pid, name in P4P_IDS.items()]

    nat = Counter(f.get("cc") for f in out_fighters.values() if f.get("cc"))
    nationalities = {
        cc: {"n": n, "name": country_name(cc), "iso": country_numeric(cc)} for cc, n in nat.most_common()
    }

    return {
        "meta": {
            "generated_at": now_iso(),
            "released": snapshot.get("released"),
            "released_note": snapshot.get("released_note"),
            "source": snapshot.get("source"),
            "source_url": snapshot.get("source_url"),
            "model": model,
            "counts": {
                "fighters": len(out_fighters),
                "placed": sum(1 for f in out_fighters.values() if f.get("gym")),
                "gyms": len(out_gyms),
                "countries": len({g["cc"] for g in out_gyms.values() if g.get("cc")}),
                "nationalities": len(nationalities),
            },
        },
        "divisions": divisions,
        "p4p": p4p,
        "fighters": out_fighters,
        "gyms": out_gyms,
        "nationalities": nationalities,
        "changes": changes,
    }
