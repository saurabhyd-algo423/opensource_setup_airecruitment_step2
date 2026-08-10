"""
Coordinates the whole post-interview evaluation flow: read the saved
transcript, re-fetch resume + JD, score technical and soft skills, generate
the hiring recommendation, build the PDF report, and persist everything.

This is the only function anything outside the evaluation package calls —
routes_interview.py's /api/finalizeInterview handler imports evaluate_candidate
from here (via services/evaluation/__init__.py) exactly as it used to import
it from the old evaluator.py.
"""
import json
import logging
import os
import time
from datetime import datetime
from typing import Dict, Optional, Tuple

from blob_storage import upload_pdf, blob_storage_configured

from repositories.evaluation_repo import get_resume, get_jd, save_evaluation, update_resume_state
from services.evaluation.text_builders import transform_resume_to_text, transform_jd_to_text
from services.evaluation.quality_checks import (
    extract_interview_duration, extract_qa_by_phase, count_meaningful_answers,
)
from services.evaluation.scoring.technical_scoring import evaluate_technical, get_grouped_technical_skills
from services.evaluation.scoring.soft_skills_scoring import evaluate_soft_skills
from services.evaluation.report.pdf_report import build_pdf, get_recommendation
from services.evaluation.settings import PDF_OUTPUT_DIR, TEMPERATURE, MAX_TOKENS
from config import openai_client, AZURE_OAI_DEPLOYMENT

logger = logging.getLogger(__name__)


def evaluate_candidate(resume_id: str, transcript_json_path: str) -> Tuple[bool, Optional[Dict], Optional[str]]:
    """
    Evaluate candidate using transcription JSON file.

    Args:
        resume_id: ID of the candidate in Cosmos DB
        transcript_json_path: Path to JSON file containing interview transcript

    Returns:
        (success, evaluation_dict, error_message)
    """
    try:
        with open(transcript_json_path, "r", encoding="utf-8") as f:
            data = json.load(f)

        transcription = data.get("transcript") or data.get("text") or data.get("content")

        if not transcription:
            transcription = json.dumps(data)

    except FileNotFoundError:
        return False, None, f"File not found: {transcript_json_path}"
    except json.JSONDecodeError as e:
        return False, None, f"Invalid JSON file: {e}"
    except Exception as e:
        return False, None, f"Error reading file: {e}"

    start_time = time.time()
    try:
        logger.info("Step 1/9 — fetching resume: %s", resume_id)
        resume = get_resume(resume_id)
        if not resume:
            return False, None, f"Candidate record not found: {resume_id}"

        if resume.get("state") != "scheduled":
            return False, None, f"Resume is in '{resume.get('state')}' state, not scheduled for interview"

        jd_id = resume.get("jd_id")
        if not jd_id:
            return False, None, f"No JD associated with resume {resume_id}"

        logger.info("Step 2/9 — fetching job description: %s", jd_id)
        jd = get_jd(jd_id)
        if not jd:
            return False, None, f"Job description not found: {jd_id}"

        if not transcription or not transcription.strip():
            return False, None, "Transcription text is empty"

        # ===== INTERVIEW QUALITY ASSESSMENT (for scoring context, not rejection) =====
        logger.info("Step 3/9 — assessing interview quality")
        duration_info = extract_interview_duration(data)
        meaningful_answers = count_meaningful_answers(data)
        interview_quality_flag = ""

        if duration_info.get("duration_seconds", 0) < 900:  # < 15 minutes
            interview_quality_flag = "SHORT_INTERVIEW"
            logger.warning("[Quality Alert] Short interview: %s (< 15m)", duration_info.get('duration_formatted'))

        if meaningful_answers < 4:
            interview_quality_flag = "LOW_ENGAGEMENT"
            logger.warning("[Quality Alert] Low meaningful responses: %s/4", meaningful_answers)

        resume_text = transform_resume_to_text(resume)
        jd_text     = transform_jd_to_text(jd)

        metadata       = resume.get("metadata", {})
        extracted_data = metadata.get("extracted_data", {})
        contact        = extracted_data.get("contact", {})
        jd_metadata    = jd.get("metadata", {})

        candidate_name     = contact.get("name") or extracted_data.get("candidate_name", "Unknown")
        candidate_email    = contact.get("email")
        candidate_location = contact.get("location")
        job_role           = jd_metadata.get("title", "Unknown Role")

        logger.info("Evaluating %s for %s", candidate_name, job_role)

        # Extract all AI questions to identify the technical skill categories being tested
        ai_questions = []
        utterances = data.get("transcription", [])
        if isinstance(utterances, list):
            for u in utterances:
                if isinstance(u, dict) and u.get("speaker") == "AI":
                    ai_questions.append(u.get("text", ""))
        ai_questions_text = "\n".join(ai_questions)

        # Extract technical evaluation categories from JD metadata and recruiter comments
        logger.info("Step 4/9 — grouping technical skills from JD")
        recruiter_comments = jd.get("recruiter_comments")
        evaluation_categories = get_grouped_technical_skills(jd_metadata, recruiter_comments)
        logger.info("Grouped skills from JD: %s", evaluation_categories)

        # Pass quality flag, AI questions, and JD-based categories to technical evaluation
        logger.info("Step 5/9 — scoring technical skills")
        technical_result = evaluate_technical(resume_text, transcription, jd_text, candidate_name, interview_quality_flag, ai_questions_text, evaluation_categories)
        logger.info("Step 6/9 — scoring soft skills")
        soft_skills_result = evaluate_soft_skills(transcription, candidate_name, interview_quality_flag)

        tech_avg = sum(s["score"] for s in technical_result) / len(technical_result) if technical_result else 0
        soft_avg = sum(s["score"] for s in soft_skills_result) / len(soft_skills_result) if soft_skills_result else 0
        overall_score = (tech_avg * 0.6 + soft_avg * 0.4)
        logger.info(
            "Scoring complete — technical=%.1f soft_skills=%.1f overall=%.1f",
            tech_avg, soft_avg, overall_score,
        )

        # Determine rating and specific recommendation text based on score
        rating, _ = get_recommendation(overall_score)

        # Generate qualitative strengths/weaknesses for the recommendation prompt
        tech_strengths = [s["name"] for s in technical_result if s["score"] >= 80]
        tech_weaknesses = [s["name"] for s in technical_result if s["score"] < 40]
        soft_strengths = [s["name"] for s in soft_skills_result if s["score"] >= 80]
        soft_weaknesses = [s["name"] for s in soft_skills_result if s["score"] < 40]

        top_technical = sorted(technical_result, key=lambda x: x["score"], reverse=True)[:3]
        top_technical_text = ', '.join([f'{s["name"]} ({s["score"]})' for s in top_technical])
        soft_skills_text = ', '.join([f'{s["name"]} ({s["score"]})' for s in soft_skills_result])

        combined_prompt = f"""You are an expert hiring manager and technical recruiter providing a final candidate evaluation.

CANDIDATE: {candidate_name}
ROLE: {job_role}
DECISION: {rating}

TECHNICAL STRENGTHS: {', '.join(tech_strengths) if tech_strengths else 'No significant strengths'}
TECHNICAL WEAKNESSES: {', '.join(tech_weaknesses) if tech_weaknesses else 'No significant weaknesses'}
SOFT SKILLS STRENGTHS: {', '.join(soft_strengths) if soft_strengths else 'No significant strengths'}
SOFT SKILLS WEAKNESSES: {', '.join(soft_weaknesses) if soft_weaknesses else 'No significant weaknesses'}

AVERAGE TECH SCORE: {tech_avg:.1f}/100
AVERAGE SOFT SCORE: {soft_avg:.1f}/100

TOP TECHNICAL SKILLS:
{top_technical_text}

SOFT SKILLS:
{soft_skills_text}

INTERVIEW HIGHLIGHTS:
{transcription}

========================
TASK
========================

Generate a STRICT JSON response with EXACTLY the following structure:

{{
  "hiring_recommendation": "2-3 sentence decision justification",
  "executive_summary": "2-3 sentence overall evaluation summary"
}}

========================
CRITICAL RULES
========================

1. OUTPUT FORMAT

- Return ONLY valid JSON
- No extra text, no markdown, no explanations
- No trailing commas

2. CONSISTENCY (VERY IMPORTANT)

- Both fields MUST reflect the SAME evaluation
- NO contradictions allowed
- Summary must align with decision: {rating}

3. TONE CONTROL (BASED ON DECISION)

- If decision is negative → be direct, critical, and highlight gaps clearly
- If decision is neutral → balanced evaluation
- If decision is positive → confident but specific

4. NO GENERIC LANGUAGE
DO NOT use vague phrases like:

- "has potential"
- "good candidate"
- "can improve"
- "strong foundation"
UNLESS clearly justified with evidence

5. NO SCORE MENTION

- Do NOT include numeric scores or percentages in output

6. NO REPETITION

- Do NOT repeat the same sentences in both fields
- Each section must add unique value

7. SPECIFICITY

- Use actual strengths, weaknesses, and interview insights
- Avoid generic summaries

8. INTERNAL VALIDATION

- Ensure output is valid JSON before responding
- Ensure both sections are aligned with the decision

========================
FINAL INSTRUCTION
========================

If the decision is negative, BOTH outputs must clearly reflect rejection.
Do NOT soften language in the summary.

Return ONLY JSON.
"""

        logger.info("Step 7/9 — generating hiring recommendation")
        try:
            combined_response = openai_client.chat.completions.create(
                model=AZURE_OAI_DEPLOYMENT,
                messages=[
                    {"role": "system", "content": "You are a professional hiring manager and technical recruiter."},
                    {"role": "user", "content": combined_prompt}
                ],
                temperature=TEMPERATURE,
                max_tokens=MAX_TOKENS,
                response_format={"type": "json_object"}
            )
            content = combined_response.choices[0].message.content.strip()
            if content.startswith("```"):
                content = content.split("```")[1]
                if content.startswith("json"):
                    content = content[4:]
            parsed = json.loads(content)
            hiring_recommendation = parsed.get("hiring_recommendation", "").strip()
            overall_result = parsed.get("executive_summary", "").strip()
        except Exception:
            logger.warning("Combined recommendation LLM call failed — using templated fallback text")
            if overall_score >= 85:
                hiring_recommendation = f"Candidate {candidate_name} is highly recommended for the {job_role} position, demonstrating exceptional technical mastery and professional soft skills throughout the interview."
                overall_result = f"Candidate {candidate_name} showed clear strength in the interview and made a strong case for the {job_role} role through focused, credible responses."
            elif overall_score >= 70:
                hiring_recommendation = f"Candidate {candidate_name} is recommended for hire, showing solid competency and professional alignment with the requirements of the {job_role} role."
                overall_result = f"Candidate {candidate_name} delivered a balanced interview performance with credible strengths and manageable gaps for the {job_role} role."
            elif overall_score >= 45:
                hiring_recommendation = f"Candidate {candidate_name} should be considered with reservations. While showing potential, specific technical or soft skill gaps were identified that may require additional support."
                overall_result = f"Candidate {candidate_name} showed some relevant strengths but also important weaknesses that limit confidence in the {job_role} role."
            else:
                hiring_recommendation = f"Candidate {candidate_name} is not recommended for the {job_role} position at this time as their performance did not meet the expected proficiency levels for the role."
                overall_result = f"Candidate {candidate_name} did not provide enough evidence of fit for the {job_role} role, and the interview raised concerns about readiness and depth."

        strengths = [s for s in technical_result if s["score"] >= 70][:3]
        weaknesses = [s for s in technical_result if s["score"] < 40][:2]
        tech_lines = []
        if strengths:
            tech_lines.append(f"{candidate_name} demonstrated strong proficiency in {', '.join([s['name'] for s in strengths[:2]])}.")
        if weaknesses:
            tech_lines.append(f"Areas for improvement include {', '.join([s['name'] for s in weaknesses])} where deeper understanding would be beneficial.")
        if not strengths and not weaknesses:
            tech_lines.append(f"{candidate_name} showed basic technical competence for the {job_role} position.")
        tech_lines.append(f"Overall technical assessment: {candidate_name} has the potential to succeed with appropriate technical guidance.")
        technical_qualitative = " ".join(tech_lines)

        comm_score = next((s["score"] for s in soft_skills_result if s["name"] == "Communication"), 0)
        problem_score = next((s["score"] for s in soft_skills_result if s["name"] == "Problem Solving"), 0)
        soft_lines = []
        if comm_score >= 70:
            soft_lines.append(f"{candidate_name} communicates clearly and articulates thoughts effectively.")
        else:
            soft_lines.append(f"{candidate_name}'s communication could be more structured and concise.")
        if problem_score >= 70:
            soft_lines.append(f"Problem-solving approach shows analytical thinking and logical reasoning.")
        else:
            soft_lines.append(f"Problem-solving skills would benefit from more structured approach.")
        if not soft_lines:
            soft_lines.append(f"{candidate_name} displays adequate interpersonal skills for the {job_role} role.")
        soft_skills_qualitative = " ".join(soft_lines)

        # Extract interview duration and Q&A by phase from transcript
        duration_info = extract_interview_duration(data)
        qa_by_phase = extract_qa_by_phase(data)

        tech_improvements = [s["name"] for s in technical_result if 40 <= s["score"] < 60]
        soft_improvements = [s["name"] for s in soft_skills_result if 40 <= s["score"] < 60]

        # Generate negative observations based on low scores or missing answers
        negative_obs = []
        if tech_avg < 40:
            negative_obs.append(f"Technical competency is below expected level for {job_role} position")
        if soft_avg < 40:
            negative_obs.append("Soft skills assessment indicates challenges in communication or problem-solving")
        if any(s["score"] < 30 for s in technical_result):
            weak_skills = [s["name"] for s in technical_result if s["score"] < 30]
            negative_obs.append(f"Significant gaps in {', '.join(weak_skills[:2])}")

        evaluation_dict = {
            "id": resume_id,
            "jd_id": jd_id,
            "evaluation": {
                "candidateData": {
                    "id": resume_id, "name": candidate_name, "email": candidate_email,
                    "location": candidate_location, "jobRole": job_role, "resumeUrl": None,
                },
                "overallResult": overall_result,
                "hiringRecommendation": hiring_recommendation,
                "technicalSkills": technical_result,
                "softSkills": soft_skills_result,
                "technicalQualitative": technical_qualitative,
                "softSkillsQualitative": soft_skills_qualitative,
                "technical_average": round(tech_avg, 2),
                "soft_skills_average": round(soft_avg, 2),
                "overall_score": round(overall_score, 2),
                "evaluation_date": datetime.now().isoformat(),
                "interview_duration_formatted": duration_info.get("duration_formatted", "N/A"),
                "interview_start": duration_info.get("interview_start"),
                "interview_end": duration_info.get("interview_end"),
                "technicalStrengths": tech_strengths,
                "technicalWeaknesses": tech_weaknesses,
                "technicalImprovements": tech_improvements,
                "softStrengths": soft_strengths,
                "softWeaknesses": soft_weaknesses,
                "softImprovements": soft_improvements,
                "negativeObservations": negative_obs,
                "qa_by_phase": qa_by_phase,
                "pdf_blob_url": None
            }
        }

        # Generate PDF report and upload to Blob Storage
        logger.info("Step 8/9 — generating PDF report")
        try:
            ts           = datetime.now().strftime('%Y%m%d_%H%M%S')
            pdf_filename = f"{resume_id}_evaluation_{ts}.pdf"
            pdf_path     = os.path.join(PDF_OUTPUT_DIR, pdf_filename)
            build_pdf(evaluation_dict["evaluation"], pdf_path)
            logger.info("PDF report generated: %s", pdf_path)
            # Upload PDF to the same candidate folder as transcription/recording
            if blob_storage_configured():
                blob_info = upload_pdf(resume_id, pdf_path, timestamp=ts)
                evaluation_dict["evaluation"]["pdf_blob_url"] = blob_info["blob_url"]
                evaluation_dict["evaluation"]["pdf_blob_name"] = blob_info["blob_name"]
                logger.info("[Eval] PDF uploaded to Blob -> %s", blob_info['blob_url'])
                save_evaluation(resume_id, evaluation_dict)  # ← persist the URL back to Cosmos
                os.remove(pdf_path)
            else:
                logger.warning("[Eval] Blob storage not configured — PDF saved locally only")
        except Exception as e:
            logger.warning("PDF generation/upload failed: %s", e)

        logger.info("Step 9/9 — persisting evaluation and resume state")
        if not save_evaluation(resume_id, evaluation_dict):
            return False, None, "Failed to save evaluation to evaluations container"

        if not update_resume_state(resume_id, "completed", resume.get("interview_link")):
            return False, None, "Failed to update resume state"

        logger.info("Evaluation completed in %.2fs", time.time() - start_time)
        logger.info(
            "Scores - Technical: %.1f%%, Soft Skills: %.1f%%, Overall: %.1f%%",
            tech_avg, soft_avg, overall_score,
        )

        return True, evaluation_dict, None

    except Exception as e:
        logger.exception("Evaluation failed for %s: %s", resume_id, e)
        return False, None, f"Evaluation failed: {str(e)}"
