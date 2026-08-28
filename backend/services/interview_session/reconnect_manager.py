"""
reconnect_manager.py
======================
Handles Session Resume-in-Place lifecycle & security validation:
  - Second device / active tab conflict checks (HTTP 409 Conflict)
  - Grace window expiration checks (HTTP 403 Forbidden)
  - Reconnect count tracking & Hard Stop cap enforcement (HTTP 403 Forbidden)
  - Interview timer freezing (adjusts interview_start by disconnect duration)
"""

import datetime
import threading
from config import (
    interview_sessions,
    sessions_lock,
    RECONNECT_GRACE_WINDOW_MINUTES,
    FREE_RECONNECT_CAP,
    CONNECTION_PING_TIMEOUT_SECONDS,
)
from services.interview_session.transcription import auto_save_session


def find_active_session_for_candidate(resume_id: str):
    """
    Finds existing session in `interview_sessions` for `resume_id` where active=True.
    Returns (session_id, state_dict) or (None, None).
    """
    with sessions_lock:
        for sid_key, s in interview_sessions.items():
            if s.get("resume_id") == resume_id and s.get("active", True):
                return sid_key, s
    return None, None


def process_reconnect_attempt(resume_id: str, incoming_connection_id: str = None, on_eval_trigger=None):
    """
    Processes a candidate's attempt to start or resume an interview.

    Returns a tuple: (result_type, payload_or_error_dict, status_code)
      - result_type: "NEW", "RESUMED", "CONFLICT", "GRACE_EXPIRED", "CAP_EXCEEDED"
      - payload_or_error_dict: dict containing JSON response fields
      - status_code: HTTP status integer (200, 403, 409)
    """
    sid, state = find_active_session_for_candidate(resume_id)
    if not state:
        return "NEW", None, 200

    now = datetime.datetime.now()

    # 1. Parse last_active_timestamp
    last_active = state.get("last_active_timestamp", state.get("interview_start"))
    if isinstance(last_active, str):
        try:
            last_active = datetime.datetime.fromisoformat(last_active)
        except Exception:
            last_active = state.get("interview_start")

    elapsed_disconnect = (now - last_active).total_seconds()
    active_conn_id = state.get("active_connection_id")

    # 2. Second Device / Active Tab Conflict Check
    # If connection was active within ping timeout (e.g. 15s) and connection_ids differ
    is_live_connection = (
        active_conn_id is not None
        and incoming_connection_id is not None
        and active_conn_id != incoming_connection_id
        and elapsed_disconnect <= CONNECTION_PING_TIMEOUT_SECONDS
    )

    if is_live_connection:
        print(f"[Reconnect] Sid {sid[:8]} second-device conflict detected (conn {incoming_connection_id} vs {active_conn_id}).")
        return "CONFLICT", {
            "error": "This interview is already open on another device or browser tab. Please close it there first before resuming.",
            "conflict": True
        }, 409

    # 3. Grace Window Expiration Check
    grace_seconds = RECONNECT_GRACE_WINDOW_MINUTES * 60
    if elapsed_disconnect > grace_seconds:
        print(f"[Reconnect] Sid {sid[:8]} grace window expired ({elapsed_disconnect:.0f}s > {grace_seconds}s). Auto-finalising.")
        state["active"] = False
        state["terminal_reason"] = "grace_expired"
        if "HARD_STOP_GRACE_EXPIRED" not in state.get("flags", []):
            state.setdefault("flags", []).append("HARD_STOP_GRACE_EXPIRED")

        auto_save_session(sid, state, save_reason="grace_expired")

        if on_eval_trigger:
            threading.Thread(target=on_eval_trigger, args=(resume_id,), daemon=True).start()

        return "GRACE_EXPIRED", {
            "error": f"Your session grace window ({RECONNECT_GRACE_WINDOW_MINUTES} minutes) has expired. This interview has been concluded and submitted to HR for evaluation.",
            "grace_expired": True
        }, 403

    # 4. Increment Reconnect Count
    new_rcount = state.get("reconnect_count", 0) + 1
    state["reconnect_count"] = new_rcount
    state.setdefault("reconnect_history", []).append({
        "timestamp": now.isoformat(),
        "disconnect_duration_seconds": round(elapsed_disconnect, 1)
    })

    # 5. Check Free Reconnect Cap (Hard Stop at 3rd reconnect)
    if new_rcount > FREE_RECONNECT_CAP:
        print(f"[Reconnect] Sid {sid[:8]} hard stop reached ({new_rcount} > {FREE_RECONNECT_CAP}). Finalising session.")
        state["active"] = False
        state["terminal_reason"] = "cap_exceeded"
        if "HARD_STOP_RECONNECT_CAP_EXCEEDED" not in state.get("flags", []):
            state.setdefault("flags", []).append("HARD_STOP_RECONNECT_CAP_EXCEEDED")

        auto_save_session(sid, state, save_reason="reconnect_cap_exceeded")

        if on_eval_trigger:
            threading.Thread(target=on_eval_trigger, args=(resume_id,), daemon=True).start()

        return "CAP_EXCEEDED", {
            "error": "You have reached the maximum number of permitted session resumptions. This interview has been concluded and submitted to HR for evaluation.",
            "reconnect_cap_exceeded": True,
            "reconnect_count": new_rcount,
            "free_reconnect_cap": FREE_RECONNECT_CAP
        }, 403

    # 6. Timer Freezing logic:
    # Offset interview_start by the disconnect duration so active timer resumes where left off
    if elapsed_disconnect > 0 and isinstance(state.get("interview_start"), datetime.datetime):
        state["interview_start"] += datetime.timedelta(seconds=elapsed_disconnect)

    state["last_active_timestamp"] = now
    if incoming_connection_id:
        state["active_connection_id"] = incoming_connection_id

    remaining_free = max(0, FREE_RECONNECT_CAP - new_rcount)

    # Format user warning message based on reconnect count
    if new_rcount == 1:
        warning_msg = (
            f"Session resumed — Continuation 1 of {FREE_RECONNECT_CAP}. "
            "Please note: a third interruption will automatically conclude and submit your interview."
        )
    elif new_rcount == 2:
        warning_msg = (
            f"Session resumed — Continuation 2 of {FREE_RECONNECT_CAP}. "
            "This is your final permitted session resumption; any further interruption will automatically conclude your interview."
        )
    else:
        warning_msg = f"Session Resumed — Reconnect {new_rcount} of {FREE_RECONNECT_CAP}."

    # Fetch latest AI statement for greeting
    latest_ai_text = ""
    for t in reversed(state.get("transcription", [])):
        if t.get("speaker") in ("ai", "interviewer", "assistant"):
            latest_ai_text = t.get("text", "")
            break
    if not latest_ai_text:
        for msg in reversed(state.get("conversation", [])):
            if msg.get("role") == "assistant":
                latest_ai_text = msg.get("content", "")
                break

    elapsed_sec = (now - state["interview_start"]).seconds

    print(f"[Reconnect] Sid {sid[:8]} successfully resumed for {resume_id} (count={new_rcount}, remaining_free={remaining_free})")

    return "RESUMED", {
        "session_id": sid,
        "is_resumed": True,
        "greeting": latest_ai_text or "Resuming your interview session.",
        "candidate_name": state["candidate_name"],
        "job_title": state["job_title"],
        "current_phase": state["current_phase"],
        "elapsed_seconds": elapsed_sec,
        "reconnect_count": new_rcount,
        "free_reconnect_cap": FREE_RECONNECT_CAP,
        "remaining_free": remaining_free,
        "reconnect_warning": warning_msg,
        "flag_raised": False,
    }, 200
