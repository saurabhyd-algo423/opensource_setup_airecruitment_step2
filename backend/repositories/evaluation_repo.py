"""
Cosmos DB access for the evaluation flow: reading the candidate's resume/JD
at evaluation time, and writing back the evaluation result + resume state.

Uses the single shared CosmosClient from cosmos_db_connector.get_cosmos_client()
instead of constructing its own — this used to be one of four separate
CosmosClient instances across the backend.
"""
import json
import logging
from typing import Any, Dict, Optional

from azure.cosmos import exceptions

from cosmos_db_connector import (
    get_cosmos_client,
    COSMOS_DATABASE,
    COSMOS_RESUME_CONTAINER,
    COSMOS_JD_CONTAINER,
    COSMOS_EVALUATIONS_CONTAINER,
)

logger = logging.getLogger(__name__)

_resume_container = None
_jd_container = None
_evaluations_container = None


def _containers():
    """Lazily build (and cache) the three containers this module needs,
    off the one shared CosmosClient."""
    global _resume_container, _jd_container, _evaluations_container
    if _resume_container is None:
        database = get_cosmos_client().get_database_client(COSMOS_DATABASE)
        _resume_container = database.get_container_client(COSMOS_RESUME_CONTAINER)
        _jd_container = database.get_container_client(COSMOS_JD_CONTAINER)
        _evaluations_container = database.get_container_client(COSMOS_EVALUATIONS_CONTAINER)
    return _resume_container, _jd_container, _evaluations_container


def get_resume(resume_id: str) -> Optional[Dict[str, Any]]:
    resume_container, _, _ = _containers()
    try:
        item = resume_container.read_item(item=resume_id, partition_key=resume_id)
        if isinstance(item.get("metadata"), str):
            item["metadata"] = json.loads(item["metadata"])
        return item
    except exceptions.CosmosResourceNotFoundError:
        return None
    except Exception as e:
        logger.error("Error getting resume %s: %s", resume_id, e)
        return None


def get_jd(jd_id: str) -> Optional[Dict[str, Any]]:
    _, jd_container, _ = _containers()
    try:
        item = jd_container.read_item(item=jd_id, partition_key=jd_id)
        if isinstance(item.get("metadata"), str):
            item["metadata"] = json.loads(item["metadata"])
        return item
    except exceptions.CosmosResourceNotFoundError:
        return None
    except Exception as e:
        logger.error("Error getting JD %s: %s", jd_id, e)
        return None


def save_evaluation(resume_id: str, evaluation: Dict[str, Any]) -> bool:
    """
    Write the evaluation document to the dedicated 'evaluations' Cosmos container.
    Document id = resume_id so it is easy to look up by candidate.
    The resume container is NOT touched here — evaluation data lives in evaluations only.
    """
    _, _, evaluations_container = _containers()
    try:
        doc = {"id": resume_id, **evaluation}
        evaluations_container.upsert_item(doc)
        logger.info("[CosmosDB] Evaluation saved to 'evaluations' container for '%s'", resume_id)
        return True
    except Exception as e:
        logger.error("Error saving evaluation for %s: %s", resume_id, e)
        return False


def update_resume_state(resume_id: str, new_state: str, interview_link: str = None) -> bool:
    resume_container, _, _ = _containers()
    try:
        resume = get_resume(resume_id)
        if not resume:
            return False
        # evaluation is stored in the 'evaluations' container — not in the resume doc
        doc = {
            "id": resume_id,
            "metadata": resume.get("metadata"),
            "state": new_state,
            "jd_id": resume.get("jd_id"),
        }
        doc["interview_link"] = (
            (interview_link if interview_link.strip() else None)
            if interview_link is not None
            else resume.get("interview_link")
        )
        resume_container.upsert_item(doc)
        return True
    except Exception as e:
        logger.error("Error updating state for %s: %s", resume_id, e)
        return False
