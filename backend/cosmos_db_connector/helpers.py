"""Id validation and safe JSON coercion helpers shared across this package."""
import json

from .client import _UUID_RE


def validate_id(raw: str, label: str = "ID") -> str:
    """
    Validate that `raw` contains a UUID somewhere (composite or pure UUID).
    Returns `raw` unchanged — the full string is the Cosmos document id.
    Raises ValueError with a clear message if no UUID is found.
    """
    raw = (raw or "").strip()
    if not raw:
        raise ValueError(f"{label} is empty.")
    if not _UUID_RE.search(raw):
        raise ValueError(
            f"Invalid {label}: '{raw}'\n"
            f"  It must contain a UUID  (xxxxxxxx-xxxx-xxxx-xxxx-xxxxxxxxxxxx)\n"
            f"  Examples:\n"
            f"    AJAY_BONGANE_9eeff9c6-720c-4e6e-ac29-f2f81e24f9ad\n"
            f"    Data_Scientist_007da85d-73a5-45d9-ad90-311769687924"
        )
    return raw


def _as_dict(value) -> dict:
    """
    Ensure `value` is a dict.

    Cosmos sometimes stores nested objects as JSON strings instead of
    embedded objects. This function handles both cases:
      - Already a dict  → returned as-is
      - A JSON string   → parsed and returned as dict
      - Anything else   → empty dict returned (safe default)

    Example issue this fixes:
      raw["metadata"] == '{"candidate_name": "John", "extracted_data": {...}}'
      instead of
      raw["metadata"] == {"candidate_name": "John", "extracted_data": {...}}
    """
    if isinstance(value, dict):
        return value
    if isinstance(value, str):
        value = value.strip()
        if value.startswith("{"):
            try:
                parsed = json.loads(value)
                if isinstance(parsed, dict):
                    return parsed
            except json.JSONDecodeError:
                pass
    return {}


def _as_list(value) -> list:
    """
    Ensure `value` is a list.
    Handles: already a list, JSON string containing a list, or anything else → [].
    """
    if isinstance(value, list):
        return value
    if isinstance(value, str):
        value = value.strip()
        if value.startswith("["):
            try:
                parsed = json.loads(value)
                if isinstance(parsed, list):
                    return parsed
            except json.JSONDecodeError:
                pass
    return []
