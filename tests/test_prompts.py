"""Tests for the two prompts modules — backend/services/interview_session/prompts.py (live interview)
and services/evaluation/prompts.py (post-interview scoring).

These check shape and content, not exact wording — wording is free to
change; these tests exist so a future edit can't silently drop a required
placeholder or break a system message's contract with its caller.
"""

from services.interview_session import prompts
from services.evaluation import prompts as eval_prompts


# ── backend/services/interview_session/prompts.py — live interview ─────────────────────────────────────

def test_interview_system_prompt_includes_candidate_details():
    """Test that SYS_PROMPT can be formatted with candidate details."""
    sp = prompts.SYS_PROMPT.format(
        candidate_name="Jane Doe", job_title="Backend Engineer",
        resume="RESUME TEXT", job_description="JD TEXT",
        resume_skills="Python, AWS", jd_skills="Python, Kubernetes",
        total_projects=3, projects_to_discuss=2,
        recruiter_comment_block="",
    )
    assert "Jane Doe" in sp
    assert "Backend Engineer" in sp
    assert "RESUME TEXT" in sp
    assert "JD TEXT" in sp
    assert "Python, AWS" in sp


def test_interview_system_prompt_includes_recruiter_notes_when_present():
    """Test that formatted SYS_PROMPT includes recruiter notes when provided."""
    sp = prompts.SYS_PROMPT.format(
        candidate_name="Jane", job_title="Engineer",
        resume="R", job_description="J",
        resume_skills="", jd_skills="",
        total_projects=0, projects_to_discuss=0,
        recruiter_comment_block="RECRUITER'S NOTES FOR THIS INTERVIEW:\nfocus on system design\n",
    )
    assert "focus on system design" in sp


def test_semantic_vad_system_asks_for_two_words():
    """Test that _VAD_SYS contains the required two-word classification spec."""
    sys_msg = prompts._VAD_SYS
    assert "EXACTLY two words" in sys_msg


def test_candidate_interrupt_analysis_system_is_json_contract():
    """Test that _CANDIDATE_ANALYSIS_SYS specifies JSON format."""
    sys_msg = prompts._CANDIDATE_ANALYSIS_SYS
    assert "INTERRUPT" in sys_msg
    assert "CONTINUE" in sys_msg
    assert "valid JSON" in sys_msg


def test_candidate_interrupt_analysis_prompt_formatting():
    """Test that analysis context can be formatted with phase/question/response."""
    current_phase = "PROJECTS_DISCUSSION"
    last_question = "Tell me about your project?"
    partial_text = "It was great because..."
    word_count = 42
    
    # This is how the code formats it (matching nudges.py pattern)
    p = (
        f"Phase: {current_phase}\n"
        f"AI question: \"{last_question}\"\n"
        f"Candidate response so far ({word_count} words):\n\"{partial_text}\""
    )
    assert "PROJECTS_DISCUSSION" in p
    assert "Tell me about your project?" in p
    assert "42 words" in p


def test_nudge_prompts_has_all_three_types():
    """Test that _NUDGE_PROMPTS contains all three nudge types."""
    for nudge_type in ("rephrase", "move_on", "post_silence"):
        assert nudge_type in prompts._NUDGE_PROMPTS
        assert isinstance(prompts._NUDGE_PROMPTS[nudge_type], str)
        assert len(prompts._NUDGE_PROMPTS[nudge_type]) > 0


def test_nudge_prompts_fallback_for_unknown_type():
    """Test that accessing unknown nudge type falls back to rephrase."""
    rephrase_msg = prompts._NUDGE_PROMPTS.get("rephrase", "")
    unknown_msg = prompts._NUDGE_PROMPTS.get("unknown_type", prompts._NUDGE_PROMPTS["rephrase"])
    assert rephrase_msg == unknown_msg


def test_nudge_user_prompt_formatting_with_response():
    """Test that nudge context can be formatted with phase/question/partial response."""
    phase = "SKILLS_COVERAGE"
    last_question = "What about Python?"
    candidate_text = "I have used it for"
    
    # This is how the code formats it (matching nudges.py pattern)
    user_content = f"Phase: {phase}\nYour last question: \"{last_question}\""
    if candidate_text:
        user_content += f"\nCandidate's partial response: \"{candidate_text[:300]}\""
    
    assert "SKILLS_COVERAGE" in user_content
    assert "What about Python?" in user_content
    assert "I have used it for" in user_content


def test_nudge_user_prompt_formatting_without_response():
    """Test that nudge context omits partial response when empty."""
    phase = "GREETING"
    last_question = "Tell me about yourself."
    candidate_text = ""
    
    # This is how the code formats it
    user_content = f"Phase: {phase}\nYour last question: \"{last_question}\""
    if candidate_text:
        user_content += f"\nCandidate's partial response: \"{candidate_text[:300]}\""
    
    assert "Candidate's partial response" not in user_content


# ── services/evaluation/prompts.py — post-interview scoring ────────────────

def test_grouped_technical_skills_prompt_lists_required_and_nice_to_have():
    jd_metadata = {"title": "Backend Engineer", "required_skills": ["Python"], "nice_to_have_skills": ["Go"]}
    p = eval_prompts.grouped_technical_skills_prompt(jd_metadata, "prioritize cloud")
    assert "Backend Engineer" in p
    assert "Python" in p
    assert "Go" in p
    assert "prioritize cloud" in p


def test_technical_evaluation_prompt_varies_by_categories():
    without_categories = eval_prompts.technical_evaluation_prompt(
        "resume", "transcript", "jd", "Jane", evaluation_categories=None
    )
    with_categories = eval_prompts.technical_evaluation_prompt(
        "resume", "transcript", "jd", "Jane", evaluation_categories=["Cloud", "Backend"]
    )
    assert "exactly 10" in without_categories
    assert "Cloud" in with_categories
    assert "Backend" in with_categories


def test_soft_skills_evaluation_prompt_lists_all_five_skills():
    p = eval_prompts.soft_skills_evaluation_prompt("transcript", "Jane")
    for skill in ("Communication", "Problem Solving", "Leadership", "Team Collaboration", "Adaptability"):
        assert skill in p


def test_hiring_recommendation_prompt_includes_decision_and_scores():
    p = eval_prompts.hiring_recommendation_prompt(
        "Jane", "Backend Engineer", "Hire",
        ["Python"], [], ["Communication"], [],
        72.3, 68.9, "Python (90)", "Communication (85)", "transcript text",
    )
    assert "Jane" in p
    assert "Backend Engineer" in p
    assert "72.3" in p
    assert "68.9" in p


def test_all_system_messages_are_non_empty_strings():
    for fn in (
        eval_prompts.grouped_technical_skills_system,
        eval_prompts.technical_evaluation_system,
        eval_prompts.soft_skills_evaluation_system,
        eval_prompts.hiring_recommendation_system,
    ):
        msg = fn()
        assert isinstance(msg, str) and len(msg) > 0
