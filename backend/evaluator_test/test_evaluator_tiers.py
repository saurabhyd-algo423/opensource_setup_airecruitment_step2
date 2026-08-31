"""
test_evaluator_tiers.py
========================
Automated 3-tier evaluator test.

Tests the evaluator's scoring accuracy by running the same resume through
three synthetic transcripts that represent Top, Mediocre, and Low-performing
candidates. All three use identical resume and JD fixtures — only the
quality of the candidate's answers differs.

Usage
-----
    cd algo-ai-interviewer-step2-custom-UI/backend
    python tests/test_evaluator_tiers.py

    # Skip PDF generation (faster):
    python tests/test_evaluator_tiers.py --no-pdf

    # Write report to custom location:
    python tests/test_evaluator_tiers.py --report-dir /tmp/eval_reports

Output
------
  • Console: live progress, per-tier score summary, PASS/FAIL assertions
  • tests/reports/tier_comparison_report.md  — full markdown comparison table
  • tests/reports/<candidate>_<tier>_*.pdf   — one PDF per tier (if enabled)
"""

import os
import sys
import json
import glob
import argparse
from datetime import datetime
from typing import Any, Dict, Optional

# ── Path setup ────────────────────────────────────────────────────────────────
_TESTS_DIR   = os.path.dirname(__file__)                  # …/backend/tests/
_BACKEND_DIR = os.path.dirname(_TESTS_DIR)               # …/backend/
_REPORTS_DIR = os.path.join(_TESTS_DIR, "reports")

if _BACKEND_DIR not in sys.path:
    sys.path.insert(0, _BACKEND_DIR)

from evaluate_direct import evaluate_from_transcript

# ── Fixture paths ─────────────────────────────────────────────────────────────
_FIXTURES = os.path.join(_TESTS_DIR, "fixtures")

FIXTURE_RESUME = os.path.join(_FIXTURES, "resume_fixture.json")
FIXTURE_JD     = os.path.join(_FIXTURES, "jd_fixture.json")


def discover_transcript_fixtures() -> Dict[str, str]:
    """
    Auto-discover every tests/fixtures/transcript_*.json file.

    This is the whole point: to add a new test scenario, just drop a new
    transcript_<name>.json file into fixtures/ — no code changes needed here.
    The tier key is the filename with the 'transcript_' prefix and '.json'
    suffix stripped, e.g. transcript_confidently_wrong.json -> "confidently_wrong".

    All discovered transcripts are evaluated against the SAME resume_fixture.json
    and jd_fixture.json, by design — that's what makes tier-to-tier comparison
    meaningful (only answer quality varies, everything else held constant).
    See tests/fixtures/README.md for the transcript schema.
    """
    paths = sorted(glob.glob(os.path.join(_FIXTURES, "transcript_*.json")))
    return {
        os.path.basename(p)[len("transcript_"):-len(".json")]: p
        for p in paths
    }


FIXTURE_TRANSCRIPT = discover_transcript_fixtures()

# Known tiers get a curated label + fixed display order. Any newly-added
# transcript file that isn't one of these still runs and reports automatically
# — it just gets a generic label and is appended after the known ones.
_KNOWN_TIER_LABELS = {
    "top":      "🟢 Top Performer",
    "mediocre": "🟡 Mediocre Performer",
    "low":      "🔴 Low Performer",
    "uneven":   "🟣 Uneven Performer",
}
_KNOWN_TIER_ORDER = ["top", "mediocre", "low", "uneven"]


def _build_tier_labels(tier_keys) -> Dict[str, str]:
    labels = {}
    for key in tier_keys:
        if key in _KNOWN_TIER_LABELS:
            labels[key] = _KNOWN_TIER_LABELS[key]
        else:
            pretty = key.replace("_", " ").replace("-", " ").title()
            labels[key] = f"⚪ {pretty}"
    return labels


def _ordered_tiers(tier_keys) -> list:
    """Known tiers first in fixed order, then any new ones alphabetically."""
    known = [t for t in _KNOWN_TIER_ORDER if t in tier_keys]
    new   = sorted(t for t in tier_keys if t not in _KNOWN_TIER_ORDER)
    return known + new


TIER_LABELS   = _build_tier_labels(FIXTURE_TRANSCRIPT.keys())
TIERS_ORDERED = _ordered_tiers(FIXTURE_TRANSCRIPT.keys())

# Categories the uneven candidate should score STRONG on (deep, correct, specific
# answers in the transcript) vs WEAK on (explicit gaps / evasion in the transcript).
# Matched by substring since evaluate_technical() names categories dynamically per run.
# This analysis only runs if a fixture named exactly transcript_uneven.json is present.
UNEVEN_STRONG_KEYWORDS = ["backend", "database", "api", "query", "system design"]
UNEVEN_WEAK_KEYWORDS   = ["frontend", "cloud", "container", "ci/cd", "ci-cd", "devops"]

# ── Assertion thresholds ───────────────────────────────────────────────────────
# These define the minimum expected score differences between tiers.
# Adjust if the LLM scoring is naturally compressed.
ASSERTIONS = {
    # Top must outscore mediocre overall by at least 10 points
    "top_gt_mediocre_overall": 10,
    # Mediocre must outscore low overall by at least 8 points
    "mediocre_gt_low_overall": 8,
    # Top technical must be >= 65 (strong performer)
    "top_technical_min": 65,
    # Low technical must be <= 55 (poor performer)
    "low_technical_max": 55,
    # Quality flag must be set for low tier
    "low_quality_flag_expected": "LOW_ENGAGEMENT",
}


# =============================================================================
# HELPERS
# =============================================================================

def _load_json(path: str) -> Dict[str, Any]:
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def _fmt_score(score: float) -> str:
    """Return a colour-coded score string for the console."""
    if score >= 75:
        return f"\033[92m{score:.1f}\033[0m"   # green
    if score >= 50:
        return f"\033[93m{score:.1f}\033[0m"   # yellow
    return f"\033[91m{score:.1f}\033[0m"        # red


def _score_label(score: float) -> str:
    if score >= 85: return "Strong Hire"
    if score >= 70: return "Hire"
    if score >= 45: return "Consider w/ Reservations"
    return "Do Not Hire"


def _bar(score: float, width: int = 30) -> str:
    """Simple ASCII progress bar."""
    filled = int((score / 100) * width)
    return "█" * filled + "░" * (width - filled)


def _pill(label: str) -> str:
    colours = {
        "🟢 Top Performer":       "\033[92m",
        "🟡 Mediocre Performer":  "\033[93m",
        "🔴 Low Performer":       "\033[91m",
    }
    return f"{colours.get(label, '')}{label}\033[0m"


# =============================================================================
# REPORT GENERATION
# =============================================================================

def build_markdown_report(
    results: Dict[str, Optional[Dict]],
    assertions_passed: list,
    assertions_failed: list,
    run_ts: str,
    report_path: str,
) -> None:
    """Write a full markdown comparison report to report_path."""
    tiers = TIERS_ORDERED

    lines = [
        "# Evaluator 3-Tier Comparison Report",
        "",
        f"**Generated:** {run_ts}",
        f"**Resume:** Aryan Mehta — Full Stack Software Engineer (same resume for all tiers)",
        f"**JD:** Full Stack Software Engineer",
        "",
        "---",
        "",
        "## Score Summary",
        "",
    ]

    # Summary table
    lines.append("| Metric | 🟢 Top | 🟡 Mediocre | 🔴 Low |")
    lines.append("|--------|--------|------------|--------|")

    def _cell(tier: str, key: str, fmt: str = ".1f") -> str:
        r = results.get(tier)
        if not r:
            return "ERROR"
        ev = r.get("evaluation", {})
        val = ev.get(key)
        if val is None:
            return "N/A"
        return f"{val:{fmt}}"

    rows = [
        ("Overall Score",    "overall_score"),
        ("Technical Avg",    "technical_average"),
        ("Soft Skills Avg",  "soft_skills_average"),
    ]
    for label, key in rows:
        lines.append(
            f"| **{label}** | {_cell('top', key)} | {_cell('mediocre', key)} | {_cell('low', key)} |"
        )

    # Recommendation row
    def _rec(tier: str) -> str:
        r = results.get(tier)
        if not r:
            return "ERROR"
        score = r.get("evaluation", {}).get("overall_score", 0)
        return _score_label(score)

    lines.append(
        f"| **Hiring Recommendation** | {_rec('top')} | {_rec('mediocre')} | {_rec('low')} |"
    )

    # Quality flag row
    def _qflag(tier: str) -> str:
        r = results.get(tier)
        if not r:
            return "ERROR"
        flag = r.get("quality_flag", "—")
        return flag if flag else "—"

    lines.append(
        f"| **Quality Flag** | {_qflag('top')} | {_qflag('mediocre')} | {_qflag('low')} |"
    )

    # Duration row
    def _dur(tier: str) -> str:
        r = results.get(tier)
        if not r:
            return "ERROR"
        return r.get("evaluation", {}).get("interview_duration_formatted", "N/A")

    lines.append(
        f"| **Interview Duration** | {_dur('top')} | {_dur('mediocre')} | {_dur('low')} |"
    )

    lines += ["", "---", "", "## Technical Skills Breakdown", ""]

    for tier in tiers:
        r = results.get(tier)
        if not r:
            lines += [f"### {TIER_LABELS[tier]}", "", "_Evaluation failed._", ""]
            continue

        ev = r.get("evaluation", {})
        tech_skills = ev.get("technicalSkills", [])

        lines += [f"### {TIER_LABELS[tier]}", ""]
        lines.append(f"**Technical Average: {ev.get('technical_average', 0):.1f} / 100**")
        lines.append("")
        lines.append("| Skill Category | Score | Level |")
        lines.append("|---------------|-------|-------|")
        for sk in tech_skills:
            score = sk.get("score", 0)
            level = "Strong" if score >= 75 else ("Moderate" if score >= 55 else "Needs Work")
            lines.append(f"| {sk['name']} | {score} | {level} |")

        strengths = ev.get("technicalStrengths", [])
        weaknesses = ev.get("technicalWeaknesses", [])
        if strengths:
            lines.append("")
            lines.append(f"**Strengths:** {', '.join(strengths)}")
        if weaknesses:
            lines.append(f"**Weaknesses:** {', '.join(weaknesses)}")
        lines.append("")

    lines += ["---", "", "## Soft Skills Breakdown", ""]

    for tier in tiers:
        r = results.get(tier)
        if not r:
            lines += [f"### {TIER_LABELS[tier]}", "", "_Evaluation failed._", ""]
            continue

        ev = r.get("evaluation", {})
        soft_skills = ev.get("softSkills", [])

        lines += [f"### {TIER_LABELS[tier]}", ""]
        lines.append(f"**Soft Skills Average: {ev.get('soft_skills_average', 0):.1f} / 100**")
        lines.append("")
        lines.append("| Soft Skill | Score | Level |")
        lines.append("|-----------|-------|-------|")
        for sk in soft_skills:
            score = sk.get("score", 0)
            level = "Strong" if score >= 75 else ("Moderate" if score >= 55 else "Needs Work")
            lines.append(f"| {sk['name']} | {score} | {level} |")
        lines.append("")

    lines += ["---", "", "## Hiring Recommendations", ""]
    for tier in tiers:
        r = results.get(tier)
        if not r:
            continue
        ev = r.get("evaluation", {})
        lines.append(f"### {TIER_LABELS[tier]}")
        lines.append("")
        lines.append(f"> {ev.get('hiringRecommendation', '_N/A_')}")
        lines.append("")
        lines.append(f"**Summary:** {ev.get('overallResult', '_N/A_')}")
        lines.append("")

    lines += ["---", "", "## Test Assertions", ""]

    if assertions_passed:
        lines.append("### ✅ Passed")
        lines.append("")
        for a in assertions_passed:
            lines.append(f"- {a}")
        lines.append("")

    if assertions_failed:
        lines.append("### ❌ Failed")
        lines.append("")
        for a in assertions_failed:
            lines.append(f"- {a}")
        lines.append("")

    total = len(assertions_passed) + len(assertions_failed)
    status = "✅ ALL PASSED" if not assertions_failed else f"❌ {len(assertions_failed)}/{total} FAILED"
    lines += [
        "---",
        "",
        f"## Result: {status}",
        "",
        f"_{len(assertions_passed)}/{total} assertions passed._",
        "",
    ]

    os.makedirs(os.path.dirname(report_path), exist_ok=True)
    with open(report_path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines))

    print(f"\n📄 Report written → {report_path}")


# =============================================================================
# UNEVEN-CANDIDATE ANALYSIS
# =============================================================================
# This is the actual test of whether the evaluator scores per-category from
# real evidence, or whether it's still applying one overall "vibe" score to
# every category regardless of what the transcript actually shows. The other
# three tiers (top/mediocre/low) are each uniformly strong, medium, or weak —
# none of them can catch a lingering halo effect. This one can.

import statistics  # noqa: E402


def analyze_category_spread(technical_skills: list) -> Dict[str, Any]:
    """
    Bucket technical skill categories by keyword into 'expected strong' /
    'expected weak' / 'unmatched', and compute the spread between them.
    """
    strong_scores, weak_scores, unmatched = [], [], []

    for sk in technical_skills:
        name_lower = sk["name"].lower()
        score = sk["score"]
        if any(kw in name_lower for kw in UNEVEN_STRONG_KEYWORDS):
            strong_scores.append((sk["name"], score))
        elif any(kw in name_lower for kw in UNEVEN_WEAK_KEYWORDS):
            weak_scores.append((sk["name"], score))
        else:
            unmatched.append((sk["name"], score))

    all_scores = [sk["score"] for sk in technical_skills]
    strong_avg = (sum(s for _, s in strong_scores) / len(strong_scores)) if strong_scores else None
    weak_avg   = (sum(s for _, s in weak_scores) / len(weak_scores)) if weak_scores else None
    gap        = (strong_avg - weak_avg) if (strong_avg is not None and weak_avg is not None) else None
    overall_stdev = statistics.pstdev(all_scores) if len(all_scores) > 1 else 0.0

    return {
        "strong_scores": strong_scores, "weak_scores": weak_scores,
        "unmatched": unmatched, "strong_avg": strong_avg, "weak_avg": weak_avg,
        "gap": gap, "overall_stdev": overall_stdev,
    }


def print_uneven_analysis(result: Optional[Dict]) -> tuple:
    """Print the category-spread analysis and return (passed, failed) assertion lists."""
    passed, failed = [], []
    sep = "=" * 60
    print(f"\n{sep}")
    print("  🎯 UNEVEN-CANDIDATE ANALYSIS — Does per-category scoring work?")
    print(sep)

    if not result:
        print("  ❌  Evaluation failed — cannot analyze.")
        failed.append("Uneven tier evaluation failed — could not run category analysis")
        return passed, failed

    tech_skills = result.get("evaluation", {}).get("technicalSkills", [])
    a = analyze_category_spread(tech_skills)

    print("\n  Categories matched STRONG (backend/database/api/query/system design):")
    for name, score in a["strong_scores"]:
        print(f"    {name:<35} {score:>3}")
    print("\n  Categories matched WEAK (frontend/cloud/container/ci-cd/devops):")
    for name, score in a["weak_scores"]:
        print(f"    {name:<35} {score:>3}")
    if a["unmatched"]:
        print("\n  Unmatched (not keyword-classified):")
        for name, score in a["unmatched"]:
            print(f"    {name:<35} {score:>3}")

    print(f"\n  Strong-category average : {a['strong_avg']:.1f}" if a["strong_avg"] is not None else "\n  Strong-category average : N/A")
    print(f"  Weak-category average   : {a['weak_avg']:.1f}" if a["weak_avg"] is not None else "  Weak-category average   : N/A")
    print(f"  Gap                     : {a['gap']:.1f}" if a["gap"] is not None else "  Gap                     : N/A")
    print(f"  Overall stdev (all 10)  : {a['overall_stdev']:.1f}")

    # --- Assertions ---
    if a["gap"] is not None:
        if a["gap"] >= 25:
            passed.append(f"Strong-vs-weak category gap = {a['gap']:.1f} pts (≥25 expected — real per-category discrimination)")
        else:
            failed.append(f"Strong-vs-weak category gap = {a['gap']:.1f} pts — expected ≥25; evaluator may still be flattening scores toward one overall impression")
    else:
        failed.append("Could not compute strong/weak category gap — keyword matching found no categories in one or both buckets (check category names printed above)")

    if a["overall_stdev"] >= 15:
        passed.append(f"Overall category-score stdev = {a['overall_stdev']:.1f} (≥15 — real variation across categories, not a flat score)")
    else:
        failed.append(f"Overall category-score stdev = {a['overall_stdev']:.1f} — expected ≥15; scores may be too uniform across categories")

    return passed, failed


# =============================================================================
# PRINT HELPERS
# =============================================================================

def print_tier_result(tier: str, result: Optional[Dict]) -> None:
    label = TIER_LABELS[tier]
    sep   = "=" * 60
    print(f"\n{sep}")
    print(f"  {_pill(label)}")
    print(sep)

    if not result:
        print("  ❌  Evaluation failed — check logs above.")
        return

    ev = result.get("evaluation", {})
    overall  = ev.get("overall_score",       0)
    tech_avg = ev.get("technical_average",   0)
    soft_avg = ev.get("soft_skills_average", 0)
    duration = ev.get("interview_duration_formatted", "N/A")
    q_flag   = result.get("quality_flag", "")

    print(f"  Overall  : {_fmt_score(overall):>6}  {_bar(overall)}")
    print(f"  Technical: {_fmt_score(tech_avg):>6}  {_bar(tech_avg)}")
    print(f"  Soft     : {_fmt_score(soft_avg):>6}  {_bar(soft_avg)}")
    print(f"  Duration : {duration}")
    print(f"  Rec.     : {_score_label(overall)}")
    if q_flag:
        print(f"  Quality  : ⚠  {q_flag}")

    print("\n  Technical Skills:")
    for sk in ev.get("technicalSkills", []):
        level = "Strong" if sk["score"] >= 75 else ("Mod." if sk["score"] >= 55 else "Weak")
        print(f"    {sk['name']:<35} {sk['score']:>3}  [{level}]")

    print("\n  Soft Skills:")
    for sk in ev.get("softSkills", []):
        level = "Strong" if sk["score"] >= 75 else ("Mod." if sk["score"] >= 55 else "Weak")
        print(f"    {sk['name']:<35} {sk['score']:>3}  [{level}]")


# =============================================================================
# ASSERTIONS
# =============================================================================

def run_assertions(results: Dict) -> tuple:
    passed, failed = [], []

    def ok(msg):  passed.append(msg)
    def fail(msg): failed.append(msg)

    top  = results.get("top")
    med  = results.get("mediocre")
    low  = results.get("low")

    # --- Score ordering ---
    if top and med:
        t = top["evaluation"]["overall_score"]
        m = med["evaluation"]["overall_score"]
        diff = t - m
        threshold = ASSERTIONS["top_gt_mediocre_overall"]
        if diff >= threshold:
            ok(f"Top ({t:.1f}) > Mediocre ({m:.1f}) by {diff:.1f} pts (threshold ≥ {threshold})")
        else:
            fail(f"Top ({t:.1f}) vs Mediocre ({m:.1f}) gap = {diff:.1f} pts — expected ≥ {threshold}")

    if med and low:
        m = med["evaluation"]["overall_score"]
        lo = low["evaluation"]["overall_score"]
        diff = m - lo
        threshold = ASSERTIONS["mediocre_gt_low_overall"]
        if diff >= threshold:
            ok(f"Mediocre ({m:.1f}) > Low ({lo:.1f}) by {diff:.1f} pts (threshold ≥ {threshold})")
        else:
            fail(f"Mediocre ({m:.1f}) vs Low ({lo:.1f}) gap = {diff:.1f} pts — expected ≥ {threshold}")

    if top and med and low:
        t  = top["evaluation"]["overall_score"]
        m  = med["evaluation"]["overall_score"]
        lo = low["evaluation"]["overall_score"]
        if t > m > lo:
            ok(f"Score ordering correct: Top ({t:.1f}) > Mediocre ({m:.1f}) > Low ({lo:.1f})")
        else:
            fail(f"Score ordering incorrect: Top={t:.1f}, Mediocre={m:.1f}, Low={lo:.1f}")

    # --- Technical averages ---
    if top:
        t_tech = top["evaluation"]["technical_average"]
        threshold = ASSERTIONS["top_technical_min"]
        if t_tech >= threshold:
            ok(f"Top technical average {t_tech:.1f} ≥ {threshold} (expected strong)")
        else:
            fail(f"Top technical average {t_tech:.1f} < {threshold} — expected stronger score for top performer")

    if low:
        lo_tech = low["evaluation"]["technical_average"]
        threshold = ASSERTIONS["low_technical_max"]
        if lo_tech <= threshold:
            ok(f"Low technical average {lo_tech:.1f} ≤ {threshold} (expected poor)")
        else:
            fail(f"Low technical average {lo_tech:.1f} > {threshold} — evaluator scored low performer too generously")

    # --- Quality flag ---
    if low:
        q_flag    = low.get("quality_flag", "")
        expected  = ASSERTIONS["low_quality_flag_expected"]
        if q_flag == expected:
            ok(f"Low tier correctly received quality flag '{q_flag}'")
        else:
            fail(f"Low tier quality flag = '{q_flag}', expected '{expected}'")

    # --- Top tier recommendation ---
    if top:
        score = top["evaluation"]["overall_score"]
        rec   = _score_label(score)
        if rec in ("Strong Hire", "Hire"):
            ok(f"Top tier recommendation: '{rec}' (positive hire decision)")
        else:
            fail(f"Top tier recommendation: '{rec}' — expected 'Strong Hire' or 'Hire'")

    # --- Low tier recommendation ---
    if low:
        score = low["evaluation"]["overall_score"]
        rec   = _score_label(score)
        if rec in ("Do Not Hire", "Consider w/ Reservations"):
            ok(f"Low tier recommendation: '{rec}' (negative/cautious hire decision)")
        else:
            fail(f"Low tier recommendation: '{rec}' — expected 'Do Not Hire' or 'Consider w/ Reservations'")

    return passed, failed


# =============================================================================
# MAIN
# =============================================================================

def main():
    parser = argparse.ArgumentParser(description="Run 3-tier evaluator test suite")
    parser.add_argument("--no-pdf",     action="store_true", help="Skip PDF generation")
    parser.add_argument("--report-dir", default=_REPORTS_DIR, help="Directory for output reports")
    args = parser.parse_args()

    generate_pdf = not args.no_pdf
    report_dir   = args.report_dir
    run_ts       = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    print("\n" + "=" * 60)
    print("  EVALUATOR 3-TIER AUTOMATED TEST")
    print(f"  Run: {run_ts}")
    print("=" * 60)

    # ── Load fixtures ─────────────────────────────────────────────────────────
    if not FIXTURE_TRANSCRIPT:
        print(f"\n❌ No transcript_*.json files found in {_FIXTURES}")
        print("   Add at least one fixture — see tests/fixtures/README.md")
        sys.exit(1)

    try:
        resume_doc = _load_json(FIXTURE_RESUME)
        jd_doc     = _load_json(FIXTURE_JD)
        transcripts = {
            tier: _load_json(path)
            for tier, path in FIXTURE_TRANSCRIPT.items()
        }
        print(f"\n✅ Fixtures loaded from {_FIXTURES}")
        print(f"   Found {len(FIXTURE_TRANSCRIPT)} transcript(s): {', '.join(TIERS_ORDERED)}")
    except Exception as e:
        print(f"\n❌ Failed to load fixtures: {e}")
        sys.exit(1)

    # ── Run evaluator for each tier ───────────────────────────────────────────
    results: Dict[str, Optional[Dict]] = {}
    errors:  Dict[str, Optional[str]]  = {}

    for tier in TIERS_ORDERED:
        label = TIER_LABELS[tier]
        print(f"\n{'─' * 60}")
        print(f"  Running evaluator → {label}")
        print(f"{'─' * 60}")

        success, eval_dict, error_msg = evaluate_from_transcript(
            resume_doc=resume_doc,
            jd_doc=jd_doc,
            transcript_data=transcripts[tier],
            generate_pdf=generate_pdf,
            pdf_output_dir=report_dir,
        )

        results[tier] = eval_dict if success else None
        errors[tier]  = error_msg

        if not success:
            print(f"\n  ❌ Evaluation FAILED: {error_msg}")

    # ── Print per-tier summaries ──────────────────────────────────────────────
    for tier in TIERS_ORDERED:
        print_tier_result(tier, results.get(tier))

    # ── Run assertions ────────────────────────────────────────────────────────
    print("\n" + "=" * 60)
    print("  ASSERTIONS")
    print("=" * 60)

    assertions_passed, assertions_failed = run_assertions(results)

    uneven_passed, uneven_failed = print_uneven_analysis(results.get("uneven"))
    assertions_passed += uneven_passed
    assertions_failed += uneven_failed

    for msg in assertions_passed:
        print(f"  ✅  {msg}")
    for msg in assertions_failed:
        print(f"  ❌  {msg}")

    total   = len(assertions_passed) + len(assertions_failed)
    outcome = "ALL PASSED ✅" if not assertions_failed else f"{len(assertions_failed)}/{total} FAILED ❌"
    print(f"\n  Result: {outcome}  ({len(assertions_passed)}/{total} assertions passed)")

    # ── Write markdown report ─────────────────────────────────────────────────
    report_filename = f"tier_comparison_report_{datetime.now().strftime('%Y%m%d_%H%M%S')}.md"
    report_path     = os.path.join(report_dir, report_filename)

    build_markdown_report(
        results=results,
        assertions_passed=assertions_passed,
        assertions_failed=assertions_failed,
        run_ts=run_ts,
        report_path=report_path,
    )

    # Exit with non-zero code if assertions failed (useful for CI)
    sys.exit(1 if assertions_failed else 0)


if __name__ == "__main__":
    main()
