"""
notification_service.py
========================
Saves interview completion notifications to Cosmos DB so the HR portal
can poll and display them as in-app bell notifications.
"""

import os
import uuid
from datetime import datetime, timedelta, timezone
from dotenv import load_dotenv
from azure.cosmos import CosmosClient

load_dotenv(override=True)

COSMOS_ENDPOINT     = os.getenv("COSMOS_ENDPOINT")
COSMOS_KEY          = os.getenv("COSMOS_KEY")
COSMOS_DATABASE     = os.getenv("COSMOS_DATABASE_NAME")
NOTIFICATIONS_CONTAINER = "notifications"   # We'll create this container

# Lazy client — only connects when first called
_client = None
_container = None

def _get_container():
    global _client, _container
    if _container is None:
        _client = CosmosClient(COSMOS_ENDPOINT, credential=COSMOS_KEY)
        db = _client.get_database_client(COSMOS_DATABASE)
        # Create container if it doesn't exist (partition key = /type)
        try:
            db.create_container_if_not_exists(
                id=NOTIFICATIONS_CONTAINER,
                partition_key={"paths": ["/type"], "kind": "Hash"},
                default_ttl=259200  # 72 hours retention
            )
        except Exception:
            pass
        _container = db.get_container_client(NOTIFICATIONS_CONTAINER)
    return _container


def save_notification(evaluation_dict: dict) -> bool:
    """
    Saves a notification document to Cosmos DB when an interview evaluation completes.
    The HR portal reads from this container to display the bell notifications.
    """
    try:
        eval_data = evaluation_dict.get("evaluation", {})
        candidate = eval_data.get("candidateData", {})

        name         = candidate.get("name", "Unknown Candidate")
        resume_id    = candidate.get("id", "")
        role         = candidate.get("jobRole", "Unknown Role")
        overall_score = eval_data.get("overall_score", 0)
        pdf_url      = eval_data.get("pdf_blob_url", "")

        if overall_score >= 85:   rating = "Strong Hire"
        elif overall_score >= 70: rating = "Hire"
        elif overall_score >= 45: rating = "Consider with Reservations"
        else:                     rating = "Do Not Hire"

        expires_at = datetime.now(timezone.utc) + timedelta(hours=72)
        doc = {
            "id":          resume_id or str(uuid.uuid4()),
            "type":        "interview_completed",
            "resume_id":   resume_id,
            "candidate":   name,
            "role":        role,
            "score":       round(overall_score, 1),
            "rating":      rating,
            "pdf_url":     pdf_url,
            "read":        False,
            "created_at":  datetime.now(timezone.utc).isoformat(),
            "expires_at":  expires_at.isoformat(),
            "ttl":         259200,
        }

        _get_container().upsert_item(doc)
        print(f"[Notification] Saved to Cosmos DB for {name} ({role})")
        return True

    except Exception as e:
        print(f"[Notification] Failed to save notification: {e}")
        return False


def get_notifications(unread_only: bool = False) -> list:
    """Fetch all (or unread-only) notifications, newest first."""
    try:
        query = "SELECT * FROM c WHERE c.type = 'interview_completed'"
        if unread_only:
            query += " AND c.read = false"
        query += " ORDER BY c.created_at DESC"

        items = list(_get_container().query_items(
            query=query,
            enable_cross_partition_query=True
        ))
        return items
    except Exception as e:
        print(f"[Notification] Failed to fetch notifications: {e}")
        return []


def mark_notifications_read(notification_ids: list) -> bool:
    """Mark a list of notification IDs as read."""
    try:
        container = _get_container()
        for nid in notification_ids:
            try:
                item = container.read_item(item=nid, partition_key="interview_completed")
                item["read"] = True
                container.upsert_item(item)
            except Exception:
                pass
        return True
    except Exception as e:
        print(f"[Notification] Failed to mark read: {e}")
        return False
