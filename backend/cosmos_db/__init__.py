"""cosmos_db_connector — Azure Cosmos DB connector.

Reads/writes users, resumes, job descriptions, and evaluations, with helper
functions for diagnostics and debugging. This package re-exports the same
public API as the previous single-file module so existing imports keep working.
"""

from .client import (
    _SDK,
    COSMOS_ENDPOINT, COSMOS_KEY, COSMOS_DATABASE,
    COSMOS_USERS_CONTAINER, COSMOS_RESUME_CONTAINER,
    COSMOS_JD_CONTAINER, COSMOS_EVALUATIONS_CONTAINER,
    _check_config,
    check_endpoint_format,
    get_cosmos_client,
)
from .helpers import validate_id
from .resumes import fetch_resume, list_all_resumes
from .jobs import fetch_jd, list_all_jds
from .users import fetch_user, list_all_users
from .combined import (
    fetch_resume_with_best_jd,
    fetch_resume_and_jd,
    fetch_resume_with_linked_jd,
)
from .diagnostics import diagnose_cosmos
from .containers import initialize_cosmos_containers
from .evaluations import save_evaluation, update_resume_state

__all__ = [
    "_SDK",
    "COSMOS_ENDPOINT", "COSMOS_KEY", "COSMOS_DATABASE",
    "COSMOS_USERS_CONTAINER", "COSMOS_RESUME_CONTAINER",
    "COSMOS_JD_CONTAINER", "COSMOS_EVALUATIONS_CONTAINER",
    "_check_config",
    "check_endpoint_format",
    "get_cosmos_client",
    "validate_id",
    "fetch_resume", "list_all_resumes",
    "fetch_jd", "list_all_jds",
    "fetch_user", "list_all_users",
    "fetch_resume_with_best_jd",
    "fetch_resume_and_jd",
    "fetch_resume_with_linked_jd",
    "diagnose_cosmos",
    "initialize_cosmos_containers",
    "save_evaluation",
    "update_resume_state",
]
