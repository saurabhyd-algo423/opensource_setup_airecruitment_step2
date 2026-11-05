"""
integrity.py
============
Route handlers for reporting client-side anti-cheating & integrity events:
  POST /api/reportViolation  -> tab-switch / fullscreen / page-refresh events
  POST /api/integrityFlag    -> camera / facial integrity events (MediaPipe)
"""

from flask import request, jsonify

from config import interview_sessions, sessions_lock
from services.anti_cheating import (
    record_proctoring_event,
    record_integrity_flag,
)
from . import interview_bp


@interview_bp.route("/api/reportViolation", methods=["POST"])
def api_report_violation():
    """
    POST body: {
        "session_id": "<UUID>",
        "event_type": "tab_switch" | "fullscreen_exit" | "page_refresh"
    }

    Records a non-terminal tab-switch, fullscreen-exit, or page-refresh event.
    """
    data = request.get_json(silent=True) or {}
    session_id = (data.get("session_id") or "").strip() or None
    resume_id = (data.get("resume_id") or "").strip() or None
    event_type = (data.get("event_type") or data.get("violation_type") or "tab_switch").strip()

    if not resume_id and not session_id:
        return jsonify({"error": "session_id or resume_id is required"}), 400

    if event_type in ("tab_switch", "fullscreen_exit", "page_refresh"):
        _res_type, payload, status = record_proctoring_event(
            event_type=event_type,
            resume_id=resume_id,
            session_id=session_id,
        )
        return jsonify(payload), status

    return jsonify({"error": f"Unknown proctoring event '{event_type}'"}), 400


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
    active = data.get("active")

    if not session_id or not flag_type:
        return jsonify({"error": "session_id and flag_type are required"}), 400
    if active is not None and not isinstance(active, bool):
        return jsonify({"error": "active must be a boolean when provided"}), 400

    with sessions_lock:
        state = interview_sessions.get(session_id)
        if not state:
            return jsonify({"error": "Session not found"}), 404
        record_integrity_flag(state, flag_type, duration_ms, active)

    return jsonify({"status": "ok"})
