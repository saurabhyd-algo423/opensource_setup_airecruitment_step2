"""Canonical interview-session package.

This is the live implementation used by the refactored route layer.
No imports from the legacy monolithic backend/interview_session.py are allowed.
"""

from .phases_config import PHASES, PHASE_MINS, TOTAL_MIN, TOTAL_MAX
from .phase_manager import _phase_ctx, _should_advance, _cover
from .session_factory import create_session
from .response_generation import get_ai_response, stream_gpt_sentences
from .speech_analysis import semantic_vad_check, analyze_candidate_speech
from .text_helpers import (
    is_role_confirmation_yes,
    is_role_confirmation_no,
    has_role_confusion,
    is_repeat_request,
    is_end_interview_request,
    evaluate_candidate_answer,
    get_remaining_text,
)
from .transcription import auto_save_session, save_turn_async, build_transcription_payload
from .nudges import generate_nudge, stream_nudge
from services.anti_cheating import process_reconnect_attempt, find_active_session_for_candidate

__all__ = [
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
    "build_transcription_payload",
    "is_role_confirmation_yes",
    "is_role_confirmation_no",
    "has_role_confusion",
    "is_repeat_request",
    "is_end_interview_request",
    "evaluate_candidate_answer",
    "get_remaining_text",
    "_phase_ctx",
    "_should_advance",
    "_cover",
    "process_reconnect_attempt",
    "find_active_session_for_candidate",
]

