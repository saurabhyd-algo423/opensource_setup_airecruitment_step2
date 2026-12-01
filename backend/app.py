"""
app.py  —  Entry point for the NDIL AI Interviewer backend
===========================================================

Responsibilities of this file (and ONLY this file):
  1. Create the Flask application instance
  2. Point Flask at the frontend template and static folders
  3. Register all route Blueprints
  4. Print startup diagnostics
  5. Run the dev server when executed directly

Everything else lives in dedicated modules:
  config.py            — env vars, shared state, openai_client
  speech_service.py    — Azure Speech / ICE token helpers
  services/interview_session/ — live interview session service (package)
  routes_avatar.py     — Blueprint: /, /api/config, /api/getSpeechToken, etc.
  routes_interview.py  — Blueprint: /api/startInterview, /api/userResponse, etc.
  routes_debug.py      — Blueprint: /api/debug/*, /api/healthcheck
  blob_storage.py      — Azure Blob Storage helpers  (unchanged)
  cosmos_db_connector.py — Cosmos DB connector       (unchanged)
  services/evaluation/ — Post-interview AI evaluation (orchestrator, scoring, PDF report)
  repositories/        — Cosmos DB access for the evaluation flow

Run:
    cd backend
    python app.py
"""

import eventlet
eventlet.monkey_patch()

import logging
import os

from flask import Flask, request

# ── Logging: one root configuration for the whole app. Without this, the
# logger.info()/warning()/error() calls in services/evaluation/* and
# repositories/* have no handler and are silently dropped. ───────────────────
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)

# ── Config must be imported first (triggers load_dotenv) ─────────────────────
from config import (
    FLASK_SECRET,
    SPEECH_KEY, SPEECH_REGION, STT_PROVIDER, TTS_PROVIDER,
    INWORLD_API_KEY, INWORLD_TTS_VOICE_ID,
    AZURE_OAI_KEY, AZURE_OAI_ENDPOINT,
    COSMOS_ENDPOINT, COSMOS_DATABASE,
    COSMOS_USERS_CONTAINER, COSMOS_RESUME_CONTAINER, COSMOS_JD_CONTAINER,
)
from cosmos_db import check_endpoint_format

# ── Services / SocketIO ────────────────────────────────────────────────────────
from services.vad_service import socketio, init_vad_namespace
from services.inworld_stt import init_inworld_stt_namespace

# ── Blueprints ────────────────────────────────────────────────────────────────
from routes.avatar    import avatar_bp
from routes.interview import interview_bp
from routes.debug     import debug_bp
from routes.cost      import cost_bp


# ══════════════════════════════════════════════════════════════════════════════
# FLASK APPLICATION FACTORY
# ══════════════════════════════════════════════════════════════════════════════

def create_app() -> Flask:
    """
    Create and configure the Flask application.
    Frontend assets are served directly from the sibling `frontend/` folder
    so no separate static-file server is needed during development.
    """
    _base = os.path.dirname(__file__)   # → .../project/backend

    template_candidates = [
        os.path.join(_base, "..", "frontend", "static", "dist"),
        os.path.join(_base, "..", "frontend", "templates"),
        os.path.join(_base, "..", "frontend", "app", "dist"),
        os.path.join(_base, "..", "frontend", "app"),
    ]
    template_folder = next((d for d in template_candidates if os.path.isdir(d)), template_candidates[0])

    app = Flask(
        __name__,
        template_folder=template_folder,
        static_folder=os.path.join(_base,   "..", "frontend", "static"),
    )
    app.secret_key = FLASK_SECRET

    # ── Register blueprints ───────────────────────────────────────────────────
    app.register_blueprint(avatar_bp)      # /, /api/config, /api/getSpeechToken …
    app.register_blueprint(interview_bp)   # /api/startInterview, /api/userResponse …
    app.register_blueprint(debug_bp)       # /api/debug/*, /api/healthcheck
    app.register_blueprint(cost_bp)        # /api/costDashboard — live LLM cost


    # ── Initialize SocketIO & VAD namespace ──────────────────────────────────
    socketio.init_app(app, cors_allowed_origins="*")
    init_vad_namespace(socketio)
    init_inworld_stt_namespace()

    @app.after_request
    def _add_cors_headers(response):
        origin = request.headers.get("Origin")
        allowed_origin = os.getenv("CORS_ALLOW_ORIGIN")

        if allowed_origin:
            response.headers["Access-Control-Allow-Origin"] = allowed_origin
        elif origin:
            response.headers["Access-Control-Allow-Origin"] = origin
        else:
            response.headers["Access-Control-Allow-Origin"] = "*"

        response.headers["Access-Control-Allow-Headers"] = "Content-Type,Authorization"
        response.headers["Access-Control-Allow-Methods"] = "GET,POST,OPTIONS"
        return response

    return app


# ══════════════════════════════════════════════════════════════════════════════
# STARTUP DIAGNOSTICS  (printed only when running directly)
# ══════════════════════════════════════════════════════════════════════════════

def _print_startup_diagnostics() -> None:
    ep_valid, ep_msg = check_endpoint_format()
    w = 68
    print("\n" + "=" * w)
    print("  STARTUP DIAGNOSTICS")
    print("=" * w)
    print(f"  STT_PROVIDER        : {STT_PROVIDER}")
    print(f"  TTS_PROVIDER        : {TTS_PROVIDER}")
    if STT_PROVIDER == "inworld" or TTS_PROVIDER == "inworld":
        print(f"  INWORLD_API_KEY     : {'SET ✓' if INWORLD_API_KEY else 'MISSING ✗ ← add to .env'}")
    if TTS_PROVIDER == "inworld":
        print(f"  INWORLD_TTS_VOICE_ID: {'SET ✓' if INWORLD_TTS_VOICE_ID else 'MISSING ✗ ← add to .env'}")
    if STT_PROVIDER == "azure" or TTS_PROVIDER == "azure":
        print(f"  SPEECH_KEY          : {'SET ✓' if SPEECH_KEY else 'MISSING ✗ ← add to .env'}")
        print(f"  SPEECH_REGION       : {SPEECH_REGION}")
    print(f"  OPENAI_KEY          : {'SET ✓' if AZURE_OAI_KEY else 'MISSING ✗ ← add to .env'}")
    print(f"  COSMOS_ENDPOINT     : {COSMOS_ENDPOINT or 'MISSING ✗ ← add to .env'}")
    if not ep_valid:
        print(f"  ⚠  ENDPOINT PROBLEM : {ep_msg}")
        print(f"     HOW TO FIX: portal.azure.com → Cosmos DB account → Keys → URI")
    print(f"  COSMOS_DATABASE     : {COSMOS_DATABASE or 'MISSING ✗ ← add COSMOS_DATABASE_NAME'}")
    print(f"  COSMOS_RESUME_CTR   : {COSMOS_RESUME_CONTAINER}")
    print(f"  COSMOS_JD_CTR       : {COSMOS_JD_CONTAINER}")
    print(f"  COSMOS_USERS_CTR    : {COSMOS_USERS_CONTAINER}")
    print(f"\n  Healthcheck         : http://localhost:5000/api/healthcheck")
    print(f"  Silero VAD WS       : ws://localhost:5000/vad")
    print(f"  List resume IDs     : http://localhost:5000/api/debug/resumes")
    print(f"  List JD IDs         : http://localhost:5000/api/debug/jds")
    print(f"  Interview UI        : http://localhost:5000/")
    print(f"  Start interview     : POST /api/startInterview")
    print(f'    body: {{"resume_id":"AJAY_BONGANE_9eeff9c6-720c-4e6e-ac29-f2f81e24f9ad"}}')
    print("=" * w + "\n")

    # Attempt to initialize required cloud resources (containers/databases)
    try:
        from services.blob_storage import init_blob_containers
        from cosmos_db import initialize_cosmos_containers

        try:
            init_blob_containers()
        except Exception as e:
            print(f"[Startup] Blob container initialization failed: {e}")

        try:
            initialize_cosmos_containers()
        except Exception as e:
            print(f"[Startup] Cosmos DB initialization failed: {e}")

    except Exception as e:
        print(f"[Startup] Skipping resource init: {e}")


# ══════════════════════════════════════════════════════════════════════════════
# MAIN
# ══════════════════════════════════════════════════════════════════════════════

app = create_app()

if __name__ == "__main__":
    _print_startup_diagnostics()
    socketio.run(app, host="0.0.0.0", port=5000, debug=True)
