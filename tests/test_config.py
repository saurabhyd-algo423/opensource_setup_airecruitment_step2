"""Sanity checks for config.py — every constant the rest of the app
depends on actually exists and has the right type."""

import config


def test_shared_openai_client_exists():
    # Note: config.py calls load_dotenv(override=True) — if a real backend/.env
    # is present locally, its values win over the dummies conftest.py sets.
    # In CI (no .env file) this falls back to the conftest dummy exactly.
    assert config.openai_client is not None
    assert isinstance(config.AZURE_OAI_DEPLOYMENT, str) and config.AZURE_OAI_DEPLOYMENT


def test_shared_session_state_exists():
    assert isinstance(config.interview_sessions, dict)
    assert hasattr(config.sessions_lock, "acquire")
    assert isinstance(config.clients, dict)
    assert hasattr(config.clients_lock, "acquire")


def test_flask_secret_has_no_insecure_default_when_env_set():
    # conftest.py sets FLASK_SECRET_KEY explicitly — confirm it's honored,
    # not silently replaced by the "dev-secret-change-me" fallback.
    assert config.FLASK_SECRET == "test-secret"


def test_cosmos_container_defaults():
    assert config.COSMOS_USERS_CONTAINER == "users"
    assert config.COSMOS_RESUME_CONTAINER == "resumes"
    assert config.COSMOS_JD_CONTAINER == "jobdescriptions"
