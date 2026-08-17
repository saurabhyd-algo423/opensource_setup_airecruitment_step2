"""
routes — Package containing Flask Blueprints for HTTP API routes.

Blueprints:
  - avatar_bp            : UI serving, avatar configuration, speech/ICE tokens
  - debug_bp             : Diagnostics, Cosmos DB inspectors, healthchecks
  - semantic_endpoint_bp : Real-time VAD semantic answer analysis
  - interview_bp         : Interview lifecycle (start, turn, interrupt, nudge, session)
"""

from .avatar import avatar_bp
from .debug import debug_bp
from .interview import interview_bp

__all__ = [
    "avatar_bp",
    "debug_bp",
    "interview_bp",
]
