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
from services.cost_tracker import cost_context
from services.evaluation.settings import TEMPERATURE, MAX_TOKENS
from services.evaluation import prompts

logger = logging.getLogger(__name__)


def get_grouped_technical_skills(jd_metadata: Dict[str, Any], recruiter_comments: Optional[str] = None) -> list:
    """
    Extract and group technical skills from JD metadata.
    Returns a list of up to 10 umbrella categories.
    """
    required = jd_metadata.get("required_skills", [])

    prompt = prompts.grouped_technical_skills_prompt(jd_metadata, recruiter_comments)
    try:
        with cost_context(purpose="technical_skill_grouping"):
            response = openai_client.chat.completions.create(
            model=AZURE_OAI_DEPLOYMENT,
            messages=[
                {"role": "system", "content": prompts.grouped_technical_skills_system()},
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


def evaluate_technical(interview_transcript: str, job_description: str, candidate_name: str, quality_flag: str = "", ai_questions: str = "", evaluation_categories: list = None) -> list:
    prompt = prompts.technical_evaluation_prompt(
        interview_transcript, job_description, candidate_name,
        quality_flag, ai_questions, evaluation_categories,
    )

    try:
        with cost_context(purpose="technical_scoring"):
            response = openai_client.chat.completions.create(
            model=AZURE_OAI_DEPLOYMENT,
            messages=[
                {"role": "system", "content": prompts.technical_evaluation_system()},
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
