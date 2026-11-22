from __future__ import annotations

import json

import pytest

from red_eye import assets, core


def test_bbox_validation_and_query_bounds():
    assert assets.validate_bbox((10, 20, 11, 21)) == (10.0, 20.0, 11.0, 21.0)
    query = assets.build_overpass_query((10, 20, 11, 21))
    assert '(10.0,20.0,11.0,21.0)' in query
    with pytest.raises(ValueError):
        assets.validate_bbox((11, 20, 10, 21))
    with pytest.raises(ValueError):
        assets.validate_bbox((0, 0, 9, 1))


@pytest.mark.parametrize(
    ("tags", "expected"),
    [
        ({"industrial": "oil_refinery"}, "Refinery"),
        ({"man_made": "storage_tank", "content": "crude oil"}, "Storage tank"),
        ({"industrial": "oil_terminal"}, "Oil terminal / depot"),
        ({"man_made": "petroleum_well"}, "Oil well"),
        ({"man_made": "pipeline", "substance": "crude_oil"}, "Pipeline segment"),
        ({"man_made": "pipeline", "substance": "gas"}, None),
        ({"man_made": "storage_tank", "content": "water"}, None),
        ({"amenity": "fuel"}, None),
    ],
)
def test_asset_classification_is_oil_specific(tags, expected):
    assert assets.classify_asset(tags) == expected


def test_normalize_way_uses_center_and_preserves_evidence():
    result = assets.normalize_element({
        "type": "way",
        "id": 123,
        "timestamp": "2026-11-01T10:00:00Z",
        "center": {"lat": 23.7, "lon": 90.4},
        "tags": {"man_made": "storage_tank", "content": "oil", "name": "Tank 12", "capacity": "5000"},
    })
    assert result["asset_id"] == "osm:way:123"
    assert result["name"] == "Tank 12"
    assert result["latitude"] == 23.7
    assert result["tags"]["capacity"] == "5000"
    assert result["source_updated_at"] == "2026-11-01T10:00:00Z"


def test_discovery_persists_assets_without_fake_fields(tmp_path, monkeypatch):
    monkeypatch.setattr(core, "DB_PATH", tmp_path / "assets.sqlite3")

    class Response:
        def raise_for_status(self):
            return None

        def json(self):
            return {"elements": [{
                "type": "node", "id": 456, "lat": 23.8, "lon": 90.3,
                "timestamp": "2026-11-01T10:00:00Z",
                "tags": {"man_made": "storage_tank", "content": "oil", "name": "Test tank"},
            }]}

    class HTTP:
        @staticmethod
        def post(*args, **kwargs):
            return Response()

    result = assets.discover_assets((23, 90, 24, 91), http=HTTP)
    assert result["count"] == 1
    saved = assets.get_asset("osm:node:456")
    assert saved["name"] == "Test tank"
    assert saved["asset_type"] == "Storage tank"
    assert "fill_level" not in saved
    assert saved["source"] == "OpenStreetMap"
    assert saved["tags"]["man_made"] == "storage_tank"



def test_resolve_place_bbox_uses_geocoder_boundary():
    class Response:
        def raise_for_status(self):
            return None

        def json(self):
            return [{
                "display_name": "Example Port, Example Country",
                "boundingbox": ["23.5", "23.8", "90.2", "90.6"],
            }]

    class HTTP:
        @staticmethod
        def get(*args, **kwargs):
            return Response()

    name, bbox = assets.resolve_place_bbox("Example Port", http=HTTP)
    assert name == "Example Port, Example Country"
    assert bbox == (23.5, 90.2, 23.8, 90.6)
