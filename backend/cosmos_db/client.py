"""
Transport layer: env vars, the lazy/cached CosmosClient (or REST fallback
when the azure-cosmos SDK isn't installed), and the low-level query/fetch/list
primitives every other module in this package builds on.
"""
import os
import re
from typing import Optional
from urllib.parse import urlparse
from dotenv import load_dotenv

try:
    from azure.cosmos import CosmosClient, PartitionKey
    from azure.core.exceptions import ServiceRequestError, HttpResponseError
    _SDK = True
except ImportError:
    _SDK = False
    import requests as _req
    import hashlib, hmac, base64, urllib.parse
    from datetime import datetime, timezone


# ══════════════════════════════════════════════════════════════════════════════
# READ .env VARIABLES
# ══════════════════════════════════════════════════════════════════════════════
load_dotenv()

COSMOS_ENDPOINT         = os.getenv("COSMOS_ENDPOINT")
COSMOS_KEY              = os.getenv("COSMOS_KEY")
COSMOS_DATABASE         = os.getenv("COSMOS_DATABASE_NAME")
COSMOS_USERS_CONTAINER  = os.getenv("COSMOS_CONTAINER",        "users")
COSMOS_RESUME_CONTAINER = os.getenv("COSMOS_RESUME_CONTAINER")
COSMOS_JD_CONTAINER     = os.getenv("COSMOS_JD_CONTAINER")
COSMOS_EVALUATIONS_CONTAINER = os.getenv("COSMOS_EVALUATIONS_CONTAINER", "evaluations")

# UUID pattern — matches anywhere inside a composite id string
_UUID_RE = re.compile(
    r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}",
    re.IGNORECASE
)


# ══════════════════════════════════════════════════════════════════════════════
# CONFIG VALIDATION
# ══════════════════════════════════════════════════════════════════════════════

def _check_config():
    """Raise EnvironmentError if any required .env key is empty."""
    missing = []
    if not COSMOS_ENDPOINT:  missing.append("COSMOS_ENDPOINT")
    if not COSMOS_KEY:       missing.append("COSMOS_KEY")
    if not COSMOS_DATABASE:  missing.append("COSMOS_DATABASE_NAME")
    if missing:
        raise EnvironmentError(
            f"Missing Cosmos DB credentials in .env:\n"
            + "\n".join(f"  - {k}" for k in missing)
            + "\n\n"
            "  HOW TO FIX:\n"
            "  1. portal.azure.com -> search 'Azure Cosmos DB'\n"
            "  2. Open your account -> left menu -> 'Keys'\n"
            "  3. Copy URI -> COSMOS_ENDPOINT\n"
            "  4. Copy PRIMARY KEY -> COSMOS_KEY\n"
            "  5. Add COSMOS_DATABASE_NAME = your database name\n"
            "  6. Restart Flask"
        )


def check_endpoint_format():
    """
    Warn if COSMOS_ENDPOINT looks like a placeholder.
    Returns (is_valid: bool, message: str).
    """
    ep = COSMOS_ENDPOINT
    if not ep:
        return False, "COSMOS_ENDPOINT is empty"
    if "<" in ep or ">" in ep:
        return False, f"COSMOS_ENDPOINT still has placeholder text: '{ep}'"
    if not ep.startswith("https://"):
        return False, f"COSMOS_ENDPOINT must start with https://  Got: '{ep}'"
    if not ep.rstrip("/").endswith(":443") and "documents.azure.com" not in ep:
        return False, f"COSMOS_ENDPOINT looks wrong: '{ep}'"
    return True, f"COSMOS_ENDPOINT looks valid: '{ep}'"


# ══════════════════════════════════════════════════════════════════════════════
# LAZY SDK CLIENT  (created once, reused)
# ══════════════════════════════════════════════════════════════════════════════

_client_cache: Optional["CosmosClient"] = None


def _cosmos_host() -> str:
    ep = (COSMOS_ENDPOINT or "").strip()
    if not ep:
        return ""
    try:
        return (urlparse(ep).hostname or "").strip()
    except Exception:
        return ""


def _bypass_dead_local_proxy_for_cosmos() -> None:
    """
    Many local environments inherit a broken proxy like 127.0.0.1:9.
    Cosmos DB should bypass that proxy entirely.
    """
    host = _cosmos_host()
    if not host:
        return

    dead_proxy_markers = ("127.0.0.1:9", "localhost:9")
    for key in ("HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY"):
        value = (os.environ.get(key) or "").strip()
        if any(marker in value for marker in dead_proxy_markers):
            os.environ.pop(key, None)

    existing_no_proxy = [
        item.strip() for item in (os.environ.get("NO_PROXY") or "").split(",") if item.strip()
    ]
    for item in (host, "documents.azure.com", ".documents.azure.com"):
        if item and item not in existing_no_proxy:
            existing_no_proxy.append(item)
    if existing_no_proxy:
        os.environ["NO_PROXY"] = ",".join(existing_no_proxy)


def _sdk_client() -> "CosmosClient":
    """
    Return a cached CosmosClient.
    Created on first call; reused on subsequent calls.
    Raises a clear ConnectionError if the endpoint is wrong.
    """
    global _client_cache
    if _client_cache is not None:
        return _client_cache

    _check_config()

    valid, msg = check_endpoint_format()
    if not valid:
        raise EnvironmentError(
            f"Invalid COSMOS_ENDPOINT - {msg}\n\n"
            "  HOW TO FIX:\n"
            "  1. portal.azure.com -> search 'Azure Cosmos DB'\n"
            "  2. Open your account -> 'Keys'\n"
            "  3. Copy URI exactly as shown -> paste as COSMOS_ENDPOINT in .env\n"
            "  4. It should look like: https://myaccount.documents.azure.com:443/\n"
            "  5. Restart Flask"
        )

    _bypass_dead_local_proxy_for_cosmos()
    print(f"[CosmosDB] Connecting to: {COSMOS_ENDPOINT}")
    try:
        client = CosmosClient(url=COSMOS_ENDPOINT, credential=COSMOS_KEY)
        # Warm up: verify the database exists
        client.get_database_client(COSMOS_DATABASE).read()
        print(f"[CosmosDB] [OK] Connected to database '{COSMOS_DATABASE}'")
        _client_cache = client
        return client
    except ServiceRequestError as e:
        host = COSMOS_ENDPOINT.replace("https://", "").split(":")[0]
        raise ConnectionError(
            f"Cannot reach Cosmos DB: '{COSMOS_ENDPOINT}'\n"
            f"  DNS resolution failed for host: '{host}'\n\n"
            f"  HOW TO FIX:\n"
            f"  1. portal.azure.com -> search 'Azure Cosmos DB'\n"
            f"  2. Open your Cosmos DB account -> left menu -> 'Keys'\n"
            f"  3. Copy the URI field exactly -> paste as COSMOS_ENDPOINT in .env\n"
            f"  4. The URI looks like: https://<accountname>.documents.azure.com:443/\n"
            f"  5. Your current .env has: COSMOS_ENDPOINT={COSMOS_ENDPOINT}\n"
            f"  6. Restart Flask after saving .env\n\n"
            f"  SDK error: {e}"
        ) from e
    except HttpResponseError as e:
        if e.status_code == 401:
            raise PermissionError(
                f"Cosmos DB 401 Unauthorized - COSMOS_KEY is wrong.\n"
                f"  1. portal.azure.com -> your Cosmos account -> 'Keys'\n"
                f"  2. Copy PRIMARY KEY -> paste as COSMOS_KEY in .env\n"
                f"  3. Restart Flask"
            ) from e
        if e.status_code == 404:
            raise KeyError(
                f"Cosmos DB database '{COSMOS_DATABASE}' not found.\n"
                f"  Check COSMOS_DATABASE_NAME in .env.\n"
                f"  Use Azure Portal -> Data Explorer to see your database name."
            ) from e
        raise RuntimeError(f"Cosmos DB error {e.status_code}: {e.message}") from e


def get_cosmos_client() -> "CosmosClient":
    """
    Public entry point to the single, cached CosmosClient shared across the
    whole backend. Other modules (e.g. repositories/evaluation_repo.py)
    should use this instead of constructing their own CosmosClient.
    """
    return _sdk_client()


def _sdk_query(container_name: str, sql: str) -> list:
    """Run any SQL query cross-partition. Returns list of documents."""
    container = (
        _sdk_client()
        .get_database_client(COSMOS_DATABASE)
        .get_container_client(container_name)
    )
    try:
        return list(container.query_items(
            query=sql,
            enable_cross_partition_query=True
        ))
    except HttpResponseError as e:
        if e.status_code == 401:
            raise PermissionError("Cosmos DB 401 - check COSMOS_KEY in .env") from e
        if e.status_code == 404:
            raise KeyError(
                f"Container '{container_name}' not found in database '{COSMOS_DATABASE}'.\n"
                f"  Check COSMOS_RESUME_CONTAINER / COSMOS_JD_CONTAINER in .env."
            ) from e
        raise RuntimeError(f"Cosmos DB error {e.status_code}: {e}") from e


def _sdk_fetch(container_name: str, doc_id: str) -> dict:
    """
    Fetch one document by its composite id.

    Tries two SQL queries:
      1. WHERE c.id = '<full composite id>'   AJAY_BONGANE_9eeff9c6-...
      2. WHERE c.id = '<uuid only>'           9eeff9c6-...  (fallback)
    """
    safe = doc_id.replace("'", "\\'")
    print(f"[CosmosDB] SELECT FROM '{container_name}' WHERE c.id = '{doc_id}'")

    rows = _sdk_query(container_name, f"SELECT * FROM c WHERE c.id = '{safe}'")
    if rows:
        print(f"[CosmosDB] [OK] Found  id='{rows[0].get('id', doc_id)}'")
        return rows[0]

    # Fallback: try UUID portion only
    m = _UUID_RE.search(doc_id)
    if m and m.group(0) != doc_id:
        uuid_only = m.group(0)
        safe_uuid = uuid_only.replace("'", "\\'")
        print(f"[CosmosDB] Not found. Trying UUID only: '{uuid_only}'")
        rows = _sdk_query(container_name, f"SELECT * FROM c WHERE c.id = '{safe_uuid}'")
        if rows:
            print(f"[CosmosDB] [OK] Found via UUID  id='{rows[0].get('id', uuid_only)}'")
            return rows[0]

    raise KeyError(
        f"Document not found in Cosmos container '{container_name}'.\n"
        f"  Searched id : '{doc_id}'\n\n"
        f"  TROUBLESHOOTING:\n"
        f"  - GET /api/debug/resumes  - lists all resume IDs in your DB\n"
        f"  - GET /api/debug/jds      - lists all JD IDs in your DB\n"
        f"  - Paste the exact id shown there into the interview setup form"
    )


def _sdk_list(container_name: str, limit: int) -> list:
    return _sdk_query(container_name, f"SELECT * FROM c OFFSET 0 LIMIT {limit}")


# ══════════════════════════════════════════════════════════════════════════════
# REST FALLBACK (when azure-cosmos SDK is not installed)
# ══════════════════════════════════════════════════════════════════════════════

def _rest_auth(verb: str, resource_type: str, resource_link: str, date_str: str) -> str:
    s2s = "\n".join([verb.lower(), resource_type.lower(), resource_link,
                     date_str.lower(), "", ""])
    sig = hmac.new(base64.b64decode(COSMOS_KEY),
                   s2s.encode(), hashlib.sha256).digest()
    return urllib.parse.quote(
        f"type=master&ver=1.0&sig={base64.b64encode(sig).decode()}"
    )


def _rest_query(container_name: str, sql: str) -> list:
    _check_config()
    rlink    = f"dbs/{COSMOS_DATABASE}/colls/{container_name}"
    url      = f"{COSMOS_ENDPOINT.rstrip('/')}/{rlink}/docs"
    date_str = datetime.now(timezone.utc).strftime("%a, %d %b %Y %H:%M:%S GMT")
    headers  = {
        "Authorization":                    _rest_auth("POST", "docs", rlink, date_str),
        "x-ms-date":                        date_str,
        "x-ms-version":                     "2018-12-31",
        "x-ms-documentdb-isquery":          "true",
        "x-ms-query-enable-crosspartition": "true",
        "Content-Type":                     "application/query+json",
    }
    try:
        r = _req.post(url, headers=headers,
                      json={"query": sql, "parameters": []}, timeout=15)
    except _req.exceptions.ConnectionError as e:
        raise ConnectionError(
            f"Cannot reach Cosmos DB: {COSMOS_ENDPOINT}\n"
            f"  Check COSMOS_ENDPOINT in .env.  Error: {e}"
        ) from e
    if r.status_code == 401:
        raise PermissionError("Cosmos DB 401 - check COSMOS_KEY in .env")
    if r.status_code != 200:
        raise RuntimeError(f"Cosmos REST {r.status_code}: {r.text[:300]}")
    return r.json().get("Documents", [])


def _rest_fetch(container_name: str, doc_id: str) -> dict:
    safe = doc_id.replace("'", "\\'")
    print(f"[CosmosDB-REST] SELECT FROM '{container_name}' WHERE c.id = '{doc_id}'")
    rows = _rest_query(container_name, f"SELECT * FROM c WHERE c.id = '{safe}'")
    if rows:
        return rows[0]
    m = _UUID_RE.search(doc_id)
    if m and m.group(0) != doc_id:
        uuid_only = m.group(0)
        rows = _rest_query(container_name, f"SELECT * FROM c WHERE c.id = '{uuid_only}'")
        if rows:
            return rows[0]
    raise KeyError(
        f"Document not found in '{container_name}'  id='{doc_id}'\n"
        f"  -> GET /api/debug/resumes or /api/debug/jds to see real IDs"
    )


def _rest_list(container_name: str, limit: int) -> list:
    return _rest_query(container_name, f"SELECT * FROM c OFFSET 0 LIMIT {limit}")


# ══════════════════════════════════════════════════════════════════════════════
# UNIFIED WRAPPERS
# ══════════════════════════════════════════════════════════════════════════════

def _fetch(container_name: str, doc_id: str) -> dict:
    return _sdk_fetch(container_name, doc_id) if _SDK else _rest_fetch(container_name, doc_id)

def _list(container_name: str, limit: int = 100) -> list:
    return _sdk_list(container_name, limit) if _SDK else _rest_list(container_name, limit)

def _query(container_name: str, sql: str) -> list:
    return _sdk_query(container_name, sql) if _SDK else _rest_query(container_name, sql)
