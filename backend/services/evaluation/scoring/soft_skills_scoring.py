"""
LLM call that scores the candidate's soft skills from the interview transcript.

Reuses the single shared Azure OpenAI client from config.py — same
consolidation as technical_scoring.py.
"""
import json
import logging

from config import openai_client, AZURE_OAI_DEPLOYMENT
from services.cost_tracker import cost_context
from services.evaluation.settings import TEMPERATURE, MAX_TOKENS
from services.evaluation import prompts

logger = logging.getLogger(__name__)


def evaluate_soft_skills(interview_transcript: str, candidate_name: str, quality_flag: str = "") -> list:
    prompt = prompts.soft_skills_evaluation_prompt(interview_transcript, candidate_name, quality_flag)
    try:
        with cost_context(purpose="soft_skills_scoring"):
            response = openai_client.chat.completions.create(
            model=AZURE_OAI_DEPLOYMENT,
            messages=[
                {"role": "system", "content": prompts.soft_skills_evaluation_system()},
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
        logger.error("Soft skills evaluation error: %s", e)
        return [{"name": "Communication", "score": 50}, {"name": "Problem Solving", "score": 50}, {"name": "Leadership", "score": 50}, {"name": "Team Collaboration", "score": 50}, {"name": "Adaptability", "score": 50}]
