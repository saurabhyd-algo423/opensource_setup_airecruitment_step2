"""User reads."""
from .client import _fetch, _list, COSMOS_USERS_CONTAINER
from .helpers import validate_id


def fetch_user(user_id: str) -> dict:
    """Fetch a user document by id. Returns the raw Cosmos document."""
    doc_id = validate_id(user_id, "User ID")
    return _fetch(COSMOS_USERS_CONTAINER, doc_id)


def list_all_users(limit: int = 100) -> list:
    """List all users. Returns raw Cosmos documents."""
    return _list(COSMOS_USERS_CONTAINER, limit)
