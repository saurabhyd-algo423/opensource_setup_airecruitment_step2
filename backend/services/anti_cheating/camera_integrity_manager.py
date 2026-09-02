"""
camera_integrity_manager.py
===========================
Records camera and visual integrity flags (no face, multiple faces, gaze away)
onto an interview session's state.

This is purely a data-recording layer — it makes no judgment, never alters
interview flow, and never terminates an interview. It ensures that
by the time the session ends, every flag raised during the interview is
recorded in state["integrity_flags"], saved with the transcript,
and surfaced in the evaluation report for HR/recruiter review.
"""

import datetime

try:
    from services.interview_session.phases_config import PHASES
except ModuleNotFoundError:  # pragma: no cover - backwards compatibility
    from interview_session.phases_config import PHASES


from services.anti_cheating.violation_manager import record_integrity_event


def record_integrity_flag(state: dict, flag_type: str, duration_ms: int = 0) -> None:
    """
    Append one camera integrity event to the session's in-memory integrity_log.

    flag_type: "no_face" | "multiple_faces" | "gaze_away" | "tab_switched_away"
    duration_ms: how long the sustained condition lasted before it triggered
                 (0 for instantaneous signals like a tab switch)
    """
    phase_idx = state.get("current_phase", 0)
    phase_name = PHASES[phase_idx] if 0 <= phase_idx < len(PHASES) else "UNKNOWN"

    event = {
        "type": f"camera_{flag_type}" if not flag_type.startswith("camera_") else flag_type,
        "duration_ms": duration_ms,
        "timestamp": datetime.datetime.now().strftime("%H:%M:%S"),
        "phase": phase_name,
    }

    record_integrity_event(state, event)
    # Keep legacy integrity_flags populated for backwards compatibility
    state.setdefault("integrity_flags", []).append({
        "flag_type": flag_type,
        "duration_ms": duration_ms,
        "timestamp": event["timestamp"],
        "phase": phase_name,
    })

