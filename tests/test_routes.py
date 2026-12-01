"""Smoke tests for the Flask app: routing and config payload shape.

These only touch endpoints that make zero network calls — /api/healthcheck
and /api/debug/* are intentionally excluded here since they call out to
Cosmos DB and would be slow/flaky without real credentials.
"""

import json
import uuid

import app as app_module
from routes import avatar as avatar_routes
from config import interview_sessions, sessions_lock
from services.interview_session.session_factory import create_session
from services import inworld_stt
from routes.interview import session as session_routes


def _client():
    app_module.app.config.update(TESTING=True)
    return app_module.app.test_client()


def test_index_serves_the_interview_ui():
    resp = _client().get("/")
    assert resp.status_code == 200
    assert resp.data


def test_api_config_shape():
    resp = _client().get("/api/config")
    assert resp.status_code == 200
    data = resp.get_json()
    for key in (
        "stt_provider", "tts_provider",
        "speech_region", "avatar_character", "avatar_style", "tts_voice",
        "avatar_turn_end_delay_ms", "initial_silence_timeout_ms",
        "end_of_utterance_silence_ms", "interrupt_min_partial_ms",
        "turn_submit_delay_ms", "semantic_vad_min_words", "semantic_vad_timeout_ms",
    ):
        assert key in data, key


def test_connect_and_release_avatar():
    c = _client()
    cid = str(uuid.uuid4())
    resp = c.post("/api/connectAvatar", json={
        "client_id": cid, "avatar_character": "lisa",
        "avatar_style": "casual-sitting", "tts_voice": "en-US-JennyNeural",
    })
    assert resp.status_code == 200
    data = resp.get_json()
    assert data["client_id"] == cid
    assert data["avatar_character"] == "lisa"
    # "lisa" forces casual-sitting regardless of what was requested
    assert data["avatar_style"] == "casual-sitting"

    resp = c.post("/api/releaseClient", json={"client_id": cid})
    assert resp.status_code == 200
    assert resp.get_json()["ok"] is True


def test_connect_avatar_defaults_when_body_is_empty():
    resp = _client().post("/api/connectAvatar", json={})
    assert resp.status_code == 200
    data = resp.get_json()
    assert data["client_id"]  # a uuid was generated


def test_start_interview_requires_resume_id():
    resp = _client().post("/api/startInterview", json={})
    assert resp.status_code == 400
    assert "resume_id" in resp.get_json()["error"]


def test_inworld_tts_uses_portal_credential_and_returns_audio(monkeypatch):
    class FakeResponse:
        def raise_for_status(self):
            pass

        def json(self):
            import base64
            return {"audioContent": base64.b64encode(b"mp3-audio").decode("ascii")}

    calls = []

    def fake_post(url, **kwargs):
        calls.append((url, kwargs))
        return FakeResponse()

    monkeypatch.setattr(avatar_routes, "TTS_PROVIDER", "inworld")
    monkeypatch.setattr(avatar_routes, "INWORLD_API_KEY", "portal-base64-credential")
    monkeypatch.setattr(avatar_routes, "INWORLD_TTS_VOICE_ID", "voice-default")
    monkeypatch.setattr(avatar_routes, "INWORLD_TTS_MODEL", "inworld-tts-2-flash")
    monkeypatch.setattr(avatar_routes.requests, "post", fake_post)
    state = create_session("Resume text", "JD text", "Test Candidate")
    with sessions_lock:
        interview_sessions["sid-inworld-tts"] = state

    try:
        response = _client().post(
            "/api/tts/synthesize",
            json={"text": "Hello there", "session_id": "sid-inworld-tts", "voice_id": "voice-custom"},
        )
    finally:
        with sessions_lock:
            interview_sessions.pop("sid-inworld-tts", None)

    assert response.status_code == 200
    assert response.data == b"mp3-audio"
    assert response.content_type == "audio/mpeg"
    url, options = calls[0]
    assert url == avatar_routes.INWORLD_TTS_URL
    assert options["headers"]["Authorization"] == "Basic portal-base64-credential"
    assert options["json"] == {
        "text": "Hello there",
        "voiceId": "voice-custom",
        "modelId": "inworld-tts-2-flash",
        "audioConfig": {"audioEncoding": "MP3"},
    }


def test_inworld_stt_configures_binary_pcm_stream(monkeypatch):
    class FakeWebSocket:
        def __init__(self, url, **callbacks):
            self.url = url
            self.callbacks = callbacks
            self.sent = []
            self.run_kwargs = None

        def run_forever(self, **kwargs):
            self.run_kwargs = kwargs
            self.callbacks["on_open"](self)

        def send(self, message, opcode=None):
            self.sent.append((message, opcode))

        def close(self):
            pass

    emitted = []
    monkeypatch.setattr(inworld_stt, "INWORLD_API_KEY", "portal-base64-credential")
    monkeypatch.setattr(inworld_stt, "INWORLD_STT_URL", "wss://stt.example.test/stream")
    monkeypatch.setattr(inworld_stt.websocket, "WebSocketApp", FakeWebSocket)
    monkeypatch.setattr(inworld_stt.socketio, "emit", lambda *args, **kwargs: emitted.append(args))

    connection = inworld_stt._SttConnection("sid-test")
    connection.start()
    connection.thread.join(timeout=1)
    connection.send_audio(b"\x01\x02")

    assert connection.ws.url == "wss://stt.example.test/stream"
    assert connection.ws.callbacks["header"] == ["Authorization: Basic portal-base64-credential"]
    assert connection.ws.run_kwargs["sslopt"]["ca_certs"] == inworld_stt.certifi.where()
    config, config_opcode = connection.ws.sent[0]
    assert config_opcode is None
    assert json.loads(config) == {
        "transcribeConfig": {
            "modelId": "inworld/inworld-stt-1",
            "audioEncoding": "LINEAR16",
            "sampleRateHertz": 48000,
            "numberOfChannels": 1,
            "language": "en",
            "endOfTurnConfidenceThreshold": 0.3,
            "inworldSttV1Config": {
                "minEndOfTurnSilenceWhenConfident": 200,
            },
        },
    }
    audio, audio_opcode = connection.ws.sent[1]
    assert audio_opcode is None
    assert json.loads(audio) == {
        "audioChunk": {
            "content": "AQI=",
        }
    }
    assert emitted[0][0] == "stt_ready"


def test_session_status_404_for_unknown_session():
    resp = _client().get("/api/sessionStatus?session_id=does-not-exist")
    assert resp.status_code == 404


def test_favicon_returns_no_content():
    resp = _client().get("/favicon.ico")
    assert resp.status_code == 204


def test_finalize_interview_starts_evaluation_only_once(monkeypatch):
    state = create_session("Resume text", "JD text", "Test Candidate")
    state["resume_id"] = "resume-once"
    with sessions_lock:
        interview_sessions.clear()
        interview_sessions["sid-once"] = state

    started = []

    class FakeThread:
        def __init__(self, **kwargs):
            started.append(kwargs)

        def start(self):
            pass

    monkeypatch.setattr(session_routes.threading, "Thread", FakeThread)
    client = _client()

    first = client.post("/api/finalizeInterview", json={"session_id": "sid-once"})
    second = client.post("/api/finalizeInterview", json={"session_id": "sid-once"})

    assert first.status_code == 200
    assert second.status_code == 200
    assert first.get_json()["message"] == "Evaluation started in background"
    assert second.get_json()["message"] == "Evaluation already started"
    assert len(started) == 1

    with sessions_lock:
        interview_sessions.clear()


def test_final_transcription_save_marks_session_inactive(monkeypatch):
    state = create_session("Resume text", "JD text", "Test Candidate")
    state["resume_id"] = "resume-final-save"
    with sessions_lock:
        interview_sessions.clear()
        interview_sessions["sid-final-save"] = state

    saved_states = []
    monkeypatch.setattr(session_routes, "blob_storage_configured", lambda: True)
    monkeypatch.setattr(
        session_routes,
        "auto_save_session",
        lambda sid, saved_state, **kwargs: saved_states.append(saved_state) or True,
    )

    response = _client().post(
        "/api/saveTranscription",
        json={"session_id": "sid-final-save", "save_reason": "final"},
    )

    assert response.status_code == 200
    assert state["active"] is False
    assert saved_states == [state]
    with sessions_lock:
        interview_sessions.clear()
