"""
integrity.py
============
Route handler for reporting client-side anti-cheating & integrity violations:
  POST /api/reportViolation
"""

from flask import request, jsonify
from services.anti_cheating import process_tab_switch_violation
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

    if violation_type == "tab_switch":
        res_type, payload, status = process_tab_switch_violation(
            resume_id=resume_id,
            session_id=session_id,
            on_eval_trigger=_process_background_evaluation,
        )
        return jsonify(payload), status

    return jsonify({"error": f"Unknown violation_type '{violation_type}'"}), 400
