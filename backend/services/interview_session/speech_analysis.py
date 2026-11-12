"""
speech_analysis.py
===================
GPT-backed analysis of live candidate speech:
  - semantic_vad_check       — combined speech-detection + completeness check
  - analyze_candidate_speech — decides whether the AI should interrupt the candidate

Moved verbatim from interview_session.py (originally the "SEMANTIC VAD" and
"AI INTERRUPT — CANDIDATE ANALYSIS" sections).
"""

import re
import json

from config import openai_client, AZURE_OAI_DEPLOYMENT, SEMANTIC_VAD_MIN_WORDS
from services.cost_tracker import cost_context
from services.interview_session.phases_config import PHASES
from services.interview_session.prompts import _VAD_SYS, _CANDIDATE_ANALYSIS_SYS

# ══════════════════════════════════════════════════════════════════════════════
# SEMANTIC VAD
# ══════════════════════════════════════════════════════════════════════════════

def semantic_vad_check(text: str, is_final: bool = False) -> dict:
    """
    Single GPT call that combines speech-detection + completeness check.
    Returns dict: {is_speech, is_complete, reason}
    """
    text  = text.strip()
    words = len(text.split())
    if words < SEMANTIC_VAD_MIN_WORDS:
        return {"is_speech": False, "is_complete": False, "reason": "too_short"}
    try:
        with cost_context(purpose="semantic_vad"):
            r = openai_client.chat.completions.create(
                model=AZURE_OAI_DEPLOYMENT, max_tokens=5, temperature=0,
                messages=[
                    {"role": "system", "content": _VAD_SYS},
                    {"role": "user",   "content": f'Transcript: "{text}"'},
                ],
            )
        label       = r.choices[0].message.content.strip().upper()
        parts       = label.split()
        is_speech   = parts[0].startswith("SPEECH") if parts else True
        is_complete = (
            parts[1].startswith("COMPLETE") if len(parts) > 1 else False
        ) if is_final else False
    except Exception as e:
        print(f"[VAD] error: {e}")
        is_speech, is_complete = True, is_final
        label = "ERROR"
    if not is_speech:
        return {"is_speech": False, "is_complete": False, "reason": label}
    return {"is_speech": True, "is_complete": is_complete, "reason": label}


# ══════════════════════════════════════════════════════════════════════════════
# AI INTERRUPT — CANDIDATE ANALYSIS
# ══════════════════════════════════════════════════════════════════════════════

# Phases where we SKIP AI interrupt analysis (short exchanges, confirmations)
_NO_INTERRUPT_PHASES = {"GREETING", "ROLE_CONFIRMATION", "CANDIDATE_QUESTIONS", "CLOSING"}


def analyze_candidate_speech(state: dict, partial_text: str) -> dict:
    """
    Content-quality based analysis to determine if the AI should interrupt
    the candidate. NOT time-based — purely evaluates what the candidate said.

    Returns: {should_interrupt: bool, reason: str, interrupt_phrase: str}
    """
    current_phase = PHASES[state.get("current_phase", 0)]
    if current_phase in _NO_INTERRUPT_PHASES:
        return {"should_interrupt": False, "reason": "phase_excluded", "interrupt_phrase": ""}

    # Find the last question the AI asked
    last_question = ""
    for msg in reversed(state.get("conversation", [])):
        if msg["role"] == "assistant":
            last_question = msg["content"]
            break

    if not last_question:
        return {"should_interrupt": False, "reason": "no_question_context", "interrupt_phrase": ""}

    word_count = len(partial_text.strip().split())

    # Never interrupt before 150 words — guarantees the candidate has given
    # a substantive answer before we cut in (fixes "interrupted at 60 words" bug)
    MIN_WORDS_TO_INTERRUPT = 300
    if word_count < MIN_WORDS_TO_INTERRUPT:
        return {"should_interrupt": False, "reason": f"too_short ({word_count}<{MIN_WORDS_TO_INTERRUPT})", "interrupt_phrase": ""}

    analysis_prompt = (
        f"Phase: {current_phase}\n"
        f"AI question: \"{last_question}\"\n"
        f"Candidate response so far ({word_count} words):\n\"{partial_text}\""
    )

    try:
        with cost_context(purpose="interrupt_analysis",
                          session_id=state.get("session_id"),
                          resume_id=state.get("resume_id")):
            r = openai_client.chat.completions.create(
                model=AZURE_OAI_DEPLOYMENT, max_tokens=80, temperature=0,
                messages=[
                    {"role": "system", "content": _CANDIDATE_ANALYSIS_SYS},
                    {"role": "user",   "content": analysis_prompt},
                ],
            )
        raw = r.choices[0].message.content.strip()
        # Strip markdown fences if model includes them despite instructions
        raw = re.sub(r"```(?:json)?|```", "", raw).strip()
        result = json.loads(raw)
        should_interrupt = result.get("decision") == "INTERRUPT"
        # Always enforce the conciseness reminder — append it if GPT omitted it
        _CONCISE_REMINDER = "Please keep your answers short and concise."
        raw_phrase = result.get("interrupt_phrase", "") if should_interrupt else ""
        if should_interrupt:
            if _CONCISE_REMINDER.lower() not in raw_phrase.lower():
                raw_phrase = (raw_phrase.rstrip(". ") + ". " if raw_phrase else "") + _CONCISE_REMINDER
        return {
            "should_interrupt": should_interrupt,
            "reason":           result.get("reason", ""),
            "interrupt_phrase": raw_phrase,
        }
    except Exception as e:
        print(f"[AnalyzeCandidate] Error: {e}")
        return {"should_interrupt": False, "reason": "error", "interrupt_phrase": ""}
