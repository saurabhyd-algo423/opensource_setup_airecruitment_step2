"""Health-check / debug introspection for a Cosmos container."""
from typing import Optional

from .client import (
    _fetch, _list, _SDK, COSMOS_DATABASE, COSMOS_ENDPOINT, check_endpoint_format,
)
from .helpers import validate_id, _as_dict


def diagnose_cosmos(container_name: str, search_id: Optional[str] = None) -> dict:
    """
    Health check for a Cosmos container.
    Returns sample ids and optionally tests a specific document lookup.
    """
    valid_ep, ep_msg = check_endpoint_format()
    report: dict = {
        "container":         container_name,
        "database":          COSMOS_DATABASE,
        "endpoint":          COSMOS_ENDPOINT,
        "endpoint_valid":    valid_ep,
        "endpoint_message":  ep_msg,
        "sdk_available":     _SDK,
        "sample_docs":       [],
        "id_search_result":  None,
        "errors":            [],
    }

    try:
        for d in _list(container_name, 5):
            report["sample_docs"].append({
                "id":    d.get("id", "-"),
                "label": (_as_dict(d.get("metadata", {})).get("candidate_name")
                          or _as_dict(d.get("metadata", {})).get("title") or "-"),
            })
    except Exception as exc:
        report["errors"].append(str(exc))

    if search_id:
        try:
            doc_id = validate_id(search_id, "search_id")
            doc    = _fetch(container_name, doc_id)
            report["id_search_result"] = {
                "found":       True,
                "document_id": doc.get("id", ""),
                "top_fields":  [k for k in doc if not k.startswith("_")][:8],
            }
        except (ValueError, KeyError, EnvironmentError, ConnectionError) as exc:
            report["id_search_result"] = {"found": False, "reason": str(exc)}
        except Exception as exc:
            report["id_search_result"] = {"found": False, "error": str(exc)}

    return report
