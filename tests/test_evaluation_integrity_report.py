"""
test_evaluation_integrity_report.py
===================================
Unit tests for the Interview Integrity Flags in evaluation reporting:
  1. Chronological sorting across all three categories (Camera, Tab, Page Refresh).
  2. Formatting of timestamp with elapsed time HH:MM:SS (MM:SS).
  3. Correct category mapping and user-friendly narrative strings.
  4. Auto-end termination reasons placed at the end of the table:
     - Reconnect cap exceeded
     - Disconnect grace window expired
     - Tab switch cap exceeded
  5. Clean interview state handling (0 flags).
  6. PDF generation with integrity flags table and clean verified card.
  7. Clubbing contiguous repeating camera flags into a single from–to range.
"""

import os
import tempfile
import pytest
from services.evaluation.quality_checks import extract_integrity_events
from services.evaluation.report.pdf_report import build_pdf


def test_extract_integrity_events_narrative_order_and_elapsed_format():
    transcript_data = {
        "start_time": "2026-09-07 12:50:00",
        "end_time": "2026-09-07 13:05:00",
        "integrity_log": [
            {
                "type": "camera_no_face",
                "duration_ms": 5000,
                "timestamp": "12:51:43",
                "phase": "Greeting",
                "elapsed_seconds": 103,
                "elapsed_formatted": "01:43",
            },
            {
                "type": "camera_gaze_away",
                "duration_ms": 8000,
                "timestamp": "12:52:24",
                "phase": "Greeting",
                "elapsed_seconds": 144,
                "elapsed_formatted": "02:24",
            },
            {
                "type": "tab_switch",
                "timestamp": "12:52:34",
                "phase": "Greeting",
                "elapsed_seconds": 154,
                "elapsed_formatted": "02:34",
            },
            {
                "type": "fullscreen_exit",
                "timestamp": "12:52:41",
                "phase": "Greeting",
                "elapsed_seconds": 161,
                "elapsed_formatted": "02:41",
            },
            {
                "type": "page_refresh",
                "timestamp": "12:53:00",
                "phase": "Greeting",
                "elapsed_seconds": 180,
                "elapsed_formatted": "03:00",
            },
            {
                "type": "reconnect",
                "reconnect_number": 1,
                "disconnect_duration_seconds": 14.0,
                "timestamp": "12:54:10",
                "phase": "Experience Deep Dive",
                "elapsed_seconds": 250,
                "elapsed_formatted": "04:10",
            },
        ],
    }

    events = extract_integrity_events(transcript_data)
    assert len(events) == 6

    # Check narrative items in chronological order
    assert events[0]["category"] == "Camera"
    assert events[0]["flag"] == "No face detected"
    assert events[0]["timestamp_display"] == "18:21:43 (01:43)"
    assert events[0]["phase"] == "Greeting"

    assert events[1]["category"] == "Camera"
    assert events[1]["flag"] == "Sustained gaze away"
    assert events[1]["timestamp_display"] == "18:22:24 (02:24)"

    assert events[2]["category"] == "Tab"
    assert events[2]["flag"] == "Switched away"
    assert events[2]["timestamp_display"] == "18:22:34 (02:34)"

    assert events[3]["category"] == "Fullscreen"
    assert events[3]["flag"] == "Exited fullscreen"

    assert events[4]["category"] == "Page Refresh"
    assert events[4]["flag"] == "Candidate refreshed the page"
    assert events[5]["category"] == "Page Refresh"
    assert "Candidate reconnected (Session resumed after 14s)" in events[5]["flag"]
    assert events[5]["phase"] == "Experience Deep Dive"


def test_club_consecutive_camera_flags_into_time_range():
    # Simulates continuous camera off with 30s heartbeat alerts, a page refresh, then camera off again
    transcript_data = {
        "start_time": "2026-09-07 11:15:02",
        "end_time": "2026-09-07 11:25:00",
        "integrity_log": [
            {"type": "camera_no_face", "timestamp": "11:15:16", "phase": "Greeting", "elapsed_seconds": 14, "elapsed_formatted": "00:14"},
            {"type": "camera_no_face", "timestamp": "11:15:47", "phase": "Greeting", "elapsed_seconds": 45, "elapsed_formatted": "00:45"},
            {"type": "camera_no_face", "timestamp": "11:16:17", "phase": "Greeting", "elapsed_seconds": 75, "elapsed_formatted": "01:15"},
            {"type": "camera_no_face", "timestamp": "11:16:47", "phase": "Greeting", "elapsed_seconds": 105, "elapsed_formatted": "01:45"},
            {"type": "camera_no_face", "timestamp": "11:17:17", "phase": "Greeting", "elapsed_seconds": 135, "elapsed_formatted": "02:15"},
            {"type": "camera_no_face", "timestamp": "11:17:47", "phase": "Greeting", "elapsed_seconds": 165, "elapsed_formatted": "02:45"},
            {"type": "camera_no_face", "timestamp": "11:18:17", "phase": "Role Confirmation", "elapsed_seconds": 195, "elapsed_formatted": "03:15"},
            {"type": "reconnect", "disconnect_duration_seconds": 40.0, "timestamp": "11:18:39", "phase": "Role Confirmation", "elapsed_seconds": 217, "elapsed_formatted": "03:37"},
            {"type": "camera_no_face", "timestamp": "11:18:48", "phase": "Role Confirmation", "elapsed_seconds": 226, "elapsed_formatted": "03:46"},
            {"type": "camera_no_face", "timestamp": "11:19:18", "phase": "Role Confirmation", "elapsed_seconds": 256, "elapsed_formatted": "04:16"},
        ],
    }

    events = extract_integrity_events(transcript_data)
    # 10 raw events must be collapsed into 3 clean rows!
    assert len(events) == 3

    # Row 1: Clubbed camera flags from 11:15:16 to 11:18:17 (3m 1s)
    assert events[0]["category"] == "Camera"
    assert "No face detected (sustained 3m 1s)" in events[0]["flag"]
    assert "16:45:16 – 16:48:17" in events[0]["timestamp_display"]
    assert "00:14 – 03:15" in events[0]["timestamp_display"]
    assert "Greeting → Role Confirmation" in events[0]["phase"]

    # Row 2: Page Refresh at 11:18:39
    assert events[1]["category"] == "Page Refresh"
    assert "Candidate reconnected (Session resumed after 40s)" in events[1]["flag"]
    assert events[1]["timestamp_display"] == "16:48:39 (03:37)"
    assert events[1]["phase"] == "Role Confirmation"

    # Row 3: Clubbed camera flags after refresh from 11:18:48 to 11:19:18 (30s)
    assert events[2]["category"] == "Camera"
    assert "No face detected (sustained 30s)" in events[2]["flag"]
    assert "16:48:48 – 16:49:18" in events[2]["timestamp_display"]


def test_camera_interval_remains_one_report_row_across_other_events():
    transcript_data = {
        "start_time": "2026-09-07 11:15:02",
        "end_time": "2026-09-07 11:25:00",
        "integrity_log": [
            {
                "type": "camera_no_face",
                "interval": True,
                "timestamp": "11:15:16",
                "end_timestamp": "11:20:16",
                "phase": "Greeting",
                "end_phase": "Role Confirmation",
                "elapsed_seconds": 14,
                "elapsed_formatted": "00:14",
                "end_elapsed_seconds": 314,
                "end_elapsed_formatted": "05:14",
            },
            {
                "type": "tab_switch",
                "timestamp": "11:17:00",
                "phase": "Greeting",
                "elapsed_seconds": 118,
                "elapsed_formatted": "01:58",
            },
            {
                "type": "page_refresh",
                "timestamp": "11:18:00",
                "phase": "Role Confirmation",
                "elapsed_seconds": 178,
                "elapsed_formatted": "02:58",
            },
        ],
    }

    events = extract_integrity_events(transcript_data)

    camera_events = [event for event in events if event["category"] == "Camera"]
    assert len(camera_events) == 1
    assert camera_events[0]["flag"] == "No face detected (sustained 5m 0s)"
    assert camera_events[0]["timestamp_display"] == "16:45:16 – 16:50:16<br/>(00:14 – 05:14)"
    assert len(events) == 3


def test_auto_end_reconnect_cap_exceeded_at_end_of_table():
    transcript_data = {
        "start_time": "2026-09-07 12:50:00",
        "end_time": "2026-09-07 13:04:30",
        "terminal_reason": "cap_exceeded",
        "auto_end_timestamp": "13:04:30",
        "integrity_log": [
            {
                "type": "reconnect",
                "reconnect_number": 1,
                "disconnect_duration_seconds": 10.0,
                "timestamp": "12:55:00",
                "phase": "Greeting",
                "elapsed_seconds": 300,
                "elapsed_formatted": "05:00",
            },
            {
                "type": "reconnect",
                "reconnect_number": 2,
                "disconnect_duration_seconds": 8.0,
                "timestamp": "13:00:00",
                "phase": "Experience Deep Dive",
                "elapsed_seconds": 600,
                "elapsed_formatted": "10:00",
            },
        ],
    }

    events = extract_integrity_events(transcript_data)
    assert len(events) == 3

    # Final event must be the auto-end closure
    auto_end_ev = events[-1]
    assert auto_end_ev["is_auto_end"] is True
    assert auto_end_ev["category"] == "Interview Closed"
    assert "Candidate reconnected more times than allowed; session was closed and cannot be rejoined" in auto_end_ev["flag"]
    assert auto_end_ev["timestamp"] == "13:04:30"
    assert "18:34:30" in auto_end_ev["timestamp_display"]


def test_auto_end_grace_expired_at_end_of_table():
    transcript_data = {
        "start_time": "2026-09-07 12:50:00",
        "end_time": "2026-09-07 12:56:40",
        "terminal_reason": "grace_expired",
        "auto_end_timestamp": "12:56:40",
        "integrity_log": [],
    }

    events = extract_integrity_events(transcript_data)
    assert len(events) == 1
    assert events[0]["is_auto_end"] is True
    assert events[0]["category"] == "Interview Closed"
    assert "Candidate lost connection and did not return in time; session was closed and cannot be rejoined" in events[0]["flag"]
    assert events[0]["timestamp"] == "12:56:40"


def test_auto_end_tab_switch_cap_exceeded_at_end_of_table():
    transcript_data = {
        "start_time": "2026-09-07 12:50:00",
        "end_time": "2026-09-07 12:55:20",
        "terminal_reason": "tab_switch_cap_exceeded",
        "auto_end_timestamp": "12:55:20",
        "integrity_log": [
            {
                "type": "tab_switch",
                "violation_number": 1,
                "timestamp": "12:51:00",
                "phase": "Greeting",
            },
            {
                "type": "tab_switch",
                "violation_number": 2,
                "timestamp": "12:53:00",
                "phase": "Greeting",
            },
            {
                "type": "tab_switch",
                "violation_number": 3,
                "timestamp": "12:55:20",
                "phase": "Greeting",
            },
        ],
    }

    events = extract_integrity_events(transcript_data)
    assert len(events) == 4
    assert events[-1]["is_auto_end"] is True
    assert events[-1]["category"] == "Interview Closed"
    assert "Candidate exceeded maximum allowed tab switches (3); session was closed and cannot be rejoined" in events[-1]["flag"]


def test_zero_integrity_flags_returns_empty():
    transcript_data = {
        "start_time": "2026-09-07 12:50:00",
        "end_time": "2026-09-07 13:10:00",
        "integrity_log": [],
    }
    events = extract_integrity_events(transcript_data)
    assert events == []


def test_build_pdf_with_integrity_flags_and_clean_state():
    mock_eval_data_with_flags = {
        "candidateData": {
            "name": "Jane Candidate",
            "jobRole": "Senior Python Developer",
            "email": "jane@example.com",
            "location": "New York, USA",
        },
        "evaluation_date": "2026-09-07T12:00:00",
        "interview_duration_formatted": "15m 30s",
        "interview_start": "12:50:00",
        "interview_end": "13:05:30",
        "overall_score": 82.5,
        "technical_average": 85.0,
        "soft_skills_average": 80.0,
        "technicalSkills": [{"name": "Python", "score": 88, "summary": "Strong core Python concepts"}],
        "softSkills": [{"name": "Communication", "score": 80, "summary": "Articulates thoughts well"}],
        "technicalStrengths": ["Deep knowledge of asyncio and memory profiling"],
        "technicalWeaknesses": ["Limited Kubernetes exposure"],
        "technicalImprovements": ["Docker orchestration"],
        "softStrengths": ["Clear articulation"],
        "softWeaknesses": [],
        "softImprovements": [],
        "negativeObservations": ["Switched away from tab twice"],
        "overallResult": "Strong candidate with comprehensive Python foundations.\n\nHire recommended.",
        "hiringRecommendation": "Strong candidate recommended for senior backend role.",
        "qa_by_phase": {
            "GREETING": [{"question": "Can you introduce yourself?", "answer": "I am a software engineer with 6 years experience."}]
        },
        "integrity_events": [
            {
                "timestamp": "12:51:43",
                "timestamp_display": "12:51:43 (01:43)",
                "category": "Camera",
                "flag": "No face detected (5.0s)",
                "phase": "Greeting",
                "is_auto_end": False,
            },
            {
                "timestamp": "12:52:34",
                "timestamp_display": "12:52:34 (02:34)",
                "category": "Tab",
                "flag": "Switched away (Strike 1 of 3)",
                "phase": "Greeting",
                "is_auto_end": False,
            },
            {
                "timestamp": "13:05:30",
                "timestamp_display": "13:05:30 (15:30)",
                "category": "Interview Closed",
                "flag": "Interview automatically closed: Candidate exceeded maximum allowed tab switches (3); session was closed and cannot be rejoined",
                "phase": "Closing",
                "is_auto_end": True,
            },
        ]
    }

    with tempfile.NamedTemporaryFile(suffix=".pdf", delete=False) as tf:
        pdf_path_with_flags = tf.name

    try:
        res = build_pdf(mock_eval_data_with_flags, pdf_path_with_flags)
        assert os.path.exists(res)
        assert os.path.getsize(res) > 1000
    finally:
        if os.path.exists(pdf_path_with_flags):
            os.remove(pdf_path_with_flags)

    # Test PDF with 0 flags (Clean state verification card)
    mock_eval_data_clean = dict(mock_eval_data_with_flags)
    mock_eval_data_clean["integrity_events"] = []

    with tempfile.NamedTemporaryFile(suffix=".pdf", delete=False) as tf:
        pdf_path_clean = tf.name

    try:
        res_clean = build_pdf(mock_eval_data_clean, pdf_path_clean)
        assert os.path.exists(res_clean)
        assert os.path.getsize(res_clean) > 1000
    finally:
        if os.path.exists(pdf_path_clean):
            os.remove(pdf_path_clean)
