"""
Transcript quality helpers: interview duration, Q&A grouping by phase, and
counting how many candidate answers actually had substance.

PHASE_ORDER imports the single source of truth from the refactored service
package instead of the legacy monolithic interview_session module.
"""
from collections import OrderedDict
from datetime import datetime
from typing import Any, Dict

from services.interview_session import PHASES as PHASE_ORDER


def extract_interview_duration(transcript_data: Dict[str, Any]) -> Dict[str, Any]:
    """
    Extract interview duration from transcript JSON.
    Strategy 1: top-level start_time / end_time.
    Strategy 2: first / last utterance timestamp.
    """
    result = {
        "interview_start": None, "interview_end": None,
        "duration_seconds": None, "duration_formatted": None,
        "duration_source": "unavailable",
    }

    def _fmt(s):
        h, r = divmod(s, 3600); m, s = divmod(r, 60)
        return f"{h}h {m}m" if h else (f"{m}m {s}s" if m else f"{s}s")

    raw_start = transcript_data.get("start_time")
    raw_end   = transcript_data.get("end_time")
    if raw_start and raw_end:
        for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%dT%H:%M:%S", "%Y-%m-%d %H:%M:%S.%f"):
            try:
                diff = int((datetime.strptime(raw_end, fmt) - datetime.strptime(raw_start, fmt)).total_seconds())
                if diff >= 0:
                    result.update({"interview_start": raw_start, "interview_end": raw_end,
                                   "duration_seconds": diff, "duration_formatted": _fmt(diff),
                                   "duration_source": "start_time/end_time fields"})
                    return result
            except ValueError:
                continue

    utterances = transcript_data.get("transcription", [])
    if isinstance(utterances, list) and len(utterances) >= 2:
        first_ts, last_ts = utterances[0].get("timestamp"), utterances[-1].get("timestamp")
        if first_ts and last_ts:
            for fmt in ("%H:%M:%S", "%H:%M:%S.%f", "%M:%S"):
                try:
                    diff = int((datetime.strptime(last_ts, fmt) - datetime.strptime(first_ts, fmt)).total_seconds())
                    if diff < 0: diff += 86400
                    result.update({"interview_start": first_ts, "interview_end": last_ts,
                                   "duration_seconds": diff, "duration_formatted": _fmt(diff),
                                   "duration_source": "first/last utterance timestamps"})
                    return result
                except ValueError:
                    continue
    return result


def extract_qa_by_phase(transcript_data: Dict[str, Any]) -> Dict[str, list]:
    """
    Parse utterance list into Q&A pairs grouped and ordered by phase.
    Pairs consecutive AI -> Candidate turns. AI turns without a reply get answer=None.
    """
    utterances = transcript_data.get("transcription", [])
    if not isinstance(utterances, list) or not utterances:
        return {}

    phase_utterances: Dict[str, list] = OrderedDict()
    for u in utterances:
        if isinstance(u, dict):
            phase_utterances.setdefault(u.get("phase", "UNKNOWN").upper(), []).append(u)

    qa_by_phase: Dict[str, list] = {}
    for phase, turns in phase_utterances.items():
        pairs, i = [], 0
        while i < len(turns):
            turn = turns[i]
            if (turn.get("speaker") or "").strip().upper() == "AI":
                answer = None
                if i + 1 < len(turns) and (turns[i+1].get("speaker") or "").strip().upper() == "CANDIDATE":
                    answer = turns[i+1].get("text", "").strip()
                    i += 1
                pairs.append({"question": turn.get("text","").strip(),
                               "answer": answer, "timestamp": turn.get("timestamp","")})
            i += 1
        if pairs:
            qa_by_phase[phase] = pairs

    ordered: Dict[str, list] = {}
    for phase in PHASE_ORDER:
        if phase in qa_by_phase: ordered[phase] = qa_by_phase[phase]
    for phase in qa_by_phase:
        if phase not in ordered: ordered[phase] = qa_by_phase[phase]
    return ordered


def count_meaningful_answers(transcript_data: Dict[str, Any]) -> int:
    """
    Count candidate responses that have meaningful technical/substantive content.
    Filters out:
    - Responses that are ONLY short non-answers: "yes", "no", "okay", "sure", "thanks"
    - Responses with explicit "I don't know" / "no knowledge" phrases
    - Responses that are way too short (< 5 words) UNLESS they contain substantive content
    """
    utterances = transcript_data.get("transcription", [])
    if not isinstance(utterances, list):
        return 0

    # Phrases that indicate lack of knowledge or disengagement
    blocker_phrases = [
        "i don't know", "don't know", "no idea", "no knowledge", "not sure",
        "i'm not sure", "unsure", "can't say", "no clue", "beats me",
        "end interview", "end session", "that's all", "i'm done"
    ]

    # Responses that are ONLY one of these are not meaningful
    single_word_nonresponses = [
        "yes", "no", "ok", "okay", "sure", "thanks", "thank you",
        "right", "got it", "understood"
    ]

    meaningful_count = 0

    for utterance in utterances:
        if not isinstance(utterance, dict):
            continue
        if (utterance.get("speaker") or "").strip().upper() != "CANDIDATE":
            continue

        text = (utterance.get("text") or "").strip()
        if not text:
            continue

        text_lower = text.lower()

        # Filter 1: Has blocker phrase = not meaningful
        if any(phrase in text_lower for phrase in blocker_phrases):
            continue

        # Filter 2: Is ONLY a single-word non-response = not meaningful
        if text_lower in single_word_nonresponses or text_lower.rstrip('.!?,') in single_word_nonresponses:
            continue

        # Filter 3: Too short (< 4 words) = not meaningful
        if len(text.split()) < 4:
            continue

        meaningful_count += 1

    return meaningful_count
