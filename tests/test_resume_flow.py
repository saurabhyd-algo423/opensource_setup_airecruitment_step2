"""Tests for resuming active sessions without grace periods or reconnect caps."""

import datetime

import pytest

from app import app
from config import interview_sessions, sessions_lock
from services.anti_cheating import process_reconnect_attempt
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


def test_reconnect_resumes_session_and_keeps_timer_position():
    resume_id = "Test_Candidate_UUID_123"
    state = create_session(resume="Resume text", jd="JD text", candidate_name="Test Candidate")
    state["resume_id"] = resume_id
    state["active_connection_id"] = "conn_111"
    with sessions_lock:
        interview_sessions["sid_1"] = state

    state["last_active_timestamp"] = datetime.datetime.now() - datetime.timedelta(seconds=10)
    result, payload, status = process_reconnect_attempt(
        resume_id,
        incoming_connection_id="conn_111",
    )

    assert result == "RESUMED"
    assert status == 200
    assert payload["is_resumed"] is True
    assert payload["reconnect_count"] == 1
    assert payload["reconnect_warning"] == "Your interview has resumed from where you left off."
    assert state["active"] is True
    assert state["integrity_log"][-1]["type"] == "reconnect"


def test_reconnect_has_no_grace_period_or_count_cap():
    resume_id = "Test_Candidate_UUID_Unlimited"
    state = create_session(resume="Resume text", jd="JD text", candidate_name="Test Candidate")
    state["resume_id"] = resume_id
    state["reconnect_count"] = 20
    state["last_active_timestamp"] = datetime.datetime.now() - datetime.timedelta(hours=4)
    with sessions_lock:
        interview_sessions["sid_unlimited"] = state

    result, payload, status = process_reconnect_attempt(
        resume_id,
        incoming_connection_id="conn_new",
    )

    assert result == "RESUMED"
    assert status == 200
    assert payload["reconnect_count"] == 21
    assert state["active"] is True
    assert "terminal_reason" not in state


def test_second_device_conflict_is_not_an_interview_end():
    resume_id = "Test_Candidate_UUID_789"
    state = create_session(resume="Resume text", jd="JD text", candidate_name="Test Candidate")
    state["resume_id"] = resume_id
    state["active_connection_id"] = "conn_original"
    state["last_active_timestamp"] = datetime.datetime.now()
    with sessions_lock:
        interview_sessions["sid_3"] = state

    result, payload, status = process_reconnect_attempt(
        resume_id,
        incoming_connection_id="conn_second_device",
    )

    assert result == "CONFLICT"
    assert status == 409
    assert payload["conflict"] is True
    assert state["active"] is True
    assert "terminal_reason" not in state


def test_session_status_heartbeat_and_disconnect_release(client):
    resume_id = "Test_Candidate_Heartbeat"
    state = create_session(resume="Resume text", jd="JD text", candidate_name="Test Candidate")
    state["resume_id"] = resume_id
    state["active_connection_id"] = "conn_owner"
    state["last_active_timestamp"] = datetime.datetime.now() - datetime.timedelta(seconds=10)
    with sessions_lock:
        interview_sessions["sid_lock"] = state

    before_heartbeat = state["last_active_timestamp"]
    response = client.get(
        "/api/sessionStatus?session_id=sid_lock&connection_id=conn_owner"
    )
    assert response.status_code == 200
    assert state["last_active_timestamp"] > before_heartbeat

    response = client.post("/api/sessionDisconnect", json={
        "session_id": "sid_lock",
        "connection_id": "conn_other",
    })
    assert response.status_code == 200
    assert state["last_active_timestamp"] > datetime.datetime.now() - datetime.timedelta(seconds=15)

    response = client.post("/api/sessionDisconnect", json={
        "session_id": "sid_lock",
        "connection_id": "conn_owner",
    })
    assert response.status_code == 200
    assert state["last_active_timestamp"] <= datetime.datetime.now() - datetime.timedelta(seconds=15)

    result, _payload, status = process_reconnect_attempt(
        resume_id, incoming_connection_id="conn_other"
    )
    assert result == "RESUMED"
    assert status == 200
