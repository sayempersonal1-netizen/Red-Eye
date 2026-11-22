from red_eye import research


class Response:
    def __init__(self,payload=None):
        self.payload=payload or {}
    def raise_for_status(self):
        return None
    def json(self):
        return self.payload


def test_openai_assessment_uses_responses_api_and_does_not_store():
    calls=[]
    class HTTP:
        @staticmethod
        def post(url,headers,json,timeout):
            calls.append((url,headers,json,timeout))
            return Response({"id":"resp-test","model":"gpt-6.2-astra",
                "output_text":"OBSERVED: source record exists. UNKNOWN: ownership."})
    result=research.openai_intelligence_assessment('{"entity":"Refinery X","evidence":[]}',
        "test-key",http=HTTP)
    assert result["text"].startswith("OBSERVED")
    assert calls[0][0]=="https://api.openai.com/v1/responses"
    assert calls[0][1]["Authorization"]=="Bearer test-key"
    assert calls[0][2]["store"] is False
    assert calls[0][2]["model"]=="gpt-6.2-astra"


def test_openai_assessment_rejects_empty_or_oversized_prompt():
    import pytest
    with pytest.raises(ValueError):
        research.openai_intelligence_assessment("", "key",http=object())
    with pytest.raises(ValueError):
        research.openai_intelligence_assessment("x"*30001, "key",http=object())
