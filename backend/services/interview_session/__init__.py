"""
Compatibility layer for legacy imports.

The application currently uses the canonical business logic in
backend/interview_session.py and the refactored route package in
backend/routes_interview/. This package mirrors the old import path for
older callers without duplicating the interview logic.
"""

from interview_session import *  # noqa: F401,F403
from routes_interview import interview_bp  # noqa: F401

__all__ = [
    "interview_bp",
    "PHASES",
    "PHASE_MINS",
    "TOTAL_MIN",
    "TOTAL_MAX",
    "analyze_candidate_speech",
    "generate_nudge",
    "stream_nudge",
    "create_session",
    "get_ai_response",
    "stream_gpt_sentences",
    "semantic_vad_check",
    "save_turn_async",
    "auto_save_session",
    "is_role_confirmation_yes",
    "is_role_confirmation_no",
    "has_role_confusion",
    "is_repeat_request",
    "evaluate_candidate_answer",
    "_phase_ctx",
    "_should_advance",
    "_cover",
]
