"""Silence handling and AI-initiated interrupts: semantic VAD, nudges when
the candidate goes quiet, and deciding whether the AI should cut in."""

import json
import datetime

from flask import request, jsonify, Response

from config import interview_sessions, sessions_lock
from services.interview_session import (
    PHASES,
    semantic_vad_check,
    analyze_candidate_speech,
    stream_nudge,
    stream_gpt_sentences,
    save_turn_async,
    _phase_ctx,
    _should_advance,
    _cover,
)

from . import interview_bp


@interview_bp.route("/api/semanticVad", methods=["POST"])
def api_semantic_vad():
    data     = request.get_json(silent=True) or {}
    text     = (data.get("text") or "").strip()
    is_final = bool(data.get("is_final", False))
    if not text:
        return jsonify({"is_speech": False, "is_complete": False, "reason": "empty"})
    return jsonify(semantic_vad_check(text, is_final=is_final))


@interview_bp.route("/api/nudgeCandidate", methods=["POST"])
def api_nudge_candidate():
    """
    Called by the frontend when the silence-watch system determines the
    candidate is stuck, silent, or has trailed off.

    POST body:
      {
        "session_id":     "...",
        "nudge_type":     "rephrase" | "move_on" | "post_silence",
        "candidate_text": "partial text candidate said this turn (may be empty)"
      }

    nudge_type semantics:
      rephrase     → candidate was silent after the question;
                     AI gently rephrases / offers a hint; stays on same question.
      move_on      → candidate remained silent even after rephrase nudge;
                     AI acknowledges gracefully and moves to next question.
      post_silence → candidate spoke some words then trailed off;
                     AI acknowledges what was said, asks if they want to continue
                     or pivots naturally to the next question.

    SSE response:
      data: {"type":"sentence","text":"..."}   (one or more)
      data: {"type":"done","interview_ended":bool}
    """
    data           = request.get_json(silent=True) or {}
    sid            = data.get("session_id", "")
    nudge_type     = data.get("nudge_type", "rephrase")
    candidate_text = (data.get("candidate_text") or "").strip()

    with sessions_lock:
        state = interview_sessions.get(sid)
    if not state:
        return jsonify({"error": "Session not found"}), 404
    if not state["active"]:
        return Response(
            f"data: {json.dumps({'type': 'done', 'interview_ended': True})}\n\n",
            content_type="text/event-stream",
        )

    if nudge_type not in ("rephrase", "move_on", "post_silence"):
        nudge_type = "rephrase"

    print(
        f"[Nudge] sid={sid[:8]} type={nudge_type} "
        f"candidate_words={len(candidate_text.split()) if candidate_text else 0}"
    )

    return Response(
        stream_nudge(state, sid, nudge_type, candidate_text),
        content_type="text/event-stream",
    )


@interview_bp.route("/api/analyzeCandidate", methods=["POST"])
def api_analyze_candidate():
    """
    Called by the frontend every N words while the candidate is speaking.
    Returns whether the AI should interrupt and the phrase to use.

    POST body: { "session_id": "...", "partial_text": "accumulated candidate speech" }
    Response:  { "should_interrupt": bool, "reason": str, "interrupt_phrase": str }
    """
    data         = request.get_json(silent=True) or {}
    sid          = data.get("session_id", "")
    partial_text = (data.get("partial_text") or "").strip()

    with sessions_lock:
        state = interview_sessions.get(sid)
    if not state:
        return jsonify({"error": "Session not found"}), 404
    if not partial_text:
        return jsonify({"should_interrupt": False, "reason": "empty", "interrupt_phrase": ""})

    result = analyze_candidate_speech(state, partial_text)
    print(
        f"[AIInterrupt] sid={sid[:8]} words={len(partial_text.split())} "
        f"decision={'INTERRUPT' if result['should_interrupt'] else 'CONTINUE'} "
        f"reason={result['reason']}"
    )
    return jsonify(result)


@interview_bp.route("/api/aiInterruptStream", methods=["POST"])
def api_ai_interrupt_stream():
    """
    Called when the AI has decided to interrupt the candidate.
    Records the partial candidate speech, then streams the next AI question.

    POST body:
      {
        "session_id":      "...",
        "partial_text":    "what candidate said before being cut off",
        "interrupt_phrase": "the short phrase the avatar will speak first"
      }

    SSE stream: same format as /api/userResponseStream
      data: {"type":"sentence","text":"..."}
      data: {"type":"done","interview_ended":bool}
    """
    data          = request.get_json(silent=True) or {}
    sid           = data.get("session_id", "")
    partial_text  = (data.get("partial_text")  or "").strip()
    int_phrase    = (data.get("interrupt_phrase") or "").strip()

    with sessions_lock:
        state = interview_sessions.get(sid)
    if not state:
        return jsonify({"error": "Session not found"}), 404
    if not state["active"]:
        return Response(
            f"data: {json.dumps({'type': 'done', 'interview_ended': True})}\n\n",
            content_type="text/event-stream",
        )

    # Record the partial candidate answer we have so far
    if partial_text:
        state["transcription"].append({
            "speaker":   "Candidate",
            "text":      partial_text,
            "timestamp": datetime.datetime.now().strftime("%H:%M:%S"),
            "phase":     PHASES[state["current_phase"]],
            "note":      "ai_interrupted",
        })

    # Build context: tell GPT to skip the interrupted question and ask the next one
    ctx = (
        f"[You interrupted the candidate who was saying: '{partial_text[:200]}'. "
        f"Do NOT repeat or finish the question you were asking. Ask a completely new next question.]"
        if partial_text
        else "[Ask your next question now.]"
    )
    state["conversation"].append({"role": "user", "content": ctx})
    _cover(state, partial_text)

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

    # interrupt_prefix is emitted as an isolated event FIRST so TTS speaks
    # it fully before the next question begins — fixes "phrase swallowed" bug.
    return Response(
        stream_gpt_sentences(msgs, state, sid, interrupt_prefix=int_phrase or None),
        content_type="text/event-stream",
    )
