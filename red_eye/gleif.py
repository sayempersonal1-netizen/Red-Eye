from __future__ import annotations

from typing import Any

import requests

BASE_URL="https://api.gleif.org/api/v1"


def _record(item: dict[str, Any], *, relation: str | None = None) -> dict[str, Any]:
    attrs=item.get("attributes") or {}
    entity=attrs.get("entity") or {}
    legal_name=entity.get("legalName") or {}
    if isinstance(legal_name,dict): name=legal_name.get("name")
    else: name=legal_name
    address=entity.get("legalAddress") or {}
    registration=attrs.get("registration") or {}
    lei=attrs.get("lei") or item.get("id")
    return {
        "lei":lei,"name":name or f"LEI {lei}","country":address.get("country") or entity.get("jurisdiction"),
        "legal_address":address,"headquarters_address":entity.get("headquartersAddress") or {},
        "entity_status":entity.get("status"),"entity_category":entity.get("category"),
        "legal_form":entity.get("legalForm") or {},"registration_status":registration.get("status"),
        "initial_registration_date":registration.get("initialRegistrationDate"),
        "last_update_date":registration.get("lastUpdateDate"),
        "next_renewal_date":registration.get("nextRenewalDate"),
        "source":"GLEIF Global LEI Index","source_url":f"{BASE_URL}/lei-records/{lei}" if lei else None,
        "relationship_type":relation,"raw_relationships":item.get("relationships") or {},
    }


def search_companies(query: str, *, limit: int = 10, http: Any = requests) -> dict[str, Any]:
    query=str(query or "").strip()
    if len(query)<2 or len(query)>160: raise ValueError("Enter a company name of 2–160 characters.")
    response=http.get(BASE_URL+"/lei-records",
        params={"filter[entity.legalName]":query,"page[size]":max(1,min(int(limit),25)),"page[number]":1},
        headers={"Accept":"application/vnd.api+json"},timeout=(8,30))
    response.raise_for_status()
    payload=response.json()
    rows=payload.get("data",[])
    if isinstance(rows,dict): rows=[rows]
    if not isinstance(rows,list): raise RuntimeError("GLEIF returned an unexpected LEI record format.")
    records=[_record(row) for row in rows if isinstance(row,dict)]
    return {"query":query,"count":len(records),"total":(payload.get("meta") or {}).get("pagination",{}).get("total"),
            "publish_date":(payload.get("meta") or {}).get("goldenCopy",{}).get("publishDate"),
            "source":"GLEIF Global LEI Index","source_url":BASE_URL+"/lei-records","records":records}


def get_entity(lei: str, *, http: Any = requests) -> dict[str, Any]:
    lei=str(lei or "").strip().upper()
    if len(lei)!=20 or not lei.isalnum(): raise ValueError("Enter a valid 20-character LEI.")
    response=http.get(f"{BASE_URL}/lei-records/{lei}",
        headers={"Accept":"application/vnd.api+json"},timeout=(8,25))
    response.raise_for_status()
    payload=response.json()
    data=payload.get("data")
    if not isinstance(data,dict): raise RuntimeError("GLEIF returned no entity record.")
    return _record(data)


def _related_records(payload: dict[str, Any], relation: str) -> list[dict[str, Any]]:
    data=payload.get("data",[])
    if isinstance(data,dict): data=[data]
    if not isinstance(data,list): return []
    return [_record(item,relation=relation) for item in data if isinstance(item,dict)]


def ownership_links(lei: str, *, http: Any = requests) -> dict[str, Any]:
    """Read published GLEIF direct/ultimate parent and direct-child records where reported."""
    lei=str(lei or "").strip().upper()
    if len(lei)!=20 or not lei.isalnum(): raise ValueError("Enter a valid 20-character LEI.")
    result={"lei":lei,"source":"GLEIF Global LEI Index","links":[],"unavailable":[]}
    for relation in ("direct-parent","ultimate-parent","direct-children"):
        url=f"{BASE_URL}/lei-records/{lei}/{relation}"
        try:
            response=http.get(url,headers={"Accept":"application/vnd.api+json"},
                              params={"page[size]":50} if relation.endswith("children") else None,
                              timeout=(8,25))
            if getattr(response,"status_code",200)==404:
                result["unavailable"].append({"relationship":relation,"reason":"No record returned by GLEIF for this relationship endpoint."})
                continue
            response.raise_for_status()
            records=_related_records(response.json(),relation)
            for record in records:
                record["relationship_url"]=url
            result["links"].extend(records)
            if not records:
                result["unavailable"].append({"relationship":relation,"reason":"No relationship records returned."})
        except requests.HTTPError:
            raise
    return result
