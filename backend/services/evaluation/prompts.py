"""
Every LLM prompt used by the evaluation flow, in one place — kept separate
from the scoring/orchestration logic that calls them so the wording can be
reviewed or tuned without touching any calling code.

Each `..._system()` is the system message for its matching prompt function.
"""
from typing import Any, Dict, Optional


# =============================================================================
# 1. Grouping JD skills into evaluation categories
#    (used by scoring/technical_scoring.py: get_grouped_technical_skills)
# =============================================================================
def grouped_technical_skills_system() -> str:
    return "Return strictly valid JSON."


def grouped_technical_skills_prompt(jd_metadata: Dict[str, Any], recruiter_comments: Optional[str] = None) -> str:
    required = jd_metadata.get("required_skills", [])
    nice_to_have = jd_metadata.get("nice_to_have_skills", [])

    return f"""You are an expert technical recruiter.
JOB TITLE: {jd_metadata.get('title', 'N/A')}
REQUIRED SKILLS: {', '.join(required)}
NICE TO HAVE: {', '.join(nice_to_have)}
RECRUITER'S COMMENTS: {recruiter_comments or 'None'}

TASK:
1. Identify all technical skills mentioned in the JD and the Recruiter's comments.
2. Group these skills into high-level, distinct technical evaluation categories (umbrella terms like 'Data Engineering', 'Frontend Development', 'Cloud Infrastructure', etc.).
3. If there are more than 10 grouped categories, use your reasoning to select the top 10 most critical ones. You MUST include at least one category that captures the recruiter's specific comments/priorities.
4. If there are 10 or fewer categories, include all of them.

Return ONLY a JSON object with a 'categories' key containing the list of strings.
Example: {{"categories": ["Python Development", "AWS Setup", "Database Design"]}}
"""


# =============================================================================
# 2. Scoring technical skills against the interview transcript
#    (used by scoring/technical_scoring.py: evaluate_technical)
# =============================================================================
def technical_evaluation_system() -> str:
    return "Return strictly valid JSON. Group individual skills into meaningful categories for evaluation."


def technical_evaluation_prompt(
    resume_text: str,
    interview_transcript: str,
    job_description: str,
    candidate_name: str,
    quality_flag: str = "",
    ai_questions: str = "",
    evaluation_categories: Optional[list] = None,
) -> str:
    quality_context = ""
    if quality_flag == "SHORT_INTERVIEW":
        quality_context = "\n⚠️ NOTE: This is a SHORT interview (< 15 minutes). Score conservatively. Cap most scores at 50-60 range unless candidate demonstrated exceptional expertise."
    elif quality_flag == "LOW_ENGAGEMENT":
        quality_context = "\n⚠️ NOTE: Candidate had LOW meaningful responses. Score conservatively in the 10-40 range unless exceptional expertise is demonstrated."

    # Use AI questions to identify skills discussed
    skills_hint = ""
    if ai_questions:
        skills_hint = f"\nQUESTIONS ASKED BY THE INTERVIEWER:\n{ai_questions}\n"

    prompt = f"""You are an expert technical interviewer evaluating candidate {candidate_name}.

JOB DESCRIPTION:
{job_description}

CANDIDATE RESUME:
{resume_text}

INTERVIEW TRANSCRIPT:
{interview_transcript}
{skills_hint}

TASK:
1. Analyze the technical questions asked by the interviewer throughout the entire interview.
"""

    if evaluation_categories:
        cat_list_text = "\n".join([f"   - {c}" for c in evaluation_categories])
        prompt += f"""2. Evaluate the candidate on the following {len(evaluation_categories)} technical categories, which have been derived from the Job Description and recruiter priorities:
{cat_list_text}
3. Evaluate the candidate on these categories based ONLY on what they demonstrated in the INTERVIEW TRANSCRIPT.
"""
    else:
        prompt += """2. Based on these questions, identify exactly 10 relevant technical evaluation categories (umbrella terms) using self-reasoning.
   - These categories should represent the core competencies being tested (e.g., 'Cloud Infrastructure', 'Data Processing', 'Backend Architecture', etc.).
3. Evaluate the candidate on these 10 categories based ONLY on what they demonstrated in the INTERVIEW TRANSCRIPT.
"""

    cat_count_text = f"exactly {len(evaluation_categories)}" if evaluation_categories else "exactly 10"
    prompt += f"""
CRITICAL SCORING RULES — READ CAREFULLY AND APPLY STRICTLY:{quality_context}

1. WHAT COUNTS AS A GOOD ANSWER:
    - A strong answer is on-topic, technically correct, and specific enough to show real
      understanding — it does NOT need to be an exhaustive walkthrough. A concise, accurate
      answer that correctly names the right technique, tool, or reasoning (e.g. "we used
      provisioned concurrency to fix Lambda cold starts") demonstrates real competence and
      should score well (70+), even if brief.
    - Reserve low scores (0-30) for answers that are actually wrong, contradict the resume,
      show clear confusion, are evasive ("I don't know", "not sure"), or fail to address
      what was asked.
    - A mid-range score (40-65) fits partial understanding: correct direction but missing
      depth, or generic/textbook phrasing without evidence of hands-on experience.

2. TRANSCRIPT IS PRIMARY: Score ONLY what the candidate demonstrated in the interview
    - Resume is background context only — do NOT infer skills the transcript doesn't show
    - Do not require exhaustive detail for credit — correct and specific is enough for a high score
    - "I don't have knowledge of this" or clear evasion → 0-15 points for that skill area

3. NO EVIDENCE IN TRANSCRIPT (NOT THE SAME AS A BAD ANSWER) — APPLY TO EVERY CATEGORY:
    - This check is MANDATORY for each and every category you score, with no exceptions.
      Before assigning a score to ANY category, first check the transcript specifically
      for that category — do not skip this check even if other categories were well covered.
    - Ask yourself, for each category one by one: "Did the interviewer ask a question about
      this, or did the candidate say anything — even briefly — that touches this specific
      category?" Use the QUESTIONS ASKED BY THE INTERVIEWER list above to confirm.
    - If the answer is NO for a category, you MUST score that category 0-10 — no exceptions,
      regardless of how strong the candidate's resume is, how well they did in OTHER
      categories, or how senior their overall profile seems. Do NOT let a high score in a
      related or adjacent category carry over to an untested one.
    - This is different from a wrong or evasive answer (rule 2) — a category with zero
      transcript coverage is scored 0-10 purely because it was untested in THIS interview,
      not because the candidate performed poorly.
    - Do not skip this check for categories that seem "implied" by other answers. If it
      was not explicitly asked or explicitly answered, it counts as no evidence.

Return ONLY valid JSON in this format:
{{
    "skills": [
        {{"name": "Category Name", "score": 0}},
        ... ({cat_count_text} categories)
    ]
}}
"""
    return prompt


# =============================================================================
# 3. Scoring soft skills from the interview transcript
#    (used by scoring/soft_skills_scoring.py: evaluate_soft_skills)
# =============================================================================
def soft_skills_evaluation_system() -> str:
    return "Return strictly valid JSON."


def soft_skills_evaluation_prompt(interview_transcript: str, candidate_name: str, quality_flag: str = "") -> str:
    quality_context = ""
    if quality_flag == "SHORT_INTERVIEW":
        quality_context = "\n⚠️ NOTE: This is a SHORT interview (< 15 minutes). Score conservatively. Cap most scores at 50-60 range unless exceptional soft skills demonstrated."
    elif quality_flag == "LOW_ENGAGEMENT":
        quality_context = "\n⚠️ NOTE: Candidate had LOW meaningful responses. Score conservatively in the 10-40 range unless exceptional soft skills demonstrated."

    return f"""You are an expert in evaluating soft skills and communication. Evaluate candidate {candidate_name}.

INTERVIEW TRANSCRIPT:
{interview_transcript}

CRITICAL SCORING RULES — APPLY STRICTLY:{quality_context}

 1. ASSESS TRANSCRIPT QUALITY FIRST:
     - If candidate has fewer than 3 meaningful turns (not "yes", "ok", "I don't know") → cap ALL scores at 15-30
     - If candidate answers are consistently evasive or short → scores should be 10-30 range
     - If interview is unusually short or candidate disengages → score conservatively
     - If answers show weak communication → score below 50

 2. FOCUS ON WHAT YOU OBSERVE:
     - Score ONLY based on this interview's actual dialogue
     - Do NOT assume soft skills from a resume
     - Weak communication patterns (short replies, evasion) = low Communication score
     - Candidates saying "I don't have knowledge" or "I'm not sure" repeatedly = low Problem Solving and Leadership

 3. CONSISTENCY RULE:
     - If overall engagement is poor, ALL soft skill scores should be similarly LOW
     - Do not give high Communication score if candidate gives one-word answers

Evaluate on these 5 soft skills (score 0-100):
1. Communication (clarity, articulation, listening)
2. Problem Solving (approach, creativity, analytical thinking)
3. Leadership (initiative, influence, decision-making)
4. Team Collaboration (teamwork, cooperation, openness)
5. Adaptability (flexibility, learning ability, handling ambiguity)

Return ONLY valid JSON:
{{
    "skills": [
        {{"name": "Communication", "score": 0}},
        {{"name": "Problem Solving", "score": 0}},
        {{"name": "Leadership", "score": 0}},
        {{"name": "Team Collaboration", "score": 0}},
        {{"name": "Adaptability", "score": 0}}
    ]
}}
"""


# =============================================================================
# 4. Final hiring recommendation + executive summary
#    (used by orchestrator.py: evaluate_candidate)
# =============================================================================
def hiring_recommendation_system() -> str:
    return "You are a professional hiring manager and technical recruiter."


def hiring_recommendation_prompt(
    candidate_name: str,
    job_role: str,
    rating: str,
    tech_strengths: list,
    tech_weaknesses: list,
    soft_strengths: list,
    soft_weaknesses: list,
    tech_avg: float,
    soft_avg: float,
    top_technical_text: str,
    soft_skills_text: str,
    transcription: str,
) -> str:
    return f"""You are an expert hiring manager and technical recruiter providing a final candidate evaluation.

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
