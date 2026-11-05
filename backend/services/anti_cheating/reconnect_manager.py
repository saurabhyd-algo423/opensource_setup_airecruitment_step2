"""
Handles resuming an active interview after a page reload or disconnect.
"""

import datetime

from config import CONNECTION_PING_TIMEOUT_SECONDS
from services.interview_session.phases_config import PHASES
from services.anti_cheating.violation_manager import (
    find_active_session_for_candidate,
    record_integrity_event,
)


def process_reconnect_attempt(resume_id: str, incoming_connection_id: str = None):
    """
    Resume an active candidate session without a grace-period or reconnect cap.

    Returns (result_type, payload, status_code).
    """
    sid, state = find_active_session_for_candidate(resume_id=resume_id)
    if not state:
        return "NEW", None, 200

    now = datetime.datetime.now()
    last_active = state.get("last_active_timestamp", state.get("interview_start"))
    if isinstance(last_active, str):
        try:
            last_active = datetime.datetime.fromisoformat(last_active)
        except ValueError:
            last_active = state.get("interview_start")

    elapsed_disconnect = (
        max(0, (now - last_active).total_seconds())
        if isinstance(last_active, datetime.datetime)
        else 0
    )
    active_conn_id = state.get("active_connection_id")
    is_live_connection = (
        active_conn_id is not None
        and incoming_connection_id is not None
        and active_conn_id != incoming_connection_id
        and elapsed_disconnect <= CONNECTION_PING_TIMEOUT_SECONDS
    )
    if is_live_connection:
        return "CONFLICT", {
            "error": "This interview is already open on another device or browser tab. Please close it there first before resuming.",
            "conflict": True,
        }, 409

    reconnect_count = state.get("reconnect_count", 0) + 1
    state["reconnect_count"] = reconnect_count
    state["final_folder_ts"] = None

    start_time = state.get("interview_start")
    elapsed_seconds = None
    elapsed_formatted = None
    if isinstance(start_time, datetime.datetime):
        elapsed_seconds = max(0, int((now - start_time).total_seconds()))
        mins, secs = divmod(elapsed_seconds, 60)
        elapsed_formatted = f"{mins:02d}:{secs:02d}"

    reconnect_entry = {
        "timestamp": now.isoformat(),
        "disconnect_duration_seconds": round(elapsed_disconnect, 1),
        "elapsed_seconds": elapsed_seconds,
        "elapsed_formatted": elapsed_formatted,
    }
    state.setdefault("reconnect_history", []).append(reconnect_entry)

    phase_idx = state.get("current_phase", 0)
    phase_name = PHASES[phase_idx] if 0 <= phase_idx < len(PHASES) else "UNKNOWN"
    record_integrity_event(state, {
        "type": "reconnect",
        "disconnect_duration_seconds": round(elapsed_disconnect, 1),
        "phase": phase_name,
        "timestamp": now.strftime("%H:%M:%S"),
        "elapsed_seconds": elapsed_seconds,
        "elapsed_formatted": elapsed_formatted,
    })

    if elapsed_disconnect > 0 and isinstance(start_time, datetime.datetime):
        state["interview_start"] = start_time + datetime.timedelta(seconds=elapsed_disconnect)

    state["last_active_timestamp"] = now
    if incoming_connection_id:
        state["active_connection_id"] = incoming_connection_id

    latest_ai_text = ""
    for turn in reversed(state.get("transcription", [])):
        if turn.get("speaker") in ("ai", "interviewer", "assistant"):
            latest_ai_text = turn.get("text", "")
            break
    if not latest_ai_text:
        for message in reversed(state.get("conversation", [])):
            if message.get("role") == "assistant":
                latest_ai_text = message.get("content", "")
                break

    elapsed_seconds = (
        max(0, int((now - state["interview_start"]).total_seconds()))
        if isinstance(state.get("interview_start"), datetime.datetime)
        else 0
    )
    return "RESUMED", {
        "session_id": sid,
        "is_resumed": True,
        "greeting": latest_ai_text or "Resuming your interview session.",
        "candidate_name": state["candidate_name"],
        "job_title": state["job_title"],
        "current_phase": state["current_phase"],
        "elapsed_seconds": elapsed_seconds,
        "reconnect_count": reconnect_count,
        "reconnect_warning": "Your interview has resumed from where you left off.",
        "flag_raised": False,
    }, 200
