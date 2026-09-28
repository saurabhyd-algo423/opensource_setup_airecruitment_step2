"""
evaluate_direct.py
==================
A CosmosDB-free wrapper around the evaluator core functions.

Extracts the scoring logic from evaluate_candidate() so it can be called
directly with pre-loaded resume and JD dicts — no database reads,
no state-check guards, no blob uploads.

evaluator.py initialises CosmosDB clients at module level, so we patch
azure.cosmos.CosmosClient and the blob_storage module before importing it.
This avoids any real network calls or credential requirements.

Usage
-----
    from evaluate_direct import evaluate_from_transcript

    result = evaluate_from_transcript(
        resume_doc=resume_fixture,
        jd_doc=jd_fixture,
        transcript_data=transcript_dict,
    )
    # result is the same evaluation dict that evaluate_candidate() produces,
    # minus the CosmosDB and Blob-storage side-effects.
"""

import os
import sys
import json
import time
from datetime import datetime
from typing import Any, Dict, Optional, Tuple
from unittest.mock import MagicMock, patch

# ── Make sure the backend package is importable when running from tests/ ──────
_BACKEND_DIR = os.path.dirname(os.path.dirname(__file__))  # …/backend/
if _BACKEND_DIR not in sys.path:
    sys.path.insert(0, _BACKEND_DIR)

# ── Load backend/.env BEFORE checking for the OpenAI key below ────────────────
# Without this, the _OPENAI_KEY check on the next few lines runs before
# evaluator.py (and the config.py it imports) ever gets a chance to load
# backend/.env — so this script would ALWAYS see no key and permanently
# mock AzureOpenAI, even with real credentials sitting in the .env file.
from dotenv import load_dotenv  # noqa: E402
load_dotenv(os.path.join(_BACKEND_DIR, ".env"))

# ── Patch everything that evaluator.py initialises at module level ────────────
# evaluator.py does three things at import time that need live credentials:
#   1. CosmosClient(COSMOS_ENDPOINT, credential=COSMOS_KEY)
#   2. AzureOpenAI(api_key=..., azure_endpoint=...)
#   3. from blob_storage import ...
# We stub (1) and (3) unconditionally, and only stub (2) if no OPENAI key
# is present — so real credentials work transparently when available.

_mock_cosmos    = MagicMock()
_mock_container = MagicMock()
_mock_cosmos.get_database_client.return_value.get_container_client.return_value = _mock_container

_cosmos_patcher = patch("azure.cosmos.CosmosClient", return_value=_mock_cosmos)
_cosmos_patcher.start()

_blob_mock = MagicMock()
_blob_mock.upload_pdf.return_value              = {"blob_url": None, "blob_name": None}
_blob_mock.blob_storage_configured.return_value = False
_blob_patcher = patch.dict(sys.modules, {"blob_storage": _blob_mock})
_blob_patcher.start()

# Mock AzureOpenAI only if credentials aren't already set
_OPENAI_KEY     = os.environ.get("AZURE_OPENAI_CHAT_KEY") or os.environ.get("OPENAI_API_KEY")
_OPENAI_MOCK    = not bool(_OPENAI_KEY)
_openai_patcher = None

if _OPENAI_MOCK:
    _mock_openai_instance = MagicMock()
    _openai_patcher = patch("openai.AzureOpenAI", return_value=_mock_openai_instance)
    _openai_patcher.start()
    print("[evaluate_direct] ⚠  No OpenAI key found — AzureOpenAI mocked. "
          "Evaluator will return dummy scores.")

# ── Import evaluator helpers ──────────────────────────────────────────────────
from config import openai_client, AZURE_OAI_DEPLOYMENT
from services.evaluation.quality_checks import (
    extract_interview_duration,
    count_meaningful_answers,
    extract_qa_by_phase,
)
from services.evaluation.text_builders import (
    transform_resume_to_text,
    transform_jd_to_text,
)
from services.evaluation.scoring.technical_scoring import (
    evaluate_technical,
    get_grouped_technical_skills,
)
from services.evaluation.scoring.soft_skills_scoring import evaluate_soft_skills
from services.evaluation.report.pdf_report import build_pdf, get_recommendation
from services.evaluation.settings import TEMPERATURE, MAX_TOKENS, PDF_OUTPUT_DIR

# import evaluator as _evaluator_module                          # noqa: E402
# from evaluator import (                                       # noqa: E402
#     extract_interview_duration,
#     count_meaningful_answers,
#     extract_qa_by_phase,
#     flatten_transcript,
#     transform_resume_to_text,
#     transform_jd_to_text,
#     evaluate_technical,
#     evaluate_soft_skills,
#     get_grouped_technical_skills,
#     build_pdf,
#     get_recommendation,
#     AZURE_OPENAI_CHAT_DEPLOYMENT,
#     TEMPERATURE,
#     MAX_TOKENS,
#     PDF_OUTPUT_DIR,
# )

AZURE_OPENAI_CHAT_DEPLOYMENT = AZURE_OAI_DEPLOYMENT


def flatten_transcript(transcript_data: Dict[str, Any]) -> str:
    """Compatibility helper for the pre-refactor evaluator API."""
    if not isinstance(transcript_data, dict):
        return ""

    for key in ("transcript", "text", "content"):
        value = transcript_data.get(key)
        if isinstance(value, str) and value.strip():
            return value.strip()

    utterances = transcript_data.get("transcription", [])
    if isinstance(utterances, list):
        chunks = []
        for item in utterances:
            if isinstance(item, dict):
                text = item.get("text")
                if isinstance(text, str) and text.strip():
                    chunks.append(text.strip())
        return "\n".join(chunks).strip()

    return ""

# # Build the real OpenAI client now (post-import, credentials may be in env)
# if _OPENAI_MOCK:
#     # Keep the mock — evaluation functions will return fallback values
#     openai_client = _mock_openai_instance
#     _evaluator_module.openai_client = openai_client
# else:
#     # Real client — patch it back into the evaluator module so the
#     # evaluate_technical / evaluate_soft_skills functions use it
#     from openai import AzureOpenAI as _AzureOpenAI             # noqa: E402
#     openai_client = _AzureOpenAI(
#         api_key=os.environ.get("AZURE_OPENAI_CHAT_KEY"),
#         api_version=os.environ.get("AZURE_OPENAI_CHAT_API_VERSION", "2024-06-01"),
#         azure_endpoint=os.environ.get("AZURE_OPENAI_CHAT_ENDPOINT"),
#     )
#     _evaluator_module.openai_client = openai_client
#     print(f"[evaluate_direct] ✅ Real AzureOpenAI client configured "
#           f"(deployment={os.environ.get('AZURE_OPENAI_CHAT_DEPLOYMENT')})")

# ---------------------------------------------------------------------------

def evaluate_from_transcript(
    resume_doc: Dict[str, Any],
    jd_doc: Dict[str, Any],
    transcript_data: Dict[str, Any],
    generate_pdf: bool = True,
    pdf_output_dir: Optional[str] = None,
) -> Tuple[bool, Optional[Dict], Optional[str]]:
    """
    Run the full evaluator pipeline on in-memory documents.

    Parameters
    ----------
    resume_doc       : resume Cosmos document dict (same schema as CosmosDB)
    jd_doc           : JD Cosmos document dict
    transcript_data  : interview transcript dict (same schema as blob JSON)
    generate_pdf     : if True, renders a PDF to pdf_output_dir (default True)
    pdf_output_dir   : directory for PDF output; defaults to evaluator.PDF_OUTPUT_DIR

    Returns
    -------
    (success: bool, evaluation_dict: dict | None, error_message: str | None)
    """
    start_time = time.time()
    try:
        # ── 1. Flatten transcript to text ────────────────────────────────────
        transcription = flatten_transcript(transcript_data)
        if not transcription or not transcription.strip():
            return False, None, "Transcription text is empty"

        # ── 2. Quality flags ─────────────────────────────────────────────────
        duration_info          = extract_interview_duration(transcript_data)
        meaningful_answers     = count_meaningful_answers(transcript_data)
        interview_quality_flag = ""

        if (duration_info.get("duration_seconds") or 0) < 900:
            interview_quality_flag = "SHORT_INTERVIEW"

        if meaningful_answers < 4:
            interview_quality_flag = "LOW_ENGAGEMENT"

        # ── 3. Build text representations ────────────────────────────────────
        resume_text = transform_resume_to_text(resume_doc)
        jd_text     = transform_jd_to_text(jd_doc)

        metadata       = resume_doc.get("metadata", {})
        extracted_data = metadata.get("extracted_data", {}) if isinstance(metadata, dict) else {}
        contact        = extracted_data.get("contact", {})
        jd_metadata    = jd_doc.get("metadata", {})

        candidate_name     = contact.get("name") or extracted_data.get("candidate_name", "Unknown")
        candidate_email    = contact.get("email")
        candidate_location = contact.get("location")
        job_role           = jd_metadata.get("title", "Unknown Role")
        resume_id          = resume_doc.get("id", "UNKNOWN_ID")
        jd_id              = jd_doc.get("id", "UNKNOWN_JD_ID")

        print(f"  [evaluate_direct] Evaluating '{candidate_name}' for '{job_role}'")
        if interview_quality_flag:
            print(f"  [evaluate_direct] Quality flag: {interview_quality_flag} "
                  f"(duration={duration_info.get('duration_formatted')}, "
                  f"meaningful_answers={meaningful_answers})")

        # ── 4. Extract AI questions ──────────────────────────────────────────
        ai_questions = []
        utterances = transcript_data.get("transcription", [])
        if isinstance(utterances, list):
            for u in utterances:
                if isinstance(u, dict) and u.get("speaker") == "AI":
                    ai_questions.append(u.get("text", ""))
        ai_questions_text = "\n".join(ai_questions)

        # ── 5. Group JD technical categories ────────────────────────────────
        recruiter_comments    = jd_doc.get("recruiter_comments")
        evaluation_categories = get_grouped_technical_skills(jd_metadata, recruiter_comments)
        print(f"  [evaluate_direct] Evaluation categories: {evaluation_categories}")

        # ── 6. Score technical + soft skills ────────────────────────────────
        technical_result   = evaluate_technical(
            transcription, jd_text, candidate_name,
            interview_quality_flag, ai_questions_text, evaluation_categories,
        )
        soft_skills_result = evaluate_soft_skills(
            transcription, candidate_name, interview_quality_flag,
        )

        tech_avg      = (sum(s["score"] for s in technical_result) / len(technical_result)
                         if technical_result else 0)
        soft_avg      = (sum(s["score"] for s in soft_skills_result) / len(soft_skills_result)
                         if soft_skills_result else 0)
        overall_score = tech_avg * 0.6 + soft_avg * 0.4

        # ── 7. Recommendation label ──────────────────────────────────────────
        rating, _ = get_recommendation(overall_score)

        tech_strengths  = [s["name"] for s in technical_result   if s["score"] >= 80]
        tech_weaknesses = [s["name"] for s in technical_result   if s["score"] <  40]
        soft_strengths  = [s["name"] for s in soft_skills_result if s["score"] >= 80]
        soft_weaknesses = [s["name"] for s in soft_skills_result if s["score"] <  40]

        top_technical      = sorted(technical_result, key=lambda x: x["score"], reverse=True)[:3]
        top_technical_text = ", ".join(f'{s["name"]} ({s["score"]})' for s in top_technical)
        soft_skills_text   = ", ".join(f'{s["name"]} ({s["score"]})' for s in soft_skills_result)

        # ── 8. Combined narrative (hiring rec + executive summary) ───────────
        combined_prompt = f"""You are an expert hiring manager and technical recruiter providing a final candidate evaluation.

CANDIDATE: {candidate_name}
ROLE: {job_role}
DECISION: {rating}

TECHNICAL STRENGTHS: {", ".join(tech_strengths) if tech_strengths else "No significant strengths"}
TECHNICAL WEAKNESSES: {", ".join(tech_weaknesses) if tech_weaknesses else "No significant weaknesses"}
SOFT SKILLS STRENGTHS: {", ".join(soft_strengths) if soft_strengths else "No significant strengths"}
SOFT SKILLS WEAKNESSES: {", ".join(soft_weaknesses) if soft_weaknesses else "No significant weaknesses"}

AVERAGE TECH SCORE: {tech_avg:.1f}/100
AVERAGE SOFT SCORE: {soft_avg:.1f}/100

TOP TECHNICAL SKILLS: {top_technical_text}
SOFT SKILLS: {soft_skills_text}

INTERVIEW HIGHLIGHTS:
{transcription[:3000]}

Generate a JSON response with EXACTLY this structure (no markdown, no extra keys):
{{
  "hiring_recommendation": "2-3 sentence decision justification",
  "executive_summary": "2-3 sentence overall evaluation summary"
}}

CRITICAL: both fields MUST reflect the SAME evaluation and align with decision: {rating}.
If decision is negative → be direct and highlight gaps clearly.
Do NOT include numeric scores. Do NOT repeat sentences across both fields.
"""
        try:
            combined_response = openai_client.chat.completions.create(
                model=AZURE_OPENAI_CHAT_DEPLOYMENT,
                messages=[
                    {"role": "system", "content": "You are a professional hiring manager. Return strictly valid JSON only."},
                    {"role": "user",   "content": combined_prompt},
                ],
                temperature=TEMPERATURE,
                max_tokens=MAX_TOKENS,
                response_format={"type": "json_object"},
            )
            content = combined_response.choices[0].message.content.strip()
            if content.startswith("```"):
                content = content.split("```")[1]
                if content.startswith("json"):
                    content = content[4:]
            parsed = json.loads(content)
            hiring_recommendation = parsed.get("hiring_recommendation", "").strip()
            overall_result        = parsed.get("executive_summary", "").strip()
        except Exception:
            # Safe fallbacks
            if overall_score >= 85:
                hiring_recommendation = (f"Candidate {candidate_name} is highly recommended for the "
                                          f"{job_role} position, demonstrating exceptional technical mastery.")
                overall_result = (f"{candidate_name} showed clear strength throughout the interview "
                                   f"and made a strong case for the {job_role} role.")
            elif overall_score >= 70:
                hiring_recommendation = (f"Candidate {candidate_name} is recommended for hire, showing "
                                          f"solid competency aligned with the {job_role} role.")
                overall_result = (f"{candidate_name} delivered a balanced performance with credible "
                                   f"strengths and manageable gaps.")
            elif overall_score >= 45:
                hiring_recommendation = (f"Candidate {candidate_name} should be considered with "
                                          f"reservations; specific gaps were identified.")
                overall_result = (f"{candidate_name} showed some relevant strengths but important "
                                   f"weaknesses limit confidence for the {job_role} role.")
            else:
                hiring_recommendation = (f"Candidate {candidate_name} is not recommended for the "
                                          f"{job_role} position at this time.")
                overall_result = (f"{candidate_name} did not provide sufficient evidence of fit and "
                                   f"the interview raised concerns about readiness.")

        # ── 9. Qualitative summaries ─────────────────────────────────────────
        strengths  = [s for s in technical_result if s["score"] >= 70][:3]
        weaknesses = [s for s in technical_result if s["score"] <  40][:2]
        tech_lines = []
        if strengths:
            tech_lines.append(f"{candidate_name} demonstrated strong proficiency in "
                               f"{', '.join(s['name'] for s in strengths[:2])}.")
        if weaknesses:
            tech_lines.append(f"Areas for improvement: {', '.join(s['name'] for s in weaknesses)}.")
        if not strengths and not weaknesses:
            tech_lines.append(f"{candidate_name} showed basic technical competence for {job_role}.")
        technical_qualitative = " ".join(tech_lines)

        comm_score    = next((s["score"] for s in soft_skills_result if s["name"] == "Communication"), 0)
        problem_score = next((s["score"] for s in soft_skills_result if s["name"] == "Problem Solving"), 0)
        soft_lines    = []
        soft_lines.append(f"{candidate_name} communicates {'clearly' if comm_score >= 70 else 'with room for improvement'}.")
        soft_lines.append(f"Problem-solving approach {'shows analytical depth' if problem_score >= 70 else 'needs more structure'}.")
        soft_skills_qualitative = " ".join(soft_lines)

        # ── 10. Duration & Q&A ───────────────────────────────────────────────
        duration_info = extract_interview_duration(transcript_data)
        qa_by_phase   = extract_qa_by_phase(transcript_data)

        tech_improvements = [s["name"] for s in technical_result   if 40 <= s["score"] < 60]
        soft_improvements = [s["name"] for s in soft_skills_result  if 40 <= s["score"] < 60]

        negative_obs = []
        if tech_avg < 40:
            negative_obs.append(f"Technical competency is below expected level for {job_role}")
        if soft_avg < 40:
            negative_obs.append("Soft skills assessment indicates challenges in communication or problem-solving")
        if any(s["score"] < 30 for s in technical_result):
            weak = [s["name"] for s in technical_result if s["score"] < 30]
            negative_obs.append(f"Significant gaps in {', '.join(weak[:2])}")

        evaluation_dict = {
            "id":    resume_id,
            "jd_id": jd_id,
            "quality_flag": interview_quality_flag,
            "evaluation": {
                "candidateData": {
                    "id": resume_id, "name": candidate_name,
                    "email": candidate_email, "location": candidate_location,
                    "jobRole": job_role, "resumeUrl": None,
                },
                "overallResult":          overall_result,
                "hiringRecommendation":   hiring_recommendation,
                "technicalSkills":        technical_result,
                "softSkills":             soft_skills_result,
                "technicalQualitative":   technical_qualitative,
                "softSkillsQualitative":  soft_skills_qualitative,
                "technical_average":      round(tech_avg, 2),
                "soft_skills_average":    round(soft_avg, 2),
                "overall_score":          round(overall_score, 2),
                "evaluation_date":        datetime.now().isoformat(),
                "interview_duration_formatted": duration_info.get("duration_formatted", "N/A"),
                "interview_start":        duration_info.get("interview_start"),
                "interview_end":          duration_info.get("interview_end"),
                "technicalStrengths":     tech_strengths,
                "technicalWeaknesses":    tech_weaknesses,
                "technicalImprovements":  tech_improvements,
                "softStrengths":          soft_strengths,
                "softWeaknesses":         soft_weaknesses,
                "softImprovements":       soft_improvements,
                "negativeObservations":   negative_obs,
                "qa_by_phase":            qa_by_phase,
                "pdf_blob_url":           None,
            }
        }

        # ── 11. PDF generation (local, no blob upload) ───────────────────────
        if generate_pdf:
            out_dir = pdf_output_dir or os.path.join(
                os.path.dirname(__file__), "reports"
            )
            os.makedirs(out_dir, exist_ok=True)
            ts           = datetime.now().strftime("%Y%m%d_%H%M%S")
            pdf_filename = f"{resume_id}_{interview_quality_flag or 'eval'}_{ts}.pdf"
            pdf_path     = os.path.join(out_dir, pdf_filename)
            try:
                build_pdf(evaluation_dict["evaluation"], pdf_path)
                evaluation_dict["evaluation"]["pdf_local_path"] = pdf_path
                print(f"  [evaluate_direct] PDF → {pdf_path}")
            except Exception as pdf_err:
                print(f"  [evaluate_direct] PDF generation failed: {pdf_err}")

        elapsed = time.time() - start_time
        print(f"  [evaluate_direct] Done in {elapsed:.1f}s — "
              f"Technical: {tech_avg:.1f}, Soft: {soft_avg:.1f}, Overall: {overall_score:.1f}")

        return True, evaluation_dict, None

    except Exception as e:
        import traceback
        traceback.print_exc()
        return False, None, f"Evaluation failed: {e}"
