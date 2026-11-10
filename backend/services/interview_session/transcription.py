"""
transcription.py
=================
Transcript persistence:
  - build_transcription_payload — builds the structured JSON payload for Blob Storage
  - auto_save_session           — uploads the transcription JSON to Blob Storage
  - save_turn_async             — fire-and-forget background save after every turn
  - _cleanup_sessions_task      — background daemon that saves + removes stale sessions
  - the module-level daemon thread start (runs once on import, same as original)

Moved verbatim from interview_session.py (originally the "TRANSCRIPTION SAVE
HELPERS" and "BACKGROUND SESSION CLEANUP DAEMON" sections).
"""

import re
import datetime
import threading
import time

from config import interview_sessions, sessions_lock
from services.blob_storage import (
    blob_storage_configured,
    upload_transcription,
    check_candidate_folder_exists,
    delete_candidate_folder,
)

_INDIA_TIMEZONE = datetime.timezone(datetime.timedelta(hours=5, minutes=30), name="IST")


def _format_india_timestamp(value: datetime.datetime) -> str:
    return value.astimezone(_INDIA_TIMEZONE).strftime("%Y-%m-%d %H:%M:%S")


# ══════════════════════════════════════════════════════════════════════════════
# TRANSCRIPTION SAVE HELPERS
# ══════════════════════════════════════════════════════════════════════════════

def build_transcription_payload(sid: str, state: dict, save_reason: str = "background") -> dict:
    """
    Build the structured JSON payload that gets uploaded to Blob Storage.

    Schema:
      session_id, resume_id, jd_id, recruiter_comment_id, candidate_name,
      start_time, end_time, save_reason, total_turns,
      resume_skills, jd_skills, covered_skills, covered_jd, covered_projects,
      transcription: [{turn, speaker, text, timestamp, phase}, ...]
    """
    numbered_turns = [
        {**turn, "turn": idx + 1}
        for idx, turn in enumerate(state["transcription"])
    ]
    return {
        "session_id":           sid,
        "resume_id":            state.get("resume_id", "unknown"),
        "jd_id":                state.get("jd_id", ""),
        "recruiter_comment_id": state.get("recruiter_comment_id"),
        "candidate_name":       state.get("candidate_name", ""),
        "start_time":           _format_india_timestamp(state["interview_start"]),
        "end_time":             _format_india_timestamp(datetime.datetime.now()),
        "save_reason":          save_reason,
        "total_turns":          len(numbered_turns),
        "resume_skills":        state["resume_skills"],
        "jd_skills":            state["jd_skills"],
        "covered_skills":       list(state["covered_skills"]),
        "covered_jd":           list(state["covered_jd"]),
        "covered_projects":     list(state["covered_projects"]),
        "reconnect_count":      state.get("reconnect_count", 0),
        "reconnect_history":    state.get("reconnect_history", []),
        "flags":                state.get("flags", []),
        "terminal_reason":      state.get("terminal_reason"),
        "auto_end_timestamp":   state.get("auto_end_timestamp"),
        "auto_end_reason":      state.get("auto_end_reason"),
        "integrity_log":        state.get("integrity_log", []),
        "integrity_flags":      state.get("integrity_flags", []),
        "consent":              state.get("consent", {}),
        "transcription":        numbered_turns,
    }



def auto_save_session(
    sid: str,
    state: dict,
    save_reason: str = "background",
    recording_timestamp: str = None,
) -> bool:
    """
    Upload the transcription JSON to Blob Storage.

    'background' / 'emergency':  overwrite the same fixed-name blob in-place.
    'final':
      1. Check if the candidate folder already exists.
      2. Delete ALL blobs in that folder (wipes old checkpoint files).
      3. Use the recording timestamp for the final transcription when supplied.
      4. Store timestamp in state['final_folder_ts'] so the recording
         upload (api_upload_recording) lands in the same folder with the
         same timestamp.
      5. Upload the transcription.

    Returns True on success, False on any failure.
    """
    if not blob_storage_configured():
        return False
    if not state.get("transcription"):
        return False

    resume_id = state.get("resume_id", "unknown")

    is_final_save = (
        save_reason in (
            "final",
        )
        or state.get("terminal_reason") is not None
    )

    if is_final_save:
        # Delete stale candidate files but retain recording segments already
        # committed for this active interview (for example, before refresh).
        try:
            if check_candidate_folder_exists(resume_id):
                result = delete_candidate_folder(
                    resume_id,
                    preserve_blob_names=state.get("recording_blob_names", []),
                )
                print(f"[AutoSave] Folder cleaned — {result['deleted']} old blob(s) removed")
        except Exception as e:
            print(f"[AutoSave] Folder cleanup warning: {e}")

        fresh_ts        = recording_timestamp or datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
        safe_rid        = re.sub(r"[^A-Za-z0-9_\-.]", "_", resume_id)
        new_blob        = f"{safe_rid}/transcription_{fresh_ts}.json"
        state["transcription_blob_name"] = new_blob
        state["final_folder_ts"]         = fresh_ts
        fixed_blob_name = new_blob
        print(f"[AutoSave] Final/Terminal save ({save_reason}) — new path: {new_blob}")
    else:
        # Skip background saves if the session is already finalized
        if state.get("final_folder_ts"):
            print(f"[AutoSave] Skipping background save — session already finalized")
            return True
        fixed_blob_name = state.get("transcription_blob_name")

    payload = build_transcription_payload(sid, state, save_reason)
    try:
        blob_info = upload_transcription(resume_id, payload, fixed_blob_name=fixed_blob_name)
        print(f"[AutoSave] {save_reason} — {len(payload['transcription'])} turns -> {blob_info['blob_url']}")
        return True
    except Exception as e:
        print(f"[AutoSave] FAILED ({save_reason}): {e}")
        return False


def save_turn_async(sid: str, state: dict) -> None:
    """
    Fire-and-forget background transcription save triggered after every turn.
    Runs in a daemon thread so it never blocks the HTTP response.
    Skipped entirely if the session is already inactive or finalized,
    preventing race conditions with the final save.
    """
    if not state.get("active", True) or state.get("final_folder_ts"):
        return   # interview ended — final save will handle it
    def _do():
        try:
            auto_save_session(sid, state, save_reason="background")
        except Exception as e:
            print(f"[TurnSave] Failed for sid={sid[:8]}: {e}")
    threading.Thread(target=_do, daemon=True).start()


# ══════════════════════════════════════════════════════════════════════════════
# BACKGROUND SESSION CLEANUP DAEMON
# ══════════════════════════════════════════════════════════════════════════════

def _cleanup_sessions_task():
    """
    Runs every 10 minutes.  Saves + removes sessions that are either:
      • Marked inactive (interview ended normally server-side), OR
      • Older than 2 hours (abandoned / power cut / network drop).
    """
    while True:
        time.sleep(600)
        now       = datetime.datetime.now()
        to_delete = []

        with sessions_lock:
            for sid, state in interview_sessions.items():
                start_time = state.get("interview_start")
                stale      = (now - start_time).total_seconds() > 7200  # 2 h
                if not state.get("active") or stale:
                    to_delete.append((sid, dict(state)))   # snapshot for thread-safety
            for sid, _ in to_delete:
                del interview_sessions[sid]

        for sid, state in to_delete:
            if state.get("transcription") and not state.get("final_folder_ts"):
                # Session ended without a proper final save (abandoned / power cut).
                # Upload whatever transcription we have as a background save so
                # it is not lost.  Never delete blobs — recordings stay untouched.
                print(f"[Cleanup] Session {sid[:8]} has no final save — uploading transcript…")
                auto_save_session(sid, state, save_reason="background")
            else:
                print(f"[Cleanup] Session {sid[:8]} already finalized — no upload needed")
            print(f"[Cleanup] Removed session {sid[:8]} from memory")


# Start the cleanup daemon once when this module is imported
_cleanup_thread = threading.Thread(target=_cleanup_sessions_task, daemon=True)
_cleanup_thread.start()
