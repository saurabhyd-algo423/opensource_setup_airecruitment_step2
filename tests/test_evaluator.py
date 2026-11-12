"""Tests for services/evaluation/'s pure transcript/text-building helpers.

No LLM or Cosmos calls: only the pure functions in quality_checks.py and
text_builders.py.
"""

from services.evaluation.quality_checks import (
    extract_interview_duration,
    extract_qa_by_phase,
    count_meaningful_answers,
)
from services.evaluation.text_builders import transform_resume_to_text, transform_jd_to_text


def _transcript(utterances, start="2026-01-01 10:00:00", end="2026-01-01 10:20:00"):
    return {"start_time": start, "end_time": end, "transcription": utterances}


# ── duration extraction ──────────────────────────────────────────────────────

def test_duration_from_top_level_fields():
    info = extract_interview_duration(_transcript([]))
    assert info["duration_seconds"] == 20 * 60
    assert info["duration_source"].startswith("start_time/end_time")


def test_duration_from_utterance_timestamps():
    data = {
        "transcription": [
            {"speaker": "AI", "timestamp": "10:00:01", "text": "Hi"},
            {"speaker": "CANDIDATE", "timestamp": "10:15:00", "text": "Hello"},
        ]
    }
    info = extract_interview_duration(data)
    assert info["duration_seconds"] == 15 * 60 - 1
    assert info["duration_source"].startswith("first/last")


def test_duration_unavailable():
    info = extract_interview_duration({"transcription": []})
    assert info["duration_seconds"] is None


# ── QA-by-phase ──────────────────────────────────────────────────────────────

def test_extract_qa_by_phase_pairs():
    data = _transcript([
        {"speaker": "AI", "phase": "GREETING", "text": "Introduce yourself?", "timestamp": "16:05:53"},
        {"speaker": "CANDIDATE", "phase": "GREETING", "text": "I am Sam"},
        {"speaker": "AI", "phase": "GREETING", "text": "Great, next Q?"},
    ])
    grouped = extract_qa_by_phase(data)
    assert "GREETING" in grouped
    pairs = grouped["GREETING"]
    assert pairs[0]["question"] == "Introduce yourself?"
    assert pairs[0]["answer"] == "I am Sam"
    assert pairs[0]["timestamp"] == "21:35:53"
    # AI turn with no candidate reply → answer None
    assert pairs[1]["answer"] is None


def test_extract_qa_empty():
    assert extract_qa_by_phase({"transcription": []}) == {}


# ── meaningful-answer counting ───────────────────────────────────────────────

def test_count_meaningful_answers_filters_short_and_filler():
    data = _transcript([
        {"speaker": "CANDIDATE", "text": "yes"},
        {"speaker": "CANDIDATE", "text": "I don't know"},
        {"speaker": "CANDIDATE", "text": "ok"},
        {"speaker": "CANDIDATE", "text": "I built a REST API using Flask and deployed it to Azure"},
        {"speaker": "AI", "text": "I built a REST API using Flask and deployed it to Azure"},
    ])
    # Only the one substantial candidate answer counts — short/filler
    # responses and AI turns are all filtered out.
    assert count_meaningful_answers(data) == 1


def test_count_meaningful_answers_empty_transcript():
    assert count_meaningful_answers({"transcription": []}) == 0


# ── resume/JD text builders ─────────────────────────────────────────────────

def test_transform_resume_to_text_includes_key_fields():
    resume_doc = {
        "metadata": {
            "extracted_data": {
                "contact": {"name": "Jane Doe", "email": "jane@example.com"},
                "summary": "Backend engineer with 5 years experience",
                "skills": ["Python", "AWS"],
            }
        }
    }
    text = transform_resume_to_text(resume_doc)
    assert "Jane Doe" in text
    assert "jane@example.com" in text
    assert "Python" in text
    assert "AWS" in text


def test_transform_resume_to_text_handles_missing_fields_gracefully():
    assert transform_resume_to_text({}) != ""  # falls back to "Unknown"
    assert "Unknown" in transform_resume_to_text({})


def test_transform_jd_to_text_includes_required_skills():
    jd_doc = {"metadata": {"title": "Backend Engineer", "required_skills": ["Python", "SQL"]}}
    text = transform_jd_to_text(jd_doc)
    assert "Backend Engineer" in text
    assert "Python" in text
    assert "SQL" in text


def test_transform_jd_to_text_handles_missing_fields_gracefully():
    assert "Unknown Role" in transform_jd_to_text({})
