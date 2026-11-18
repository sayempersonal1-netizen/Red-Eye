from streamlit.testing.v1 import AppTest


def test_app_starts_in_standby_without_provider_requests():
    app = AppTest.from_file("app.py", default_timeout=20).run()
    assert not app.exception
    assert any("Oil intelligence" in title.value for title in app.title)
    assert any("GO LIVE" in button.label for button in app.button)
