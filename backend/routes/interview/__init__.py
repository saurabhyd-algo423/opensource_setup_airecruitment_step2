"""
routes_interview — Flask Blueprint for all interview lifecycle routes.

This package re-exports the same ``interview_bp`` Blueprint as the previous
single-file module, split into feature submodules:

  POST /api/startInterview           → start session, return greeting
  POST /api/userResponse             → handle candidate reply (blocking)
  POST /api/userResponseStream       → handle candidate reply (SSE stream)
  POST /api/notifyInterrupt          → record avatar interrupt position
  POST /api/resumeAfterInterrupt     → resume after interrupt (blocking)
  POST /api/resumeAfterInterruptStream → resume after interrupt (SSE stream)
  POST /api/semanticVad              → server-side VAD check
  POST /api/nudgeCandidate           → silence/stuck nudge (SSE stream)
  POST /api/analyzeCandidate         → AI interrupt decision
  POST /api/aiInterruptStream        → AI-initiated interrupt (SSE stream)
  GET  /api/sessionStatus            → current phase / progress
  POST /api/saveTranscription        → background / final transcript save
  POST /api/uploadRecording          → upload webm recording chunk
  POST /api/finalizeInterview        → trigger background AI evaluation
  GET  /api/notifications            → HR notification bell
  POST /api/reportViolation          → report tab-switch/fullscreen integrity violation
  POST /api/integrityFlag            → record camera/face/gaze integrity flag
"""

from flask import Blueprint

interview_bp = Blueprint("interview", __name__)

from . import start, turn, interrupt, nudge, session, integrity  # noqa: E402,F401
