"""
phases_config.py
=================
Interview phase definitions and timing constants.

Moved verbatim from interview_session.py (original section:
"INTERVIEW PHASES & TIMING").
"""

# ══════════════════════════════════════════════════════════════════════════════
# INTERVIEW PHASES & TIMING
# ══════════════════════════════════════════════════════════════════════════════

PHASES = [
    "GREETING",
    "ROLE_CONFIRMATION",
    "EXPERIENCE_DEEP_DIVE",
    "PROJECTS_DISCUSSION",
    "SKILLS_COVERAGE",
    "JD_ALIGNMENT",
    "BEHAVIORAL",
    "CANDIDATE_QUESTIONS",
    "CLOSING",
]

# Each phase has a (min_mins, max_mins) range.
# The AI paces naturally within this range — no hard cutoff at a fixed minute.
# Total interview target: 30-40 mins depending on candidate depth.
PHASE_MINS = {
    "GREETING":             (1, 2),
    "ROLE_CONFIRMATION":    (1, 2),
    "EXPERIENCE_DEEP_DIVE": (4, 6),
    "PROJECTS_DISCUSSION":  (7, 9),
    "SKILLS_COVERAGE":      (4, 6),
    "JD_ALIGNMENT":         (5, 7),
    "BEHAVIORAL":           (3, 5),
    "CANDIDATE_QUESTIONS":  (2, 3),
    "CLOSING":              (1, 2),
}
TOTAL_MIN = 30   # soft lower bound — interview can run up to TOTAL_MAX
TOTAL_MAX = 40   # soft upper bound — start wrapping up when approaching this
