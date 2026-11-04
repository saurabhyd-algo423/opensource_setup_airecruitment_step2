"""
vad_service.py  —  Server-side Silero VAD over WebSocket
=========================================================

Real-time Voice Activity Detection and Prosody Analysis service for the AI Interviewer.

Install / Dependencies:
    pip install flask-socketio silero-vad onnxruntime numpy eventlet

Register alongside your Flask app (in app.py):
    from services.vad_service import socketio, init_vad_namespace
    socketio.init_app(app, cors_allowed_origins="*")
    init_vad_namespace(socketio)

Run with eventlet/gevent worker:
    socketio.run(app, host="0.0.0.0", port=5000)

Silero expects mono PCM16, 16kHz, in fixed 512-sample (32ms) windows.
The browser sends frames from vad-processor.js worklet.
"""

import time

import numpy as np
import torch
from collections import deque
from flask_socketio import SocketIO, Namespace, emit
from silero_vad import load_silero_vad

socketio = SocketIO()

_SAMPLE_RATE = 16000
_WINDOW_SAMPLES = 512          # Silero's required window size at 16kHz
_SPEECH_PROB_THRESHOLD = 0.5    # tune against candidates' mic/room noise

_model = load_silero_vad(onnx=True)  # ONNX backend — lightweight inference

# Rate-limit VAD inference error logs so a bad stream can't flood the terminal
_VAD_ERROR_LOG_INTERVAL_S = 3.0
_vad_last_error_time = 0.0

# Per-session hidden state buffers
_session_buffers: dict[str, bytearray] = {}

# ════════════════════════════════════════════════════════════════════
# Prosody & Intonation Analysis
# ════════════════════════════════════════════════════════════════════
# Runs on the SAME 512-sample / 32ms window Silero scores.
# For every window we estimate pitch (F0) and RMS energy,
# then evaluate trends over ~1.5s windows per session:
#   • pitch climbing near the end of a phrase  -> candidate mid-thought
#   • pitch/energy dropping and staying low     -> genuine pause
_PITCH_HISTORY_LEN      = 47     # ~1.5s of 32ms windows
_ENERGY_HISTORY_LEN     = 47
_MIN_F0, _MAX_F0        = 75, 400   # human voice fundamental-frequency range (Hz)
_PITCH_RISE_HZ          = 8      # min upward slope (Hz) across the window to call it "rising"
_ENERGY_FADE_RATIO      = 0.55   # last-third avg / first-third avg below this => "fading"
_VOICED_PERIODICITY_MIN = 0.30   # autocorrelation peak strength threshold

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
        _session_pitch.pop(self._sid(), None)
        _session_energy.pop(self._sid(), None)
        print(f"[VAD] client disconnected: {self._sid()}")

    def on_audio_chunk(self, data):
        """
        data: raw bytes, PCM16 mono @ 16kHz.
        """
        sid = self._sid()
        buf = _session_buffers.setdefault(sid, bytearray())
        buf.extend(data)

        pitch_hist = _session_pitch.setdefault(sid, deque(maxlen=_PITCH_HISTORY_LEN))
        energy_hist = _session_energy.setdefault(sid, deque(maxlen=_ENERGY_HISTORY_LEN))

        bytes_per_window = _WINDOW_SAMPLES * 2  # int16 = 2 bytes/sample
        while len(buf) >= bytes_per_window:
            window_bytes = bytes(buf[:bytes_per_window])
            del buf[:bytes_per_window]

            pcm = np.frombuffer(window_bytes, dtype=np.int16).astype(np.float32) / 32768.0
            try:
                # Silero needs a float32 torch tensor (pcm is already scaled to [-1, 1]);
                # call the model ONCE per chunk — it keeps internal RNN state.
                pcm_t = torch.from_numpy(pcm)
                out = _model(pcm_t, _SAMPLE_RATE)
                prob = float(out.item())
            except Exception as exc:  # never let a bad chunk kill the stream
                now = time.time()
                if now - _vad_last_error_time > _VAD_ERROR_LOG_INTERVAL_S:
                    _vad_last_error_time = now
                    print(f"[VAD] inference error: {exc!r}")
                prob = 0.0  # safe default: "not speech"
            is_speech = prob >= _SPEECH_PROB_THRESHOLD

            rms = float(np.sqrt(np.mean(pcm ** 2)))
            pitch_hz = _estimate_pitch(pcm) if (is_speech or rms > 0.01) else 0.0
            pitch_hist.append(pitch_hz)
            energy_hist.append(rms)

            p_trend = _pitch_trend(pitch_hist)
            e_trend = _energy_trend(energy_hist)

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
