"""
violation_manager.py
====================
Shared core helpers for anti-cheating, reconnects, and integrity management:
  - find_active_session_for_candidate: locate in-memory session by resume_id or session_id
  - record_violation: shared helper for appending flags, updating history, and triggering auto-save
"""

import datetime
import threading
from config import interview_sessions, sessions_lock
from services.interview_session.transcription import auto_save_session


def find_active_session_for_candidate(resume_id: str = None, session_id: str = None):
    """
    Finds existing session in `interview_sessions` for `resume_id` or `session_id` where active=True.
    Returns (session_id, state_dict) or (None, None).
    """
    with sessions_lock:
        if session_id and session_id in interview_sessions:
            s = interview_sessions[session_id]
            if s.get("active", True):
                if resume_id is None or s.get("resume_id") == resume_id:
                    return session_id, s

        if resume_id:
            for sid_key, s in interview_sessions.items():
                if s.get("resume_id") == resume_id and s.get("active", True):
                    return sid_key, s

    return None, None


def record_violation(
    sid: str,
    state: dict,
    flag_name: str = None,
    history_key: str = None,
    history_entry: dict = None,
    save_reason: str = "integrity_violation",
    is_terminal: bool = False,
    terminal_reason: str = None,
    on_eval_trigger=None,
):
    """
    Records a violation flag in state['flags'], updates timestamped history,
    optionally marks session inactive, triggers auto_save_session, and executes background evaluation if terminal.
    """
    if flag_name and flag_name not in state.get("flags", []):
        state.setdefault("flags", []).append(flag_name)

    if history_key and history_entry:
        state.setdefault(history_key, []).append(history_entry)

    if is_terminal:
        state["active"] = False
        if terminal_reason:
            state["terminal_reason"] = terminal_reason
        auto_save_session(sid, state, save_reason=save_reason)
        if on_eval_trigger and state.get("resume_id"):
            threading.Thread(
                target=on_eval_trigger,
                args=(state["resume_id"],),
                daemon=True,
            ).start()
    else:
        # Checkpoint auto save in background thread
        def _bg_save():
            try:
                auto_save_session(sid, state, save_reason=save_reason)
            except Exception as e:
                print(f"[ViolationManager] Auto-save error for {sid[:8]}: {e}")
        threading.Thread(target=_bg_save, daemon=True).start()


def record_integrity_event(state: dict, event: dict) -> None:
    """
    Appends a standardized chronological integrity event to state['integrity_log'].
    Event schema:
      {
        "type": "tab_switch" | "reconnect" | "camera_no_face" | "camera_multiple_faces" | "camera_gaze_away",
        "timestamp": "HH:MM:SS",
        "phase": "<CURRENT_PHASE>",
        ... [extra optional metadata like duration_ms, count, etc.]
      }
    """
    if "integrity_log" not in state:
        state["integrity_log"] = []
    state["integrity_log"].append(event)

