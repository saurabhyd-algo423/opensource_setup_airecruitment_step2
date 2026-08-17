"""
Server-side Silero VAD over WebSocket.

Install:
    pip install flask-socketio silero-vad onnxruntime numpy eventlet

Register alongside your existing Flask app:
    from vad_server import socketio, init_vad_namespace
    socketio.init_app(app, cors_allowed_origins="*")
    init_vad_namespace(socketio)

Run with eventlet/gevent worker (required for WS):
    socketio.run(app, host="0.0.0.0", port=5000)

Silero expects mono PCM16, 16kHz, in fixed 512-sample (32ms) windows.
The browser sends exactly that — see the updated vad-processor.js worklet.
"""

import numpy as np
from collections import deque
from flask_socketio import SocketIO, Namespace, emit
from silero_vad import load_silero_vad

socketio = SocketIO()

_SAMPLE_RATE = 16000
_WINDOW_SAMPLES = 512          # Silero's required window size at 16kHz
_SPEECH_PROB_THRESHOLD = 0.5    # tune against your candidates' mic/room noise

_model = load_silero_vad(onnx=True)  # ONNX backend — much lighter than torch at inference time

# Per-session hidden state buffers (Silero is stateless per-call via onnx wrapper,
# but we keep a small ring buffer per session in case partial frames arrive)
_session_buffers: dict[str, bytearray] = {}

# ════════════════════════════════════════════════════════════════════
# Approach 4 — Prosody & Intonation Analysis
# ════════════════════════════════════════════════════════════════════
# Runs on the SAME 512-sample / 32ms window Silero already scores — no
# extra audio capture, no client-side change, no new socket channel.
# For every window we additionally estimate pitch (F0) and RMS energy,
# then look at the trend over the last ~1.5s of windows per session:
#   • pitch climbing near the end of a phrase  -> candidate is likely
#     still mid-thought (e.g. reciting a list), even through a brief
#     VAD-silent gap.
#   • pitch/energy dropping and staying low     -> a genuine finished-
#     speaking pause.
#
# NOTE on tooling choice: Azure Speaker Recognition is an
# enrollment/verification API, not a low-latency per-frame pitch
# tracker, and pyAudioAnalysis' stFeatureExtraction is built for
# offline/batch feature extraction over whole files — neither exposes
# a streaming, per-32ms-window call suitable for live turn-taking.
# So pitch/energy are computed in-process with numpy (autocorrelation
# pitch estimation), reusing the audio already in memory here and
# avoiding any extra dependency or network hop.
_PITCH_HISTORY_LEN      = 47     # ~1.5s of 32ms windows
_ENERGY_HISTORY_LEN     = 47
_MIN_F0, _MAX_F0        = 75, 400   # human voice fundamental-frequency range (Hz)
_PITCH_RISE_HZ          = 8      # min upward slope (Hz) across the window to call it "rising"
_ENERGY_FADE_RATIO      = 0.55   # last-third avg / first-third avg below this => "fading"
_VOICED_PERIODICITY_MIN = 0.30   # autocorrelation peak strength below this => unvoiced/noise, ignore

_session_pitch: dict[str, deque] = {}
_session_energy: dict[str, deque] = {}


def _estimate_pitch(frame: np.ndarray, sr: int = _SAMPLE_RATE) -> float:
    """Autocorrelation-based F0 estimate for a single 32ms window.
    Returns 0.0 when the frame is silent or not clearly voiced."""
    frame = frame - np.mean(frame)
    if np.max(np.abs(frame)) < 1e-4:
        return 0.0
    corr = np.correlate(frame, frame, mode='full')
    corr = corr[len(corr) // 2:]
    if corr[0] <= 0:
        return 0.0
    min_lag = int(sr / _MAX_F0)
    max_lag = int(sr / _MIN_F0)
    if max_lag >= len(corr) or min_lag >= max_lag:
        return 0.0
    segment = corr[min_lag:max_lag]
    peak_idx = int(np.argmax(segment))
    periodicity = segment[peak_idx] / corr[0]
    if periodicity < _VOICED_PERIODICITY_MIN:
        return 0.0
    peak_lag = min_lag + peak_idx
    return sr / peak_lag


def _pitch_trend(history: deque) -> str:
    """'rising' | 'falling' | 'flat' over the voiced samples in the window."""
    voiced = [p for p in history if p > 0]
    if len(voiced) < 5:
        return 'flat'
    third = max(1, len(voiced) // 3)
    delta = float(np.mean(voiced[-third:]) - np.mean(voiced[:third]))
    if delta >= _PITCH_RISE_HZ:
        return 'rising'
    if delta <= -_PITCH_RISE_HZ:
        return 'falling'
    return 'flat'


def _energy_trend(history: deque) -> str:
    """'fading' | 'stable' over the RMS energy window."""
    if len(history) < 5:
        return 'stable'
    hist = list(history)
    third = max(1, len(hist) // 3)
    first_avg = float(np.mean(hist[:third]))
    last_avg = float(np.mean(hist[-third:]))
    if first_avg <= 1e-6:
        return 'stable'
    return 'fading' if (last_avg / first_avg) <= _ENERGY_FADE_RATIO else 'stable'


class VadNamespace(Namespace):
    def on_connect(self):
        _session_buffers[self._sid()] = bytearray()
        print(f"[VAD] client connected: {self._sid()}")

    def on_disconnect(self):
        _session_buffers.pop(self._sid(), None)
        _session_pitch.pop(self._sid(), None)      # Approach 4: clean up prosody buffers
        _session_energy.pop(self._sid(), None)
        print(f"[VAD] client disconnected: {self._sid()}")

    def on_audio_chunk(self, data):
        """
        data: raw bytes, PCM16 mono @ 16kHz. May not align exactly to
        512-sample windows (worklet sends ~512-sample frames, but we
        buffer/flush defensively in case of jitter).
        """
        sid = self._sid()
        buf = _session_buffers.setdefault(sid, bytearray())
        buf.extend(data)

        # Approach 4: per-session rolling pitch/energy history
        pitch_hist = _session_pitch.setdefault(sid, deque(maxlen=_PITCH_HISTORY_LEN))
        energy_hist = _session_energy.setdefault(sid, deque(maxlen=_ENERGY_HISTORY_LEN))

        bytes_per_window = _WINDOW_SAMPLES * 2  # int16 = 2 bytes/sample
        while len(buf) >= bytes_per_window:
            window_bytes = bytes(buf[:bytes_per_window])
            del buf[:bytes_per_window]

            pcm = np.frombuffer(window_bytes, dtype=np.int16).astype(np.float32) / 32768.0
            prob = float(_model(pcm, _SAMPLE_RATE).item()) if hasattr(_model(pcm, _SAMPLE_RATE), "item") \
                else float(_model(pcm, _SAMPLE_RATE))
            is_speech = prob >= _SPEECH_PROB_THRESHOLD

            # ── Approach 4: Prosody & Intonation Analysis ──────────────────
            # Same window, no extra audio capture. Pitch is only trusted
            # when the window has any real signal (Silero speech OR audible
            # RMS) — keeps silent/noise windows from polluting the trend.
            rms = float(np.sqrt(np.mean(pcm ** 2)))
            pitch_hz = _estimate_pitch(pcm) if (is_speech or rms > 0.01) else 0.0
            pitch_hist.append(pitch_hz)
            energy_hist.append(rms)

            p_trend = _pitch_trend(pitch_hist)
            e_trend = _energy_trend(energy_hist)

            # "Still talking" cue: a climbing pitch contour (e.g. mid-list,
            # mid-thought) is a much stronger "not finished" signal than a
            # brief VAD-silent gap. A fading energy trend confirms the
            # opposite (they ARE wrapping up), so it overrides and never
            # sets a hold even if pitch happens to be rising.
            prosody_hold = (p_trend == 'rising') and (e_trend != 'fading')

            emit("vad_result", {
                "is_speech": is_speech,
                "prob": prob,
                "pitch_hz": round(pitch_hz, 1),
                "pitch_trend": p_trend,
                "energy_trend": e_trend,
                "prosody_hold": prosody_hold,
            })

    @staticmethod
    def _sid():
        from flask import request
        return request.sid


def init_vad_namespace(sio: SocketIO):
    sio.on_namespace(VadNamespace("/vad"))