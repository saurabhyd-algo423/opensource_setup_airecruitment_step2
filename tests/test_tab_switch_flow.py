"""
test_tab_switch_flow.py
=======================
Unit and route tests for the Anti-Cheating & Integrity tab switch detection flow:
  1. Violation 1 & 2 return 200 WARNING, session stays active, flags appended.
  2. Violation 3 returns 403 CAP_EXCEEDED, session deactivated, eval triggered.
  3. Nonexistent session returns 404 SESSION_NOT_FOUND.
  4. Independent counters: reconnects and tab switches do not overwrite each other.
  5. HTTP endpoint POST /api/reportViolation.
"""

import pytest
from config import interview_sessions, sessions_lock, TAB_SWITCH_CAP
from services.interview_session.session_factory import create_session
from services.anti_cheating import (
    process_tab_switch_violation,
    process_reconnect_attempt,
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
    with app.test_client() as client:
        yield client


def test_tab_switch_warnings_and_hard_stop():
    resume_id = "Test_Candidate_Integrity_1"
    state = create_session(resume="Resume text", jd="JD text", candidate_name="Test Candidate")
    state["resume_id"] = resume_id

    with sessions_lock:
        interview_sessions["sid_integrity_1"] = state

    # Violation 1
    res_type, payload, status = process_tab_switch_violation(resume_id=resume_id)
    assert res_type == "WARNING"
    assert status == 200
    assert payload["violation_count"] == 1
    assert payload["cap"] == TAB_SWITCH_CAP
    assert payload["remaining_violations"] == 2
    assert state["active"] is True
    assert "TAB_SWITCH_WARNING_1" in state["flags"]
    assert state["tab_switch_count"] == 1
    assert len(state["tab_switch_history"]) == 1

    # Violation 2
    res_type, payload, status = process_tab_switch_violation(resume_id=resume_id)
    assert res_type == "WARNING"
    assert status == 200
    assert payload["violation_count"] == 2
    assert payload["remaining_violations"] == 1
    assert state["active"] is True
    assert "TAB_SWITCH_WARNING_2" in state["flags"]
    assert state["tab_switch_count"] == 2
    assert len(state["tab_switch_history"]) == 2

    # Violation 3 (Hard Stop)
    eval_triggered = []
    def mock_eval(rid):
        eval_triggered.append(rid)

    res_type, payload, status = process_tab_switch_violation(
        resume_id=resume_id,
        on_eval_trigger=mock_eval,
    )
    assert res_type == "CAP_EXCEEDED"
    assert status == 403
    assert payload["violation_count"] == 3
    assert payload["tab_switch_cap_exceeded"] is True
    assert state["active"] is False
    assert state["terminal_reason"] == "tab_switch_cap_exceeded"
    assert "HARD_STOP_TAB_SWITCH_CAP_EXCEEDED" in state["flags"]
    assert eval_triggered == [resume_id]


def test_tab_switch_session_not_found():
    res_type, payload, status = process_tab_switch_violation(resume_id="Nonexistent_Resume")
    assert res_type == "SESSION_NOT_FOUND"
    assert status == 404
    assert payload["result_type"] == "SESSION_NOT_FOUND"


def test_independent_counters_reconnect_and_tab_switch():
    resume_id = "Test_Candidate_Independent_Counters"
    state = create_session(resume="Resume text", jd="JD text", candidate_name="Test Candidate")
    state["resume_id"] = resume_id
    state["active_connection_id"] = "conn_main"

    with sessions_lock:
        interview_sessions["sid_independent"] = state

    # Trigger 1 reconnect
    process_reconnect_attempt(resume_id=resume_id, incoming_connection_id="conn_main")
    # Trigger 1 tab switch
    process_tab_switch_violation(resume_id=resume_id)

    # Trigger second of each
    process_reconnect_attempt(resume_id=resume_id, incoming_connection_id="conn_main")
    process_tab_switch_violation(resume_id=resume_id)

    assert state["reconnect_count"] == 2
    assert state["tab_switch_count"] == 2
    assert state["active"] is True
    assert "TAB_SWITCH_WARNING_1" in state["flags"]
    assert "TAB_SWITCH_WARNING_2" in state["flags"]


def test_api_report_violation_endpoint(client):
    resume_id = "Test_Candidate_Route_Report"
    state = create_session(resume="Resume text", jd="JD text", candidate_name="Test Candidate")
    state["resume_id"] = resume_id

    with sessions_lock:
        interview_sessions["sid_route_report"] = state

    # Test missing payload
    resp = client.post("/api/reportViolation", json={})
    assert resp.status_code == 400

    # Test tab_switch violation 1 via endpoint
    resp = client.post("/api/reportViolation", json={
        "resume_id": resume_id,
        "session_id": "sid_route_report",
        "violation_type": "tab_switch",
    })
    assert resp.status_code == 200
    data = resp.get_json()
    assert data["result_type"] == "WARNING"
    assert data["violation_count"] == 1


def test_unified_integrity_log(client):
    resume_id = "Test_Candidate_Unified_Log"
    state = create_session(resume="Resume text", jd="JD text", candidate_name="Test Candidate")
    state["resume_id"] = resume_id
    state["active_connection_id"] = "conn_1"

    with sessions_lock:
        interview_sessions["sid_unified"] = state

    # 1. Trigger tab switch
    process_tab_switch_violation(resume_id=resume_id)

    # 2. Trigger camera integrity flag via endpoint
    resp = client.post("/api/integrityFlag", json={
        "session_id": "sid_unified",
        "flag_type": "no_face",
        "duration_ms": 5000,
    })
    assert resp.status_code == 200

    # 3. Trigger reconnect
    process_reconnect_attempt(resume_id=resume_id, incoming_connection_id="conn_1")

    # Assert unified chronological integrity_log has all 3 events
    log = state.get("integrity_log", [])
    assert len(log) == 3
    assert log[0]["type"] == "tab_switch"
    assert log[0]["violation_number"] == 1
    assert log[1]["type"] == "camera_no_face"
    assert log[1]["duration_ms"] == 5000
    assert log[2]["type"] == "reconnect"
    assert log[2]["reconnect_number"] == 1


def test_lockdown_grace_expired_and_candidate_exit(client):
    resume_id = "Test_Candidate_Grace_And_Exit"
    state = create_session(resume="Resume text", jd="JD text", candidate_name="Test Candidate")
    state["resume_id"] = resume_id

    with sessions_lock:
        interview_sessions["sid_grace_exit"] = state

    # Test candidate exit
    resp_exit = client.post("/api/reportViolation", json={
        "session_id": "sid_grace_exit",
        "resume_id": resume_id,
        "violation_type": "candidate_exit",
    })
    assert resp_exit.status_code == 200
    assert resp_exit.get_json()["result_type"] == "CANDIDATE_EXIT"
    assert state["active"] is False
    assert state["terminal_reason"] == "candidate_exit"
    assert "CANDIDATE_EXITED_LOCKDOWN" in state["flags"]

    # Re-activate to test grace window expired
    state["active"] = True
    resp_grace = client.post("/api/reportViolation", json={
        "session_id": "sid_grace_exit",
        "resume_id": resume_id,
        "violation_type": "grace_window_expired",
    })
    assert resp_grace.status_code == 403
    assert resp_grace.get_json()["result_type"] == "GRACE_EXPIRED"
    assert state["active"] is False
    assert state["terminal_reason"] == "lockdown_grace_expired"
    assert "HARD_STOP_LOCKDOWN_GRACE_EXPIRED" in state["flags"]


