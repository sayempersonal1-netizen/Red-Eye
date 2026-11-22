from __future__ import annotations

import json
import re
import uuid
from datetime import datetime, timezone
from typing import Any

from . import core

_INTEL_DB_INITIALIZED_FOR: str | None = None


def _now() -> str:
    return core.iso()


def _json(value: Any) -> str:
    return json.dumps(value if value is not None else {}, ensure_ascii=False, default=str)[:12000]


def init_intelligence_store() -> None:
    global _INTEL_DB_INITIALIZED_FOR
    db_identity = str(core.DB_PATH)
    if _INTEL_DB_INITIALIZED_FOR == db_identity:
        return
    core.init_db()
    with core.connection() as conn:
        conn.executescript("""
        CREATE TABLE IF NOT EXISTS intel_entities (
            entity_id TEXT PRIMARY KEY,
            entity_type TEXT NOT NULL,
            name TEXT NOT NULL,
            aliases_json TEXT NOT NULL DEFAULT '[]',
            country TEXT,
            latitude REAL,
            longitude REAL,
            status TEXT NOT NULL DEFAULT 'unverified',
            attributes_json TEXT NOT NULL DEFAULT '{}',
            source TEXT NOT NULL,
            source_url TEXT,
            source_updated_at TEXT,
            first_seen_at TEXT NOT NULL,
            last_seen_at TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_intel_entities_type ON intel_entities(entity_type);
        CREATE INDEX IF NOT EXISTS idx_intel_entities_name ON intel_entities(name);
        CREATE TABLE IF NOT EXISTS intel_relationships (
            relationship_id TEXT PRIMARY KEY,
            from_entity_id TEXT NOT NULL,
            to_entity_id TEXT NOT NULL,
            relationship_type TEXT NOT NULL,
            relationship_status TEXT NOT NULL,
            confidence REAL,
            description TEXT,
            source TEXT NOT NULL,
            source_url TEXT,
            observed_at TEXT,
            created_at TEXT NOT NULL,
            UNIQUE(from_entity_id,to_entity_id,relationship_type,source,source_url)
        );
        CREATE INDEX IF NOT EXISTS idx_intel_rel_from ON intel_relationships(from_entity_id);
        CREATE INDEX IF NOT EXISTS idx_intel_rel_to ON intel_relationships(to_entity_id);
        CREATE TABLE IF NOT EXISTS intel_evidence (
            evidence_id TEXT PRIMARY KEY,
            entity_id TEXT,
            evidence_type TEXT NOT NULL,
            title TEXT NOT NULL,
            detail TEXT,
            source TEXT NOT NULL,
            source_url TEXT,
            observed_at TEXT,
            retrieved_at TEXT NOT NULL,
            confidence REAL,
            metadata_json TEXT NOT NULL DEFAULT '{}'
        );
        CREATE INDEX IF NOT EXISTS idx_intel_evidence_entity ON intel_evidence(entity_id,retrieved_at);
        CREATE TABLE IF NOT EXISTS intel_investigations (
            investigation_id TEXT PRIMARY KEY,
            title TEXT NOT NULL,
            objective TEXT,
            status TEXT NOT NULL DEFAULT 'open',
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS intel_investigation_entities (
            investigation_id TEXT NOT NULL,
            entity_id TEXT NOT NULL,
            added_at TEXT NOT NULL,
            note TEXT,
            PRIMARY KEY(investigation_id,entity_id)
        );
        CREATE TABLE IF NOT EXISTS intel_watchlist (
            entity_id TEXT PRIMARY KEY,
            priority TEXT NOT NULL DEFAULT 'normal',
            note TEXT,
            added_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS intel_alerts (
            alert_id TEXT PRIMARY KEY,
            entity_id TEXT,
            alert_type TEXT NOT NULL,
            severity TEXT NOT NULL,
            title TEXT NOT NULL,
            detail TEXT,
            source TEXT NOT NULL,
            source_url TEXT,
            status TEXT NOT NULL DEFAULT 'open',
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS intel_assessments (
            assessment_id TEXT PRIMARY KEY,
            entity_id TEXT,
            investigation_id TEXT,
            model TEXT NOT NULL,
            response_id TEXT,
            content TEXT NOT NULL,
            evidence_ids_json TEXT NOT NULL DEFAULT '[]',
            created_at TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_intel_assessments_entity ON intel_assessments(entity_id,created_at);
        CREATE INDEX IF NOT EXISTS idx_intel_assessments_case ON intel_assessments(investigation_id,created_at);
        CREATE INDEX IF NOT EXISTS idx_intel_alerts_status ON intel_alerts(status,created_at);
        """)
        conn.commit()
    _INTEL_DB_INITIALIZED_FOR = db_identity


def upsert_entity(
    entity_id: str,
    entity_type: str,
    name: str,
    *,
    aliases: list[str] | None = None,
    country: str | None = None,
    latitude: float | None = None,
    longitude: float | None = None,
    status: str = "unverified",
    attributes: dict[str, Any] | None = None,
    source: str = "Analyst entry",
    source_url: str | None = None,
    source_updated_at: str | None = None,
) -> dict[str, Any]:
    init_intelligence_store()
    entity_id = str(entity_id).strip()[:240]
    entity_type = str(entity_type).strip().lower()[:60]
    name = str(name).strip()[:300]
    if not entity_id or not entity_type or not name:
        raise ValueError("Entity ID, type and name are required.")
    if latitude is not None and not -90 <= float(latitude) <= 90:
        raise ValueError("Latitude must be between -90 and 90.")
    if longitude is not None and not -180 <= float(longitude) <= 180:
        raise ValueError("Longitude must be between -180 and 180.")
    now = _now()
    with core.connection() as conn:
        conn.execute("""
        INSERT INTO intel_entities(entity_id,entity_type,name,aliases_json,country,latitude,longitude,status,
          attributes_json,source,source_url,source_updated_at,first_seen_at,last_seen_at)
        VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)
        ON CONFLICT(entity_id) DO UPDATE SET
          entity_type=excluded.entity_type,name=excluded.name,
          aliases_json=excluded.aliases_json,country=COALESCE(excluded.country,intel_entities.country),
          latitude=COALESCE(excluded.latitude,intel_entities.latitude),
          longitude=COALESCE(excluded.longitude,intel_entities.longitude),
          status=excluded.status,attributes_json=excluded.attributes_json,
          source=excluded.source,source_url=COALESCE(excluded.source_url,intel_entities.source_url),
          source_updated_at=COALESCE(excluded.source_updated_at,intel_entities.source_updated_at),
          last_seen_at=excluded.last_seen_at
        """, (entity_id,entity_type,name,_json(aliases or []),country,latitude,longitude,status,
              _json(attributes or {}),source,source_url,source_updated_at,now,now))
        conn.commit()
    return get_entity(entity_id) or {}


def _entity(row: Any) -> dict[str, Any]:
    item = dict(row)
    for field in ("aliases_json", "attributes_json"):
        try:
            item[field.removesuffix("_json")] = json.loads(item.pop(field) or ("[]" if field.startswith("aliases") else "{}"))
        except (TypeError, ValueError):
            item[field.removesuffix("_json")] = [] if field.startswith("aliases") else {}
    return item


def get_entity(entity_id: str) -> dict[str, Any] | None:
    init_intelligence_store()
    with core.connection() as conn:
        row = conn.execute("SELECT * FROM intel_entities WHERE entity_id=?", (entity_id,)).fetchone()
    return _entity(row) if row else None


def list_entities(*, entity_type: str | None = None, query: str | None = None, limit: int = 500) -> list[dict[str, Any]]:
    init_intelligence_store()
    clauses, params = [], []
    if entity_type and entity_type != "All":
        clauses.append("entity_type=?"); params.append(entity_type.lower())
    if query and query.strip():
        clauses.append("(name LIKE ? OR aliases_json LIKE ? OR entity_id LIKE ?)")
        term = f"%{query.strip()[:100]}%"
        params.extend([term,term,term])
    params.append(max(1,min(int(limit),5000)))
    where = " WHERE " + " AND ".join(clauses) if clauses else ""
    with core.connection() as conn:
        rows = conn.execute(f"SELECT * FROM intel_entities{where} ORDER BY last_seen_at DESC,name LIMIT ?",params).fetchall()
    return [_entity(row) for row in rows]


def sync_existing_records() -> dict[str, int]:
    """Index only records already stored locally; performs no network requests."""
    init_intelligence_store()
    from .assets import list_assets
    assets = list_assets(limit=5000)
    vessels = core.vessel_positions(limit=10000)
    observations = core.observations(limit=5000)
    now = _now()
    pending_alerts: list[tuple[str,str,str,str | None]] = []
    evidence_count = 0
    with core._DB_LOCK, core.connection() as conn:
        for asset in assets:
            conn.execute("""
            INSERT INTO intel_entities(entity_id,entity_type,name,aliases_json,country,latitude,longitude,status,
              attributes_json,source,source_url,source_updated_at,first_seen_at,last_seen_at)
            VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)
            ON CONFLICT(entity_id) DO UPDATE SET name=excluded.name,latitude=excluded.latitude,
              longitude=excluded.longitude,status=excluded.status,attributes_json=excluded.attributes_json,
              source_updated_at=excluded.source_updated_at,last_seen_at=excluded.last_seen_at
            """,(asset["asset_id"],"facility_asset",asset["name"],"[]",None,asset["latitude"],asset["longitude"],
                 "mapped_unverified",_json({"asset_type":asset["asset_type"],"osm_tags":asset.get("tags",{})}),
                 asset["source"],asset["source_url"],asset.get("source_updated_at"),now,now))
            cur=conn.execute("""INSERT OR IGNORE INTO intel_evidence(evidence_id,entity_id,evidence_type,title,detail,
              source,source_url,observed_at,retrieved_at,confidence,metadata_json)
              VALUES(?,?,?,?,?,?,?,?,?,?,?)""",
              ("asset-source:"+asset["asset_id"],asset["asset_id"],"mapped_asset_record",
               asset["name"],"Mapped OSM feature; tags do not independently confirm operating status, ownership, capacity or inventory.",
               asset["source"],asset["source_url"],asset.get("source_updated_at"),now,None,
               _json({"asset_type":asset["asset_type"],"latitude":asset["latitude"],"longitude":asset["longitude"],
                      "tags":asset.get("tags",{})})))
            if cur.rowcount: evidence_count += 1
            if cur.rowcount and conn.execute("SELECT 1 FROM intel_watchlist WHERE entity_id=?",(asset["asset_id"],)).fetchone():
                pending_alerts.append((asset["asset_id"],"New mapped source record: "+asset["name"],"OpenStreetMap",asset["source_url"]))
        for vessel in vessels:
            entity_id=f"vessel:mmsi:{vessel['mmsi']}"
            name=(vessel.get("ship_name") or "").strip() or f"Vessel MMSI {vessel['mmsi']}"
            attributes={"mmsi":vessel["mmsi"],"imo":vessel.get("imo"),"ship_type":vessel.get("ship_type"),
                "call_sign":vessel.get("call_sign"),"destination_reported":vessel.get("destination"),
                "speed_knots":vessel.get("sog"),"course_degrees":vessel.get("cog"),
                "position_observed_at":vessel.get("observed_at"),"position_retrieved_at":vessel.get("retrieved_at")}
            conn.execute("""
            INSERT INTO intel_entities(entity_id,entity_type,name,aliases_json,country,latitude,longitude,status,
              attributes_json,source,source_url,source_updated_at,first_seen_at,last_seen_at)
            VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)
            ON CONFLICT(entity_id) DO UPDATE SET name=excluded.name,latitude=excluded.latitude,
              longitude=excluded.longitude,status=excluded.status,attributes_json=excluded.attributes_json,
              last_seen_at=excluded.last_seen_at
            """,(entity_id,"vessel",name,_json([vessel["mmsi"]]),None,vessel["latitude"],vessel["longitude"],
                 "ais_observed",_json(attributes),"AISstream","https://www.aisstream.io/",
                 vessel.get("observed_at"),now,now))
            vessel_evidence_id=f"ais-position:{vessel['id']}"
            cur=conn.execute("""INSERT OR IGNORE INTO intel_evidence(evidence_id,entity_id,evidence_type,title,detail,
              source,source_url,observed_at,retrieved_at,confidence,metadata_json)
              VALUES(?,?,?,?,?,?,?,?,?,?,?)""",
              (vessel_evidence_id,entity_id,"ais_position_observation",
               f"AIS position observation · {name}",
               f"Received position {vessel['latitude']:.5f}, {vessel['longitude']:.5f}; speed {vessel.get('sog')}; course {vessel.get('cog')}; broadcast destination field: {vessel.get('destination') or 'not reported'}.",
               "AISstream","https://www.aisstream.io/documentation/",vessel.get("observed_at"),
               vessel.get("retrieved_at") or now,1.0,
               _json({"mmsi":vessel["mmsi"],"imo":vessel.get("imo"),"ship_type":vessel.get("ship_type"),
                      "latitude":vessel["latitude"],"longitude":vessel["longitude"],"destination_reported":vessel.get("destination")})))
            if cur.rowcount: evidence_count += 1
            if cur.rowcount and conn.execute("SELECT 1 FROM intel_watchlist WHERE entity_id=?",(entity_id,)).fetchone():
                pending_alerts.append((entity_id,"New AIS position received: "+name,"AISstream","https://www.aisstream.io/documentation/"))
        for obs in observations:
            evidence_id=f"observation:{obs['id']}"
            conn.execute("""
            INSERT OR IGNORE INTO intel_evidence(evidence_id,entity_id,evidence_type,title,detail,source,
              source_url,observed_at,retrieved_at,confidence,metadata_json)
            VALUES(?,NULL,?,?,?,?,?,?,?,1.0,?)
            """,(evidence_id,"market_or_economic_observation",
                 f"{obs['metric']} · {obs['value']} {obs.get('unit') or ''}".strip(),
                 f"Provider observation dated {obs.get('observed_at')}; retrieved {obs.get('retrieved_at')}.",
                 obs["provider"],None,obs.get("observed_at"),now,
                 _json({"metric":obs["metric"],"value":obs["value"],"unit":obs.get("unit"),
                        "session_id":obs.get("session_id"),"cycle":obs.get("cycle_number")})))
        conn.commit()
    for entity_id,title,source,source_url in pending_alerts:
        create_alert(entity_id=entity_id,alert_type="new_source_observation",severity="info",
            title=title,detail="A new source record was indexed. Review the underlying evidence before drawing conclusions.",
            source=source,source_url=source_url)
    return {"assets_indexed":len(assets),"vessel_records_indexed":len(vessels),
            "observations_indexed":len(observations),"evidence_records_indexed":evidence_count}


def create_relationship(
    from_entity_id: str, to_entity_id: str, relationship_type: str, *,
    relationship_status: str = "analyst_confirmed", confidence: float | None = None,
    description: str = "", source: str = "Analyst entry", source_url: str | None = None,
    observed_at: str | None = None,
) -> dict[str, Any]:
    init_intelligence_store()
    if from_entity_id == to_entity_id:
        raise ValueError("An entity cannot be related to itself.")
    if not get_entity(from_entity_id) or not get_entity(to_entity_id):
        raise ValueError("Both entities must exist before linking them.")
    allowed = {"observed","analyst_confirmed","inferred","disputed"}
    if relationship_status not in allowed:
        raise ValueError("Unsupported relationship status.")
    if confidence is not None and not 0 <= float(confidence) <= 1:
        raise ValueError("Confidence must be between 0 and 1.")
    rel_id = str(uuid.uuid4())
    with core.connection() as conn:
        conn.execute("""
        INSERT INTO intel_relationships(relationship_id,from_entity_id,to_entity_id,relationship_type,
          relationship_status,confidence,description,source,source_url,observed_at,created_at)
        VALUES(?,?,?,?,?,?,?,?,?,?,?)
        ON CONFLICT(from_entity_id,to_entity_id,relationship_type,source,source_url)
        DO UPDATE SET relationship_status=excluded.relationship_status,confidence=excluded.confidence,
          description=excluded.description,observed_at=excluded.observed_at
        """,(rel_id,from_entity_id,to_entity_id,str(relationship_type).strip()[:100],
             relationship_status,confidence,str(description)[:2000],str(source)[:120],source_url,observed_at,_now()))
        conn.commit()
        row=conn.execute("""SELECT * FROM intel_relationships WHERE from_entity_id=? AND to_entity_id=?
          AND relationship_type=? AND source=? AND source_url IS ?""",
          (from_entity_id,to_entity_id,str(relationship_type).strip()[:100],str(source)[:120],source_url)).fetchone()
    return dict(row)


def list_relationships(entity_id: str | None = None, limit: int = 1000) -> list[dict[str, Any]]:
    init_intelligence_store()
    params: list[Any] = []
    where = ""
    if entity_id:
        where = " WHERE from_entity_id=? OR to_entity_id=?"; params.extend([entity_id,entity_id])
    params.append(max(1,min(int(limit),5000)))
    with core.connection() as conn:
        rows=conn.execute(f"SELECT * FROM intel_relationships{where} ORDER BY created_at DESC LIMIT ?",params).fetchall()
    return [dict(row) for row in rows]


def add_evidence(
    *, evidence_id: str | None = None, entity_id: str | None, evidence_type: str,
    title: str, detail: str = "", source: str, source_url: str | None = None,
    observed_at: str | None = None, confidence: float | None = None,
    metadata: dict[str, Any] | None = None,
) -> dict[str, Any]:
    init_intelligence_store()
    if entity_id and not get_entity(entity_id):
        raise ValueError("Evidence entity does not exist.")
    if confidence is not None and not 0 <= float(confidence) <= 1:
        raise ValueError("Confidence must be between 0 and 1.")
    eid=evidence_id or str(uuid.uuid4())
    with core.connection() as conn:
        conn.execute("""
        INSERT OR IGNORE INTO intel_evidence(evidence_id,entity_id,evidence_type,title,detail,source,
          source_url,observed_at,retrieved_at,confidence,metadata_json)
        VALUES(?,?,?,?,?,?,?,?,?,?,?)
        """,(eid,entity_id,str(evidence_type)[:100],str(title)[:500],str(detail)[:4000],
             str(source)[:120],source_url,observed_at,_now(),confidence,_json(metadata or {})))
        conn.commit()
        row=conn.execute("SELECT * FROM intel_evidence WHERE evidence_id=?",(eid,)).fetchone()
        inserted = conn.execute("SELECT changes()").fetchone()[0] > 0
        watched = bool(entity_id and conn.execute("SELECT 1 FROM intel_watchlist WHERE entity_id=?",(entity_id,)).fetchone())
    if inserted and watched:
        create_alert(entity_id=entity_id,alert_type="new_evidence",severity="info",
            title=f"New evidence added: {str(title)[:180]}",
            detail=f"{source}: {str(detail)[:1200]}",
            source=source,source_url=source_url)
    return dict(row) if row else {}


def list_evidence(entity_id: str | None = None, limit: int = 500) -> list[dict[str, Any]]:
    init_intelligence_store()
    params: list[Any]=[]
    where=""
    if entity_id:
        where=" WHERE entity_id=?";params.append(entity_id)
    params.append(max(1,min(int(limit),3000)))
    with core.connection() as conn:
        rows=conn.execute(f"SELECT * FROM intel_evidence{where} ORDER BY retrieved_at DESC LIMIT ?",params).fetchall()
    return [dict(row) for row in rows]


def create_investigation(title: str, objective: str = "") -> dict[str, Any]:
    init_intelligence_store()
    title=str(title).strip()[:240]
    if len(title)<3: raise ValueError("Investigation title must contain at least 3 characters.")
    iid=str(uuid.uuid4()); now=_now()
    with core.connection() as conn:
        conn.execute("INSERT INTO intel_investigations VALUES(?,?,?,?,?,?)",
                     (iid,title,str(objective)[:3000],"open",now,now))
        conn.commit()
    return get_investigation(iid) or {}


def get_investigation(investigation_id: str) -> dict[str, Any] | None:
    init_intelligence_store()
    with core.connection() as conn:
        row=conn.execute("SELECT * FROM intel_investigations WHERE investigation_id=?",(investigation_id,)).fetchone()
    return dict(row) if row else None


def list_investigations(limit: int = 100) -> list[dict[str, Any]]:
    init_intelligence_store()
    with core.connection() as conn:
        rows=conn.execute("SELECT * FROM intel_investigations ORDER BY updated_at DESC LIMIT ?",(max(1,min(int(limit),500)),)).fetchall()
    return [dict(row) for row in rows]


def attach_entity(investigation_id: str, entity_id: str, note: str = "") -> None:
    init_intelligence_store()
    if not get_investigation(investigation_id) or not get_entity(entity_id):
        raise ValueError("Investigation and entity must both exist.")
    with core.connection() as conn:
        conn.execute("INSERT OR IGNORE INTO intel_investigation_entities VALUES(?,?,?,?)",
                     (investigation_id,entity_id,_now(),str(note)[:1000]))
        conn.execute("UPDATE intel_investigations SET updated_at=? WHERE investigation_id=?",
                     (_now(),investigation_id))
        conn.commit()


def investigation_entities(investigation_id: str) -> list[dict[str, Any]]:
    init_intelligence_store()
    with core.connection() as conn:
        rows=conn.execute("""SELECT e.*,ie.added_at,ie.note FROM intel_investigation_entities ie
          JOIN intel_entities e ON e.entity_id=ie.entity_id WHERE ie.investigation_id=?
          ORDER BY ie.added_at DESC""",(investigation_id,)).fetchall()
    return [_entity(row) | {"added_at":row["added_at"],"note":row["note"]} for row in rows]


def watch_entity(entity_id: str, priority: str = "normal", note: str = "") -> None:
    init_intelligence_store()
    if not get_entity(entity_id):
        raise ValueError("Entity does not exist.")
    if priority not in {"low","normal","high","critical"}:
        raise ValueError("Unsupported watch priority.")
    with core.connection() as conn:
        conn.execute("""INSERT INTO intel_watchlist(entity_id,priority,note,added_at) VALUES(?,?,?,?)
          ON CONFLICT(entity_id) DO UPDATE SET priority=excluded.priority,note=excluded.note""",
          (entity_id,priority,str(note)[:1000],_now()))
        conn.commit()


def unwatch_entity(entity_id: str) -> None:
    init_intelligence_store()
    with core.connection() as conn:
        conn.execute("DELETE FROM intel_watchlist WHERE entity_id=?",(entity_id,))
        conn.commit()


def list_watchlist() -> list[dict[str, Any]]:
    init_intelligence_store()
    with core.connection() as conn:
        rows=conn.execute("""SELECT w.*,e.name,e.entity_type,e.status AS entity_status
          FROM intel_watchlist w JOIN intel_entities e ON e.entity_id=w.entity_id
          ORDER BY CASE w.priority WHEN 'critical' THEN 0 WHEN 'high' THEN 1 WHEN 'normal' THEN 2 ELSE 3 END,w.added_at DESC""").fetchall()
    return [dict(row) for row in rows]


def create_alert(*, entity_id: str | None, alert_type: str, severity: str,
                 title: str, detail: str = "", source: str = "RED EYE",
                 source_url: str | None = None) -> dict[str, Any]:
    init_intelligence_store()
    if entity_id and not get_entity(entity_id):
        raise ValueError("Alert entity does not exist.")
    if severity not in {"info","low","medium","high","critical"}:
        raise ValueError("Unsupported alert severity.")
    aid=str(uuid.uuid4()); now=_now()
    with core.connection() as conn:
        conn.execute("INSERT INTO intel_alerts VALUES(?,?,?,?,?,?,?,?,?,?,?)",
          (aid,entity_id,str(alert_type)[:100],severity,str(title)[:500],str(detail)[:3000],
           str(source)[:120],source_url,"open",now,now))
        conn.commit()
        row=conn.execute("SELECT * FROM intel_alerts WHERE alert_id=?",(aid,)).fetchone()
    return dict(row)


def list_alerts(status: str | None = None, limit: int = 500) -> list[dict[str, Any]]:
    init_intelligence_store()
    params: list[Any]=[]
    where=""
    if status and status!="All":
        where=" WHERE status=?";params.append(status)
    params.append(max(1,min(int(limit),2000)))
    with core.connection() as conn:
        rows=conn.execute(f"SELECT * FROM intel_alerts{where} ORDER BY created_at DESC LIMIT ?",params).fetchall()
    return [dict(row) for row in rows]


def update_alert_status(alert_id: str, status: str) -> None:
    init_intelligence_store()
    if status not in {"open","acknowledged","resolved"}:
        raise ValueError("Unsupported alert status.")
    with core.connection() as conn:
        conn.execute("UPDATE intel_alerts SET status=?,updated_at=? WHERE alert_id=?",
                     (status,_now(),alert_id))
        conn.commit()


def investigation_report(investigation_id: str) -> str:
    case=get_investigation(investigation_id)
    if not case: raise ValueError("Investigation does not exist.")
    entities=investigation_entities(investigation_id)
    lines=[f"# {case['title']}","",f"**Status:** {case['status']}  ",
           f"**Created:** {case['created_at']}  ",f"**Updated:** {case['updated_at']}","","## Objective",
           case.get("objective") or "No objective recorded.","","## Entities"]
    if not entities: lines.append("No entities attached.")
    for entity in entities:
        lines += [f"### {entity['name']}",f"- Type: {entity['entity_type']}",
                  f"- ID: {entity['entity_id']}",f"- Status: {entity['status']}",
                  f"- Source: {entity['source']}",f"- Source URL: {entity.get('source_url') or 'Not supplied'}",
                  f"- Analyst note: {entity.get('note') or 'None'}"]
        attrs=entity.get("attributes") or {}
        if attrs: lines += ["- Attributes:", chr(96)*3+"json",json.dumps(attrs,ensure_ascii=False,indent=2,default=str),chr(96)*3]
        lines.append("")
    ids={e["entity_id"] for e in entities}
    rels=[r for r in list_relationships(limit=5000)
          if r["from_entity_id"] in ids or r["to_entity_id"] in ids]
    lines += ["## Relationships"]
    if not rels: lines.append("No recorded relationships.")
    for rel in rels:
        lines.append(f"- {rel['from_entity_id']} -- {rel['relationship_type']} --> {rel['to_entity_id']}; status: {rel['relationship_status']}; confidence: {rel['confidence']}; source: {rel['source']}; URL: {rel['source_url'] or 'Not supplied'}; note: {rel['description'] or 'None'}")
    lines += ["","## Evidence"]
    evidence=[]
    for eid in ids: evidence.extend(list_evidence(eid,limit=500))
    if not evidence: lines.append("No entity-specific evidence attached.")
    for item in evidence:
        lines.append(f"- {item['title']} -- {item['source']}; observed: {item['observed_at'] or 'Unknown'}; retrieved: {item['retrieved_at']}; confidence: {item['confidence']}; URL: {item['source_url'] or 'Not supplied'}. {item['detail'] or ''}")
    assessments=list_assessments(investigation_id=investigation_id,limit=50)
    lines += ["","## AI assessments"]
    if not assessments: lines.append("No AI assessments saved for this investigation.")
    for assessment in assessments:
        lines += ["### " + str(assessment["created_at"]) + " · " + str(assessment["model"]),
                  "The following is a model-generated analysis of the cited records, not an independently verified source fact.",
                  assessment["content"],""]
    lines += ["## Limitations","This report contains recorded source observations and analyst-entered relationships, plus separately labelled model assessments where available. It is not an automated verification of claims. Missing data is not evidence of absence; inferred and disputed relationships retain their stated status."]
    return "\n".join(lines)


def entity_brief(entity_id: str) -> dict[str, Any]:
    """Produce a deterministic evidence-coverage brief; it does not infer unobserved facts."""
    entity=get_entity(entity_id)
    if not entity: raise ValueError("Entity does not exist.")
    rels=list_relationships(entity_id,limit=500)
    evidence=list_evidence(entity_id,limit=500)
    sources=sorted({item["source"] for item in evidence if item.get("source")})
    observed=sum(1 for rel in rels if rel["relationship_status"]=="observed")
    confirmed=sum(1 for rel in rels if rel["relationship_status"]=="analyst_confirmed")
    inferred=sum(1 for rel in rels if rel["relationship_status"]=="inferred")
    disputed=sum(1 for rel in rels if rel["relationship_status"]=="disputed")
    gaps=[]
    if entity.get("latitude") is None or entity.get("longitude") is None: gaps.append("No source-backed coordinates are recorded.")
    if not evidence: gaps.append("No entity-specific evidence has been attached.")
    if not rels: gaps.append("No relationships have been recorded; ownership, operator and supply-chain links remain unknown.")
    if not entity.get("country"): gaps.append("Country is not normalized in the current source record.")
    if entity["entity_type"]=="vessel" and not (entity.get("attributes") or {}).get("imo"):
        gaps.append("IMO identifier is not present in the received AIS static data.")
    if entity["entity_type"]=="vessel" and not (entity.get("attributes") or {}).get("destination_reported"):
        gaps.append("No destination is reported in the latest indexed AIS fields.")
    coverage="low" if len(evidence)<2 or len(sources)<2 else ("moderate" if len(evidence)<8 or len(sources)<3 else "broader")
    return {
        "entity":entity,"evidence_count":len(evidence),"source_count":len(sources),"sources":sources,
        "relationship_count":len(rels),"observed_relationships":observed,
        "analyst_confirmed_relationships":confirmed,"inferred_relationships":inferred,
        "disputed_relationships":disputed,"evidence_coverage":coverage,"gaps":gaps,
        "generated_at":_now(),
        "disclaimer":"This is a deterministic inventory of recorded evidence and missing fields, not an AI prediction, independent verification or proof that unrecorded facts do not exist."
    }



def entity_dossier(entity_id: str) -> dict[str, Any]:
    entity=get_entity(entity_id)
    if not entity: raise ValueError("Entity does not exist.")
    rels=list_relationships(entity_id,limit=250)
    evidence=list_evidence(entity_id,limit=250)
    related_ids={rel["from_entity_id"] for rel in rels}|{rel["to_entity_id"] for rel in rels}
    related=[get_entity(eid) for eid in related_ids if eid!=entity_id]
    return {"entity":entity,"relationships":rels,"related_entities":[e for e in related if e],
            "evidence":evidence,"evidence_brief":entity_brief(entity_id)}


def save_assessment(*, content: str, model: str, entity_id: str | None = None,
                    investigation_id: str | None = None, response_id: str | None = None,
                    evidence_ids: list[str] | None = None) -> dict[str, Any]:
    init_intelligence_store()
    if not entity_id and not investigation_id:
        raise ValueError("Attach an assessment to an entity or investigation.")
    if entity_id and not get_entity(entity_id): raise ValueError("Assessment entity does not exist.")
    if investigation_id and not get_investigation(investigation_id): raise ValueError("Investigation does not exist.")
    aid=str(uuid.uuid4()); now=_now()
    with core.connection() as conn:
        conn.execute("INSERT INTO intel_assessments VALUES(?,?,?,?,?,?,?,?)",
            (aid,entity_id,investigation_id,str(model)[:120],response_id,str(content)[:30000],
             _json(evidence_ids or []),now))
        conn.commit()
        row=conn.execute("SELECT * FROM intel_assessments WHERE assessment_id=?",(aid,)).fetchone()
    return dict(row)


def list_assessments(*, entity_id: str | None = None, investigation_id: str | None = None,
                     limit: int = 50) -> list[dict[str, Any]]:
    init_intelligence_store()
    clauses=[];params: list[Any]=[]
    if entity_id: clauses.append("entity_id=?");params.append(entity_id)
    if investigation_id: clauses.append("investigation_id=?");params.append(investigation_id)
    where=" WHERE "+" AND ".join(clauses) if clauses else ""
    params.append(max(1,min(int(limit),200)))
    with core.connection() as conn:
        rows=conn.execute(f"SELECT * FROM intel_assessments{where} ORDER BY created_at DESC LIMIT ?",params).fetchall()
    output=[]
    for row in rows:
        item=dict(row)
        try: item["evidence_ids"]=json.loads(item.pop("evidence_ids_json") or "[]")
        except ValueError: item["evidence_ids"]=[]
        output.append(item)
    return output
