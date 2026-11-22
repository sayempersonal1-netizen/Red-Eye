from pathlib import Path

from streamlit.testing.v1 import AppTest

from red_eye import assets, core, research, planet, gleif


def test_app_starts_in_standby_without_provider_requests(monkeypatch):
    calls = []
    monkeypatch.setattr(core.HTTP, "get", lambda *args, **kwargs: calls.append(args))
    monkeypatch.setattr(assets.requests, "get", lambda *args, **kwargs: calls.append(args))
    monkeypatch.setattr(assets.requests, "post", lambda *args, **kwargs: calls.append(args))
    monkeypatch.setattr(research.HTTP, "get", lambda *args, **kwargs: calls.append(args))
    monkeypatch.setattr(research.HTTP, "post", lambda *args, **kwargs: calls.append(args))
    monkeypatch.setattr(planet.requests, "get", lambda *args, **kwargs: calls.append(args))
    monkeypatch.setattr(planet.requests, "post", lambda *args, **kwargs: calls.append(args))
    monkeypatch.setattr(gleif.requests, "get", lambda *args, **kwargs: calls.append(args))
    app = AppTest.from_file(Path(__file__).resolve().parents[1] / "app.py", default_timeout=20).run()
    assert not app.exception
    assert calls == []
    assert any("GO LIVE" in button.label for button in app.button)
