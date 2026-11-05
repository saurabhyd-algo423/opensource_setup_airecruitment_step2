"""
Records tab-switch and fullscreen events without changing interview state.
"""

import datetime

from services.anti_cheating.violation_manager import (
    find_active_session_for_candidate,
    record_integrity_event,
)
from services.interview_session.phases_config import PHASES


PROCTORING_EVENT_TYPES = {"tab_switch", "fullscreen_exit", "page_refresh"}


def record_proctoring_event(
    event_type: str,
    resume_id: str = None,
    session_id: str = None,
):
    """Append a non-terminal proctoring event to an active session's report log."""
    if event_type not in PROCTORING_EVENT_TYPES:
        return "UNKNOWN_EVENT", {
            "error": f"Unknown proctoring event '{event_type}'",
        }, 400

    sid, state = find_active_session_for_candidate(
        resume_id=resume_id,
        session_id=session_id,
    )
    if not state:
        return "SESSION_NOT_FOUND", {
            "result_type": "SESSION_NOT_FOUND",
            "error": "No active interview session found for this candidate.",
        }, 404

    now = datetime.datetime.now()
    start_time = state.get("interview_start")
    elapsed_seconds = (
        max(0, int((now - start_time).total_seconds()))
        if isinstance(start_time, datetime.datetime)
        else None
    )
    elapsed_formatted = None
    if elapsed_seconds is not None:
        mins, secs = divmod(elapsed_seconds, 60)
        elapsed_formatted = f"{mins:02d}:{secs:02d}"

    phase_idx = state.get("current_phase", 0)
    phase_name = PHASES[phase_idx] if 0 <= phase_idx < len(PHASES) else "UNKNOWN"
    record_integrity_event(state, {
        "type": event_type,
        "timestamp": now.strftime("%H:%M:%S"),
        "elapsed_seconds": elapsed_seconds,
        "elapsed_formatted": elapsed_formatted,
        "phase": phase_name,
    })

    return "RECORDED", {
        "result_type": "RECORDED",
        "event_type": event_type,
        "session_id": sid,
    }, 200
