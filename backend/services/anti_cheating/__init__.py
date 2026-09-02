"""
anti_cheating package
=====================
Unified anti-cheating, reconnect integrity, and tab switch detection.
"""

from .violation_manager import (
    find_active_session_for_candidate,
    record_violation,
    record_integrity_event,
)
from .reconnect_manager import process_reconnect_attempt
from .tab_switch_manager import process_tab_switch_violation
from .camera_integrity_manager import record_integrity_flag

__all__ = [
    "find_active_session_for_candidate",
    "record_violation",
    "record_integrity_event",
    "process_reconnect_attempt",
    "process_tab_switch_violation",
    "record_integrity_flag",
]


