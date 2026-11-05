"""Tests for non-terminal proctoring event reporting."""

import pytest

from app import app
from config import interview_sessions, sessions_lock
from services.anti_cheating import (
    process_reconnect_attempt,
    record_integrity_flag,
    record_proctoring_event,
)
from services.interview_session.session_factory import create_session


@pytest.fixture(autouse=True)
def clean_sessions():
    with sessions_lock:
        interview_sessions.clear()
    yield
    with sessions_lock:
        interview_sessions.clear()


@pytest.fixture
def client():
    app.config["TESTING"] = True
    with app.test_client() as test_client:
        yield test_client


def test_tab_and_fullscreen_events_are_non_terminal():
    resume_id = "Test_Candidate_Integrity_1"
    state = create_session(resume="Resume text", jd="JD text", candidate_name="Test Candidate")
    state["resume_id"] = resume_id
    with sessions_lock:
        interview_sessions["sid_integrity_1"] = state

    for event_type in ("tab_switch", "fullscreen_exit", "page_refresh"):
        result, payload, status = record_proctoring_event(
            event_type=event_type,
            resume_id=resume_id,
        )
        assert result == "RECORDED"
        assert payload["event_type"] == event_type
        assert status == 200

    assert state["active"] is True
    assert "terminal_reason" not in state
    assert "tab_switch_count" not in state
    assert "tab_switch_history" not in state
    assert [event["type"] for event in state["integrity_log"]] == [
        "tab_switch",
        "fullscreen_exit",
        "page_refresh",
    ]


def test_missing_session_and_unknown_event():
    result, payload, status = record_proctoring_event(
        event_type="tab_switch",
        resume_id="Nonexistent_Resume",
    )
    assert result == "SESSION_NOT_FOUND"
    assert status == 404
    assert payload["result_type"] == "SESSION_NOT_FOUND"

    result, payload, status = record_proctoring_event(
        event_type="grace_window_expired",
        resume_id="Nonexistent_Resume",
    )
    assert result == "UNKNOWN_EVENT"
    assert status == 400
    assert "Unknown proctoring event" in payload["error"]


def test_api_report_integrity_events(client):
    resume_id = "Test_Candidate_Route_Report"
    state = create_session(resume="Resume text", jd="JD text", candidate_name="Test Candidate")
    state["resume_id"] = resume_id
    with sessions_lock:
        interview_sessions["sid_route_report"] = state

    assert client.post("/api/reportViolation", json={}).status_code == 400

    response = client.post("/api/reportViolation", json={
        "session_id": "sid_route_report",
        "event_type": "page_refresh",
    })
    assert response.status_code == 200
    assert response.get_json()["result_type"] == "RECORDED"
    assert state["active"] is True
    assert state["integrity_log"][-1]["type"] == "page_refresh"


def test_unified_integrity_log_includes_proctoring_camera_and_reconnect(client):
    resume_id = "Test_Candidate_Unified_Log"
    state = create_session(resume="Resume text", jd="JD text", candidate_name="Test Candidate")
    state["resume_id"] = resume_id
    state["active_connection_id"] = "conn_1"
    with sessions_lock:
        interview_sessions["sid_unified"] = state

    record_proctoring_event("tab_switch", resume_id=resume_id)
    record_integrity_flag(state, "no_face", 5000)
    process_reconnect_attempt(resume_id=resume_id, incoming_connection_id="conn_1")

    log = state["integrity_log"]
    assert [event["type"] for event in log] == [
        "tab_switch",
        "camera_no_face",
        "reconnect",
    ]
    assert log[1]["duration_ms"] == 5000
    assert state["active"] is True


def test_camera_condition_start_and_end_is_recorded_once_across_other_events(client):
    resume_id = "Test_Candidate_Camera_Interval"
    state = create_session(resume="Resume text", jd="JD text", candidate_name="Test Candidate")
    state["resume_id"] = resume_id
    with sessions_lock:
        interview_sessions["sid_camera_interval"] = state

    start_payload = {
        "session_id": "sid_camera_interval",
        "flag_type": "no_face",
        "duration_ms": 5000,
        "active": True,
    }
    assert client.post("/api/integrityFlag", json=start_payload).status_code == 200
    record_proctoring_event("tab_switch", resume_id=resume_id)
    assert client.post("/api/integrityFlag", json=start_payload).status_code == 200
    record_proctoring_event("page_refresh", resume_id=resume_id)
    assert client.post("/api/integrityFlag", json={
        **start_payload,
        "duration_ms": 0,
        "active": False,
    }).status_code == 200

    camera_events = [
        event for event in state["integrity_log"]
        if event["type"] == "camera_no_face"
    ]
    assert len(camera_events) == 1
    assert camera_events[0]["interval"] is True
    assert camera_events[0]["end_timestamp"]
    assert "no_face" not in state["_active_integrity_flags"]
