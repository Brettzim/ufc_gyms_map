"""Local changes to the bundled MapLibre that its public API can't make."""

from pathlib import Path

MAPLIBRE = Path(__file__).resolve().parent.parent / "site" / "vendor" / "maplibre-gl" / "maplibre-gl.mjs"


def test_pinch_zoom_glides_a_little_further_than_maplibre_default():
    # MapLibre 6.21 slows pinch-zoom inertia at deceleration 20 and offers no option to change it.
    # The site uses 14 (about 1.4x further and longer). After upgrading MapLibre, find
    # "{deceleration:20,maxSpeed:1400" (the zoom inertia defaults) and change it again.
    src = MAPLIBRE.read_text()
    assert "{deceleration:14,maxSpeed:1400," in src
    assert "{deceleration:20,maxSpeed:1400," not in src
