"""
LLM calls that score the candidate's technical skills: grouping the JD into
evaluation categories, then scoring the interview transcript against them.

Reuses the single shared Azure OpenAI client from config.py instead of
constructing its own — this file used to build a second, separately
configured AzureOpenAI client just for these calls.
"""
import json
import logging
from typing import Any, Dict, Optional

from config import openai_client, AZURE_OAI_DEPLOYMENT
from services.evaluation.settings import TEMPERATURE, MAX_TOKENS

logger = logging.getLogger(__name__)


def get_grouped_technical_skills(jd_metadata: Dict[str, Any], recruiter_comments: Optional[str] = None) -> list:
    """
    Extract and group technical skills from JD metadata.
    Returns a list of up to 10 umbrella categories.
    """
    required = jd_metadata.get("required_skills", [])
    nice_to_have = jd_metadata.get("nice_to_have_skills", [])

    # Combine all potential technical content
    skills_list = required + nice_to_have

    prompt = f"""You are an expert technical recruiter.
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
    try:
        response = openai_client.chat.completions.create(
            model=AZURE_OAI_DEPLOYMENT,
            messages=[
                {"role": "system", "content": "Return strictly valid JSON."},
                {"role": "user", "content": prompt}
            ],
            temperature=0.3,
            max_tokens=MAX_TOKENS,
            response_format={"type": "json_object"}
        )
        content = response.choices[0].message.content.strip()
        data = json.loads(content)
        return data.get("categories", [])
    except Exception as e:
        logger.error("Error grouping JD skills: %s", e)
        # Fallback: just return the first few required skills if grouping fails
        return (required[:10] if required else ["General Technical Proficiency"])


def evaluate_technical(resume_text: str, interview_transcript: str, job_description: str, candidate_name: str, quality_flag: str = "", ai_questions: str = "", evaluation_categories: list = None) -> list:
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

1. FIRST: Assess interview transcript QUALITY:
    - Count answers with actual technical substance (not filler, "I don't know", single words, or evasion)
    - If FEWER than 4 SUBSTANTIAL technical answers → cap ALL scores at 12-30 range
    - If FEWER than 6 total meaningful responses → cap ALL scores at 20-40 range
    - If answers are vague, incomplete, or the candidate says "I don't know" for most questions → score 0-15
    - Short interviews or lack of depth → score conservatively (0-30 range)

2. TRANSCRIPT IS PRIMARY: Score ONLY what the candidate demonstrated in the interview
    - Resume is background context only — do NOT infer skills if transcript doesn't show them
    - Incomplete explanations = low scores (no credit for "we got 85% accuracy" without details)
    - "I don't have knowledge of this" → 0-10 points for that skill area

3. CONSISTENCY CHECK: If most answers are evasive, all scores should be consistently LOW (10-25 range)
    - Do not give high scores in one area if overall transcript shows weak engagement

Return ONLY valid JSON in this format:
{{
    "skills": [
        {{"name": "Category Name", "score": 0}},
        ... ({cat_count_text} categories)
    ]
}}
"""

    try:
        response = openai_client.chat.completions.create(
            model=AZURE_OAI_DEPLOYMENT,
            messages=[
                {"role": "system", "content": "Return strictly valid JSON. Group individual skills into meaningful categories for evaluation."},
                {"role": "user", "content": prompt}
            ],
            temperature=TEMPERATURE,
            max_tokens=MAX_TOKENS,
            response_format={"type": "json_object"}
        )
        content = response.choices[0].message.content
        if content.startswith("```"):
            content = content.split("```")[1]
            if content.startswith("json"): content = content[4:]
        data = json.loads(content.strip())
        return data.get("skills", [])
    except Exception as e:
        logger.error("Technical evaluation error: %s", e)
        # Default fallback if LLM fails
        return [
            {"name": "Programming Languages", "score": 50},
            {"name": "System Design", "score": 50},
            {"name": "Database Knowledge", "score": 50},
            {"name": "Cloud Platforms", "score": 50},
            {"name": "DevOps Practices", "score": 50},
            {"name": "API Development", "score": 50},
            {"name": "Testing Methodologies", "score": 50},
            {"name": "Code Quality", "score": 50},
            {"name": "Problem Solving", "score": 50},
            {"name": "Architecture Understanding", "score": 50}
        ]
