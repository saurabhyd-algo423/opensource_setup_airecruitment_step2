"""
routes_avatar.py
================
Flask Blueprint for avatar-related and speech-token routes:

  GET  /                                           → serve index.html (Jinja2)
  GET  /api/config                                 → runtime config for frontend
  GET  /api/getSpeechToken                         → Azure Speech token
  GET  /api/getIceToken                            → ICE relay token for WebRTC
  POST /api/connectAvatar                          → register avatar client
  POST /api/releaseClient                          → release avatar client
  GET  /favicon.ico
  GET  /.well-known/appspecific/com.chrome.devtools.json
"""

import uuid
import datetime
import traceback as _tb
import base64
import requests

from flask import Blueprint, render_template, request, jsonify, Response

from config import (
    SPEECH_REGION, AVATAR_CHARACTER, AVATAR_STYLE, TTS_VOICE,
    STT_PROVIDER, TTS_PROVIDER, INWORLD_API_KEY,
    INWORLD_TTS_URL, INWORLD_TTS_MODEL, INWORLD_TTS_VOICE_ID,
    AVATAR_TURN_END_DELAY_MS, INITIAL_SILENCE_TIMEOUT_MS,
    END_OF_UTTERANCE_SILENCE_MS, INTERRUPT_MIN_PARTIAL_MS,
    TURN_SUBMIT_DELAY_MS, SEMANTIC_VAD_MIN_WORDS, SEMANTIC_VAD_TIMEOUT_MS,
    clients, clients_lock, interview_sessions, sessions_lock,
)
from services.speech_service import get_speech_token, get_ice_token

avatar_bp = Blueprint("avatar", __name__)


# ── Serve the main interview UI ───────────────────────────────────────────────

@avatar_bp.route("/")
def index():
    return render_template(
        "index.html",
        avatar_character=AVATAR_CHARACTER,
        avatar_style=AVATAR_STYLE,
        tts_voice=TTS_VOICE,
        speech_region=SPEECH_REGION,
        avatar_turn_end_delay_ms=AVATAR_TURN_END_DELAY_MS,
        initial_silence_timeout_ms=INITIAL_SILENCE_TIMEOUT_MS,
        end_of_utterance_silence_ms=END_OF_UTTERANCE_SILENCE_MS,
        interrupt_min_partial_ms=INTERRUPT_MIN_PARTIAL_MS,
        turn_submit_delay_ms=TURN_SUBMIT_DELAY_MS,
        semantic_vad_min_words=SEMANTIC_VAD_MIN_WORDS,
        semantic_vad_timeout_ms=SEMANTIC_VAD_TIMEOUT_MS,
    )


# ── Runtime config endpoint (consumed by frontend JS if needed) ───────────────

@avatar_bp.route("/api/config")
def api_config():
    return jsonify({
        "stt_provider":              STT_PROVIDER,
        "tts_provider":              TTS_PROVIDER,
        "speech_region":              SPEECH_REGION,
        "avatar_character":           AVATAR_CHARACTER,
        "avatar_style":               AVATAR_STYLE,
        "tts_voice":                  INWORLD_TTS_VOICE_ID if TTS_PROVIDER == "inworld" else TTS_VOICE,
        "avatar_turn_end_delay_ms":   AVATAR_TURN_END_DELAY_MS,
        "initial_silence_timeout_ms": INITIAL_SILENCE_TIMEOUT_MS,
        "end_of_utterance_silence_ms": END_OF_UTTERANCE_SILENCE_MS,
        "interrupt_min_partial_ms":   INTERRUPT_MIN_PARTIAL_MS,
        "turn_submit_delay_ms":       TURN_SUBMIT_DELAY_MS,
        "semantic_vad_min_words":     SEMANTIC_VAD_MIN_WORDS,
        "semantic_vad_timeout_ms":    SEMANTIC_VAD_TIMEOUT_MS,
    })


@avatar_bp.route("/api/tts/synthesize", methods=["POST"])
def api_synthesize_tts():
    """Synthesize one interview sentence through Inworld without exposing keys."""
    if TTS_PROVIDER != "inworld":
        return jsonify({"error": "Inworld TTS is not enabled"}), 409
    if not INWORLD_API_KEY or not INWORLD_TTS_VOICE_ID:
        return jsonify({"error": "Inworld TTS credentials or voice ID are not configured"}), 503

    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify({"error": "A JSON request body is required"}), 400
    text = data.get("text")
    session_id = data.get("session_id")
    voice_id = data.get("voice_id") or INWORLD_TTS_VOICE_ID
    if not isinstance(text, str) or not isinstance(session_id, str) or not isinstance(voice_id, str):
        return jsonify({"error": "Text, session ID, and voice ID must be strings"}), 400
    text = text.strip()
    session_id = session_id.strip()
    voice_id = voice_id.strip()
    with sessions_lock:
        session = interview_sessions.get(session_id)
    if not session or not session.get("active", True):
        return jsonify({"error": "Active interview session required"}), 403
    if not text or len(text.encode("utf-16-le")) // 2 > 2000:
        return jsonify({"error": "Text must contain 1 to 2000 characters"}), 400
    if not voice_id:
        return jsonify({"error": "Inworld voice ID is not configured"}), 503

    try:
        upstream = requests.post(
            INWORLD_TTS_URL,
            headers={"Authorization": f"Basic {INWORLD_API_KEY}"},
            json={
                "text": text,
                "voiceId": voice_id,
                "modelId": INWORLD_TTS_MODEL,
                "audioConfig": {"audioEncoding": "MP3"},
            },
            timeout=30,
        )
        upstream.raise_for_status()
        result = upstream.json()
        encoded_audio = result.get("audioContent")
        if not isinstance(encoded_audio, str) or not encoded_audio:
            return jsonify({"error": "Inworld response did not contain audio"}), 502
        audio = base64.b64decode(encoded_audio, validate=True)
        return Response(audio, content_type="audio/mpeg")
    except requests.RequestException as exc:
        status = getattr(getattr(exc, "response", None), "status_code", 502)
        return jsonify({"error": f"Inworld TTS request failed ({status})"}), 502
    except (ValueError, KeyError) as exc:
        return jsonify({"error": f"Invalid Inworld TTS response: {exc}"}), 502


# ── Speech token (pre-fetched by interview.js on page load) ───────────────────

@avatar_bp.route("/api/getSpeechToken")
def api_speech_token():
    """
    Return an Azure Speech token.

    Query params:
      ?force=1  — bypass the 9-minute backend cache and fetch a brand-new token
                  from Azure.  Used by the frontend after a reactive STT rebuild
                  (StatusCode 1006 auth failure) to guarantee a fully fresh token.

    Response JSON:
      { "token": "...", "region": "...", "expiresAt": <unix-milliseconds> }
    """
    try:
        force = request.args.get("force", "0") == "1"
        result = get_speech_token(force=force)
        return jsonify(result)
    except PermissionError as e:
        return jsonify({"error": str(e)}), 401
    except ValueError as e:
        return jsonify({"error": str(e)}), 400
    except Exception as e:
        _tb.print_exc()
        return jsonify({"error": str(e)}), 500


# ── ICE relay token (needed to establish WebRTC peer connection for avatar) ───

@avatar_bp.route("/api/getIceToken")
def api_ice_token():
    try:
        return jsonify(get_ice_token())
    except Exception as e:
        _tb.print_exc()
        return jsonify({"error": str(e)}), 500


# ── Avatar client registration ────────────────────────────────────────────────

@avatar_bp.route("/api/connectAvatar", methods=["POST"])
def api_connect_avatar():
    """
    Register an avatar client.  If the POST body carries candidate-specific
    avatar fields (sourced from Cosmos DB resume metadata), those values take
    precedence over the .env defaults so every interview uses the character
    assigned to that candidate.

    Expected body (all fields optional):
      {
        "client_id":        "<uuid>",
        "avatar_character": "<character>",  # overrides AVATAR_CHARACTER env var
        "avatar_style":     "<style>",      # overrides AVATAR_STYLE env var
        "tts_voice":        "<voice>",      # overrides TTS_VOICE env var
      }
    """
    data      = request.get_json(silent=True) or {}
    client_id = data.get("client_id") or str(uuid.uuid4())

    # Prefer candidate-specific values from Cosmos DB; fall back to .env defaults
    character = data.get("avatar_character") or AVATAR_CHARACTER
    style     = data.get("avatar_style")     or AVATAR_STYLE
    voice     = data.get("tts_voice")        or TTS_VOICE

    if character and character.lower() == "lisa":
        style = "casual-sitting"

    with clients_lock:
        clients[client_id] = {
            "created":          datetime.datetime.now().isoformat(),
            "avatar_character": character,
            "avatar_style":     style,
            "tts_voice":        voice,
        }
    return jsonify({
        "client_id":        client_id,
        "avatar_character": character,
        "avatar_style":     style,
        "tts_voice":        voice,
        "speech_region":    SPEECH_REGION,
    })


@avatar_bp.route("/api/releaseClient", methods=["POST"])
def api_release_client():
    data = request.get_json(silent=True) or {}
    with clients_lock:
        clients.pop(data.get("client_id", ""), None)
    return jsonify({"ok": True})


# ── Browser noise suppression ─────────────────────────────────────────────────

@avatar_bp.route("/favicon.ico")
def favicon():
    return Response(status=204)


@avatar_bp.route("/.well-known/appspecific/com.chrome.devtools.json")
def chrome_devtools():
    return Response(status=204)