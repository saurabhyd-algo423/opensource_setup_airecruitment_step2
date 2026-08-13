"""Shared pytest fixtures.

Makes the `backend/` package importable and sets dummy Azure credentials so
config.py / cosmos_db_connector.py can be imported without real .env values.
No test in this suite makes a real network call to Azure.
"""

import os
import sys
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parent.parent / "backend"

sys.path.insert(0, str(BACKEND_DIR))

# Must be set before any backend module is imported — config.py and
# cosmos_db_connector.py read these at import time (constructing clients
# lazily, but reading env vars eagerly).
os.environ.setdefault("AZURE_OPENAI_CHAT_ENDPOINT", "https://example.invalid/")
os.environ.setdefault("AZURE_OPENAI_CHAT_KEY", "test-key")
os.environ.setdefault("AZURE_OPENAI_CHAT_DEPLOYMENT", "test-deployment")
os.environ.setdefault("COSMOS_ENDPOINT", "https://example.invalid:443/")
os.environ.setdefault("COSMOS_KEY", "test-key")
os.environ.setdefault("COSMOS_DATABASE_NAME", "test-db")
os.environ.setdefault("FLASK_SECRET_KEY", "test-secret")
