"""Candidate-answer turn handling: blocking and SSE-streaming variants."""

import json
import datetime

from flask import request, jsonify, Response

from config import interview_sessions, sessions_lock
from services.interview_session import (
    PHASES,
    is_role_confirmation_yes,
    is_role_confirmation_no,
    has_role_confusion,
    is_repeat_request,
    evaluate_candidate_answer,
    get_ai_response,
    stream_gpt_sentences,
    save_turn_async,
    _phase_ctx,
    _should_advance,
    _cover,
)

from . import interview_bp


@interview_bp.route("/api/userResponse", methods=["POST"])
def api_user_response():
    data  = request.get_json(silent=True) or {}
    sid   = data.get("session_id", "")
    text  = (data.get("text") or "").strip()

    with sessions_lock:
        state = interview_sessions.get(sid)
    if not state:
        return jsonify({"error": "Session not found"}), 404
    if not state["active"]:
        return jsonify({"ai_response": "", "interview_ended": True})
    state["last_active_timestamp"] = datetime.datetime.now()

    # Snapshot phase BEFORE any advance so the candidate answer is logged
    # under the phase the question was asked in (Fix 3)
    candidate_phase_label = PHASES[state["current_phase"]]
    state["transcription"].append({
        "speaker":   "Candidate",
        "text":      text,
        "timestamp": datetime.datetime.now().strftime("%H:%M:%S"),
        "phase":     candidate_phase_label,
    })

    # ── Role confirmation (ROLE_CONFIRMATION phase) ───────────────────────────
    if PHASES[state["current_phase"]] == "ROLE_CONFIRMATION":
        expected_role = state.get("job_title", "")
        spoken_text   = text.strip()

        if state.get("awaiting_role_confirmation", False):
            if is_role_confirmation_no(spoken_text):
                farewell = "I understand. Our HR will contact you soon. Thank you for your time."
                state["active"] = False
                state["awaiting_role_confirmation"] = False
                return jsonify({"ai_response": farewell, "interview_ended": True})
            if is_role_confirmation_yes(spoken_text):
                state["awaiting_role_confirmation"] = False
                state["role_mismatch_confirmed"]    = False
                state["current_phase"] += 1
                state["qa_count"]      = 0
                state["phase_start"]   = datetime.datetime.now()
                ai_text = get_ai_response(state, text)
                return jsonify({"ai_response": ai_text, "interview_ended": not state["active"]})
            confirm_q = (f"This interview is for the role of {expected_role}. "
                         "Would you like to continue with this interview?")
            return jsonify({"ai_response": confirm_q, "interview_ended": False})

        if is_role_confirmation_no(spoken_text):
            state["active"] = False
            farewell = "I understand. Our HR will contact you soon. Thank you for your time."
            return jsonify({"ai_response": farewell, "interview_ended": True})

        if has_role_confusion(spoken_text, expected_role):
            state["awaiting_role_confirmation"] = True
            state["role_mismatch_confirmed"]    = True
            confirm_q = (f"I understand there might be some confusion. "
                         f"This interview is for the role of {expected_role}. "
                         "Would you like to proceed with the interview for this role?")
            return jsonify({"ai_response": confirm_q, "interview_ended": False})

        if is_role_confirmation_yes(spoken_text):
            state["awaiting_role_confirmation"] = False
            state["role_mismatch_confirmed"]    = False
            state["current_phase"] += 1
            state["qa_count"]      = 0
            state["phase_start"]   = datetime.datetime.now()
            ai_text = get_ai_response(state, text)
            return jsonify({"ai_response": ai_text, "interview_ended": not state["active"]})

        state["awaiting_role_confirmation"] = True
        confirm_q = (f"This interview is for the role of {expected_role}. "
                     "Would you like to continue with this interview?")
        return jsonify({"ai_response": confirm_q, "interview_ended": False})

    # ── Repeat-question request ───────────────────────────────────────────────
    if is_repeat_request(text):
        last_q = ""
        for msg in reversed(state["conversation"]):
            if msg["role"] == "assistant":
                last_q = msg["content"]
                break
        if last_q:
            repeat_response = "Sure, let me repeat that. " + last_q
            state["transcription"].append({
                "speaker":   "AI",
                "text":      repeat_response,
                "timestamp": datetime.datetime.now().strftime("%H:%M:%S"),
                "phase":     PHASES[state["current_phase"]],
                "note":      "repeat_question",
            })
            save_turn_async(sid, state)
            return jsonify({"ai_response": repeat_response, "interview_ended": False})

    # ── Explicit end-interview command ────────────────────────────────────────
    if any(p in text.lower() for p in ["end interview", "stop interview", "finish interview"]):
        farewell = ("Thank you so much for your time today. It was a real pleasure. "
                    "We will be in touch about next steps. Have a wonderful day!")
        state["active"] = False
        save_turn_async(sid, state)
        return jsonify({"ai_response": farewell, "interview_ended": True})

    # ── Answer evaluation (Idea 3 — pure Python, zero latency) ─────────────
    answer_quality = evaluate_candidate_answer(text)
    if answer_quality == "incomplete":
        incomplete_response = "Sure, go ahead and complete your thought."
        state["transcription"].append({
            "speaker":   "AI",
            "text":      incomplete_response,
            "timestamp": datetime.datetime.now().strftime("%H:%M:%S"),
            "phase":     PHASES[state["current_phase"]],
            "note":      "answer_incomplete",
        })
        save_turn_async(sid, state)
        return jsonify({"ai_response": incomplete_response, "interview_ended": False})
    if answer_quality == "too_long":
        toolong_response = "Thank you for that detailed answer. Could you give a shorter and more focused response?"
        state["transcription"].append({
            "speaker":   "AI",
            "text":      toolong_response,
            "timestamp": datetime.datetime.now().strftime("%H:%M:%S"),
            "phase":     PHASES[state["current_phase"]],
            "note":      "answer_too_long",
        })
        save_turn_async(sid, state)
        return jsonify({"ai_response": toolong_response, "interview_ended": False})

    # ── Normal interview turn ─────────────────────────────────────────────────
    ai_text = get_ai_response(state, text)
    save_turn_async(sid, state)
    return jsonify({"ai_response": ai_text, "interview_ended": not state["active"]})


@interview_bp.route("/api/userResponseStream", methods=["POST"])
def api_user_response_stream():
    """Stream AI reply sentence-by-sentence as Server-Sent Events."""
    data          = request.get_json(silent=True) or {}
    sid           = data.get("session_id", "")
    text          = (data.get("text") or "").strip()
    tts_complete  = bool(data.get("tts_complete", True))   # frontend sets False while TTS playing

    with sessions_lock:
        state = interview_sessions.get(sid)
    if not state:
        return jsonify({"error": "Session not found"}), 404
    if not state["active"]:
        return Response(
            f"data: {json.dumps({'type': 'done', 'interview_ended': True})}\n\n",
            content_type="text/event-stream",
        )
    state["last_active_timestamp"] = datetime.datetime.now()

    # ── Bug 1 guard: reject candidate speech that arrived while TTS was still
    #    playing — this is the STT/TTS race that caused duplicate answers.
    #    The frontend should send tts_complete=False when it detects the
    #    candidate spoke while the AI was still talking.
    if not tts_complete:
        def _wait_stream():
            yield f"data: {json.dumps({'type': 'tts_still_playing', 'text': ''})}\n\n"
            yield f"data: {json.dumps({'type': 'done', 'interview_ended': False})}\n\n"
        return Response(_wait_stream(), content_type="text/event-stream")

    # Deduplicate: if this exact text was the last thing we logged, skip it
    last_candidate = next(
        (t for t in reversed(state["transcription"]) if t["speaker"] == "Candidate"), None
    )
    if last_candidate and last_candidate["text"] == text:
        def _dedup_stream():
            yield f"data: {json.dumps({'type': 'duplicate', 'text': ''})}\n\n"
            yield f"data: {json.dumps({'type': 'done', 'interview_ended': False})}\n\n"
        return Response(_dedup_stream(), content_type="text/event-stream")

    # Snapshot phase BEFORE any advance so the candidate answer is logged
    # under the phase the question was asked in (Fix 3)
    candidate_phase_label = PHASES[state["current_phase"]]
    state["transcription"].append({
        "speaker":   "Candidate",
        "text":      text,
        "timestamp": datetime.datetime.now().strftime("%H:%M:%S"),
        "phase":     candidate_phase_label,
    })

    # ── Repeat-question request (SSE) ────────────────────────────────────────
    if is_repeat_request(text):
        last_q = ""
        for msg in reversed(state["conversation"]):
            if msg["role"] == "assistant":
                last_q = msg["content"]
                break
        if last_q:
            repeat_response = "Sure, let me repeat that. " + last_q
            state["transcription"].append({
                "speaker":   "AI",
                "text":      repeat_response,
                "timestamp": datetime.datetime.now().strftime("%H:%M:%S"),
                "phase":     PHASES[state["current_phase"]],
                "note":      "repeat_question",
            })
            save_turn_async(sid, state)

            def _repeat_stream():
                yield f"data: {json.dumps({'type': 'sentence', 'text': repeat_response})}\n\n"
                yield f"data: {json.dumps({'type': 'done', 'interview_ended': False})}\n\n"
            return Response(_repeat_stream(), content_type="text/event-stream")

    # Explicit end-interview shortcut
    if any(p in text.lower() for p in ["end interview", "stop interview", "finish interview"]):
        farewell = ("Thank you so much for your time today. It was a real pleasure. "
                    "We will be in touch about next steps. Have a wonderful day!")
        state["active"] = False
        state["transcription"].append({
            "speaker":   "AI",
            "text":      farewell,
            "timestamp": datetime.datetime.now().strftime("%H:%M:%S"),
            "phase":     PHASES[state["current_phase"]],
        })
        save_turn_async(sid, state)

        def _farewell_stream():
            yield f"data: {json.dumps({'type': 'sentence', 'text': farewell})}\n\n"
            yield f"data: {json.dumps({'type': 'done', 'interview_ended': True})}\n\n"
        return Response(_farewell_stream(), content_type="text/event-stream")

    # ── Answer evaluation (Idea 3 — pure Python, zero latency) ─────────────
    answer_quality = evaluate_candidate_answer(text)
    if answer_quality == "incomplete":
        incomplete_response = "Sure, go ahead and complete your thought."
        state["transcription"].append({
            "speaker":   "AI",
            "text":      incomplete_response,
            "timestamp": datetime.datetime.now().strftime("%H:%M:%S"),
            "phase":     PHASES[state["current_phase"]],
            "note":      "answer_incomplete",
        })
        save_turn_async(sid, state)
        def _incomplete_stream():
            yield f"data: {json.dumps({'type': 'sentence', 'text': incomplete_response})}\n\n"
            yield f"data: {json.dumps({'type': 'done', 'interview_ended': False})}\n\n"
        return Response(_incomplete_stream(), content_type="text/event-stream")

    if answer_quality == "too_long":
        toolong_response = "Thank you for that detailed answer. Could you give a shorter and more focused response?"
        state["transcription"].append({
            "speaker":   "AI",
            "text":      toolong_response,
            "timestamp": datetime.datetime.now().strftime("%H:%M:%S"),
            "phase":     PHASES[state["current_phase"]],
            "note":      "answer_too_long",
        })
        save_turn_async(sid, state)
        def _toolong_stream():
            yield f"data: {json.dumps({'type': 'sentence', 'text': toolong_response})}\n\n"
            yield f"data: {json.dumps({'type': 'done', 'interview_ended': False})}\n\n"
        return Response(_toolong_stream(), content_type="text/event-stream")

    # Normal GPT turn
    state["conversation"].append({"role": "user", "content": text})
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
    return Response(stream_gpt_sentences(msgs, state, sid), content_type="text/event-stream")
