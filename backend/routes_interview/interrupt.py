"""Interrupt handling: recording where the candidate cut the avatar off,
then resuming with the next question (blocking and SSE variants)."""

import json
import datetime

from flask import request, jsonify, Response

from config import interview_sessions, sessions_lock
from services.interview_session import (
    PHASES,
    get_remaining_text,
    get_ai_response,
    stream_gpt_sentences,
    save_turn_async,
    _phase_ctx,
    _should_advance,
    _cover,
)

from . import interview_bp


@interview_bp.route("/api/notifyInterrupt", methods=["POST"])
def api_notify_interrupt():
    """Record the word index at which the candidate interrupted the avatar."""
    data = request.get_json(silent=True) or {}
    sid  = data.get("session_id", "")
    wi   = int(data.get("word_index", -1))

    with sessions_lock:
        state = interview_sessions.get(sid)
    if not state:
        return jsonify({"error": "Session not found"}), 404

    state["interrupt_word_idx"] = wi
    rem = get_remaining_text(state["last_spoken_text"], wi)
    state["remaining_text"] = rem
    return jsonify({"ok": True, "remaining_preview": rem[:80]})


@interview_bp.route("/api/resumeAfterInterrupt", methods=["POST"])
def api_resume_after_interrupt():
    """Blocking: acknowledge the interrupt then generate the next question."""
    data = request.get_json(silent=True) or {}
    sid  = data.get("session_id", "")
    text = (data.get("text") or "").strip()

    with sessions_lock:
        state = interview_sessions.get(sid)
    if not state:
        return jsonify({"error": "Session not found"}), 404
    if not state["active"]:
        return jsonify({"ai_response": "", "interview_ended": True})

    state["remaining_text"]     = ""
    state["interrupt_word_idx"] = -1
    state["transcription"].append({
        "speaker":   "Candidate",
        "text":      text,
        "timestamp": datetime.datetime.now().strftime("%H:%M:%S"),
        "phase":     PHASES[state["current_phase"]],
        "note":      "after_interrupt",
    })

    # Skip the interrupted question entirely — move straight to the next one
    ctx    = (f"[The candidate interrupted you. Ignore what you were saying. "
              f"The candidate said: '{text}'. Ask your next question now.]"
              if text else "[The candidate interrupted you. Ask your next question now.]")
    next_q = get_ai_response(state, ctx)
    save_turn_async(sid, state)
    return jsonify({
        "ai_response":     next_q,
        "interview_ended": not state["active"],
    })


@interview_bp.route("/api/resumeAfterInterruptStream", methods=["POST"])
def api_resume_after_interrupt_stream():
    """SSE stream: emit remaining text first, then GPT next question."""
    data = request.get_json(silent=True) or {}
    sid  = data.get("session_id", "")
    text = (data.get("text") or "").strip()

    with sessions_lock:
        state = interview_sessions.get(sid)
    if not state:
        return jsonify({"error": "Session not found"}), 404
    if not state["active"]:
        return Response(
            f"data: {json.dumps({'type': 'done', 'interview_ended': True})}\n\n",
            content_type="text/event-stream",
        )

    state["remaining_text"]     = ""
    state["interrupt_word_idx"] = -1
    state["transcription"].append({
        "speaker":   "Candidate",
        "text":      text,
        "timestamp": datetime.datetime.now().strftime("%H:%M:%S"),
        "phase":     PHASES[state["current_phase"]],
        "note":      "after_interrupt",
    })

    # Skip the interrupted question entirely — move straight to the next one
    ctx = (f"[The candidate interrupted you. Ignore what you were saying. "
           f"The candidate said: '{text}'. Ask your next question now.]"
           if text else "[The candidate interrupted you. Ask your next question now.]")
    state["conversation"].append({"role": "user", "content": ctx})
    _cover(state, text)

    if _should_advance(state) and state["current_phase"] < len(PHASES) - 1:
        state["current_phase"] += 1
        state["qa_count"]      = 0
        state["phase_start"]   = datetime.datetime.now()
    if PHASES[state["current_phase"]] == "CLOSING" and state["qa_count"] >= 1:
        state["active"] = False
        save_turn_async(sid, state)
        return Response(
            f"data: {json.dumps({'type': 'done', 'interview_ended': True})}\n\n",
            content_type="text/event-stream",
        )

    msgs = state["conversation"].copy()
    msgs.append({"role": "system", "content": _phase_ctx(state)})
    # No extra_prefix — do NOT replay any fragment of the interrupted question
    return Response(
        stream_gpt_sentences(msgs, state, sid),
        content_type="text/event-stream",
    )
