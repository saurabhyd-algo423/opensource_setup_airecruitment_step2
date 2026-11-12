"""Startup-time database/container provisioning."""
import os

from .client import (
    _SDK, COSMOS_ENDPOINT, COSMOS_KEY, COSMOS_DATABASE,
    COSMOS_USERS_CONTAINER, COSMOS_RESUME_CONTAINER,
    COSMOS_JD_CONTAINER, COSMOS_EVALUATIONS_CONTAINER,
)

if _SDK:
    from azure.cosmos import CosmosClient, PartitionKey


def initialize_cosmos_containers():
    """Create database and required containers if they do not exist.

    Safe to call at application startup. Requires the Azure Cosmos SDK to be
    installed and valid credentials in environment variables.
    """
    if not _SDK:
        print("[CosmosDB] azure-cosmos SDK not installed — skipping init.")
        return False

    try:
        client = CosmosClient(url=COSMOS_ENDPOINT, credential=COSMOS_KEY)
        db = client.create_database_if_not_exists(id=COSMOS_DATABASE)
        containers = [COSMOS_USERS_CONTAINER, COSMOS_RESUME_CONTAINER or "resumes",
                      COSMOS_JD_CONTAINER or "jobdescriptions", COSMOS_EVALUATIONS_CONTAINER or "evaluations"]
        for c in containers:
            if not c:
                continue
            try:
                db.create_container_if_not_exists(id=c, partition_key=PartitionKey(path="/id"))
                print(f"[CosmosDB] Ensured container exists: '{c}'")
            except Exception as e:
                print(f"[CosmosDB] Error ensuring container '{c}': {e}")
                raise
        # Cost events container — partitioned by session for per-session queries.
        try:
            cost_container = os.getenv("COSMOS_COST_CONTAINER", "llm_cost_events")
            db.create_container_if_not_exists(id=cost_container, partition_key=PartitionKey(path="/session_id"))
            print(f"[CosmosDB] Ensured container exists: '{cost_container}'")
        except Exception as e:
            print(f"[CosmosDB] Error ensuring cost container: {e}")
        return True
    except Exception as e:
        print(f"[CosmosDB] Failed to initialize database/containers: {e}")
        raise
