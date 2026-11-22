from red_eye import research


class Response:
    def __init__(self, payload):
        self.payload = payload
    def raise_for_status(self):
        return None
    def json(self):
        return self.payload


def test_gdelt_search_normalizes_articles_and_uses_bounded_limit():
    calls = []
    class HTTP:
        @staticmethod
        def get(url, params, timeout):
            calls.append((url,params,timeout))
            return Response({"articles":[
                {"title":"Oil terminal update","url":"https://news.example/story","domain":"news.example",
                 "language":"English","sourcecountry":"United States","seendate":"20261122090000"}
            ]})
    result = research.search_global_news("oil terminal",timespan="7d",limit=5,http=HTTP,enforce_pacing=False)
    assert result["count"] == 1
    assert result["articles"][0]["title"] == "Oil terminal update"
    assert calls[0][1]["maxrecords"] == 5
    assert calls[0][1]["format"] == "json"


def test_gdelt_rejects_empty_or_unsupported_queries():
    import pytest
    with pytest.raises(ValueError):
        research.search_global_news(" ",http=object(),enforce_pacing=False)
    with pytest.raises(ValueError):
        research.search_global_news("oil",timespan="365d",http=object(),enforce_pacing=False)


def test_world_bank_indicator_results_are_attributed():
    class HTTP:
        @staticmethod
        def get(url,params,timeout):
            indicator=url.rsplit("/",1)[-1]
            return Response([{"country":{"value":"Saudi Arabia"}},[
                {"value":12.5,"date":"2024","country":{"value":"Saudi Arabia"}}
            ]])
    result=research.world_bank_country_indicators("SAU",http=HTTP)
    assert result["country"] == "Saudi Arabia"
    assert len(result["results"]) == len(research.WORLD_BANK_INDICATORS)
    assert all(row["source"] == "World Bank Indicators API v2" for row in result["results"])


def test_world_bank_rejects_invalid_country_code():
    import pytest
    with pytest.raises(ValueError):
        research.world_bank_country_indicators("Saudi Arabia",http=object())



def test_operational_weather_normalizes_selected_location():
    class WeatherHTTP:
        @staticmethod
        def get(url,params,timeout):
            assert params["lat"] == 24.0
            assert params["lon"] == 54.0
            assert params["units"] == "metric"
            return Response({"name":"Abu Dhabi","sys":{"country":"AE"},
                "main":{"temp":31,"feels_like":35,"humidity":60,"pressure":1008},
                "wind":{"speed":4.2,"gust":6.0},"weather":[{"description":"clear sky"}],
                "visibility":10000,"dt":1790000000})
    result=research.operational_weather(24,54,"test-key",http=WeatherHTTP)
    assert result["location"] == "Abu Dhabi"
    assert result["temperature_c"] == 31
    assert result["source"] == "OpenWeather Current Weather API"
