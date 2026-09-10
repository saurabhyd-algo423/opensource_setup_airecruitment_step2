"""
text_helpers.py
================
Pure-Python, zero-API-cost text classifiers used throughout the interview
flow — none of these call GPT:
  - Role-confirmation yes/no/confusion detection
  - Repeat-question request detection
  - Candidate answer quality evaluation (incomplete / too_long / ok)
  - get_remaining_text — used to compute what was left unspoken on interrupt

Moved verbatim from interview_session.py (originally split across the
"ROLE CONFIRMATION KEYWORD LISTS", "TEXT / ROLE-CONFIRMATION HELPERS",
"Repeat-question detection", and "ANSWER EVALUATION" sections, plus
get_remaining_text from the "STREAMING AI RESPONSE" section).
"""

import re

# ══════════════════════════════════════════════════════════════════════════════
# ROLE CONFIRMATION KEYWORD LISTS
# ══════════════════════════════════════════════════════════════════════════════

ROLE_CONFIRM_YES = [
    "yes", "yeah", "yep", "sure", "okay", "ok", "correct", "right",
    "i am ready", "i'm ready", "ready to proceed", "yes i want to continue",
    "i want to continue", "continue", "proceed", "let's continue",
    "lets continue", "go ahead",
]

ROLE_CONFIRM_NO = [
    "no", "nope", "not ready", "do not proceed", "don't proceed",
    "dont proceed", "do not want to proceed", "don't want to proceed",
    "dont want to proceed", "i do not want to proceed", "i don't want to proceed",
    "i dont want to proceed", "not interested", "not this role", "wrong role",
    "wrong interview", "i decline", "i refuse", "stop", "end interview",
]

ROLE_CONFUSION_HINTS = [
    "different role", "another role", "other role", "wrong role",
    "wrong interview", "thought this was", "i thought this was",
    "i was expecting", "i applied for", "for a different role",
    "for another role", "for some other role",
]

# ══════════════════════════════════════════════════════════════════════════════
# TEXT / ROLE-CONFIRMATION HELPERS
# ══════════════════════════════════════════════════════════════════════════════

def _normalize_text(text: str) -> str:
    """Collapse whitespace, strip, lowercase."""
    return re.sub(r"\s+", " ", (text or "").strip().lower())


def _contains_any(text: str, patterns: list) -> bool:
    return any(p in text for p in patterns)


def is_role_confirmation_yes(text: str) -> bool:
    return _contains_any(_normalize_text(text), ROLE_CONFIRM_YES)


def is_role_confirmation_no(text: str) -> bool:
    return _contains_any(_normalize_text(text), ROLE_CONFIRM_NO)


def has_role_confusion(text: str, expected_role: str) -> bool:
    t        = _normalize_text(text)
    expected = _normalize_text(expected_role)
    if _contains_any(t, ROLE_CONFUSION_HINTS):
        return True
    if (any(token in t for token in ["role", "position", "interview", "job"])
            and expected and expected not in t):
        return True
    return False


# ── Repeat-question detection ─────────────────────────────────────────────────

_REPEAT_PHRASES = [
    "repeat the question",
    "repeat that",
    "say that again",
    "can you repeat",
    "could you repeat",
    "please repeat",
    "come again",
    "say again",
    "pardon",
    "didn't catch",
    "didn't hear",
    "couldn't hear",
    "couldn't catch",
    "not clear",
    "what was the question",
    "what's the question",
    "what is the question",
    "can you ask again",
    "could you ask again",
    "please ask again",
    "one more time",
    "once more",
    "repeat please",
    "i didn't understand",
    "i don't understand the question",
    "can you rephrase",
    "could you rephrase",
    "please rephrase",
]


def is_repeat_request(text: str) -> bool:
    """Return True if the candidate is asking the AI to repeat its last question."""
    return _contains_any(_normalize_text(text), _REPEAT_PHRASES)


_END_INTERVIEW_PHRASES = [
    "end interview",
    "end the interview",
    "stop interview",
    "stop the interview",
    "finish interview",
    "finish the interview",
    "i am done",
    "i'm done",
    "i am finished",
    "i'm finished",
    "end the session",
    "finish the session",
]


def is_end_interview_request(text: str) -> bool:
    """Return True when the candidate explicitly asks to end the interview."""
    return _contains_any(_normalize_text(text), _END_INTERVIEW_PHRASES)


# ══════════════════════════════════════════════════════════════════════════════
# ANSWER EVALUATION — pure Python, zero latency, no extra API call
# ══════════════════════════════════════════════════════════════════════════════

_INCOMPLETE_ENDINGS = (
    ", and", ", but", ", so", ", because", ", which", ", that",
    ", or", ", nor", "and", "but", "so", "because", "like",
    "um", "uh", "hmm", "...", "…",
)

def evaluate_candidate_answer(text: str) -> str:
    """
    Pure-Python answer quality check — runs before every GPT call, zero cost.

    Returns:
      'incomplete'  — candidate trailed off mid-sentence (< 25 words + no ending punctuation)
      'too_long'    — answer exceeds 500 words
      'ok'          — answer is complete and reasonable length
    """
    stripped   = text.strip()
    word_count = len(stripped.split())

    # Too long?
    if word_count > 500:
        return "too_long"

    # Incomplete: short AND no sentence-ending punctuation AND ends on a filler/conjunction
    has_ending = stripped.endswith((".", "?", "!"))
    ends_mid   = any(stripped.lower().endswith(e) for e in _INCOMPLETE_ENDINGS)
    if not has_ending and ends_mid and word_count < 25:
        return "incomplete"

    return "ok"


# ══════════════════════════════════════════════════════════════════════════════
# INTERRUPT HELPER
# ══════════════════════════════════════════════════════════════════════════════

def get_remaining_text(full_text: str, word_idx: int) -> str:
    """Return the portion of full_text starting at word_idx (used for interrupts)."""
    if not full_text or word_idx < 0:
        return ""
    words = full_text.split()
    return " ".join(words[max(0, word_idx - 1):]) if word_idx < len(words) else ""
