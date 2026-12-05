"""Gym street addresses: OpenStreetMap first, then AI + geocoding, always checked against the city."""

from types import SimpleNamespace

from pipeline.address import format_address, update_addresses

ATT_HV = {"name": "American Top Team Happy Valley", "city": "Pleasant Gap", "region": "Pennsylvania",
          "country": "United States", "cc": "US", "lat": 40.8681, "lon": -77.7467, "precision": "city"}


class FakeNominatim:
    def __init__(self, replies):
        self.replies, self.queries = replies, []

    def search(self, **params):
        q = params.get("q") or " ".join(f"{k}={v}" for k, v in params.items() if k != "countrycodes")
        self.queries.append(q)
        for key, reply in self.replies.items():
            if key in q:
                return reply
        return []


def osm_hit(name, lat, lon, **addr):
    return {"name": name, "lat": str(lat), "lon": str(lon), "osm_type": "way", "osm_id": 1, "address": addr}


def test_formats_us_and_other_addresses():
    assert format_address({"house_number": "1830", "road": "Hamilton Avenue", "city": "San Jose",
                           "ISO3166-2-lvl4": "US-CA", "postcode": "95125", "country_code": "us"}) \
        == "1830 Hamilton Avenue, San Jose, CA 95125"
    assert format_address({"house_number": "123", "road": "Rua Augusta", "city": "São Paulo",
                           "postcode": "01305-000", "country_code": "br"}) == "Rua Augusta 123, 01305-000 São Paulo"


def test_openstreetmap_match_moves_the_pin_and_sets_the_address():
    gyms = {"att-hv": dict(ATT_HV)}
    nom = FakeNominatim({"American Top Team Happy Valley": [
        osm_hit("Planet Fitness", 40.80, -77.86, road="X"),                       # wrong name
        osm_hit("American Top Team Happy Valley", 40.85, -77.79, house_number="100", road="Example Rd",
                town="Pleasant Gap", **{"ISO3166-2-lvl4": "US-PA"}, postcode="16823", country_code="us"),
    ]})
    found, used = update_addresses(gyms, {"att-hv"}, nom, log=lambda *a: None)
    g = gyms["att-hv"]
    assert found == 1 and not used
    assert g["address"] == "100 Example Rd, Pleasant Gap, PA 16823"
    assert (g["lat"], g["lon"], g["precision"]) == (40.85, -77.79, "exact")


def test_a_namesake_in_another_city_is_not_used():
    gyms = {"att-hv": dict(ATT_HV)}
    nom = FakeNominatim({"American Top Team": [osm_hit("American Top Team Happy Valley", 26.25, -80.18, road="Far Rd")]})
    assert update_addresses(gyms, {"att-hv"}, nom, log=lambda *a: None)[0] == 0
    assert "address" not in gyms["att-hv"] and gyms["att-hv"]["osm_checked"]   # retried after RECHECK_DAYS


class FakeClient:
    """Answers like Claude: one web search result, then record_address."""

    def __init__(self, address, source, seen):
        self.address, self.source, self.seen = address, source, seen
        self.beta = SimpleNamespace(messages=SimpleNamespace(create=self.create))

    def create(self, **kwargs):
        content = [
            SimpleNamespace(type="web_search_tool_result", content=[SimpleNamespace(type="web_search_result", url=self.seen)]),
            SimpleNamespace(type="tool_use", name="record_address",
                            input={"found": True, "street_address": self.address, "source_url": self.source}),
        ]
        return SimpleNamespace(content=content, stop_reason="tool_use", usage=SimpleNamespace(input_tokens=10, output_tokens=5))


def test_ai_address_is_geocoded_and_checked():
    gyms = {"att-hv": dict(ATT_HV)}
    nom = FakeNominatim({"Example Rd": [osm_hit("", 40.86, -77.75)]})
    client = FakeClient("100 Example Rd, Pleasant Gap, PA 16823, United States", "https://atthv.example/contact",
                        seen="https://atthv.example/contact")
    found, used = update_addresses(gyms, {"att-hv"}, nom, client, "m", max_ai=5, log=lambda *a: None)
    g = gyms["att-hv"]
    assert found == 1 and len(used) == 1
    assert g["address"] == "100 Example Rd, Pleasant Gap, PA 16823"
    assert (g["lat"], g["lon"], g["precision"]) == (40.86, -77.75, "exact")


def test_ai_address_from_a_page_it_never_saw_is_ignored():
    gyms = {"att-hv": dict(ATT_HV)}
    client = FakeClient("1 Made Up St, Pleasant Gap, PA", "https://invented.example/", seen="https://other.example/")
    assert update_addresses(gyms, {"att-hv"}, FakeNominatim({}), client, "m", max_ai=5, log=lambda *a: None)[0] == 0
    assert "address" not in gyms["att-hv"]


def test_formats_uk_and_canada():
    assert format_address({"house_number": "1", "road": "Spurgeon Street", "town": "Colchester", "postcode": "CO2 8JZ",
                           "country_code": "gb"}) == "1 Spurgeon Street, Colchester CO2 8JZ"
    assert format_address({"house_number": "5275", "road": "Rue Ferrier", "city": "Montreal", "postcode": "H4P 1L7",
                           "ISO3166-2-lvl4": "CA-QC", "country_code": "ca"}) == "5275 Rue Ferrier, Montreal, QC H4P 1L7"


def test_an_openstreetmap_miss_still_lets_ai_try():
    gyms = {"att-hv": {**ATT_HV, "osm_checked": "2099-01-01"}}       # OSM tried recently: skip it, go to AI
    nom = FakeNominatim({"Example Rd": [osm_hit("", 40.86, -77.75)]})
    client = FakeClient("100 Example Rd, Pleasant Gap, PA 16823", "https://a.example/", seen="https://a.example/")
    assert update_addresses(gyms, {"att-hv"}, nom, client, "m", max_ai=5, log=lambda *a: None)[0] == 1
    assert nom.queries == ["100 Example Rd, Pleasant Gap, PA 16823"]


def test_country_is_dropped_and_unit_numbers_do_not_stop_the_pin():
    gyms = {"att-hv": dict(ATT_HV)}
    nom = FakeNominatim({"100 Example Rd, Pleasant Gap": [osm_hit("", 40.86, -77.75)]})
    client = FakeClient("100 Example Rd, Ste 2, Pleasant Gap, PA 16823, United States", "https://a.example/",
                        seen="https://a.example/")
    assert update_addresses(gyms, {"att-hv"}, nom, client, "m", max_ai=5, log=lambda *a: None)[0] == 1
    g = gyms["att-hv"]
    assert g["address"] == "100 Example Rd, Ste 2, Pleasant Gap, PA 16823"
    assert (g["lat"], g["precision"]) == (40.86, "exact")
    assert nom.queries[1:] == ["100 Example Rd, Ste 2, Pleasant Gap, PA 16823", "100 Example Rd, Pleasant Gap, PA 16823"]


def test_a_known_address_without_a_pin_is_placed_later_falling_back_to_its_postcode():
    gyms = {"att-hv": {**ATT_HV, "address": "Unit 9, Nowhere Lane, Pleasant Gap, PA 16823", "ai_checked": "2099-01-01"}}
    nom = FakeNominatim({"postalcode=16823": [osm_hit("", 40.87, -77.74)]})
    update_addresses(gyms, {"att-hv"}, nom, log=lambda *a: None)
    assert (gyms["att-hv"]["lat"], gyms["att-hv"]["precision"]) == (40.87, "postcode")
