"""
test_resume_flow.py
===================
Unit tests for the Session Resume-in-Place flow:
  1. Reconnect 1 & 2 return `is_resumed: True` with timer freezing & warning messages.
  2. 3rd reconnect attempt is rejected (HTTP 403 Forbidden) and auto-finalized with
     HARD_STOP_RECONNECT_CAP_EXCEEDED flag.
  3. Second device connection while first is active returns 409 Conflict.
  4. Grace window expiration (> 3 min disconnect) auto-finalizes session with 403 Forbidden.
"""

import datetime
import pytest
from config import interview_sessions, sessions_lock
from services.interview_session.session_factory import create_session
from services.anti_cheating import (
    process_reconnect_attempt,
    find_active_session_for_candidate,
)
from app import app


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


def test_first_and_second_reconnect_succeed():
    resume_id = "Test_Candidate_UUID_123"
    state = create_session(resume="Resume text", jd="JD text", candidate_name="Test Candidate")
    state["resume_id"] = resume_id
    state["active_connection_id"] = "conn_111"
    
    with sessions_lock:
        interview_sessions["sid_1"] = state

    # Simulate candidate disconnect for 10 seconds
    stale_time = datetime.datetime.now() - datetime.timedelta(seconds=10)
    state["last_active_timestamp"] = stale_time

    # Attempt Reconnect 1 from same connection or after ping timeout
    res_type, payload, status = process_reconnect_attempt(resume_id, incoming_connection_id="conn_111")
    
    assert res_type == "RESUMED"
    assert status == 200
    assert payload["is_resumed"] is True
    assert payload["reconnect_count"] == 1
    assert payload["remaining_free"] == 1
    assert "Continuation 1 of 2" in payload["reconnect_warning"]

    # Simulate another disconnect for 5 seconds
    state["last_active_timestamp"] = datetime.datetime.now() - datetime.timedelta(seconds=5)

    # Attempt Reconnect 2
    res_type, payload, status = process_reconnect_attempt(resume_id, incoming_connection_id="conn_111")

    assert res_type == "RESUMED"
    assert status == 200
    assert payload["is_resumed"] is True
    assert payload["reconnect_count"] == 2
    assert payload["remaining_free"] == 0
    assert "Continuation 2 of 2" in payload["reconnect_warning"]
    assert "final permitted session resumption" in payload["reconnect_warning"]


def test_third_reconnect_triggers_hard_stop():
    resume_id = "Test_Candidate_UUID_456"
    state = create_session(resume="Resume text", jd="JD text", candidate_name="Test Candidate")
    state["resume_id"] = resume_id
    state["reconnect_count"] = 2  # Already used 2 free reconnects
    
    with sessions_lock:
        interview_sessions["sid_2"] = state

    # Simulate disconnect
    state["last_active_timestamp"] = datetime.datetime.now() - datetime.timedelta(seconds=10)

    eval_triggered = []
    def mock_eval(rid):
        eval_triggered.append(rid)

    # Attempt Reconnect 3 (Hard Stop)
    res_type, payload, status = process_reconnect_attempt(
        resume_id,
        incoming_connection_id="conn_222",
        on_eval_trigger=mock_eval
    )

    assert res_type == "CAP_EXCEEDED"
    assert status == 403
    assert payload["reconnect_cap_exceeded"] is True
    assert payload["reconnect_count"] == 3
    assert state["active"] is False
    assert "HARD_STOP_RECONNECT_CAP_EXCEEDED" in state["flags"]
    assert eval_triggered == [resume_id]


def test_second_device_conflict_blocked():
    resume_id = "Test_Candidate_UUID_789"
    state = create_session(resume="Resume text", jd="JD text", candidate_name="Test Candidate")
    state["resume_id"] = resume_id
    state["active_connection_id"] = "conn_original"
    state["last_active_timestamp"] = datetime.datetime.now()  # Live pinging

    with sessions_lock:
        interview_sessions["sid_3"] = state

    # Attempt connection from second device (different connection_id)
    res_type, payload, status = process_reconnect_attempt(
        resume_id,
        incoming_connection_id="conn_second_device"
    )

    assert res_type == "CONFLICT"
    assert status == 409
    assert payload["conflict"] is True
    assert "already open on another device" in payload["error"]


def test_grace_window_expired_auto_finalizes():
    resume_id = "Test_Candidate_UUID_Expired"
    state = create_session(resume="Resume text", jd="JD text", candidate_name="Test Candidate")
    state["resume_id"] = resume_id
    
    # 4 minutes ago (> 3 minutes grace window)
    state["last_active_timestamp"] = datetime.datetime.now() - datetime.timedelta(minutes=4)

    with sessions_lock:
        interview_sessions["sid_expired"] = state

    eval_triggered = []
    def mock_eval(rid):
        eval_triggered.append(rid)

    res_type, payload, status = process_reconnect_attempt(
        resume_id,
        incoming_connection_id="conn_new",
        on_eval_trigger=mock_eval
    )

    assert res_type == "GRACE_EXPIRED"
    assert status == 403
    assert payload["grace_expired"] is True
    assert state["active"] is False
    assert "HARD_STOP_GRACE_EXPIRED" in state["flags"]
    assert eval_triggered == [resume_id]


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

    result_type, _payload, status = process_reconnect_attempt(
        resume_id, incoming_connection_id="conn_other"
    )
    assert result_type == "RESUMED"
    assert status == 200

