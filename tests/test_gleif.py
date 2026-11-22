from red_eye import gleif


def record(lei,name,country="US"):
    return {"type":"lei-records","id":lei,"attributes":{"lei":lei,
        "entity":{"legalName":{"name":name},"legalAddress":{"country":country},
                  "status":"ACTIVE","category":"GENERAL"},
        "registration":{"status":"ISSUED","lastUpdateDate":"2026-10-01"}}}


class Response:
    def __init__(self,payload,status=200):
        self.payload=payload;self.status_code=status
    def raise_for_status(self):
        if self.status_code>=400:
            import requests
            raise requests.HTTPError(response=self)
    def json(self):
        return self.payload


def test_gleif_company_search_normalizes_records():
    calls=[]
    class HTTP:
        @staticmethod
        def get(url,params,headers,timeout):
            calls.append((url,params))
            return Response({"meta":{"goldenCopy":{"publishDate":"2026-10-01"},
                "pagination":{"total":1}},"data":[record("5493001KJTIIGC8Y1R12","Energy Holdings","GB")]})
    result=gleif.search_companies("Energy Holdings",http=HTTP)
    assert result["count"]==1
    assert result["records"][0]["lei"]=="5493001KJTIIGC8Y1R12"
    assert result["records"][0]["country"]=="GB"
    assert calls[0][1]["filter[entity.legalName]"]=="Energy Holdings"


def test_gleif_ownership_links_distinguish_parent_and_children():
    lei="5493001KJTIIGC8Y1R12"
    class HTTP:
        @staticmethod
        def get(url,headers,params=None,timeout=None):
            if url.endswith("/direct-parent"):
                return Response({"data":record("549300PARENT000000001","Parent Co","GB")})
            if url.endswith("/ultimate-parent"):
                return Response({"data":record("549300ULTIMATE00001","Ultimate Co","GB")})
            if url.endswith("/direct-children"):
                return Response({"data":[record("549300CHILD00000001","Child Co","GB")]})
            return Response({},404)
    result=gleif.ownership_links(lei,http=HTTP)
    assert [item["relationship_type"] for item in result["links"]]==[
        "direct-parent","ultimate-parent","direct-children"]
    assert result["links"][0]["name"]=="Parent Co"


def test_gleif_search_validates_query():
    import pytest
    with pytest.raises(ValueError):
        gleif.search_companies("x",http=object())



def test_gleif_missing_parent_is_reported_as_unavailable_not_no_parent():
    lei="5493001KJTIIGC8Y1R12"
    class HTTP:
        @staticmethod
        def get(url,headers,params=None,timeout=None):
            if url.endswith("/direct-parent"):
                return Response({},404)
            if url.endswith("/ultimate-parent"):
                return Response({},404)
            if url.endswith("/direct-children"):
                return Response({"data":[]})
            return Response({},404)
    result=gleif.ownership_links(lei,http=HTTP)
    assert len(result["unavailable"])==3
    assert "No record returned" in result["unavailable"][0]["reason"]
