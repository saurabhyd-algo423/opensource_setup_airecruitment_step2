"""Fetchers that join a resume with its job description in one call —
these are what routes_interview and the evaluation flow actually call."""
from .client import _list, COSMOS_JD_CONTAINER
from .helpers import _as_dict, _as_list
from .resumes import fetch_resume
from .jobs import fetch_jd


def fetch_resume_with_best_jd(resume_id: str) -> dict:
    """
    Fetch a resume by ID, then automatically select the best-matching JD
    from the JD container based on skill overlap with the resume.

    No jd_id is needed from the caller — the JD is resolved automatically.

    Selection strategy:
      1. Fetch the resume.
      2. List all JDs (up to 100).
      3. Score each JD by counting how many of its required_skills appear
         in the candidate's resume text (case-insensitive).
      4. Pick the highest-scoring JD.  Ties broken by whichever appears first.
      5. If no JDs exist, raises KeyError with a clear message.

    Returns the same dict shape as fetch_resume_and_jd() so the rest of
    main.py (create_session, etc.) needs no changes.
    """
    resume_data = fetch_resume(resume_id)
    resume_text_lower = resume_data["resume_text"].lower()

    # List all JDs — metadata only (light query)
    jd_docs = _list(COSMOS_JD_CONTAINER, limit=100)
    if not jd_docs:
        raise KeyError(
            "No job descriptions found in Cosmos DB.\n"
            "  Make sure COSMOS_JD_CONTAINER is set correctly in .env and "
            "that at least one JD document exists."
        )

    # Score each JD by skill overlap
    best_doc  = None
    best_score = -1
    for doc in jd_docs:
        meta     = _as_dict(doc.get("metadata", {}))
        skills   = _as_list(meta.get("required_skills", []))
        # also check raw_text for any keyword hits
        raw_text = (meta.get("raw_text", "") or "").lower()
        score    = sum(
            1 for s in skills
            if s.lower() in resume_text_lower or s.lower() in raw_text
        )
        if score > best_score:
            best_score = score
            best_doc   = doc

    # Fetch the full best JD document
    best_jd_id = best_doc.get("id", "")
    print(f"[CosmosDB] Auto-selected JD  id='{best_jd_id}'  skill_overlap={best_score}")
    jd_data = fetch_jd(best_jd_id)

    return {
        "candidate_name":  resume_data["candidate_name"],
        "job_title":       jd_data["job_title"],
        "resume":          resume_data["resume_text"],
        "job_description": jd_data["jd_text"],
        "resume_data":     resume_data,
        "jd_data":         jd_data,
        "avatar":          resume_data["raw"].get("avatar", {}),
    }


def fetch_resume_and_jd(resume_id: str, jd_id: str) -> dict:
    """
    Fetch both resume and JD from Cosmos DB in one call.

    IDs come from the HTTP request — nothing is hardcoded.
    Example:
        resume_id = "AJAY_BONGANE_9eeff9c6-720c-4e6e-ac29-f2f81e24f9ad"
        jd_id     = "Data_Scientist_007da85d-73a5-45d9-ad90-311769687924"

    Returns the dict that create_session() in main.py expects:
        {
          "candidate_name":  str,
          "job_title":       str,
          "resume":          str,   # formatted resume text for the AI
          "job_description": str,   # formatted JD text for the AI
          "resume_data":     dict,  # full fetch_resume() result
          "jd_data":         dict,  # full fetch_jd() result
        }
    """
    resume_data = fetch_resume(resume_id)
    jd_data     = fetch_jd(jd_id)
    return {
        "candidate_name":  resume_data["candidate_name"],
        "job_title":       jd_data["job_title"],
        "resume":          resume_data["resume_text"],
        "job_description": jd_data["jd_text"],
        "resume_data":     resume_data,
        "jd_data":         jd_data,
        "avatar":          resume_data["raw"].get("avatar", {}),
    }


def fetch_resume_with_linked_jd(resume_id: str) -> dict:
    """
    Fetch a resume by ID, then fetch the JD using the ``jd_id`` field
    that is stored directly on the resume document.

    Resume schema (top-level field):
        {
          "id":    "Aashay_Vaidya_f6b8b2e8-...",
          "jd_id": "Senior_Data_Scientist_7a8b9c0d-...",   ← used here
          "metadata": { ... },
          ...
        }

    Raises:
        KeyError  — if the resume has no ``jd_id`` field or it is empty
        KeyError  — if the JD document cannot be found
        ValueError — if resume_id is invalid
    """
    resume_data = fetch_resume(resume_id)
    raw_doc     = resume_data["raw"]

    # Read jd_id from the top-level resume document
    jd_id = (raw_doc.get("jd_id") or "").strip()
    if not jd_id:
        raise KeyError(
            f"Resume '{resume_id}' has no 'jd_id' field.\n"
            f"  Make sure the resume document in Cosmos DB contains a top-level "
            f"'jd_id' field pointing to the matched job description."
        )

    print(f"[CosmosDB] Resume '{resume_id}' -> linked jd_id='{jd_id}'")
    jd_data = fetch_jd(jd_id)

    # recruiter_comment_id is optional — None when no comment was added at JD upload time.
    recruiter_comment_id = jd_data.get("recruiter_comments") or None

    return {
        "candidate_name":       resume_data["candidate_name"],
        "job_title":            jd_data["job_title"],
        "resume":               resume_data["resume_text"],
        "job_description":      jd_data["jd_text"],
        "resume_data":          resume_data,
        "jd_data":              jd_data,
        "jd_id":                jd_id,
        "recruiter_comment_id": recruiter_comment_id,
        "avatar":               resume_data["raw"].get("avatar", {}),
    }
