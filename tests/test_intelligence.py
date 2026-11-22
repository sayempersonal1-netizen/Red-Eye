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
    intelligence.upsert_entity("vessel:mmsi:123456789","vessel","Tanker X")
    intelligence.watch_entity("vessel:mmsi:123456789","high","Monitor vessel")
    result = intelligence.sync_existing_records()
    assert result["assets_indexed"] == 1
    assert result["vessel_records_indexed"] == 1
    assert result["evidence_records_indexed"] >= 2
    assert intelligence.get_entity("osm:node:5")["name"] == "Mapped Tank"
    assert intelligence.get_entity("vessel:mmsi:123456789")["attributes"]["mmsi"] == "123456789"
    assert len(intelligence.list_evidence("osm:node:5")) == 1
    assert len(intelligence.list_evidence("vessel:mmsi:123456789")) == 1
    assert len(intelligence.list_alerts("open")) == 1
    # Re-indexing the same source IDs must not create duplicate evidence or alerts.
    intelligence.sync_existing_records()
    assert len(intelligence.list_alerts("open")) == 1



def test_watchlist_evidence_creates_alert_and_can_be_resolved(tmp_path, monkeypatch):
    _db(tmp_path, monkeypatch)
    intelligence.upsert_entity("vessel:1","vessel","Test Vessel")
    intelligence.watch_entity("vessel:1","high","Monitor route")
    intelligence.add_evidence(entity_id="vessel:1",evidence_type="news_article",
        title="Port closure report",source="GDELT",source_url="https://news.example/1")
    alerts=intelligence.list_alerts("open")
    assert len(alerts)==1
    assert alerts[0]["entity_id"]=="vessel:1"
    intelligence.update_alert_status(alerts[0]["alert_id"],"acknowledged")
    assert intelligence.list_alerts("acknowledged")[0]["status"]=="acknowledged"


def test_investigation_report_preserves_relationships_and_limitations(tmp_path, monkeypatch):
    _db(tmp_path, monkeypatch)
    case=intelligence.create_investigation("Supply-chain review","Map known links.")
    intelligence.upsert_entity("ship:1","vessel","Vessel One",source="AISstream")
    intelligence.upsert_entity("port:1","port","Port One",source="OSM")
    intelligence.attach_entity(case["investigation_id"],"ship:1")
    intelligence.attach_entity(case["investigation_id"],"port:1")
    intelligence.create_relationship("ship:1","port:1","destination_reported",
        relationship_status="observed",source="AISstream",description="Destination field in AIS static data")
    intelligence.save_assessment(content="OBSERVED: AIS destination field exists.",model="test-model",investigation_id=case["investigation_id"])
    report=intelligence.investigation_report(case["investigation_id"])
    assert "Supply-chain review" in report
    assert "destination_reported" in report
    assert "not an automated verification" in report
    assert "OBSERVED: AIS destination field exists." in report



def test_entity_brief_reports_evidence_coverage_and_unknowns(tmp_path, monkeypatch):
    _db(tmp_path, monkeypatch)
    intelligence.upsert_entity("vessel:2","vessel","Vessel Two",source="AISstream",
        attributes={"mmsi":"987654321"})
    brief=intelligence.entity_brief("vessel:2")
    assert brief["evidence_coverage"] == "low"
    assert brief["evidence_count"] == 0
    assert any("destination" in gap for gap in brief["gaps"])
    assert "not an AI prediction" in brief["disclaimer"]



def test_assessment_is_saved_against_entity_and_case(tmp_path, monkeypatch):
    _db(tmp_path, monkeypatch)
    entity=intelligence.upsert_entity("asset:ai","facility","Assessment Facility")
    case=intelligence.create_investigation("AI review","Review facility evidence.")
    intelligence.attach_entity(case["investigation_id"],entity["entity_id"])
    saved=intelligence.save_assessment(content="OBSERVED: source record exists.",model="test-model",
        entity_id=entity["entity_id"],response_id="resp-1",evidence_ids=["ev-1"])
    assert saved["response_id"]=="resp-1"
    assert intelligence.list_assessments(entity_id=entity["entity_id"])[0]["evidence_ids"]==["ev-1"]
    case_saved=intelligence.save_assessment(content="UNKNOWN: ownership.",model="test-model",
        investigation_id=case["investigation_id"])
    assert case_saved["investigation_id"]==case["investigation_id"]
