"""
LLM call that scores the candidate's soft skills from the interview transcript.

Reuses the single shared Azure OpenAI client from config.py — same
consolidation as technical_scoring.py.
"""
import json
import logging

from config import openai_client, AZURE_OAI_DEPLOYMENT
from services.evaluation.settings import TEMPERATURE, MAX_TOKENS

logger = logging.getLogger(__name__)


def evaluate_soft_skills(interview_transcript: str, candidate_name: str, quality_flag: str = "") -> list:
    quality_context = ""
    if quality_flag == "SHORT_INTERVIEW":
        quality_context = "\n⚠️ NOTE: This is a SHORT interview (< 15 minutes). Score conservatively. Cap most scores at 50-60 range unless exceptional soft skills demonstrated."
    elif quality_flag == "LOW_ENGAGEMENT":
        quality_context = "\n⚠️ NOTE: Candidate had LOW meaningful responses. Score conservatively in the 10-40 range unless exceptional soft skills demonstrated."

    prompt = f"""You are an expert in evaluating soft skills and communication. Evaluate candidate {candidate_name}.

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
    try:
        response = openai_client.chat.completions.create(
            model=AZURE_OAI_DEPLOYMENT,
            messages=[
                {"role": "system", "content": "Return strictly valid JSON."},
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
