"""
integrity.py
============
Route handlers for reporting client-side anti-cheating & integrity events:
  POST /api/reportViolation  -> tab-switch / fullscreen lockdown violations
  POST /api/integrityFlag    -> camera / facial integrity events (MediaPipe)
"""

from flask import request, jsonify

from config import interview_sessions, sessions_lock
from services.anti_cheating import (
    process_tab_switch_violation,
    record_integrity_flag,
)
from .session import _process_background_evaluation
from . import interview_bp


@interview_bp.route("/api/reportViolation", methods=["POST"])
def api_report_violation():
    """
    POST body: {
        "session_id": "<UUID>",
        "resume_id": "<Candidate_UUID>",
        "violation_type": "tab_switch"
    }

    Processes client-side integrity/tab-switch violation:
      - Violations 1 & 2: returns 200 with WARNING payload & remaining count
      - Violation 3: returns 403 Forbidden with CAP_EXCEEDED, marks session inactive, and triggers background HR evaluation
    """
    data = request.get_json(silent=True) or {}
    session_id = (data.get("session_id") or "").strip() or None
    resume_id = (data.get("resume_id") or "").strip() or None
    violation_type = (data.get("violation_type") or "tab_switch").strip()

    if not resume_id and not session_id:
        return jsonify({"error": "session_id or resume_id is required"}), 400

    if violation_type in ("tab_switch", "grace_window_expired", "candidate_exit"):
        res_type, payload, status = process_tab_switch_violation(
            resume_id=resume_id,
            session_id=session_id,
            on_eval_trigger=_process_background_evaluation,
            terminal_override=violation_type if violation_type != "tab_switch" else None,
        )
        return jsonify(payload), status

    return jsonify({"error": f"Unknown violation_type '{violation_type}'"}), 400


@interview_bp.route("/api/integrityFlag", methods=["POST"])
def api_integrity_flag():
    """
    POST body: {
        "session_id": "<UUID>",
        "flag_type": "no_face" | "multiple_faces" | "gaze_away",
        "duration_ms": <int>
    }

    Records camera and visual integrity events from MediaPipe into session state.
    """
    data = request.get_json(force=True, silent=True) or {}
    session_id = data.get("session_id")
    flag_type = data.get("flag_type")
    duration_ms = data.get("duration_ms", 0)

    if not session_id or not flag_type:
        return jsonify({"error": "session_id and flag_type are required"}), 400

    with sessions_lock:
        state = interview_sessions.get(session_id)
        if not state:
            return jsonify({"error": "Session not found"}), 404
        record_integrity_flag(state, flag_type, duration_ms)

    return jsonify({"status": "ok"})
