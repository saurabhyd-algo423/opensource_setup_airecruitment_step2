# Evaluator Test Suite

Automated testing for `evaluator.py`'s scoring logic — runs synthetic candidate
transcripts through the real scoring pipeline (Azure OpenAI included) without
needing to conduct an actual live interview.

## Quick start

```bash
cd backend
python tests/test_evaluator_tiers.py --no-pdf     # fast, console output only
python tests/test_evaluator_tiers.py               # also generates PDF reports
```

Requires a real `AZURE_OPENAI_CHAT_KEY` in `backend/.env` — without one, the
script mocks the OpenAI client and every score comes back as a flat 50. If you
see that, check your `.env` before assuming anything about the scores.

## How it works

Every `transcript_*.json` file in `fixtures/` is automatically discovered and
run — **you do not need to touch any `.py` file to add a new test scenario.**
Drop a new file in, rerun the script, done.

All transcripts are evaluated against the **same** `resume_fixture.json` and
`jd_fixture.json`. This is intentional, not a limitation to work around: it's
what makes comparing scores across transcripts meaningful — only the quality
of the candidate's answers changes, everything else is held constant. If you
want to test against a genuinely different job posting, see "Testing a
different resume/JD" below.

## Adding a new transcript scenario

1. Copy an existing file in `fixtures/` (e.g. `transcript_mediocre.json`) as your starting point.
2. Rename it `transcript_<your_scenario_name>.json` — the name after `transcript_` becomes the tier's display label (e.g. `transcript_confidently_wrong.json` → "Confidently Wrong").
3. Edit the `transcription` array — see schema below.
4. Run `python tests/test_evaluator_tiers.py --no-pdf` — your new scenario appears automatically in the console output and the markdown report.

### Transcript JSON schema

```json
{
  "session_id": "test_session_<your_scenario_name>",
  "resume_id": "TEST_CANDIDATE_aryan_mehta_abc123",
  "jd_id": "TEST_JD_fullstack_engineer_xyz456",
  "candidate_name": "Aryan Mehta",
  "start_time": "2026-08-13 11:00:00",
  "end_time": "2026-08-13 11:31:00",
  "save_reason": "test_<your_scenario_name>",
  "transcription": [
    {
      "speaker": "AI",
      "text": "Question or statement text here",
      "timestamp": "11:00:10",
      "phase": "GREETING"
    },
    {
      "speaker": "Candidate",
      "text": "Candidate's answer here",
      "timestamp": "11:00:20",
      "phase": "GREETING"
    }
  ]
}
```

`resume_id` and `jd_id` must match the IDs in `resume_fixture.json` /
`jd_fixture.json` exactly. `phase` should be one of the real interview phases
(`GREETING`, `ROLE_CONFIRMATION`, `EXPERIENCE_DEEP_DIVE`, `PROJECTS_DISCUSSION`,
`SKILLS_COVERAGE`, `JD_ALIGNMENT`, `BEHAVIORAL`, `CANDIDATE_QUESTIONS`, `CLOSING`)
so the transcript reads like a real session, though the evaluator does not
strictly require exact phase names to function.

### Good scenarios to test

Beyond "good/medium/bad," the most useful scenarios are ones that probe a
*specific* failure mode:
- A candidate who's confidently wrong (fluent, technically incorrect) — tests whether the evaluator can be fooled by confidence alone.
- A candidate who's quiet but correct (short, unpolished, but accurate answers) — tests whether brevity is unfairly penalized.
- An uneven candidate (strong in some areas, honestly weak in others — see `transcript_uneven.json`) — tests whether scoring is genuinely per-category or one overall "vibe" applied everywhere.

## Testing a different resume/JD

The harness is intentionally built around one fixed resume/JD pair for clean
tier-to-tier comparison. To test a genuinely different job posting:

- **Simplest:** replace `resume_fixture.json` and `jd_fixture.json` directly — this affects every existing transcript fixture too, so only do this if you're deliberately starting a fresh comparison set (consider clearing out the old `transcript_*.json` files first, or renaming them for reference).
- **To keep both sets side by side:** copy this whole `tests/` folder (e.g. to `tests_backend_role/`) with its own `fixtures/`, `resume_fixture.json`, `jd_fixture.json`, and transcripts. The harness doesn't currently support multiple resume/JD sets in one run — this is a known scope boundary, not a bug.

## Output

- Console: live progress, per-tier score summary, PASS/FAIL assertions, and (if a `transcript_uneven.json` fixture is present) a dedicated category-spread analysis.
- `tests/reports/tier_comparison_report_<timestamp>.md` — full comparison table across all discovered tiers.
- `tests/reports/<candidate>_<tier>_*.pdf` — one evaluation PDF per tier, unless run with `--no-pdf`.

## Known assertion thresholds

The `ASSERTIONS` dict near the top of `test_evaluator_tiers.py` defines the
expected gaps between tiers (e.g. Top must outscore Mediocre by ≥10 points
overall). These are calibration targets based on the `top`/`mediocre`/`low`
fixtures specifically — if you rename or remove those three files, some
assertions will simply be skipped (they check `if top:` / `if low:` before
running), not fail incorrectly.
