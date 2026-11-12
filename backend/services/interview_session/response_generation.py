"""
response_generation.py
=======================
Generating the AI interviewer's next question:
  - get_ai_response      — blocking version
  - stream_gpt_sentences  — streaming (SSE) version, one sentence at a time

Moved verbatim from interview_session.py (originally the "AI RESPONSE —
BLOCKING" and "STREAMING AI RESPONSE — SSE GENERATOR" sections).
"""

import json
import datetime
import traceback as _tb

from config import openai_client, AZURE_OAI_DEPLOYMENT
from services.cost_tracker import cost_context
from services.interview_session.phases_config import PHASES
from services.interview_session.phase_manager import _phase_ctx, _should_advance, _cover
from services.interview_session.transcription import save_turn_async

# ══════════════════════════════════════════════════════════════════════════════
# AI RESPONSE — BLOCKING
# ══════════════════════════════════════════════════════════════════════════════

def get_ai_response(state: dict, user_input: str = None) -> str:
    """
    Append user_input to the conversation, advance phase if needed,
    call GPT, record the reply in transcription, return the text.
    """
    if user_input:
        state["conversation"].append({"role": "user", "content": user_input})
        _cover(state, user_input)

    # Snapshot the phase BEFORE advancing so the transcript label reflects
    # which phase the AI question was actually generated in (Fix 3)
    phase_at_generation = PHASES[state["current_phase"]]

    if _should_advance(state) and state["current_phase"] < len(PHASES) - 1:
        state["current_phase"] += 1
        state["qa_count"]       = 0
        state["phase_start"]    = datetime.datetime.now()
        # Update snapshot to new phase if we just advanced
        phase_at_generation = PHASES[state["current_phase"]]

    if PHASES[state["current_phase"]] == "CLOSING" and state["qa_count"] >= 1:
        state["active"] = False
        return ""

    msgs = state["conversation"].copy()
    msgs.append({"role": "system", "content": _phase_ctx(state)})

    with cost_context(purpose="question_generation",
                      session_id=state.get("session_id"),
                      resume_id=state.get("resume_id")):
        r = openai_client.chat.completions.create(
            model=AZURE_OAI_DEPLOYMENT, max_tokens=150, temperature=0.7, messages=msgs)
    ai_text = r.choices[0].message.content.strip()

    # Enforce single-question rule
    if ai_text.count("?") > 1:
        ai_text = ai_text.split("?")[0] + "?"

    state["conversation"].append({"role": "assistant", "content": ai_text})
    state["qa_count"]          += 1
    state["last_spoken_text"]   = ai_text
    state["interrupt_word_idx"] = -1
    state["remaining_text"]     = ""
    _cover(state, ai_text)
    state["transcription"].append({
        "speaker":   "AI",
        "text":      ai_text,
        "timestamp": datetime.datetime.now().strftime("%H:%M:%S"),
        "phase":     phase_at_generation,   # always the phase this Q was generated in
    })
    return ai_text


# ══════════════════════════════════════════════════════════════════════════════
# STREAMING AI RESPONSE — SSE GENERATOR
# ══════════════════════════════════════════════════════════════════════════════

_SENTENCE_ENDS = frozenset("。！？；.!?;")


def stream_gpt_sentences(msgs, state: dict, sid: str,
                         extra_prefix: str = None,
                         interrupt_prefix: str = None):
    """
    Generator that streams the GPT response as Server-Sent Events,
    one sentence at a time.

    interrupt_prefix: the interrupt/conciseness phrase spoken BEFORE the next
      question. Emitted as its own isolated 'sentence' event so the frontend
      TTS finishes speaking it completely before the question begins. This
      prevents the phrase being swallowed when both play simultaneously.

    extra_prefix: legacy param — kept for backward compat, same behaviour.

    Yields:
      data: {"type":"sentence","text":"..."}\\n\\n   for each sentence
      data: {"type":"done","interview_ended":bool}\\n\\n when finished
      data: {"type":"error","message":"..."}\\n\\n on GPT failure

    Enforces the single-question rule: stops emitting after the first '?'.
    Updates state (conversation, transcription, covered_*) when done.
    """
    all_sent      = []
    collected     = []
    question_sent = False

    # Emit interrupt_prefix as a fully isolated sentence event FIRST.
    # The frontend must complete TTS for this before starting the next stream.
    if interrupt_prefix:
        yield f"data: {json.dumps({'type': 'interrupt_phrase', 'text': interrupt_prefix})}\n\n"
        all_sent.append(interrupt_prefix)

    if extra_prefix:
        all_sent.append(extra_prefix)
        yield f"data: {json.dumps({'type': 'sentence', 'text': extra_prefix})}\n\n"

    try:
        with cost_context(purpose="question_generation", session_id=sid,
                          resume_id=state.get("resume_id")):
            stream = openai_client.chat.completions.create(
                model=AZURE_OAI_DEPLOYMENT, max_tokens=150,
                temperature=0.7, messages=msgs, stream=True,
            )
        for chunk in stream:
            if not chunk.choices:
                continue
            delta = chunk.choices[0].delta
            if not delta or not delta.content:
                continue
            token = delta.content
            collected.append(token)
            if question_sent:
                continue
            ch = token.rstrip()
            if ch and ch[-1] in _SENTENCE_ENDS:
                sentence = "".join(collected).strip()
                if sentence:
                    all_sent.append(sentence)
                    yield f"data: {json.dumps({'type': 'sentence', 'text': sentence})}\n\n"
                    if "?" in sentence:
                        question_sent = True
                    collected = []

        # Flush any remaining tokens
        if not question_sent:
            remainder = "".join(collected).strip()
            if remainder:
                all_sent.append(remainder)
                yield f"data: {json.dumps({'type': 'sentence', 'text': remainder})}\n\n"

    except Exception as e:
        print(f"[Stream] GPT error: {e}")
        _tb.print_exc()
        yield f"data: {json.dumps({'type': 'error', 'message': str(e)})}\n\n"

    # ── Update session state ─────────────────────────────────────────────
    full_text = " ".join(all_sent)
    ai_only   = " ".join(all_sent[1:]) if (extra_prefix or interrupt_prefix) and len(all_sent) > 1 else full_text

    # Snapshot phase at time of writing — _should_advance may have already
    # run in the route handler before this generator was called (Fix 3)
    phase_label = PHASES[state["current_phase"]]

    state["conversation"].append({"role": "assistant", "content": ai_only})
    state["qa_count"]          += 1
    state["last_spoken_text"]   = full_text
    state["interrupt_word_idx"] = -1
    state["remaining_text"]     = ""
    _cover(state, full_text)
    state["transcription"].append({
        "speaker":   "AI",
        "text":      full_text,
        "timestamp": datetime.datetime.now().strftime("%H:%M:%S"),
        "phase":     phase_label,
    })
    save_turn_async(sid, state)

    yield f"data: {json.dumps({'type': 'done', 'interview_ended': not state['active']})}\n\n"
