"""
routes_integrity.py
====================
Handles incoming camera-integrity flags from the frontend's integrity-monitor.js.

Deliberately tiny: one endpoint, no decision-making. All it does is validate
the session exists and hand off to integrity.py to record the flag on the
session state — same "thin route, real logic lives elsewhere" pattern as
routes_interview.py delegating to interview_session.
"""

from flask import Blueprint, request, jsonify

from config import interview_sessions, sessions_lock
from services.integrity import record_integrity_flag

integrity_bp = Blueprint("integrity_bp", __name__)


@integrity_bp.route("/api/integrityFlag", methods=["POST"])
def api_integrity_flag():
    data = request.get_json(force=True) or {}
    session_id = data.get("session_id")
    flag_type = data.get("flag_type")
    duration_ms = data.get("duration_ms", 0)

    if not session_id or not flag_type:
        return jsonify({"error": "session_id and flag_type are required"}), 400

    with sessions_lock:
        state = interview_sessions.get(session_id)
        if not state:
            return jsonify({"error": "session not found"}), 404
        record_integrity_flag(state, flag_type, duration_ms)

    return jsonify({"status": "ok"})
