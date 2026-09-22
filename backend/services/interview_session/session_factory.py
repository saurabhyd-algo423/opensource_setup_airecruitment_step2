"""
session_factory.py
===================
Builds a fresh interview session state dict:
  - _extract       — extracts matching skills + detects project bullets from resume/JD
  - create_session — builds the full session state dict (stored in
                      config.interview_sessions[sid])

Moved verbatim from interview_session.py (originally the "SKILL / PROJECT
EXTRACTION" and "SESSION CREATION" sections).
"""

import re
import datetime

from services.interview_session.prompts import SYS_PROMPT

# ══════════════════════════════════════════════════════════════════════════════
# SKILL / PROJECT EXTRACTION
# ══════════════════════════════════════════════════════════════════════════════

def _extract(resume: str, jd: str,
             jd_skills_meta: list = None,
             resume_skills_meta: list = None):
    """
    Extract matching skills from resume and JD, and detect project bullets
    from the resume.  Returns (resume_skills, jd_skills, projects).

    jd_skills_meta     — list from Cosmos JD metadata (required_skills +
                         nice_to_have_skills).  Used as-is for jd_skills.
    resume_skills_meta — list from Cosmos resume metadata (extracted_data.skills).
                         Used as-is for resume_skills.

    When both are provided, Cosmos metadata is the authoritative source —
    no substring scanning
    """
    rs, js, projs = [], [], []

    if jd_skills_meta is not None and resume_skills_meta is not None:
        # Use Cosmos metadata directly — no text scanning needed
        js = [s.strip().lower() for s in jd_skills_meta    if s and s.strip()]
        rs = [s.strip().lower() for s in resume_skills_meta if s and s.strip()]

    in_p, cur = False, []
    for line in resume.split("\n"):
        ll = line.lower()
        if any(x in ll for x in ["projects:", "project experience:", "key projects"]):
            in_p = True
            continue
        if in_p and line.strip():
            if line.strip()[0] in "-•*" or re.match(r"^\d+\.", line.strip()):
                if cur: projs.append(" ".join(cur))
                cur = [line.strip()]
            elif cur:
                cur.append(line.strip())
        elif in_p and not line.strip():
            in_p = False
            if cur: projs.append(" ".join(cur)); cur = []
    if cur: projs.append(" ".join(cur))

    # Fallback: grab any bullet lines from the whole resume
    if not projs:
        for line in resume.split("\n"):
            s = line.strip()
            if s and (s[0] in "-•*" or re.match(r"^\d+\.", s)):
                projs.append(s)
    return rs, js, projs


# ══════════════════════════════════════════════════════════════════════════════
# SESSION CREATION
# ══════════════════════════════════════════════════════════════════════════════

def create_session(resume: str, jd: str, candidate_name: str = "",
                   job_title: str = "", recruiter_comment_id=None,
                   jd_skills_meta: list = None,
                   resume_skills_meta: list = None) -> dict:
    """
    Build a fresh interview session state dict.
    The dict is stored in config.interview_sessions[sid].

    jd_skills_meta     — skills from Cosmos JD metadata (required_skills +
                         nice_to_have_skills). Used directly, no GPT call.
    resume_skills_meta — skills from Cosmos resume metadata (extracted_data.skills).
                         Used directly, no text scanning.
    Both follow the same pattern as recruiter_comment_id — sourced from
    the already-fetched Cosmos documents, no extra DB call needed.
    """
    rs, js, projs = _extract(resume, jd,
                             jd_skills_meta=jd_skills_meta,
                             resume_skills_meta=resume_skills_meta)
    ptd = min(3, max(1, len(projs))) if projs else 0

    recruiter_comment_block = (
        "RECRUITER'S NOTES FOR THIS INTERVIEW:\n"
        f"{recruiter_comment_id}\n"
        "Use these notes to guide your questions — make sure to probe the candidate\n"
        "on the areas or concerns the recruiter has highlighted above.\n\n"
    ) if recruiter_comment_id else ""

    sp = SYS_PROMPT.format(
        candidate_name=candidate_name or "the candidate",
        job_title=job_title or "the applied role",
        resume=resume, job_description=jd,
        resume_skills=", ".join(rs) or "not specified",
        jd_skills=", ".join(js) or "not specified",
        total_projects=len(projs), projects_to_discuss=ptd,
        recruiter_comment_block=recruiter_comment_block,
    )
    now = datetime.datetime.now()
    return {
        "candidate_name": candidate_name, "job_title": job_title,
        "resume": resume, "job_description": jd,
        "resume_skills": rs, "jd_skills": js, "projects": projs,
        "projects_to_discuss": ptd, "current_phase": 0, "qa_count": 0,
        "covered_skills": set(), "covered_jd": set(), "covered_projects": set(),
        "interview_start": now, "phase_start": now, "active": True,
        "conversation": [{"role": "system", "content": sp}],
        "transcription": [],
        "recruiter_comment_id": recruiter_comment_id,
        "transcription_blob_name": None,
        "final_folder_ts": None,
        "awaiting_role_confirmation": False,
        "last_spoken_text": "", "interrupt_word_idx": -1, "remaining_text": "",
        "reconnect_count": 0,
        "reconnect_history": [],
        "tab_switch_count": 0,
        "tab_switch_history": [],
        "last_active_timestamp": now,
        "active_connection_id": None,
        "flags": [],
        "integrity_log": [],
        "integrity_flags": [],
        "consent": {"agreed": False, "timestamp": None},
    }
