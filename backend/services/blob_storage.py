"""
Azure Blob Storage helpers for interview assets and evaluation PDFs.
"""

import json
import os
import base64
import datetime
import threading
from pathlib import Path

from dotenv import load_dotenv
from azure.storage.blob import BlobBlock, generate_blob_sas, BlobSasPermissions

try:
    from azure.storage.blob import BlobServiceClient
    _BLOB_AVAILABLE = True
except ImportError:
    _BLOB_AVAILABLE = False
    print("[BlobStorage] azure-storage-blob not installed. Run: pip install azure-storage-blob")

# Load the backend-specific .env reliably, regardless of the process working directory.
BACKEND_ENV_FILE = Path(__file__).resolve().parents[1] / ".env"
load_dotenv(dotenv_path=BACKEND_ENV_FILE)

BLOB_CONNECTION_STRING = os.getenv("AZURE_BLOB_CONNECTION_STRING")
BLOB_ACCOUNT_NAME = os.getenv("AZURE_BLOB_ACCOUNT_NAME")
BLOB_ACCOUNT_KEY = os.getenv("AZURE_BLOB_ACCOUNT_KEY")
BLOB_CONTAINER_NAME = os.getenv("AZURE_INTERVIEW_CONTAINER", "algo-interview-files")
EVALUATIONS_CONTAINER = os.getenv("AZURE_BLOB_EVALUATIONS_CONTAINER", "algo-evaluations")
_ENSURED_CONTAINERS = set()
_ENSURE_CONTAINER_LOCK = threading.Lock()


def get_recording_sas_token(resume_id: str, recording_id: str, expiry_minutes: int = 60) -> dict:
    """
    Generate a SAS token for direct browser upload to a specific recording blob.
    
    The token allows write (create/block blob) permissions on a specific blob path.
    Frontend can use this to upload directly to Azure Blob Storage without proxying through backend.
    
    Args:
        resume_id: Candidate's resume ID (used as folder prefix)
        recording_id: Unique recording identifier (timestamp format: YYYYMMDD_HHMMSS)
        expiry_minutes: Token validity in minutes (default 60)
    
    Returns:
        Dict with sas_token, blob_url, blob_name, container_name
    """
    account_name = BLOB_ACCOUNT_NAME
    account_key = BLOB_ACCOUNT_KEY
    if (not account_name or not account_key) and BLOB_CONNECTION_STRING:
        # Parse AccountName / AccountKey out of the connection string.
        for part in BLOB_CONNECTION_STRING.split(";"):
            part = part.strip()
            if part.lower().startswith("accountname="):
                account_name = part.split("=", 1)[1]
            elif part.lower().startswith("accountkey="):
                account_key = part.split("=", 1)[1]
    if not account_name or not account_key:
        raise EnvironmentError(
            "Azure Blob Storage credentials not found — set AZURE_BLOB_CONNECTION_STRING "
            "(with AccountName/AccountKey) or AZURE_BLOB_ACCOUNT_NAME + AZURE_BLOB_ACCOUNT_KEY."
        )
    
    safe_id = _safe_blob_name(resume_id)
    blob_name = f"{safe_id}/recording_{recording_id}.webm"
    
    # Generate SAS token with write permissions (create, write, add blocks)
    sas_token = generate_blob_sas(
        account_name=account_name,
        container_name=BLOB_CONTAINER_NAME,
        blob_name=blob_name,
        account_key=account_key,
        permission=BlobSasPermissions(
            create=True,
            write=True,
            add=True,
            list=False,
            read=False,
            delete=False
        ),
        expiry=datetime.datetime.utcnow() + datetime.timedelta(minutes=expiry_minutes),
        start=datetime.datetime.utcnow() - datetime.timedelta(minutes=5),  # Allow 5 min clock skew
    )
    
    blob_url = f"https://{account_name}.blob.core.windows.net/{BLOB_CONTAINER_NAME}/{blob_name}"
    
    return {
        "sas_token": sas_token,
        "blob_url": blob_url,
        "blob_name": blob_name,
        "container_name": BLOB_CONTAINER_NAME,
        "account_name": account_name,
        "expiry_minutes": expiry_minutes
    }


def _get_blob_service_client():
    """Build a BlobServiceClient from the configured connection credentials."""
    if not _BLOB_AVAILABLE:
        raise ImportError("azure-storage-blob is not installed. Run: pip install azure-storage-blob")
    if BLOB_CONNECTION_STRING:
        return BlobServiceClient.from_connection_string(BLOB_CONNECTION_STRING)
    if BLOB_ACCOUNT_NAME and BLOB_ACCOUNT_KEY:
        account_url = f"https://{BLOB_ACCOUNT_NAME}.blob.core.windows.net"
        from azure.storage.blob import BlobServiceClient as _BSC
        from azure.core.credentials import AzureNamedKeyCredential
        credential = AzureNamedKeyCredential(BLOB_ACCOUNT_NAME, BLOB_ACCOUNT_KEY)
        return _BSC(account_url=account_url, credential=credential)
    raise EnvironmentError(
        "Azure Blob Storage is not configured. Set AZURE_BLOB_CONNECTION_STRING "
        "or both AZURE_BLOB_ACCOUNT_NAME and AZURE_BLOB_ACCOUNT_KEY in backend/.env."
    )


def _ensure_container(client, container_name):
    """Create a named container if it does not exist (idempotent)."""
    if not container_name:
        return
    with _ENSURE_CONTAINER_LOCK:
        if container_name in _ENSURED_CONTAINERS:
            return
        try:
            client.get_container_client(container_name).create_container()
            print(f"[BlobStorage] Created container '{container_name}'")
        except Exception as e:
            if "ContainerAlreadyExists" not in str(e) and "409" not in str(e):
                raise
        _ENSURED_CONTAINERS.add(container_name)


def init_blob_containers():
    """Ensure configured interview and evaluation blob containers exist."""
    try:
        client = _get_blob_service_client()
    except Exception as e:
        print(f"[BlobStorage] Skipping container init - client not available: {e}")
        return False

    for name in dict.fromkeys((BLOB_CONTAINER_NAME, EVALUATIONS_CONTAINER)):
        if not name:
            continue
        try:
            client.get_container_client(name).create_container()
            print(f"[BlobStorage] Ensured container exists: '{name}' (created)")
        except Exception as e:
            if "ContainerAlreadyExists" in str(e) or "409" in str(e):
                print(f"[BlobStorage] Ensured container exists: '{name}' (already exists)")
            else:
                print(f"[BlobStorage] Error ensuring container '{name}': {e}")
                raise
        _ENSURED_CONTAINERS.add(name)
    return True


def _safe_blob_name(name: str) -> str:
    """Strip characters invalid in blob names or folder prefixes."""
    import re
    return re.sub(r"[^A-Za-z0-9_\-.]", "_", name)


def check_candidate_folder_exists(resume_id: str) -> bool:
    """Check whether a candidate has any blobs in the interview container."""
    try:
        client = _get_blob_service_client()
        container = client.get_container_client(BLOB_CONTAINER_NAME)
        prefix = f"{_safe_blob_name(resume_id)}/"
        exists = next(iter(container.list_blobs(name_starts_with=prefix)), None) is not None
        print(f"[BlobStorage] Folder check '{prefix}' -> exists={exists}")
        return exists
    except Exception as e:
        print(f"[BlobStorage] check_candidate_folder_exists error: {e}")
        return False


def delete_candidate_folder(resume_id: str, preserve_blob_names=None) -> dict:
    """Delete candidate interview blobs, except explicitly preserved blobs."""
    client = _get_blob_service_client()
    container = client.get_container_client(BLOB_CONTAINER_NAME)
    prefix = f"{_safe_blob_name(resume_id)}/"
    try:
        blobs = list(container.list_blobs(name_starts_with=prefix))
    except Exception as e:
        print(f"[BlobStorage] delete_candidate_folder: list failed - {e}")
        return {"deleted": 0, "folder": prefix, "blobs": []}

    preserved = set(preserve_blob_names or [])
    deleted_names = []
    for blob in blobs:
        if blob.name in preserved:
            continue
        try:
            container.delete_blob(blob.name)
            deleted_names.append(blob.name)
            print(f"[BlobStorage] Deleted {blob.name}")
        except Exception as e:
            print(f"[BlobStorage] Could not delete {blob.name}: {e}")
    print(f"[BlobStorage] Folder '{prefix}' cleared - {len(deleted_names)} blob(s) removed")
    return {"deleted": len(deleted_names), "folder": prefix, "blobs": deleted_names}


def upload_transcription(resume_id: str, transcription_data: dict,
                         fixed_blob_name: str = None) -> dict:
    """Upload interview transcription JSON to the configured interview container."""
    client = _get_blob_service_client()
    _ensure_container(client, BLOB_CONTAINER_NAME)
    safe_id = _safe_blob_name(resume_id)
    ts = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
    blob_name = fixed_blob_name or f"{safe_id}/transcription_{ts}.json"
    data_bytes = json.dumps(transcription_data, indent=2, ensure_ascii=False).encode("utf-8")
    blob_client = client.get_blob_client(container=BLOB_CONTAINER_NAME, blob=blob_name)
    blob_client.upload_blob(data_bytes, overwrite=True, content_settings=_json_content_settings())
    print(f"[BlobStorage] Transcription uploaded -> {blob_client.url}")
    return {"blob_name": blob_name, "blob_url": blob_client.url, "container": BLOB_CONTAINER_NAME}


def get_latest_transcription_blob(resume_id):
    """Download the most recent JSON transcript for a candidate."""
    try:
        client = _get_blob_service_client()
        container = client.get_container_client(BLOB_CONTAINER_NAME)
        prefix = f"{_safe_blob_name(resume_id)}/"
        json_blobs = [b for b in container.list_blobs(name_starts_with=prefix) if b.name.endswith(".json")]
        if not json_blobs:
            return None
        latest = sorted(json_blobs, key=lambda b: b.name, reverse=True)[0]
        return json.loads(container.get_blob_client(latest.name).download_blob().readall())
    except Exception as e:
        print(f"Blob Fetch Error: {e}")
        return None


def _media_content_settings(content_type: str):
    from azure.storage.blob import ContentSettings
    return ContentSettings(content_type=content_type)


def _ext_for_mime(content_type: str) -> str:
    mapping = {
        "video/webm": ".webm", "audio/webm": ".webm",
        "video/mp4": ".mp4", "audio/mp4": ".mp4",
        "audio/ogg": ".ogg", "audio/wav": ".wav",
    }
    return mapping.get(content_type.lower().split(";")[0].strip(), ".bin")


def upload_recording(resume_id: str, recording_bytes: bytes,
                     content_type: str = "video/webm",
                     timestamp: str = None) -> dict:
    """Upload recording bytes to the configured interview container."""
    client = _get_blob_service_client()
    _ensure_container(client, BLOB_CONTAINER_NAME)
    ts = timestamp or datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
    blob_name = f"{_safe_blob_name(resume_id)}/recording_{ts}{_ext_for_mime(content_type)}"
    blob_client = client.get_blob_client(container=BLOB_CONTAINER_NAME, blob=blob_name)
    block_list = []
    for index in range(0, len(recording_bytes), 4 * 1024 * 1024):
        chunk_num = index // (4 * 1024 * 1024)
        block_id = base64.b64encode(f"{chunk_num:06d}".encode()).decode()
        blob_client.stage_block(block_id, recording_bytes[index:index + 4 * 1024 * 1024], timeout=120)
        block_list.append(BlobBlock(block_id=block_id))
    blob_client.commit_block_list(block_list, content_settings=_media_content_settings(content_type))
    print(f"[BlobStorage] Recording uploaded ({len(recording_bytes):,} bytes) -> {blob_client.url}")
    return {"blob_name": blob_name, "blob_url": blob_client.url, "container": BLOB_CONTAINER_NAME}


def stage_recording_block(resume_id: str, recording_id: str, block_index: int,
                          recording_bytes: bytes, content_type: str = "video/webm") -> dict:
    """Stage one ordered recording block without buffering the full video."""
    client = _get_blob_service_client()
    _ensure_container(client, BLOB_CONTAINER_NAME)
    blob_name = f"{_safe_blob_name(resume_id)}/recording_{recording_id}.webm"
    block_id = base64.b64encode(f"{block_index:08d}".encode()).decode()
    client.get_blob_client(container=BLOB_CONTAINER_NAME, blob=blob_name).stage_block(
        block_id, recording_bytes, timeout=120
    )
    return {"blob_name": blob_name, "block_id": block_id, "content_type": content_type}


def commit_recording_blocks(resume_id: str, recording_id: str, block_count: int,
                            content_type: str = "video/webm") -> dict:
    """Commit previously staged ordered blocks as a playable recording blob.

    Block IDs are discovered from the blob's staged block list rather than
    regenerated. This matters because the browser stages blocks via SAS with
    base64 wire IDs (`MDAwMDAwMDA=`); the SDK re-encodes whatever ID it is
    given, so passing pre-encoded IDs here produced a *different* wire ID
    (double-encoded) and Azure rejected the commit with InvalidBlobOrBlock.
    Passing the raw IDs returned by get_block_list reproduces the exact IDs
    the browser staged. Also clamps the count to what was actually staged,
    so a trailing in-flight/failed block can no longer break the commit.
    """
    if block_count < 1:
        raise ValueError("A recording must contain at least one uploaded block")
    client = _get_blob_service_client()
    _ensure_container(client, BLOB_CONTAINER_NAME)
    blob_name = f"{_safe_blob_name(resume_id)}/recording_{recording_id}.webm"
    blob_client = client.get_blob_client(container=BLOB_CONTAINER_NAME, blob=blob_name)

    # Discover the staged block IDs in the exact form the SDK expects.
    try:
        committed_blocks, uncommitted_blocks = blob_client.get_block_list("all")
        staged_ids = {blk.id for blk in committed_blocks} | {blk.id for blk in uncommitted_blocks}
        ordered_ids = sorted(staged_ids)
    except Exception:
        # Blob has no staged blocks yet — fall back to the generated form
        # (used when the backend itself staged the blocks via stage_recording_block).
        ordered_ids = [base64.b64encode(f"{i:08d}".encode()).decode() for i in range(block_count)]

    count = min(block_count, len(ordered_ids))
    if count < 1:
        raise ValueError("No staged blocks found for this recording")
    if count < block_count:
        print(f"[BlobStorage] Commit clamped: requested {block_count} blocks, "
              f"{count} actually staged — committing {count} (trailing blocks dropped)")

    block_list = [BlobBlock(block_id=bid) for bid in ordered_ids[:count]]
    blob_client.commit_block_list(block_list, content_settings=_media_content_settings(content_type))
    print(f"[BlobStorage] Recording committed ({count} blocks) -> {blob_client.url}")
    return {"blob_name": blob_name, "blob_url": blob_client.url, "container": BLOB_CONTAINER_NAME}


def upload_pdf(resume_id: str, pdf_path: str, timestamp: str = None) -> dict:
    """Upload an evaluation PDF to the configured evaluations blob container."""
    target_container = EVALUATIONS_CONTAINER or BLOB_CONTAINER_NAME
    client = _get_blob_service_client()
    _ensure_container(client, target_container)
    ts = timestamp or datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
    blob_name = f"{_safe_blob_name(resume_id)}/evaluation_{ts}.pdf"
    with open(pdf_path, "rb") as f:
        pdf_bytes = f.read()
    from azure.storage.blob import ContentSettings
    blob_client = client.get_blob_client(container=target_container, blob=blob_name)
    blob_client.upload_blob(
        pdf_bytes,
        overwrite=True,
        content_settings=ContentSettings(content_type="application/pdf"),
    )
    print(f"[BlobStorage] Evaluation PDF uploaded to '{target_container}' "
          f"({len(pdf_bytes):,} bytes) -> {blob_client.url}")
    return {"blob_name": blob_name, "blob_url": blob_client.url, "container": target_container}


def _json_content_settings():
    from azure.storage.blob import ContentSettings
    return ContentSettings(content_type="application/json")


def blob_storage_configured() -> bool:
    """Return whether Blob Storage credentials are configured."""
    return bool(BLOB_CONNECTION_STRING or (BLOB_ACCOUNT_NAME and BLOB_ACCOUNT_KEY))
