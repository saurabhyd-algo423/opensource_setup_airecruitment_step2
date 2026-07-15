"""
Semantic Endpoint route — add this to your Flask avatar app.

Env vars needed (Azure OpenAI):
    AZURE_OPENAI_ENDPOINT     e.g. https://your-resource.openai.azure.com
    AZURE_OPENAI_API_KEY      your Azure OpenAI key
    AZURE_OPENAI_DEPLOYMENT   your chat-completion deployment name (e.g. gpt-4o-mini)
    AZURE_OPENAI_API_VERSION  e.g. 2024-08-01-preview

This mirrors the existing /api/semanticVad and /api/analyzeCandidate
patterns already in your app — same blueprint, same session lookup style.
"""

import os
import json
import logging

import requests
from flask import Blueprint, request, jsonify

logger = logging.getLogger(__name__)

semantic_endpoint_bp = Blueprint("semantic_endpoint", __name__)

AZURE_OPENAI_ENDPOINT = os.environ["AZURE_OPENAI_ENDPOINT"].rstrip("/")
AZURE_OPENAI_API_KEY = os.environ["AZURE_OPENAI_API_KEY"]
AZURE_OPENAI_DEPLOYMENT = os.environ["AZURE_OPENAI_DEPLOYMENT"]
AZURE_OPENAI_API_VERSION = os.environ.get("AZURE_OPENAI_API_VERSION", "2024-08-01-preview")

_CHAT_URL = (
    f"{AZURE_OPENAI_ENDPOINT}/openai/deployments/{AZURE_OPENAI_DEPLOYMENT}"
    f"/chat/completions?api-version={AZURE_OPENAI_API_VERSION}"
)

_SYSTEM_PROMPT = """You analyze a candidate's in-progress spoken interview answer in real time.
You are given the interview question and the FULL running transcript of the candidate's
answer so far (which may be mid-sentence or include trailing filler words like "um", "so,").

Judge:
- thought_complete: has the current sentence/clause structurally finished?
- question_answered: has the candidate given enough substance to count as answering the question?
- continue_probability: 0-1, how likely the candidate intends to keep speaking after this pause
- completion_probability: 0-1, how likely this answer is fully complete and ready to move to the next question
- reason: one short sentence explaining the judgment

Calibration notes:
- Trailing filler words ("um", "so,", "and,") strongly suggest continue_probability should be HIGH.
- A trailing-off answer with a clear concluding clause suggests completion_probability should be HIGH.
- Short transcripts with no clear point yet should have LOW completion_probability and LOW question_answered.

Respond with ONLY a JSON object, no markdown fences, no preamble. Example:
{"thought_complete": false, "question_answered": true, "continue_probability": 0.82, "completion_probability": 0.25, "reason": "Trailing filler word suggests mid-thought pause."}
"""


def _call_azure_openai(question: str, transcript: str) -> dict:
    headers = {
        "Content-Type": "application/json",
        "api-key": AZURE_OPENAI_API_KEY,
    }
    payload = {
        "messages": [
            {"role": "system", "content": _SYSTEM_PROMPT},
            {
                "role": "user",
                "content": f'Question: "{question}"\nRunning transcript so far: "{transcript}"',
            },
        ],
        "max_tokens": 200,
        "temperature": 0,
        "response_format": {"type": "json_object"},  # forces valid JSON on supported deployments
    }

    resp = requests.post(_CHAT_URL, headers=headers, json=payload, timeout=4)
    resp.raise_for_status()
    data = resp.json()
    content = data["choices"][0]["message"]["content"]
    return json.loads(content)


_FALLBACK = {
    "thought_complete": False,
    "question_answered": False,
    "continue_probability": 0.6,
    "completion_probability": 0.3,
    "reason": "parse_error_or_azure_error_fallback",
}


@semantic_endpoint_bp.route("/api/semanticEndpoint", methods=["POST"])
def semantic_endpoint():
    body = request.get_json(silent=True) or {}
    session_id = body.get("session_id", "")
    question = (body.get("question") or "").strip()
    transcript = (body.get("transcript") or "").strip()

    if not transcript:
        # Nothing said yet — definitely not complete, definitely might continue.
        return jsonify(
            {
                "thought_complete": False,
                "question_answered": False,
                "continue_probability": 0.9,
                "completion_probability": 0.0,
                "reason": "empty_transcript",
            }
        )

    try:
        result = _call_azure_openai(question, transcript)
        # Defensive defaults in case the model omits a field
        result.setdefault("thought_complete", False)
        result.setdefault("question_answered", False)
        result.setdefault("continue_probability", 0.5)
        result.setdefault("completion_probability", 0.3)
        result.setdefault("reason", "")
        return jsonify(result)
    except Exception as exc:  # noqa: BLE001 — fail safe, never break the interview flow
        logger.warning("[SemanticEndpoint] session=%s error=%s", session_id, exc)
        return jsonify(_FALLBACK)