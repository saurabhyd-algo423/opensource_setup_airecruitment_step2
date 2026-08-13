"""
phase_manager.py
=================
Per-turn phase context building, phase-advance decision logic, and
skill/project/JD "covered" tracking:
  - _phase_ctx      — builds the per-turn system message with pacing info
  - _should_advance — decides if the interview should move to the next phase
  - _cover          — marks which resume skills / JD skills / projects were
                       mentioned in a given piece of text

Moved verbatim from interview_session.py (originally the "PHASE CONTEXT &
ADVANCE LOGIC" section, plus the _cover function from just above the
"AI RESPONSE — BLOCKING" section).
"""

import datetime

from services.interview_session.phases_config import PHASES, PHASE_MINS, TOTAL_MIN, TOTAL_MAX

# ══════════════════════════════════════════════════════════════════════════════
# PHASE CONTEXT & ADVANCE LOGIC
# ══════════════════════════════════════════════════════════════════════════════

def _phase_ctx(state: dict) -> str:
    """
    Build the per-turn system message injected at the end of each GPT call.
    Tells the model which phase it's in, per-phase time remaining, total time
    remaining, and what's uncovered — so the AI paces questions within each phase.
    """
    ph            = PHASES[state["current_phase"]]
    ph_idx        = state["current_phase"]
    now           = datetime.datetime.now()

    # Per-phase elapsed time and the flexible range for this phase
    phase_elapsed        = (now - state["phase_start"]).seconds / 60
    phase_min, phase_max = list(PHASE_MINS.values())[ph_idx]

    # Total interview elapsed
    total_elapsed = (now - state["interview_start"]).seconds / 60

    usk = [s for s in state["resume_skills"] if s not in state["covered_skills"]]
    ujd = [s for s in state["jd_skills"]     if s not in state["covered_jd"]]
    upr = [p for p in state["projects"]       if p not in state["covered_projects"]]

    ctx  = f"\n\nCURRENT PHASE: {ph}."
    ctx += f" Phase target: {phase_min}-{phase_max} min | Used so far: {phase_elapsed:.1f} min."
    ctx += f" Total interview time so far: {total_elapsed:.1f} min (target: {TOTAL_MIN}-{TOTAL_MAX} min)."
    ctx += f"\nQuestions asked this phase: {state['qa_count']}."
    ctx += f"\nSkills uncovered: {', '.join(usk[:6]) or 'all done'}."
    ctx += f"\nJD uncovered: {', '.join(ujd[:4]) or 'all done'}."
    ctx += f"\nProjects covered: {len(state['covered_projects'])}/{len(state['projects'])}."
    if upr:
        ctx += f" Next project: {upr[0][:80]}..."

    # Pacing instructions — range-aware, no hard cutoff
    if phase_elapsed < phase_min:
        ctx += (
            f"\nPACING: Still in the early part of this phase ({phase_elapsed:.1f} min of "
            f"{phase_min}-{phase_max} min target). Keep exploring — ask follow-up questions "
            f"if the candidate's answer was brief."
        )
    elif phase_elapsed <= phase_max:
        ctx += (
            f"\nPACING: You are within the target window for this phase ({phase_elapsed:.1f} min of "
            f"{phase_min}-{phase_max} min). Wrap up naturally — one or two more questions "
            f"then transition when the conversation reaches a good stopping point."
        )
    else:
        ctx += (
            f"\nPHASE OVER-RUN: This phase has exceeded its target ({phase_elapsed:.1f} min, "
            f"target was {phase_min}-{phase_max} min). Finish your current thought in one sentence "
            f"and move to the next phase immediately."
        )

    if total_elapsed >= TOTAL_MAX:
        ctx += (
            f"\nINTERVIEW TIME: {total_elapsed:.1f} min elapsed — past the {TOTAL_MAX}-min upper bound. "
            f"Move to CLOSING now."
        )
    elif total_elapsed >= TOTAL_MIN:
        ctx += (
            f"\nINTERVIEW TIME: {total_elapsed:.1f} min elapsed — within the {TOTAL_MIN}-{TOTAL_MAX} min "
            f"target window. Wrap up remaining phases naturally."
        )

    rc = state.get("recruiter_comment_id")
    if rc and ph == "JD_ALIGNMENT":
        ctx += (
            f"\nRECRUITER FOCUS: The recruiter noted — \"{rc}\"."
            "\nAsk at least one question directly related to this comment."
            " Connect it to the candidate's experience or the JD requirements."
        )
    ctx += "\nRemember: ONE question only, under 60 words, no markdown."
    ctx += (
        "\nBEHAVIOUR RULES:\n"
        "- If you were mid-sentence when interrupted, do NOT finish or repeat that question. Move directly to a new question.\n"
        "- Never re-ask a question the candidate has already answered.\n"
        "- If candidate answer is over 500 words, redirect before asking the next question."
    )
    return ctx


def _should_advance(state: dict) -> bool:
    """
    Return True if the interview should move to the next phase.

    Rules (in priority order):
      1. Hard upper bound — total elapsed >= TOTAL_MAX (40 min).
      2. Phase exceeded its MAX window AND at least 1 question was asked.
      3. Content fully covered AND phase has run at least its MIN time,
         so a brief answer doesn't skip the phase prematurely.
    Phase advances naturally within the (min, max) range — no fixed cutoff.
    """
    ph, name             = state["current_phase"], PHASES[state["current_phase"]]
    now                  = datetime.datetime.now()

    # Per-phase elapsed time
    phase_elapsed        = (now - state["phase_start"]).seconds / 60
    phase_min, phase_max = list(PHASE_MINS.values())[ph]

    # Total interview elapsed
    total_elapsed        = (now - state["interview_start"]).seconds / 60

    # Minimum questions required per phase before time-based advance can trigger.
    # GREETING and ROLE_CONFIRMATION need only 1 (simple exchanges).
    # All substantive phases need at least 3 so a quick answer can't skip a phase.
    _MIN_QA = {
        "GREETING":             1,
        "ROLE_CONFIRMATION":    1,
        "EXPERIENCE_DEEP_DIVE": 3,
        "PROJECTS_DISCUSSION":  3,
        "SKILLS_COVERAGE":      3,
        "JD_ALIGNMENT":         3,
        "BEHAVIORAL":           2,
        "CANDIDATE_QUESTIONS":  1,
        "CLOSING":              1,
    }
    min_qa_needed = _MIN_QA.get(name, 1)

    # 1. Hard upper bound: total interview has hit TOTAL_MAX — force close
    if total_elapsed >= TOTAL_MAX and ph < len(PHASES) - 1:
        return True

    # 2. Phase exceeded its MAX window AND minimum questions asked
    if phase_elapsed >= phase_max and state["qa_count"] >= min_qa_needed:
        return True

    # 3. Content fully covered AND phase has run at least its MIN time
    #    AND minimum questions asked — prevents single long answer from
    #    marking all skills covered and skipping the phase.
    if phase_elapsed >= phase_min and state["qa_count"] >= min_qa_needed:
        if (name == "PROJECTS_DISCUSSION"
                and state["projects_to_discuss"] > 0
                and len(state["covered_projects"]) >= state["projects_to_discuss"]):
            return True
        if (name == "SKILLS_COVERAGE"
                and state["resume_skills"]
                and len(state["covered_skills"]) >= len(state["resume_skills"])):
            return True
        if (name == "JD_ALIGNMENT"
                and state["jd_skills"]
                and len(state["covered_jd"]) >= len(state["jd_skills"])):
            return True

    return False


def _cover(state: dict, text: str) -> None:
    """
    Mark which skills and projects were mentioned in *text*.
    Limited to MAX 2 new skills per call so a single long rambling answer
    cannot prematurely mark all skills covered and skip the phase.
    Projects are not rate-limited (candidate discusses one at a time).
    """
    tl        = text.lower()
    new_skills = 0
    new_jd     = 0
    MAX_NEW    = 2   # max new skills to mark from one candidate answer

    for s in state["resume_skills"]:
        if s not in state["covered_skills"] and s in tl:
            if new_skills < MAX_NEW:
                state["covered_skills"].add(s)
                new_skills += 1

    for s in state["jd_skills"]:
        if s not in state["covered_jd"] and s in tl:
            if new_jd < MAX_NEW:
                state["covered_jd"].add(s)
                new_jd += 1

    for p in state["projects"]:
        kw = [w for w in p.lower().split() if len(w) > 3][:3]
        if any(k in tl for k in kw):
            state["covered_projects"].add(p)
