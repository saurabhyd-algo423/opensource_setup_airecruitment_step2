"""Start-interview route: fetch candidate data, create the session, greet."""

import logging
import os
import re
import uuid
import datetime
import threading

from flask import request, jsonify
import traceback as _tb

from config import (
    interview_sessions,
    sessions_lock,
    RECONNECT_GRACE_WINDOW_MINUTES,
    FREE_RECONNECT_CAP,
)
from cosmos_db import fetch_resume_with_linked_jd
from services.blob_storage import blob_storage_configured
from services.interview_session import (
    create_session,
    get_ai_response,
    auto_save_session,
)
from services.anti_cheating import process_reconnect_attempt
from .session import start_background_evaluation

from . import interview_bp

# ════════════════════════════════════════════════════════════════════════════
# TEMP ERROR LOGGING — /api/startInterview
# Logs full tracebacks to backend/startinterview_error.log (+ console) so the
# 500 cause can be identified without relying on the terminal. REVERTABLE:
# delete this logger block + the try/except around the route body (below).
# ════════════════════════════════════════════════════════════════════════════
_start_interview_logger = logging.getLogger("start_interview")
_start_interview_logger.setLevel(logging.ERROR)
_log_path = os.path.abspath(
    os.path.join(os.path.dirname(__file__), "..", "..", "startinterview_error.log")
)
_fh = logging.FileHandler(_log_path)
_fh.setLevel(logging.ERROR)
_fh.setFormatter(
    logging.Formatter("%(asctime)s [%(levelname)s] %(name)s: %(message)s")
)
_start_interview_logger.addHandler(_fh)


def _get_candidate_data(resume_id: str) -> dict:
    """Fetch resume + linked JD from Cosmos DB."""
    print(f"[DB] Fetching resume_id='{resume_id}' (jd_id read from resume document)")
    return fetch_resume_with_linked_jd(resume_id)


@interview_bp.route("/api/startInterview", methods=["POST"])
def api_start_interview():
    """
    POST body: { "resume_id": "<Name_UUID>", "connection_id": "<UUID>" }

    Fetches resume + JD from Cosmos DB, creates a session (or resumes an active one),
    generates/restores the greeting, initialises the transcription blob, and returns:
      { session_id, greeting, candidate_name, job_title, avatar, is_resumed, ... }
    """
    data          = request.get_json(silent=True) or {}
    resume_id     = (data.get("resume_id") or "").strip()
    connection_id = (data.get("connection_id") or "").strip() or None
    consent_data  = data.get("consent") or {}   # { agreed: bool, timestamp: ISO-str }

    if not resume_id:
        return jsonify({"error": "resume_id is required"}), 400

    try:
        cd = _get_candidate_data(resume_id)

        # Check if the candidate's interview is scheduled
        resume_state = cd.get("resume_data", {}).get("raw", {}).get("state", "").lower()
        if resume_state != "scheduled":
            return jsonify({
                "error": "This interview is not scheduled or has already been completed. Please contact HR for further information."
            }), 403

    except ValueError as e:
        return jsonify({"error": str(e)}), 400
    except EnvironmentError as e:
        return jsonify({"error": str(e),
                        "hint": "Your COSMOS_ENDPOINT or COSMOS_KEY in .env is missing or wrong."}), 500
    except ConnectionError as e:
        return jsonify({
            "error": str(e),
            "hint": (
                "Cannot reach Cosmos DB. Fix COSMOS_ENDPOINT in .env:\n"
                "  1. portal.azure.com → your Cosmos account → Keys\n"
                "  2. Copy the URI field exactly\n"
                "  3. Paste as COSMOS_ENDPOINT=https://... in .env\n"
                "  4. Restart Flask"
            ),
        }), 503
    except PermissionError as e:
        return jsonify({"error": str(e),
                        "hint": "Fix COSMOS_KEY in .env — copy PRIMARY KEY from Azure Portal → Keys"}), 401
    except KeyError as e:
        return jsonify({
            "error":     str(e),
            "hint":      "Visit /api/debug/resumes to see real Resume IDs. "
                         "Make sure the resume document has a 'jd_id' field.",
            "resume_id": resume_id,
        }), 404
    except Exception as e:
        _tb.print_exc()
        return jsonify({"error": str(e)}), 500

    avatar_data = cd.get("avatar", {})
    if avatar_data.get("avatar_character", "").lower() == "lisa":
        avatar_data["avatar_style"] = "casual-sitting"

    # ══════════════════════════════════════════════════════════════════════════
    # SESSION RESUME-IN-PLACE CHECK
    # ══════════════════════════════════════════════════════════════════════════
    res_type, res_payload, status_code = process_reconnect_attempt(
        resume_id,
        incoming_connection_id=connection_id,
        on_eval_trigger=start_background_evaluation,
    )

    if res_type != "NEW":
        if res_payload and "avatar" not in res_payload and status_code == 200:
            res_payload["avatar"] = avatar_data
        return jsonify(res_payload), status_code


    # ══════════════════════════════════════════════════════════════════════════
    # NEW SESSION CREATION
    # ══════════════════════════════════════════════════════════════════════════
    sid   = str(uuid.uuid4())
    _jd_meta        = cd.get("jd_data", {})
    _jd_skills_meta = (
        _jd_meta.get("required_skills", []) +
        _jd_meta.get("nice_to_have_skills", [])
    )
    _resume_skills_meta = cd.get("resume_data", {}).get("skills", [])
    state = create_session(
        cd["resume"], cd["job_description"], cd["candidate_name"],
        job_title=cd.get("job_title", ""),
        recruiter_comment_id=cd.get("recruiter_comment_id"),
        jd_skills_meta=_jd_skills_meta,
        resume_skills_meta=_resume_skills_meta,
    )
    state["resume_id"] = resume_id
    state["jd_id"]     = cd.get("jd_id", cd["jd_data"]["id"])
    state["active_connection_id"] = connection_id
    state["consent"]   = {
        "agreed":    bool(consent_data.get("agreed", False)),
        "timestamp": consent_data.get("timestamp") or datetime.datetime.now().isoformat(),
    }
    # Fixed blob name for background checkpoint saves
    _safe_rid = re.sub(r"[^A-Za-z0-9_\-.]", "_", resume_id)

    _tx_ts    = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
    state["transcription_blob_name"] = f"{_safe_rid}/transcription_{_tx_ts}.json"

    with sessions_lock:
        interview_sessions[sid] = state

    try:
        greeting = get_ai_response(state)
        print(f"[Interview] Started sid={sid[:8]} candidate='{cd['candidate_name']}' "
              f"job='{cd['job_title']}' jd_id='{state['jd_id']}' "
              f"skills={len(state['resume_skills'])} projects={len(state['projects'])}")

        # Initialise the transcription blob asynchronously
        if blob_storage_configured():
            def _init_blob():
                try:
                    auto_save_session(sid, state, save_reason="background")
                    print(f"[Interview] Initial transcription created for sid={sid[:8]}")
                except Exception as e:
                    print(f"[Interview] Initial blob setup failed: {e}")
            threading.Thread(target=_init_blob, daemon=True).start()

        return jsonify({
            "session_id":     sid,
            "is_resumed":     False,
            "greeting":       greeting,
            "candidate_name": cd["candidate_name"],
            "job_title":      cd["job_title"],
            "avatar":         avatar_data,
        })
    except Exception as e:  # TEMP — log any uncaught exception (e.g. Azure OpenAI DeploymentNotFound)
        _start_interview_logger.exception("Uncaught exception in /api/startInterview")
        return jsonify({"error": str(e)}), 500

