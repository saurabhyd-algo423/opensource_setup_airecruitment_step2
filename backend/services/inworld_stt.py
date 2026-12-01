"""Inworld streaming STT bridged to the browser through Socket.IO."""

import base64
import json
import logging
import threading
import time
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
_MAX_PENDING_CHUNKS = 300


class _SttConnection:
    def __init__(self, sid, session_id=""):
        self.sid = sid
        self.session_id = session_id
        self.lock = threading.Lock()
        self.pending = deque(maxlen=_MAX_PENDING_CHUNKS)
        self.ready = False
        self.closing = False
        self.ws = None
        self.thread = None
        self._diag_utterance_start_ts = None
        self._diag_chunk_count = 0
        self._diag_chunk_window_ts = time.time()

    def _diag_record_chunk_sent(self):
        now = time.time()
        if self._diag_utterance_start_ts is None:
            self._diag_utterance_start_ts = now
        self._diag_chunk_count += 1
        elapsed = now - self._diag_chunk_window_ts
        if elapsed >= 5.0:
            logger.info(
                "[DIAG-STT] Audio chunks sent to Inworld: count=%d in %.2fs (sid=%s)",
                self._diag_chunk_count,
                elapsed,
                self.sid,
            )
            self._diag_chunk_count = 0
            self._diag_chunk_window_ts = now

    def start(self):
        self._start_ws()

    def _start_ws(self):
        with self.lock:
            self.ready = False
            self._diag_utterance_start_ts = None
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
        logger.error("Inworld STT error for sid=%s: %s", self.sid, message)
        socketio.emit("stt_error", {"message": message}, namespace="/stt", to=self.sid)

    def _on_open(self, ws):
        logger.info("[DIAG-STT] Inworld WebSocket opened (sid=%s)", self.sid)
        config_message = {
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
            }
        }
        try:
            with self.lock:
                if self.closing:
                    return
                ws.send(json.dumps(config_message))
                self.ready = True
                while self.pending:
                    chunk = self.pending.popleft()
                    audio_b64 = base64.b64encode(chunk).decode("ascii")
                    ws.send(json.dumps({"audioChunk": {"content": audio_b64}}))
                    self._diag_record_chunk_sent()
            logger.info("Inworld STT upstream stream ready for sid=%s", self.sid)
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
                self.pending.append(audio)
                return
            try:
                audio_b64 = base64.b64encode(audio).decode("ascii")
                self.ws.send(json.dumps({"audioChunk": {"content": audio_b64}}))
                self._diag_record_chunk_sent()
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
            logger.error("[DIAG-STT] Inworld error payload (sid=%s): %s", self.sid, error)
            logger.error("Inworld STT error: %s", error)
            message = error.get("message") if isinstance(error, dict) else None
            self._emit_error(message or "Inworld speech recognition failed.")
            return

        result = payload.get("result") or {}
        if not isinstance(result, dict):
            return
        transcription = result.get("transcription")
        if isinstance(transcription, dict):
            text = (transcription.get("transcript") or "").strip()
            is_final = bool(transcription.get("isFinal"))
            with self.lock:
                start_ts = self._diag_utterance_start_ts
                if is_final:
                    self._diag_utterance_start_ts = None
            elapsed_ms = round((time.time() - start_ts) * 1000, 1) if start_ts is not None else -1
            logger.info(
                "[DIAG-STT] Inworld message received: type=%s, text_len=%d, ms_since_first_audio=%s (sid=%s)",
                "final" if is_final else "partial",
                len(text),
                elapsed_ms,
                self.sid,
            )
            if text:
                logger.info("Inworld STT transcript for sid=%s (final=%s): %s", self.sid, is_final, text)
                socketio.emit(
                    "transcript",
                    {
                        "text": text,
                        "is_final": is_final,
                    },
                    namespace="/stt",
                    to=self.sid,
                )
                logger.info(
                    "[DIAG-STT] Emitted transcript to browser: type=%s, text_len=%d (sid=%s)",
                    "final" if is_final else "partial",
                    len(text),
                    self.sid,
                )

    def _on_error(self, _ws, error):
        logger.error("[DIAG-STT] Inworld WebSocket error (sid=%s): %s", self.sid, error)
        with self.lock:
            expected = self.closing
        if not expected:
            logger.error("Inworld STT WebSocket error: %s", error)

    def _on_close(self, _ws, status_code, message):
        with self.lock:
            expected = self.closing
            self.ready = False
        logger.info(
            "[DIAG-STT] Inworld WebSocket closed (sid=%s, code=%s, reason=%s, expected=%s)",
            self.sid,
            status_code,
            message,
            expected,
        )
        if not expected:
            logger.warning(
                "Inworld STT WebSocket closed unexpectedly (status=%s, msg=%s) for sid=%s",
                status_code, message, self.sid
            )
            if not self.closing:
                logger.info("[DIAG-STT] Reconnect attempt to Inworld WebSocket (sid=%s)", self.sid)
                logger.info("Auto-reconnecting Inworld STT stream for sid=%s", self.sid)
                try:
                    self._start_ws()
                    return
                except Exception:
                    logger.exception("Failed to auto-reconnect Inworld STT")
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
                close_timer = threading.Timer(1.5, ws.close)
                close_timer.daemon = True
                close_timer.start()
            except Exception:
                logger.exception("Could not gracefully close Inworld STT stream")
                ws.close()
        elif ws:
            ws.close()


class InworldSttNamespace(Namespace):
    def on_connect(self, auth=None):
        session_id = auth.get("session_id", "") if isinstance(auth, dict) else ""
        if not INWORLD_API_KEY:
            logger.error("[Inworld STT] Connection rejected: INWORLD_API_KEY is not set in environment")
            return False

        logger.info("[Inworld STT] Client connected to /stt namespace: sid=%s, session_id=%s", request.sid, session_id)
        connection = _SttConnection(request.sid, session_id)
        with _connections_lock:
            _connections[request.sid] = connection
        connection.start()

    def on_audio_chunk(self, data):
        with _connections_lock:
            connection = _connections.get(request.sid)
        if not connection or connection.closing:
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
