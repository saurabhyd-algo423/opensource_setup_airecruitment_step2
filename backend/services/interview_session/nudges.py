"""
nudges.py
=========
Handling a silent or stuck candidate:
  - generate_nudge — generates a single contextual nudge sentence
  - stream_nudge    — streams the nudge as SSE, then (for move_on / post_silence)
                       follows up with the next GPT question
  - _cover_text     — alias used internally in stream_nudge (avoids circular
                       ref with _cover, kept exactly as in the original)

Moved verbatim from interview_session.py (originally the "NUDGE GENERATION —
silence / stuck candidate handler" section).
"""

import json
import datetime

from config import openai_client, AZURE_OAI_DEPLOYMENT
from services.cost_tracker import cost_context
from services.interview_session.phases_config import PHASES
from services.interview_session.prompts import _NUDGE_PROMPTS
from services.interview_session.phase_manager import _phase_ctx, _should_advance, _cover
from services.interview_session.transcription import save_turn_async
from services.interview_session.response_generation import _SENTENCE_ENDS


from services.cost_tracker import cost_context


from services.cost_tracker import cost_context


def generate_nudge(state: dict, nudge_type: str, candidate_text: str = "") -> str:
    """
    Generate a single contextual nudge sentence for a silent or stuck candidate.
    Returns plain text (no markdown, no question mark enforced).

    nudge_type: 'rephrase' | 'move_on' | 'post_silence'
    candidate_text: optional partial speech the candidate produced this turn.
    """
    phase       = PHASES[state.get("current_phase", 0)]
    instruction = _NUDGE_PROMPTS.get(nudge_type, _NUDGE_PROMPTS["rephrase"])

    # Find the last AI question
    last_q = ""
    for msg in reversed(state.get("conversation", [])):
        if msg["role"] == "assistant":
            last_q = msg["content"]
            break

    user_content = f"Phase: {phase}\nYour last question: \"{last_q}\""
    if candidate_text:
        user_content += f"\nCandidate's partial response: \"{candidate_text[:300]}\""

    try:
        with cost_context(purpose="nudge", session_id=state.get("session_id"),
                          resume_id=state.get("resume_id")):
            r = openai_client.chat.completions.create(
                model=AZURE_OAI_DEPLOYMENT, max_tokens=60, temperature=0.7,
                messages=[
                    {"role": "system", "content": instruction},
                    {"role": "user",   "content": user_content},
                ],
            )
        return r.choices[0].message.content.strip()
    except Exception as e:
        print(f"[Nudge] Error: {e}")
        # Safe fallbacks
        fallbacks = {
            "rephrase":    "No problem — feel free to start wherever you are most comfortable.",
            "move_on":     "That's completely fine — let's move on to the next topic.",
            "post_silence": "Great, thank you — feel free to continue or we can move on.",
        }
        return fallbacks.get(nudge_type, "Let's continue.")


def stream_nudge(state: dict, sid: str, nudge_type: str, candidate_text: str = ""):
    """
    Generator that streams a nudge as SSE, then (for move_on / post_silence)
    follows up with the next GPT question.

    Yields same SSE format as stream_gpt_sentences:
      data: {"type":"sentence","text":"..."}
      data: {"type":"done","interview_ended":bool}
    """
    # 1. Generate and emit the nudge phrase immediately
    nudge_phrase = generate_nudge(state, nudge_type, candidate_text)
    if nudge_phrase:
        yield f"data: {json.dumps({'type': 'sentence', 'text': nudge_phrase})}\n\n"

    # 2. For move_on and post_silence, also stream the next AI question
    if nudge_type in ("move_on", "post_silence"):
        # Record partial candidate text if we have it
        if candidate_text:
            state["transcription"].append({
                "speaker":   "Candidate",
                "text":      candidate_text,
                "timestamp": datetime.datetime.now().strftime("%H:%M:%S"),
                "phase":     PHASES[state["current_phase"]],
                "note":      f"nudge_{nudge_type}_partial",
            })
            state["conversation"].append({"role": "user", "content": candidate_text})
            _cover_text(state, candidate_text)

        ctx = (
            f"[Nudge: candidate was silent / trailing off. "
            f"You just said: '{nudge_phrase}'. Now ask your next question naturally.]"
        )
        state["conversation"].append({"role": "user", "content": ctx})

        if _should_advance(state) and state["current_phase"] < len(PHASES) - 1:
            state["current_phase"] += 1
            state["qa_count"]      = 0
            state["phase_start"]   = datetime.datetime.now()

        if PHASES[state["current_phase"]] == "CLOSING" and state["qa_count"] >= 1:
            state["active"] = False
            save_turn_async(sid, state)
            yield f"data: {json.dumps({'type': 'done', 'interview_ended': True})}\n\n"
            return

        msgs = state["conversation"].copy()
        msgs.append({"role": "system", "content": _phase_ctx(state)})

        # Stream GPT next question (re-using core stream logic inline)
        collected     = []
        question_sent = False
        try:
            with cost_context(purpose="nudge", session_id=sid,
                              resume_id=state.get("resume_id")):
                stream = openai_client.chat.completions.create(
                    model=AZURE_OAI_DEPLOYMENT, max_tokens=150,
                    temperature=0.7, messages=msgs, stream=True,
                )
            for chunk in stream:
                if not chunk.choices: continue
                delta = chunk.choices[0].delta
                if not delta or not delta.content: continue
                token = delta.content
                collected.append(token)
                if question_sent: continue
                ch = token.rstrip()
                if ch and ch[-1] in _SENTENCE_ENDS:
                    sentence = "".join(collected).strip()
                    if sentence:
                        yield f"data: {json.dumps({'type': 'sentence', 'text': sentence})}\n\n"
                        if "?" in sentence:
                            question_sent = True
                        collected = []
            # flush
            if not question_sent:
                remainder = "".join(collected).strip()
                if remainder:
                    yield f"data: {json.dumps({'type': 'sentence', 'text': remainder})}\n\n"
        except Exception as e:
            print(f"[Nudge stream] GPT error: {e}")

        full_ai = nudge_phrase + " " + "".join(collected)
        state["conversation"].append({"role": "assistant", "content": full_ai.strip()})
        state["qa_count"] += 1
        state["last_spoken_text"]   = full_ai.strip()
        state["interrupt_word_idx"] = -1
        state["remaining_text"]     = ""
        _cover_text(state, full_ai)
        state["transcription"].append({
            "speaker":   "AI",
            "text":      full_ai.strip(),
            "timestamp": datetime.datetime.now().strftime("%H:%M:%S"),
            "phase":     PHASES[state["current_phase"]],
            "note":      f"nudge_{nudge_type}",
        })
        save_turn_async(sid, state)

    elif nudge_type == "rephrase":
        # Just record the nudge phrase itself in conversation/transcription
        state["conversation"].append({"role": "assistant", "content": nudge_phrase})
        state["transcription"].append({
            "speaker":   "AI",
            "text":      nudge_phrase,
            "timestamp": datetime.datetime.now().strftime("%H:%M:%S"),
            "phase":     PHASES[state["current_phase"]],
            "note":      "nudge_rephrase",
        })
        save_turn_async(sid, state)

    yield f"data: {json.dumps({'type': 'done', 'interview_ended': not state['active']})}\n\n"


def _cover_text(state: dict, text: str) -> None:
    """Alias used internally in stream_nudge (avoids circular ref with _cover)."""
    _cover(state, text)
