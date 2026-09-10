"""Tests for backend/interview_session.py's pure-Python helpers — no
Azure OpenAI calls, only the classifiers and text checks that run before
any GPT call is made."""

from services import interview_session as isess


# ── role confirmation classifiers ───────────────────────────────────────────

def test_is_role_confirmation_yes():
    assert isess.is_role_confirmation_yes("Yes, let's continue")
    assert isess.is_role_confirmation_yes("sure, go ahead")
    assert not isess.is_role_confirmation_yes("What is the weather like today")


def test_is_role_confirmation_no():
    assert isess.is_role_confirmation_no("No, I don't want to proceed")
    assert isess.is_role_confirmation_no("wrong role")
    assert not isess.is_role_confirmation_no("yes please")


def test_has_role_confusion():
    assert isess.has_role_confusion("I thought this was for a different role", "Backend Engineer")
    assert isess.has_role_confusion("what role is this interview for", "Backend Engineer")
    assert not isess.has_role_confusion("I am ready for the Backend Engineer interview", "Backend Engineer")


# ── repeat-question detection ────────────────────────────────────────────────

def test_is_repeat_request():
    assert isess.is_repeat_request("Can you repeat that question?")
    assert not isess.is_repeat_request("I built a REST API using Flask")


def test_is_end_interview_request():
    assert isess.is_end_interview_request("Please end the interview")
    assert isess.is_end_interview_request("I am done")
    assert not isess.is_end_interview_request("I am ready to continue")


# ── answer-quality pure check ───────────────────────────────────────────────

def test_evaluate_candidate_answer_too_long():
    long_answer = "word " * 501
    assert isess.evaluate_candidate_answer(long_answer) == "too_long"


def test_evaluate_candidate_answer_incomplete_trails_off():
    trailing = "I worked on a project where we used Python and"
    assert isess.evaluate_candidate_answer(trailing) == "incomplete"


def test_evaluate_candidate_answer_ok_when_complete():
    assert isess.evaluate_candidate_answer("I built a REST API using Flask and deployed it on Azure.") == "ok"


# ── interrupt remaining-text helper ─────────────────────────────────────────

def test_get_remaining_text_from_word_index():
    full_text = "one two three four five"
    assert isess.get_remaining_text(full_text, 2) == "two three four five"


def test_get_remaining_text_empty_when_index_out_of_range():
    assert isess.get_remaining_text("one two three", 10) == ""


def test_get_remaining_text_empty_for_negative_index():
    assert isess.get_remaining_text("one two three", -1) == ""


# ── phase constants used across routes ──────────────────────────────────────

def test_phases_list_is_well_formed():
    assert isess.PHASES[0] == "GREETING"
    assert isess.PHASES[-1] == "CLOSING"
    assert len(isess.PHASES) == len(isess.PHASE_MINS)
    for phase in isess.PHASES:
        assert phase in isess.PHASE_MINS
