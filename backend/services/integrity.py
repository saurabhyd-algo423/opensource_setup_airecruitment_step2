"""
integrity.py
============
Records camera-integrity flags onto an interview session's state.

This is purely a data-recording layer — it makes no judgment, never alters
interview flow, and never marks a candidate as anything. It exists so that
by the time the session ends, every flag raised during the interview is
sitting in state["integrity_flags"], ready to be saved with the transcript
and surfaced to the recruiter in the evaluation report.
"""

import datetime

try:
    from services.interview_session.phases_config import PHASES
except ModuleNotFoundError:  # pragma: no cover - backwards compatibility
    from interview_session.phases_config import PHASES


def record_integrity_flag(state: dict, flag_type: str, duration_ms: int = 0) -> None:
    """
    Append one integrity flag to the session's in-memory state.

    flag_type: "no_face" | "multiple_faces" | "gaze_away" | "tab_switched_away"
    duration_ms: how long the sustained condition lasted before it triggered
                 (0 for instantaneous signals like a tab switch)
    """
    if "integrity_flags" not in state:
        state["integrity_flags"] = []

    phase_idx = state.get("current_phase", 0)
    phase_name = PHASES[phase_idx] if 0 <= phase_idx < len(PHASES) else "UNKNOWN"

    state["integrity_flags"].append({
        "flag_type": flag_type,
        "duration_ms": duration_ms,
        "timestamp": datetime.datetime.now().strftime("%H:%M:%S"),
        "phase": phase_name,
    })
