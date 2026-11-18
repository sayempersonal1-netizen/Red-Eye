from datetime import timedelta

from red_eye import core


def test_session_is_exactly_one_hour(tmp_path, monkeypatch):
    monkeypatch.setattr(core, "DB_PATH", tmp_path / "red-eye-test.sqlite3")
    core.init_db()
    session = core.start_session()
    start = core.parse_time(session["started_at"])
    end = core.parse_time(session["ends_at"])
    assert end - start == timedelta(seconds=3600)
    assert session["status"] == "active"
    assert session["completed_cycles"] == 0
    assert session["next_cycle"] == 1


def test_session_progress_counts_down(tmp_path, monkeypatch):
    monkeypatch.setattr(core, "DB_PATH", tmp_path / "red-eye-test.sqlite3")
    core.init_db()
    session = core.start_session()
    progress = core.session_progress(session)
    assert progress["active"] is True
    assert progress["remaining"] <= 3600
    assert progress["remaining"] > 0


def test_no_live_observations_before_collection(tmp_path, monkeypatch):
    monkeypatch.setattr(core, "DB_PATH", tmp_path / "red-eye-test.sqlite3")
    core.init_db()
    session = core.start_session()
    assert core.observations(session_id=session["id"]) == []
    assert core.thermal_detections(session_id=session["id"]) == []


def test_expired_session_is_completed(tmp_path, monkeypatch):
    monkeypatch.setattr(core, "DB_PATH", tmp_path / "red-eye-test.sqlite3")
    core.init_db()
    session = core.start_session()
    old_end = core.iso(core.now_utc() - timedelta(seconds=1))
    with core.db() as conn:
        conn.execute("UPDATE live_sessions SET ends_at=? WHERE id=?", (old_end, session["id"]))
        conn.commit()
    expired = core.get_active_session()
    core.stop_expired_session(expired)
    assert core.get_active_session() is None
    assert core.get_latest_session()["status"] == "completed"
