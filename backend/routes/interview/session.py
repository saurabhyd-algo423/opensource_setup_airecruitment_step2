"""
Session lifecycle: status polling, periodic transcript/recording saves,
finalizing the interview (which kicks off background AI evaluation), and
the HR notification bell that surfaces evaluation results.
"""

import re
import json
import datetime
import threading
import tempfile
import os
import time
import traceback as _tb

from flask import request, jsonify

from config import interview_sessions, sessions_lock
from services.blob_storage import (
    blob_storage_configured,
    upload_recording,
    stage_recording_block,
    commit_recording_blocks,
    get_latest_transcription_blob,
    get_recording_sas_token,
)
from services.interview_session import PHASES, auto_save_session
from services.evaluation import evaluate_candidate
from services.email_service import send_hr_notification_email
from services.notification_service import save_notification, get_notifications, mark_notifications_read

from . import interview_bp


def _process_background_evaluation(resume_id: str) -> None:
    """
    Downloads the latest transcript from Blob Storage, runs the AI evaluator,
    and writes results back to Cosmos DB.  Runs in a daemon thread.
    """
    try:
        time.sleep(3)   # give the final transcription upload a moment to complete

        transcript_data = get_latest_transcription_blob(resume_id)
        if not transcript_data:
            print(f"[Eval] No transcript found in Blob for {resume_id}")
            return

        # Ensure latest in-memory anti-cheating events & flags are merged
        with sessions_lock:
            for sid, s in interview_sessions.items():
                if s.get("resume_id") == resume_id:
                    mem_log = s.get("integrity_log", [])
                    blob_log = transcript_data.get("integrity_log", [])
                    if len(mem_log) >= len(blob_log):
                        transcript_data["integrity_log"] = list(mem_log)
                    if s.get("flags"):
                        for f in s.get("flags", []):
                            if f not in transcript_data.setdefault("flags", []):
                                transcript_data["flags"].append(f)
                    if s.get("terminal_reason") and not transcript_data.get("terminal_reason"):
                        transcript_data["terminal_reason"] = s.get("terminal_reason")
                    if s.get("auto_end_reason") and not transcript_data.get("auto_end_reason"):
                        transcript_data["auto_end_reason"] = s.get("auto_end_reason")
                    if s.get("auto_end_timestamp") and not transcript_data.get("auto_end_timestamp"):
                        transcript_data["auto_end_timestamp"] = s.get("auto_end_timestamp")
                    break

        with tempfile.NamedTemporaryFile(
                delete=False, suffix=".json", mode="w", encoding="utf-8") as tf:
            json.dump(transcript_data, tf)
            temp_path = tf.name

        print(f"[Eval] Starting AI Evaluation for Resume: {resume_id}")
        success, _results, error = evaluate_candidate(resume_id, temp_path)

        if success:
            print(f"[Eval] Successfully updated Cosmos DB for {resume_id}")
            send_hr_notification_email(_results)  # terminal print
            save_notification(_results)            # persist to Cosmos DB for HR portal
        else:
            print(f"[Eval] Evaluation failed: {error}")

        if os.path.exists(temp_path):
            os.remove(temp_path)

    except Exception as e:
        print(f"[Eval] Critical background error: {e}")


def start_background_evaluation(resume_id: str) -> bool:
    """Start evaluation once for the in-memory interview session."""
    with sessions_lock:
        matching_states = [
            state for state in interview_sessions.values()
            if state.get("resume_id") == resume_id
        ]
        if not matching_states:
            return False

        if any(state.get("evaluation_started") for state in matching_states):
            return False

        for state in matching_states:
            state["evaluation_started"] = True

    threading.Thread(
        target=_process_background_evaluation, args=(resume_id,), daemon=True
    ).start()
    return True


@interview_bp.route("/api/sessionStatus")
def api_session_status():
    sid = request.args.get("session_id", "")
    connection_id = (request.args.get("connection_id") or "").strip() or None
    with sessions_lock:
        state = interview_sessions.get(sid)
        if not state:
            return jsonify({"error": "Session not found"}), 404
        active_connection_id = state.get("active_connection_id")
        if (connection_id and active_connection_id
                and connection_id != active_connection_id):
            return jsonify({
                "error": "This interview is already active in another browser tab or device.",
                "conflict": True,
            }), 409
        state["last_active_timestamp"] = datetime.datetime.now()
    elapsed = (datetime.datetime.now() - state["interview_start"]).seconds
    return jsonify({
        "active":           state["active"],
        "phase":            PHASES[state["current_phase"]],
        "phase_index":      state["current_phase"],
        "elapsed_seconds":  elapsed,
        "skills_covered":   len(state["covered_skills"]),
        "total_skills":     len(state["resume_skills"]),
        "jd_covered":       len(state["covered_jd"]),
        "total_jd":         len(state["jd_skills"]),
        "projects_covered": len(state["covered_projects"]),
        "total_projects":   len(state["projects"]),
    })


@interview_bp.route("/api/sessionDisconnect", methods=["POST"])
def api_session_disconnect():
    """Release the active connection when its browser tab is closing."""
    data = request.get_json(silent=True) or {}
    sid = (data.get("session_id") or "").strip()
    connection_id = (data.get("connection_id") or "").strip()

    with sessions_lock:
        state = interview_sessions.get(sid)
        if not state:
            return jsonify({"error": "Session not found"}), 404
        if connection_id and connection_id == state.get("active_connection_id"):
            state["last_active_timestamp"] = (
                datetime.datetime.now() - datetime.timedelta(seconds=30)
            )

    return jsonify({"ok": True})


@interview_bp.route("/api/saveTranscription", methods=["POST"])
def api_save_transcription():
    """
    Called by the frontend:
      • Every 30 s  → save_reason = "background"
      • On finish   → save_reason = "final"
      • On tab close (sendBeacon) → save_reason = "emergency"
    """
    data = request.get_json(silent=True) or {}
    sid  = data.get("session_id", "")

    with sessions_lock:
        state = interview_sessions.get(sid)
    if not state:
        return jsonify({"error": "Session not found"}), 404

    save_reason = data.get("save_reason", "background")
    recording_timestamp = data.get("recording_timestamp")
    if recording_timestamp is not None and (
        not isinstance(recording_timestamp, str)
        or not re.fullmatch(r"\d{8}_\d{6}", recording_timestamp)
    ):
        return jsonify({"error": "Invalid recording_timestamp"}), 400
    resume_id   = state.get("resume_id", "unknown")

    if not blob_storage_configured():
        return jsonify({
            "error": "Blob Storage not configured",
            "hint":  "Add AZURE_BLOB_CONNECTION_STRING to .env",
        }), 503

    if save_reason == "final":
        with sessions_lock:
            state["active"] = False

    ok = auto_save_session(
        sid,
        state,
        save_reason=save_reason,
        recording_timestamp=recording_timestamp,
    )
    if not ok:
        return jsonify({"error": "Upload failed — check server logs"}), 500

    safe_rid = re.sub(r"[^A-Za-z0-9_\-.]", "_", resume_id)
    resp = {
        "ok":          True,
        "resume_id":   resume_id,
        "turns_saved": len(state["transcription"]),
        "save_reason": save_reason,
        "folder":      f"{safe_rid}/",
    }
    if save_reason == "final":
        resp["note"] = (
            "Stale interview files deleted; committed recording segments from "
            "this session were preserved."
        )
    return jsonify(resp)


@interview_bp.route("/api/uploadRecording", methods=["POST"])
def api_upload_recording():
    """
    Receives a WebM recording blob from the browser MediaRecorder.
    Blob path: {resume_id}/recording_{timestamp}.webm
    The timestamp is shared with the transcription file (set by auto_save_session
    on final save) so both files are co-located with the same timestamp.
    """
    sid = (request.form.get("session_id") or "").strip()

    with sessions_lock:
        state = interview_sessions.get(sid)
    if not state:
        return jsonify({"error": "Session not found"}), 404

    recording_file = request.files.get("recording")
    if not recording_file:
        return jsonify({"error": "No 'recording' file in request"}), 400

    if not blob_storage_configured():
        return jsonify({
            "error": "Azure Blob Storage is not configured",
            "hint":  "Add AZURE_BLOB_CONNECTION_STRING to .env",
        }), 503

    resume_id    = state.get("resume_id", "unknown")
    content_type = recording_file.content_type or "video/webm"
    timestamp    = (state.get("final_folder_ts") or
                    datetime.datetime.now().strftime("%Y%m%d_%H%M%S"))

    try:
        recording_bytes = recording_file.read()
        blob_info = upload_recording(resume_id, recording_bytes, content_type, timestamp)
        with sessions_lock:
            blob_names = state.setdefault("recording_blob_names", [])
            if blob_info["blob_name"] not in blob_names:
                blob_names.append(blob_info["blob_name"])
        print(f"[Interview] Recording saved -> {blob_info['blob_url']}")
        return jsonify({"ok": True, "resume_id": resume_id, "blob": blob_info})
    except Exception as e:
        _tb.print_exc()
        return jsonify({"error": str(e)}), 500


@interview_bp.route("/api/uploadRecordingBlock", methods=["POST"])
def api_upload_recording_block():
    """Stage a small ordered recording block directly in Azure Blob Storage."""
    sid = (request.form.get("session_id") or "").strip()
    recording_id = (request.form.get("recording_id") or "").strip()
    block_index_raw = request.form.get("block_index", "")
    block_file = request.files.get("chunk")

    with sessions_lock:
        state = interview_sessions.get(sid)
    if not state:
        return jsonify({"error": "Session not found"}), 404
    if not re.fullmatch(r"\d{8}_\d{6}", recording_id):
        return jsonify({"error": "Invalid recording_id"}), 400
    try:
        block_index = int(block_index_raw)
    except (TypeError, ValueError):
        return jsonify({"error": "block_index must be an integer"}), 400
    if block_index < 0 or block_index >= 50_000:
        return jsonify({"error": "block_index is outside the supported range"}), 400
    if not block_file:
        return jsonify({"error": "No 'chunk' file in request"}), 400
    if not blob_storage_configured():
        return jsonify({"error": "Azure Blob Storage is not configured"}), 503

    block_bytes = block_file.stream.read(1024 * 1024 + 1)
    if not block_bytes:
        return jsonify({"error": "Recording block is empty"}), 400
    if len(block_bytes) > 1024 * 1024:
        return jsonify({"error": "Recording block exceeds 1 MiB"}), 413

    content_type = request.form.get("content_type") or "video/webm"
    if content_type != "video/webm":
        return jsonify({"error": "Only video/webm recording blocks are supported"}), 400
    try:
        staged = stage_recording_block(
            state.get("resume_id", "unknown"),
            recording_id,
            block_index,
            block_bytes,
            content_type,
        )
        return jsonify({"ok": True, "block_index": block_index, "blob_name": staged["blob_name"]})
    except Exception as e:
        _tb.print_exc()
        return jsonify({"error": str(e)}), 500


@interview_bp.route("/api/completeRecording", methods=["POST"])
def api_complete_recording():
    """Commit staged recording blocks; supports a small page-exit beacon body."""
    data = request.get_json(silent=True) or {}
    sid = (data.get("session_id") or "").strip()
    recording_id = (data.get("recording_id") or "").strip()
    block_count = data.get("block_count")

    with sessions_lock:
        state = interview_sessions.get(sid)
    if not state:
        return jsonify({"error": "Session not found"}), 404
    if not re.fullmatch(r"\d{8}_\d{6}", recording_id):
        return jsonify({"error": "Invalid recording_id"}), 400
    if isinstance(block_count, bool) or not isinstance(block_count, int):
        return jsonify({"error": "block_count must be an integer"}), 400
    if block_count < 1 or block_count > 50_000:
        return jsonify({"error": "block_count is outside the supported range"}), 400
    if not blob_storage_configured():
        return jsonify({"error": "Azure Blob Storage is not configured"}), 503

    content_type = data.get("content_type") or "video/webm"
    if content_type != "video/webm":
        return jsonify({"error": "Only video/webm recordings are supported"}), 400
    try:
        blob_info = commit_recording_blocks(
            state.get("resume_id", "unknown"),
            recording_id,
            block_count,
            content_type,
        )
        with sessions_lock:
            blob_names = state.setdefault("recording_blob_names", [])
            if blob_info["blob_name"] not in blob_names:
                blob_names.append(blob_info["blob_name"])
        return jsonify({"ok": True, "blob": blob_info})
    except Exception as e:
        _tb.print_exc()
        return jsonify({"error": str(e)}), 500


@interview_bp.route("/api/getRecordingSasToken", methods=["POST"])
def api_get_recording_sas_token():
    """
    Generate a SAS token for direct browser upload to Azure Blob Storage.
    
    Body: { "session_id": "...", "recording_id": "YYYYMMDD_HHMMSS" }
    Returns: { sas_token, blob_url, blob_name, container_name, account_name, expiry_minutes }
    
    The frontend can then upload blocks directly using the Azure Blob Storage REST API
    or @azure/storage-blob browser SDK, bypassing the backend entirely.
    """
    data = request.get_json(silent=True) or {}
    sid = (data.get("session_id") or "").strip()
    recording_id = (data.get("recording_id") or "").strip()

    with sessions_lock:
        state = interview_sessions.get(sid)
    if not state:
        return jsonify({"error": "Session not found"}), 404
    if not re.fullmatch(r"\d{8}_\d{6}", recording_id):
        return jsonify({"error": "Invalid recording_id format (expected YYYYMMDD_HHMMSS)"}), 400
    if not blob_storage_configured():
        return jsonify({"error": "Azure Blob Storage is not configured"}), 503

    try:
        resume_id = state.get("resume_id", "unknown")
        sas_info = get_recording_sas_token(resume_id, recording_id, expiry_minutes=120)
        return jsonify({"ok": True, **sas_info})
    except EnvironmentError as e:
        return jsonify({"error": str(e)}), 500
    except Exception as e:
        _tb.print_exc()
        return jsonify({"error": str(e)}), 500


@interview_bp.route("/api/finalizeInterview", methods=["POST"])
def api_finalize_interview():
    """
    Called by the frontend when the interview ends.
    Launches the evaluation in a background thread so the UI is never blocked.
    """
    data = request.get_json(silent=True) or {}
    sid  = data.get("session_id")

    with sessions_lock:
        state = interview_sessions.get(sid)
        if not state:
            return jsonify({"error": "Session not found"}), 404
        resume_id = state.get("resume_id")

    started = start_background_evaluation(resume_id)
    return jsonify({
        "ok": True,
        "message": (
            "Evaluation started in background"
            if started else "Evaluation already started"
        ),
    })


@interview_bp.route("/api/notifications", methods=["GET", "OPTIONS"])
def api_get_notifications():
    """
    Returns interview-completion notifications stored in Cosmos DB.
    Query param: ?unread_only=true  to filter unread notifications only.
    """
    if request.method == "OPTIONS":
        return jsonify({"ok": True})

    unread_only = request.args.get("unread_only", "false").lower() == "true"
    notifications = get_notifications(unread_only=unread_only)
    return jsonify({"notifications": notifications, "count": len(notifications)})


@interview_bp.route("/api/notifications/mark-read", methods=["POST", "OPTIONS"])
def api_mark_notifications_read():
    """
    Marks a list of notification IDs as read.
    Body: { "ids": ["id1", "id2", ...] }
    """
    if request.method == "OPTIONS":
        return jsonify({"ok": True})

    data = request.get_json(silent=True) or {}
    ids  = data.get("ids", [])
    if not ids:
        return jsonify({"error": "No ids provided"}), 400
    ok = mark_notifications_read(ids)
    return jsonify({"ok": ok})
