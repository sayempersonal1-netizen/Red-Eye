from __future__ import annotations

from red_eye import core, intelligence


def _db(tmp_path, monkeypatch):
    monkeypatch.setattr(core, "DB_PATH", tmp_path / "intelligence.sqlite3")
    core.init_db()
    intelligence.init_intelligence_store()


def test_entities_relationships_and_evidence_are_persisted(tmp_path, monkeypatch):
    _db(tmp_path, monkeypatch)
    a = intelligence.upsert_entity("asset:a", "facility", "Refinery A", source="OSM")
    b = intelligence.upsert_entity("company:b", "company", "Operator B", source="Company register")
    assert a["name"] == "Refinery A"
    rel = intelligence.create_relationship(
        "company:b", "asset:a", "operates", relationship_status="inferred",
        confidence=0.65, description="Analyst hypothesis", source="Analyst entry",
    )
    assert rel["relationship_status"] == "inferred"
    assert len(intelligence.list_relationships("asset:a")) == 1
    ev = intelligence.add_evidence(
        entity_id="asset:a", evidence_type="source_record", title="Mapped facility",
        source="OpenStreetMap", source_url="https://www.openstreetmap.org/",
    )
    assert ev["entity_id"] == "asset:a"
    assert intelligence.list_evidence("asset:a")[0]["title"] == "Mapped facility"


def test_relationship_validation_requires_existing_distinct_entities(tmp_path, monkeypatch):
    _db(tmp_path, monkeypatch)
    intelligence.upsert_entity("a", "facility", "A")
    try:
        intelligence.create_relationship("a", "missing", "owns")
        assert False, "expected missing endpoint rejection"
    except ValueError:
        pass
    try:
        intelligence.create_relationship("a", "a", "owns")
        assert False, "expected self-edge rejection"
    except ValueError:
        pass


def test_investigation_can_attach_entities(tmp_path, monkeypatch):
    _db(tmp_path, monkeypatch)
    case = intelligence.create_investigation("Terminal ownership review", "Establish operator.")
    intelligence.upsert_entity("terminal:1", "terminal", "Terminal One")
    intelligence.attach_entity(case["investigation_id"], "terminal:1", "Primary asset")
    linked = intelligence.investigation_entities(case["investigation_id"])
    assert len(linked) == 1
    assert linked[0]["entity_id"] == "terminal:1"
    assert linked[0]["note"] == "Primary asset"


def test_sync_indexes_only_locally_stored_asset_and_vessel_records(tmp_path, monkeypatch):
    _db(tmp_path, monkeypatch)
    from red_eye import assets
    assets.init_asset_store()
    with core.connection() as conn:
        conn.execute("""INSERT INTO oil_assets(asset_id,osm_type,osm_id,name,asset_type,latitude,longitude,
          tags_json,source,source_url,source_updated_at,first_seen_at,last_seen_at)
          VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)""",
          ("osm:node:5","node","5","Mapped Tank","Storage tank",1.0,2.0,'{"content":"oil"}',
           "OpenStreetMap","https://www.openstreetmap.org/node/5",None,core.iso(),core.iso()))
        conn.execute("""INSERT INTO vessel_positions(session_id,cycle_number,mmsi,ship_name,latitude,longitude,
          observed_at,retrieved_at) VALUES(?,?,?,?,?,?,?,?)""",
          ("session",1,"123456789","Tanker X",3.0,4.0,core.iso(),core.iso()))
        conn.commit()
    result = intelligence.sync_existing_records()
    assert result["assets_indexed"] == 1
    assert result["vessel_records_indexed"] == 1
    assert intelligence.get_entity("osm:node:5")["name"] == "Mapped Tank"
    assert intelligence.get_entity("vessel:mmsi:123456789")["attributes"]["mmsi"] == "123456789"
