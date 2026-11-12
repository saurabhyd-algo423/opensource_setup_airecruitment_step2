"""
Transcript quality helpers: interview duration, Q&A grouping by phase, and
counting how many candidate answers actually had substance.

PHASE_ORDER imports the single source of truth from the refactored service
package instead of the legacy monolithic interview_session module.
"""
from collections import OrderedDict
import datetime
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List

from services.interview_session import PHASES as PHASE_ORDER

_INDIA_TIMEZONE = timezone(timedelta(hours=5, minutes=30), name="IST")


def _format_ist_timestamp(value: Any) -> str:
    """Format a UTC timestamp as an IST clock time for report display."""
    raw = str(value or "").strip()
    if not raw:
        return ""

    try:
        if "T" in raw or " " in raw:
            parsed = datetime.fromisoformat(raw.replace("Z", "+00:00"))
        else:
            parsed = datetime.strptime(raw.split(".")[0], "%H:%M:%S")
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=timezone.utc)
        return parsed.astimezone(_INDIA_TIMEZONE).strftime("%H:%M:%S")
    except ValueError:
        return raw


def extract_interview_duration(transcript_data: Dict[str, Any]) -> Dict[str, Any]:
    """
    Extract interview duration from transcript JSON.
    Strategy 1: top-level start_time / end_time.
    Strategy 2: first / last utterance timestamp.
    """
    result = {
        "interview_start": None, "interview_end": None,
        "duration_seconds": None, "duration_formatted": None,
        "duration_source": "unavailable",
    }

    def _fmt(s):
        h, r = divmod(s, 3600); m, s = divmod(r, 60)
        return f"{h}h {m}m" if h else (f"{m}m {s}s" if m else f"{s}s")

    raw_start = transcript_data.get("start_time")
    raw_end   = transcript_data.get("end_time")
    if raw_start and raw_end:
        for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%dT%H:%M:%S", "%Y-%m-%d %H:%M:%S.%f"):
            try:
                diff = int((datetime.strptime(raw_end, fmt) - datetime.strptime(raw_start, fmt)).total_seconds())
                if diff >= 0:
                    result.update({"interview_start": raw_start, "interview_end": raw_end,
                                   "duration_seconds": diff, "duration_formatted": _fmt(diff),
                                   "duration_source": "start_time/end_time fields"})
                    return result
            except ValueError:
                continue

    utterances = transcript_data.get("transcription", [])
    if isinstance(utterances, list) and len(utterances) >= 2:
        first_ts, last_ts = utterances[0].get("timestamp"), utterances[-1].get("timestamp")
        if first_ts and last_ts:
            for fmt in ("%H:%M:%S", "%H:%M:%S.%f", "%M:%S"):
                try:
                    diff = int((datetime.strptime(last_ts, fmt) - datetime.strptime(first_ts, fmt)).total_seconds())
                    if diff < 0: diff += 86400
                    result.update({"interview_start": first_ts, "interview_end": last_ts,
                                   "duration_seconds": diff, "duration_formatted": _fmt(diff),
                                   "duration_source": "first/last utterance timestamps"})
                    return result
                except ValueError:
                    continue
    return result


def extract_qa_by_phase(transcript_data: Dict[str, Any]) -> Dict[str, list]:
    """
    Parse utterance list into Q&A pairs grouped and ordered by phase.
    Pairs consecutive AI -> Candidate turns. AI turns without a reply get answer=None.
    """
    utterances = transcript_data.get("transcription", [])
    if not isinstance(utterances, list) or not utterances:
        return {}

    phase_utterances: Dict[str, list] = OrderedDict()
    for u in utterances:
        if isinstance(u, dict):
            phase_utterances.setdefault(u.get("phase", "UNKNOWN").upper(), []).append(u)

    qa_by_phase: Dict[str, list] = {}
    for phase, turns in phase_utterances.items():
        pairs, i = [], 0
        while i < len(turns):
            turn = turns[i]
            if (turn.get("speaker") or "").strip().upper() == "AI":
                answer = None
                if i + 1 < len(turns) and (turns[i+1].get("speaker") or "").strip().upper() == "CANDIDATE":
                    answer = turns[i+1].get("text", "").strip()
                    i += 1
                pairs.append({"question": turn.get("text","").strip(),
                               "answer": answer,
                               "timestamp": _format_ist_timestamp(turn.get("timestamp", ""))})
            i += 1
        if pairs:
            qa_by_phase[phase] = pairs

    ordered: Dict[str, list] = {}
    for phase in PHASE_ORDER:
        if phase in qa_by_phase: ordered[phase] = qa_by_phase[phase]
    for phase in qa_by_phase:
        if phase not in ordered: ordered[phase] = qa_by_phase[phase]
    return ordered


def count_meaningful_answers(transcript_data: Dict[str, Any]) -> int:
    """
    Count candidate responses that have meaningful technical/substantive content.
    Filters out:
    - Responses that are ONLY short non-answers: "yes", "no", "okay", "sure", "thanks"
    - Responses with explicit "I don't know" / "no knowledge" phrases
    - Responses that are way too short (< 5 words) UNLESS they contain substantive content
    """
    utterances = transcript_data.get("transcription", [])
    if not isinstance(utterances, list):
        return 0

    # Phrases that indicate lack of knowledge or disengagement
    blocker_phrases = [
        "i don't know", "don't know", "no idea", "no knowledge", "not sure",
        "i'm not sure", "unsure", "can't say", "no clue", "beats me",
        "end interview", "end session", "that's all", "i'm done"
    ]

    # Responses that are ONLY one of these are not meaningful
    single_word_nonresponses = [
        "yes", "no", "ok", "okay", "sure", "thanks", "thank you",
        "right", "got it", "understood"
    ]

    meaningful_count = 0

    for utterance in utterances:
        if not isinstance(utterance, dict):
            continue
        if (utterance.get("speaker") or "").strip().upper() != "CANDIDATE":
            continue

        text = (utterance.get("text") or "").strip()
        if not text:
            continue

        text_lower = text.lower()

        # Filter 1: Has blocker phrase = not meaningful
        if any(phrase in text_lower for phrase in blocker_phrases):
            continue

        # Filter 2: Is ONLY a single-word non-response = not meaningful
        if text_lower in single_word_nonresponses or text_lower.rstrip('.!?,') in single_word_nonresponses:
            continue

        # Filter 3: Too short (< 4 words) = not meaningful
        if len(text.split()) < 4:
            continue

        meaningful_count += 1

    return meaningful_count


def extract_integrity_events(transcript_data: Dict[str, Any]) -> List[Dict[str, Any]]:
    """
    Extracts, normalizes, and sorts all anti-cheating / integrity events across
    Camera, Tab Switch, Page Refresh (Reconnect), and Auto-End into a unified narrative.
    Renders camera condition intervals as single 'from – to' rows.
    """
    start_dt = None
    raw_start = transcript_data.get("start_time") or transcript_data.get("interview_start")
    if raw_start:
        for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%dT%H:%M:%S", "%Y-%m-%d %H:%M:%S.%f"):
            try:
                start_dt = datetime.strptime(str(raw_start), fmt)
                break
            except Exception:
                continue

    raw_events = [dict(event) for event in transcript_data.get("integrity_log", [])]

    # Fallback: merge legacy history lists if integrity_log is empty
    if not raw_events:
        for tab_ev in transcript_data.get("tab_switch_history", []):
            raw_events.append({
                "type": "tab_switch",
                "violation_number": tab_ev.get("violation_number", 1),
                "timestamp": tab_ev.get("timestamp", "").split("T")[-1][:8] if "T" in tab_ev.get("timestamp", "") else tab_ev.get("timestamp", ""),
                "elapsed_seconds": tab_ev.get("elapsed_seconds"),
                "elapsed_formatted": tab_ev.get("elapsed_formatted"),
                "phase": tab_ev.get("phase", "General"),
            })
        for rec_ev in transcript_data.get("reconnect_history", []):
            raw_events.append({
                "type": "reconnect",
                "disconnect_duration_seconds": rec_ev.get("disconnect_duration_seconds", 0),
                "timestamp": rec_ev.get("timestamp", "").split("T")[-1][:8] if "T" in rec_ev.get("timestamp", "") else rec_ev.get("timestamp", ""),
                "elapsed_seconds": rec_ev.get("elapsed_seconds"),
                "elapsed_formatted": rec_ev.get("elapsed_formatted"),
                "phase": rec_ev.get("phase", "General"),
            })
        for cam_ev in transcript_data.get("integrity_flags", []):
            raw_events.append({
                "type": f"camera_{cam_ev.get('flag_type', 'unknown')}",
                "duration_ms": cam_ev.get("duration_ms", 0),
                "timestamp": cam_ev.get("timestamp", ""),
                "phase": cam_ev.get("phase", "General"),
            })

    # ── 1. Parse individual events ──
    parsed_events: List[Dict[str, Any]] = []
    has_auto_end = False
    last_transcript_phase = next(
        (
            turn.get("phase")
            for turn in reversed(transcript_data.get("transcription", []))
            if isinstance(turn, dict) and turn.get("phase")
        ),
        None,
    )

    for ev in raw_events:
        ev_type = str(ev.get("type", "")).lower()
        raw_ts = str(ev.get("timestamp", "")).strip()
        time_part = raw_ts.split(" ")[-1][:8] if " " in raw_ts else raw_ts[:8]

        phase_raw = ev.get("phase", "—")
        phase_str = str(phase_raw).replace("_", " ").title() if phase_raw else "—"

        elapsed_sec = ev.get("elapsed_seconds")
        elapsed_fmt = ev.get("elapsed_formatted")

        # Compute elapsed time if missing but start_dt and time_part exist
        if elapsed_sec is None and start_dt and time_part:
            try:
                parsed_t = datetime.strptime(time_part[:8], "%H:%M:%S").time()
                event_dt = datetime.combine(start_dt.date(), parsed_t)
                if event_dt < start_dt:
                    event_dt += timedelta(days=1)
                elapsed_sec = max(0, int((event_dt - start_dt).total_seconds()))
            except Exception:
                pass

        if elapsed_sec is not None and not elapsed_fmt:
            mins, secs = divmod(int(elapsed_sec), 60)
            elapsed_fmt = f"{mins:02d}:{secs:02d}"

        interval_end_time = ev.get("end_timestamp")
        interval_end_elapsed = ev.get("end_elapsed_formatted")
        interval_end_phase = ev.get("end_phase")
        if ev.get("interval") and not interval_end_time:
            raw_end = str(transcript_data.get("end_time") or "").strip()
            interval_end_time = raw_end.split(" ")[-1][:8] if raw_end else None
            interval_end_phase = interval_end_phase or last_transcript_phase or phase_raw
            if start_dt and raw_end:
                try:
                    end_dt = datetime.strptime(raw_end, "%Y-%m-%d %H:%M:%S")
                    end_elapsed = max(0, int((end_dt - start_dt).total_seconds()))
                    mins, secs = divmod(end_elapsed, 60)
                    interval_end_elapsed = f"{mins:02d}:{secs:02d}"
                except ValueError:
                    pass

        # ── Map category & base flag ──
        category = "General"
        base_flag = ""
        is_auto_end = False
        clubbable = False

        if "auto_end" in ev_type:
            category = "Interview Closed"
            is_auto_end = True
            has_auto_end = True
            reason_text = ev.get("reason_text") or ev.get("terminal_reason") or "Interview automatically closed by system"
            base_flag = f"Interview automatically closed: {reason_text}"

        elif "no_face" in ev_type:
            category = "Camera"
            base_flag = "No face detected"
            clubbable = True

        elif "gaze_away" in ev_type:
            category = "Camera"
            base_flag = "Sustained gaze away"
            clubbable = True

        elif "multiple_faces" in ev_type:
            category = "Camera"
            base_flag = "Multiple faces detected"
            clubbable = True

        elif "fullscreen" in ev_type:
            category = "Fullscreen"
            base_flag = "Exited fullscreen"

        elif "tab" in ev_type:
            category = "Tab"
            base_flag = "Switched away"

        elif "page_refresh" in ev_type:
            category = "Page Refresh"
            base_flag = "Candidate refreshed the page"

        elif "reconnect" in ev_type:
            category = "Page Refresh"
            disc_sec = ev.get("disconnect_duration_seconds")
            if disc_sec:
                base_flag = f"Candidate reconnected (Session resumed after {disc_sec:.0f}s)"
            else:
                base_flag = "Candidate reconnected"

        else:
            category = "Integrity"
            base_flag = ev.get("flag") or ev_type

        parsed_events.append({
            "timestamp": time_part,
            "elapsed_seconds": elapsed_sec if elapsed_sec is not None else 99999,
            "elapsed_formatted": elapsed_fmt,
            "category": category,
            "base_flag": base_flag,
            "phase": phase_str,
            "is_auto_end": is_auto_end,
            "clubbable": clubbable,
            "interval_end_time": interval_end_time,
            "interval_end_elapsed": interval_end_elapsed,
            "interval_end_phase": (
                str(interval_end_phase).replace("_", " ").title()
                if interval_end_phase else phase_str
            ),
        })

    # ── 2. Sort strictly by clock TIMESTAMP ──
    def _clock_sort_key(item):
        if item.get("is_auto_end"):
            return (1, "99:99:99")
        return (0, item.get("timestamp", ""))

    parsed_events.sort(key=_clock_sort_key)

    # ── 3. Club contiguous repeating events ──
    clubbed_groups: List[Dict[str, Any]] = []

    for ev in parsed_events:
        if ev.get("is_auto_end"):
            clubbed_groups.append({
                "category": ev["category"],
                "base_flag": ev["base_flag"],
                "start_time": ev["timestamp"],
                "end_time": ev["timestamp"],
                "start_elapsed": ev["elapsed_formatted"],
                "end_elapsed": ev["elapsed_formatted"],
                "start_phase": ev["phase"],
                "end_phase": ev["phase"],
                "count": 1,
                "is_auto_end": True,
                "clubbable": False,
            })
            continue

        if ev.get("interval_end_time"):
            clubbed_groups.append({
                "category": ev["category"],
                "base_flag": ev["base_flag"],
                "start_time": ev["timestamp"],
                "end_time": ev["interval_end_time"],
                "start_elapsed": ev["elapsed_formatted"],
                "end_elapsed": ev["interval_end_elapsed"],
                "start_phase": ev["phase"],
                "end_phase": ev["interval_end_phase"],
                "count": 2 if ev["timestamp"] != ev["interval_end_time"] else 1,
                "is_auto_end": False,
                "clubbable": False,
            })
            continue

        if clubbed_groups and ev.get("clubbable"):
            last = clubbed_groups[-1]
            if last.get("clubbable") and last["category"] == ev["category"] and last["base_flag"] == ev["base_flag"]:
                # Check gap between last event time and this event time (e.g. <= 60 seconds)
                time_gap = 0
                try:
                    t1 = datetime.strptime(last["end_time"], "%H:%M:%S")
                    t2 = datetime.strptime(ev["timestamp"], "%H:%M:%S")
                    time_gap = (t2 - t1).total_seconds()
                except Exception:
                    time_gap = 0

                if 0 <= time_gap <= 60:
                    last["end_time"] = ev["timestamp"]
                    last["end_elapsed"] = ev["elapsed_formatted"]
                    last["end_phase"] = ev["phase"]
                    last["count"] += 1
                    continue

        clubbed_groups.append({
            "category": ev["category"],
            "base_flag": ev["base_flag"],
            "start_time": ev["timestamp"],
            "end_time": ev["timestamp"],
            "start_elapsed": ev["elapsed_formatted"],
            "end_elapsed": ev["elapsed_formatted"],
            "start_phase": ev["phase"],
            "end_phase": ev["phase"],
            "count": 1,
            "is_auto_end": False,
            "clubbable": ev.get("clubbable", False),
        })

    # ── 4. Format final output rows ──
    normalized: List[Dict[str, Any]] = []

    for grp in clubbed_groups:
        start_ts = grp["start_time"]
        end_ts = grp["end_time"]
        start_el = grp["start_elapsed"]
        end_el = grp["end_elapsed"]
        base_flag = grp["base_flag"]
        start_phase = grp["start_phase"]
        end_phase = grp["end_phase"]
        count = grp["count"]
        is_auto_end = grp["is_auto_end"]

        if count > 1 and start_ts != end_ts:
            # Calculate sustained duration
            span_sec = 0
            try:
                t1 = datetime.strptime(start_ts, "%H:%M:%S")
                t2 = datetime.strptime(end_ts, "%H:%M:%S")
                span_sec = max(0, int((t2 - t1).total_seconds()))
            except Exception:
                pass

            m, s = divmod(span_sec, 60)
            span_str = f"{m}m {s}s" if m else f"{s}s"
            flag_text = f"{base_flag} (sustained {span_str})"

            start_display = _format_ist_timestamp(start_ts)
            end_display = _format_ist_timestamp(end_ts)
            if start_el and end_el and start_el != end_el:
                ts_display = f"{start_display} – {end_display}<br/>({start_el} – {end_el})"
            elif start_el:
                ts_display = f"{start_display} – {end_display}<br/>({start_el})"
            else:
                ts_display = f"{start_display} – {end_display}"

            phase_text = f"{start_phase} → {end_phase}" if start_phase != end_phase and end_phase != "—" else start_phase

        else:
            flag_text = base_flag
            start_display = _format_ist_timestamp(start_ts)
            ts_display = f"{start_display} ({start_el})" if start_el else start_display
            phase_text = start_phase

        normalized.append({
            "timestamp": start_ts,
            "timestamp_display": ts_display,
            "category": grp["category"],
            "flag": flag_text,
            "phase": phase_text,
            "is_auto_end": is_auto_end,
        })

    # ── 5. Auto-end terminal check (if not already logged) ──
    term_reason = transcript_data.get("terminal_reason")
    auto_reason = transcript_data.get("auto_end_reason")
    flags_list = [str(f) for f in transcript_data.get("flags", [])]
    if not has_auto_end and (term_reason or auto_reason or any("HARD_STOP" in f for f in flags_list) or any("CANDIDATE_EXITED" in f for f in flags_list)):
        if not auto_reason:
            if term_reason == "tab_switch_cap_exceeded" or "HARD_STOP_TAB_SWITCH_CAP_EXCEEDED" in flags_list:
                auto_reason = "Candidate exceeded maximum allowed tab switches (3); session was closed and cannot be rejoined"
            elif term_reason in ("grace_expired", "lockdown_grace_expired") or any(f in flags_list for f in ("HARD_STOP_GRACE_EXPIRED", "HARD_STOP_LOCKDOWN_GRACE_EXPIRED")):
                auto_reason = "Candidate lost connection and did not return in time; session was closed and cannot be rejoined"
            elif term_reason == "candidate_exit" or "CANDIDATE_EXITED_LOCKDOWN" in flags_list:
                auto_reason = "Candidate chose to exit the interview early; session was closed"
            elif term_reason in ("cap_exceeded", "reconnect_cap_exceeded") or "HARD_STOP_RECONNECT_CAP_EXCEEDED" in flags_list:
                auto_reason = "Candidate reconnected more times than allowed; session was closed and cannot be rejoined"
            else:
                auto_reason = "Session was closed by system policy and cannot be rejoined"

        auto_ts = transcript_data.get("auto_end_timestamp") or transcript_data.get("end_time") or ""
        time_part = auto_ts.split(" ")[-1][:8] if " " in auto_ts else auto_ts[:8]
        if not time_part:
            time_part = datetime.now().strftime("%H:%M:%S")

        auto_elapsed_fmt = None
        if start_dt and time_part:
            try:
                parsed_t = datetime.strptime(time_part[:8], "%H:%M:%S").time()
                e_dt = datetime.combine(start_dt.date(), parsed_t)
                if e_dt < start_dt: e_dt += timedelta(days=1)
                auto_elapsed_sec = max(0, int((e_dt - start_dt).total_seconds()))
                mins, secs = divmod(auto_elapsed_sec, 60)
                auto_elapsed_fmt = f"{mins:02d}:{secs:02d}"
            except Exception:
                pass

        display_time = _format_ist_timestamp(auto_ts or time_part)
        ts_disp = f"{display_time} ({auto_elapsed_fmt})" if auto_elapsed_fmt else display_time
        last_phase = normalized[-1]["phase"] if normalized else "Closing"

        normalized.append({
            "timestamp": time_part,
            "timestamp_display": ts_disp,
            "category": "Interview Closed",
            "flag": f"Interview automatically closed: {auto_reason}",
            "phase": last_phase,
            "is_auto_end": True,
        })

    return normalized
