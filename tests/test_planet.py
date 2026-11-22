from red_eye import planet


class Response:
    def __init__(self,payload=None,content=b"",headers=None):
        self.payload=payload or {}
        self.content=content
        self.headers=headers or {}
    def raise_for_status(self):
        return None
    def json(self):
        return self.payload


def test_planet_catalog_search_uses_point_geometry_and_no_activation():
    calls=[]
    class HTTP:
        @staticmethod
        def post(url,params,json,auth,headers,timeout):
            calls.append((url,params,json,auth))
            return Response({"features":[{
                "id":"scene-123","item_type":"PSScene",
                "properties":{"acquired":"2026-11-01T10:00:00Z","cloud_cover":0.12,"gsd":3.0},
                "_links":{"thumbnail":"https://tiles.planet.com/thumb/scene-123","_self":"https://api.planet.com/data/v1/item-types/PSScene/items/scene-123"},
                "_permissions":["assets:download"],"assets":{"visual":{"status":"inactive"}}
            }]})
    result=planet.planet_catalog_search(23.7,90.4,"secret",start_date="2026-10-01",
        end_date="2026-11-01",cloud_cover_max=0.5,http=HTTP)
    assert result["count"]==1
    assert result["features"][0]["id"]=="scene-123"
    assert calls[0][0].endswith("/quick-search")
    assert calls[0][3]==("secret","")
    assert calls[0][2]["filter"]["config"][1]["config"]["coordinates"]==[90.4,23.7]
    assert "activate" not in calls[0][0].lower()
    assert "orders" not in calls[0][0].lower()


def test_planet_search_rejects_invalid_dates_and_hosts():
    import pytest
    with pytest.raises(ValueError):
        planet.planet_catalog_search(0,0,"key",start_date="2026-12-01",end_date="2026-01-01",http=object())
    with pytest.raises(ValueError):
        planet.planet_fetch_preview("https://example.com/image.png","key",http=object())
    with pytest.raises(ValueError):
        planet.planet_fetch_preview("https://evilplanet.com/image.png","key",http=object())


def test_planet_preview_fetches_only_image_content():
    calls=[]
    class HTTP:
        @staticmethod
        def get(url,auth,timeout):
            calls.append((url,auth))
            return Response(content=b"fake-png",headers={"Content-Type":"image/png"})
    image=planet.planet_fetch_preview("https://tiles.planet.com/thumb/1","api-key",http=HTTP)
    assert image==b"fake-png"
    assert calls[0][1]==("api-key","")
