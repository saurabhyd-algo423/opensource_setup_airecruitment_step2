"""
tab_switch_manager.py
=====================
Handles Tab Switch / Focus Loss / Integrity Violation logic:
  - Violation count tracking & timestamped history
  - Flagging (TAB_SWITCH_WARNING_1, TAB_SWITCH_WARNING_2, HARD_STOP_TAB_SWITCH_CAP_EXCEEDED)
  - Hard stop cap enforcement (HTTP 403 Forbidden) and auto-evaluation triggering
  - Session continues running during strikes 1 and 2 (no server-side pause)
"""

import datetime
from config import TAB_SWITCH_CAP
from services.interview_session.phases_config import PHASES
from services.anti_cheating.violation_manager import (
    find_active_session_for_candidate,
    record_violation,
    record_integrity_event,
)



def process_tab_switch_violation(
    resume_id: str = None,
    session_id: str = None,
    on_eval_trigger=None,
    terminal_override: str = None,
):
    """
    Processes a tab switch or integrity violation reported by the client.

    Returns a tuple: (result_type, payload_or_error_dict, status_code)
      - result_type: "WARNING", "CAP_EXCEEDED", "SESSION_NOT_FOUND", "GRACE_EXPIRED", "CANDIDATE_EXIT"
      - payload_or_error_dict: dict containing JSON response fields
      - status_code: HTTP status integer (200, 403, 404)
    """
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
    phase_idx = state.get("current_phase", 0)
    phase_name = PHASES[phase_idx] if 0 <= phase_idx < len(PHASES) else "UNKNOWN"
    elapsed_seconds = int((now - state["interview_start"]).total_seconds())
    mins, secs = divmod(elapsed_seconds, 60)

    if terminal_override == "grace_window_expired":
        print(f"[Integrity] Sid {sid[:8]} lockdown grace window expired. Finalising session.")
        flag_name = "HARD_STOP_LOCKDOWN_GRACE_EXPIRED"
        reason_text = "Candidate did not return to fullscreen within the 2-minute Grace Window."
        record_integrity_event(state, {
            "type": "auto_end",
            "terminal_reason": "lockdown_grace_expired",
            "reason_text": reason_text,
            "phase": phase_name,
            "timestamp": now.strftime("%H:%M:%S"),
            "elapsed_seconds": elapsed_seconds,
            "elapsed_formatted": f"{mins:02d}:{secs:02d}",
        })
        state["auto_end_timestamp"] = now.strftime("%H:%M:%S")
        state["auto_end_reason"] = reason_text
        record_violation(
            sid=sid,
            state=state,
            flag_name=flag_name,
            save_reason="lockdown_grace_expired",
            is_terminal=True,
            terminal_reason="lockdown_grace_expired",
            on_eval_trigger=on_eval_trigger,
        )
        return "GRACE_EXPIRED", {
            "result_type": "GRACE_EXPIRED",
            "error": reason_text,
            "grace_expired": True,
            "violation_count": state.get("tab_switch_count", 0),
            "cap": TAB_SWITCH_CAP,
        }, 403

    if terminal_override == "candidate_exit":
        print(f"[Integrity] Sid {sid[:8]} candidate exited from lockdown banner. Finalising session.")
        flag_name = "CANDIDATE_EXITED_LOCKDOWN"
        reason_text = "Candidate chose to exit the interview from the warning banner."
        record_integrity_event(state, {
            "type": "auto_end",
            "terminal_reason": "candidate_exit",
            "reason_text": reason_text,
            "phase": phase_name,
            "timestamp": now.strftime("%H:%M:%S"),
            "elapsed_seconds": elapsed_seconds,
            "elapsed_formatted": f"{mins:02d}:{secs:02d}",
        })
        state["auto_end_timestamp"] = now.strftime("%H:%M:%S")
        state["auto_end_reason"] = reason_text
        record_violation(
            sid=sid,
            state=state,
            flag_name=flag_name,
            save_reason="candidate_exit",
            is_terminal=True,
            terminal_reason="candidate_exit",
            on_eval_trigger=on_eval_trigger,
        )
        return "CANDIDATE_EXIT", {
            "result_type": "CANDIDATE_EXIT",
            "error": reason_text,
            "candidate_exit": True,
            "violation_count": state.get("tab_switch_count", 0),
            "cap": TAB_SWITCH_CAP,
        }, 200

    # 1. Increment tab switch count
    new_count = state.get("tab_switch_count", 0) + 1
    state["tab_switch_count"] = new_count

    elapsed_seconds = int((now - state["interview_start"]).total_seconds())
    mins, secs = divmod(elapsed_seconds, 60)
    history_entry = {
        "timestamp": now.isoformat(),
        "violation_number": new_count,
        "elapsed_seconds": elapsed_seconds,
        "elapsed_formatted": f"{mins}:{secs:02d}",
    }
    state.setdefault("tab_switch_history", []).append(history_entry)

    phase_idx = state.get("current_phase", 0)
    phase_name = PHASES[phase_idx] if 0 <= phase_idx < len(PHASES) else "UNKNOWN"
    record_integrity_event(state, {
        "type": "tab_switch",
        "violation_number": new_count,
        "elapsed_seconds": elapsed_seconds,
        "phase": phase_name,
        "timestamp": now.strftime("%H:%M:%S"),
    })


    # 2. Check if cap is exceeded
    if new_count >= TAB_SWITCH_CAP:
        print(f"[Integrity] Sid {sid[:8]} tab switch cap reached ({new_count} >= {TAB_SWITCH_CAP}). Finalising session.")
        flag_name = "HARD_STOP_TAB_SWITCH_CAP_EXCEEDED"
        reason_text = f"Candidate exceeded maximum allowed tab switches ({TAB_SWITCH_CAP}); session was closed and cannot be rejoined"
        record_integrity_event(state, {
            "type": "auto_end",
            "terminal_reason": "tab_switch_cap_exceeded",
            "reason_text": reason_text,
            "phase": phase_name,
            "timestamp": now.strftime("%H:%M:%S"),
            "elapsed_seconds": elapsed_seconds,
            "elapsed_formatted": f"{mins:02d}:{secs:02d}",
        })
        state["auto_end_timestamp"] = now.strftime("%H:%M:%S")
        state["auto_end_reason"] = reason_text

        record_violation(
            sid=sid,
            state=state,
            flag_name=flag_name,
            save_reason="tab_switch_cap_exceeded",
            is_terminal=True,
            terminal_reason="tab_switch_cap_exceeded",
            on_eval_trigger=on_eval_trigger,
        )

        return "CAP_EXCEEDED", {
            "result_type": "CAP_EXCEEDED",
            "error": f"You have reached the maximum number of tab switch / fullscreen exit violations ({TAB_SWITCH_CAP}). This interview has been concluded and submitted to HR for evaluation.",
            "tab_switch_cap_exceeded": True,
            "violation_count": new_count,
            "cap": TAB_SWITCH_CAP,
        }, 403

    # 3. Warning (Violations 1 & 2)
    flag_name = f"TAB_SWITCH_WARNING_{new_count}"
    print(f"[Integrity] Sid {sid[:8]} tab switch warning {new_count} of {TAB_SWITCH_CAP} recorded.")
    record_violation(
        sid=sid,
        state=state,
        flag_name=flag_name,
        save_reason=f"tab_switch_warning_{new_count}",
        is_terminal=False,
    )

    return "WARNING", {
        "result_type": "WARNING",
        "warning": f"Tab switch violation {new_count} of {TAB_SWITCH_CAP}.",
        "violation_count": new_count,
        "cap": TAB_SWITCH_CAP,
        "remaining_violations": max(0, TAB_SWITCH_CAP - new_count),
    }, 200
