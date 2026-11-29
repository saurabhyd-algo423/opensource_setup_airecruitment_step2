"""Inworld streaming STT bridged to the browser through Socket.IO."""

import json
import logging
import threading
from collections import deque

import certifi
import websocket
from flask import request
from flask_socketio import Namespace

from config import INWORLD_API_KEY, INWORLD_STT_URL, interview_sessions, sessions_lock
from services.vad_service import socketio

logger = logging.getLogger(__name__)
_connections = {}
_connections_lock = threading.Lock()
_MAX_PENDING_CHUNKS = 100


class _SttConnection:
    def __init__(self, sid):
        self.sid = sid
        self.lock = threading.Lock()
        self.pending = deque()
        self.ready = False
        self.closing = False
        self.ws = None
        self.thread = None

    def start(self):
        self.ws = websocket.WebSocketApp(
            INWORLD_STT_URL,
            header=[f"Authorization: Basic {INWORLD_API_KEY}"],
            on_open=self._on_open,
            on_message=self._on_message,
            on_error=self._on_error,
            on_close=self._on_close,
        )
        self.thread = threading.Thread(
            target=self.ws.run_forever,
            kwargs={
                "ping_interval": 20,
                "ping_timeout": 10,
                "sslopt": {"ca_certs": certifi.where()},
            },
            daemon=True,
        )
        self.thread.start()

    def _emit_error(self, message):
        socketio.emit("stt_error", {"message": message}, namespace="/stt", to=self.sid)

    def _on_open(self, ws):
        config_message = {
            "transcribeConfig": {
                "modelId": "inworld/inworld-stt-1",
                "audioEncoding": "LINEAR16",
                "sampleRateHertz": 48000,
                "numberOfChannels": 1,
                "language": "en",
            },
            "audioProtocol": "BINARY",
        }
        try:
            with self.lock:
                if self.closing:
                    return
                ws.send(json.dumps(config_message))
                self.ready = True
                while self.pending:
                    ws.send(self.pending.popleft(), opcode=websocket.ABNF.OPCODE_BINARY)
            socketio.emit("stt_ready", {}, namespace="/stt", to=self.sid)
        except Exception:
            logger.exception("Could not configure Inworld STT stream")
            self._emit_error("Could not initialize Inworld speech recognition.")
            ws.close()

    def send_audio(self, audio):
        with self.lock:
            if self.closing:
                return
            if not self.ready:
                if len(self.pending) >= _MAX_PENDING_CHUNKS:
                    self.closing = True
                    self._emit_error("Inworld STT connection took too long to start.")
                    self.ws.close()
                    return
                self.pending.append(audio)
                return
            try:
                self.ws.send(audio, opcode=websocket.ABNF.OPCODE_BINARY)
            except Exception:
                logger.exception("Could not send audio to Inworld STT")
                self._emit_error("Could not send audio to Inworld speech recognition.")
                self.ws.close()

    def _on_message(self, _ws, message):
        try:
            payload = json.loads(message)
        except (TypeError, ValueError):
            self._emit_error("Inworld STT returned an invalid response.")
            return
        if not isinstance(payload, dict):
            self._emit_error("Inworld STT returned an invalid response.")
            return
        if payload.get("error"):
            error = payload["error"]
            logger.error("Inworld STT error: %s", error)
            message = error.get("message") if isinstance(error, dict) else None
            self._emit_error(message or "Inworld speech recognition failed.")
            return

        result = payload.get("result") or {}
        if not isinstance(result, dict):
            self._emit_error("Inworld STT returned an invalid response.")
            return
        transcription = result.get("transcription")
        if isinstance(transcription, dict):
            socketio.emit(
                "transcript",
                {
                    "text": transcription.get("transcript", ""),
                    "is_final": bool(transcription.get("isFinal")),
                },
                namespace="/stt",
                to=self.sid,
            )

    def _on_error(self, _ws, error):
        with self.lock:
            expected = self.closing
        if not expected:
            logger.error("Inworld STT WebSocket failed: %s", error)
            self._emit_error("Inworld speech recognition connection failed.")

    def _on_close(self, _ws, _status_code, _message):
        with self.lock:
            expected = self.closing
            self.ready = False
        if not expected:
            self._emit_error("Inworld speech recognition connection closed.")
        with _connections_lock:
            if _connections.get(self.sid) is self:
                _connections.pop(self.sid, None)

    def close(self):
        with self.lock:
            if self.closing:
                return
            self.closing = True
            self.pending.clear()
            ready = self.ready
            ws = self.ws
        if ws and ready:
            try:
                ws.send(json.dumps({"closeStream": {}}))
                close_timer = threading.Timer(3, ws.close)
                close_timer.daemon = True
                close_timer.start()
            except Exception:
                logger.exception("Could not gracefully close Inworld STT stream")
        elif ws:
            ws.close()


class InworldSttNamespace(Namespace):
    def on_connect(self, auth=None):
        session_id = auth.get("session_id", "") if isinstance(auth, dict) else ""
        if not isinstance(session_id, str):
            return False
        with sessions_lock:
            session = interview_sessions.get(session_id)
        if not session or not session.get("active", True):
            return False
        if not INWORLD_API_KEY:
            return False

        connection = _SttConnection(request.sid)
        with _connections_lock:
            _connections[request.sid] = connection
        connection.start()

    def on_audio_chunk(self, data):
        with _connections_lock:
            connection = _connections.get(request.sid)
        if not connection:
            return
        if not isinstance(data, (bytes, bytearray, memoryview)):
            connection._emit_error("Invalid audio data received for Inworld STT.")
            return
        connection.send_audio(bytes(data))

    def on_disconnect(self):
        with _connections_lock:
            connection = _connections.pop(request.sid, None)
        if connection:
            connection.close()


def init_inworld_stt_namespace():
    socketio.on_namespace(InworldSttNamespace("/stt"))
