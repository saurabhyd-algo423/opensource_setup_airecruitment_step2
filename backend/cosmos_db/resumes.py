"""Resume reads."""
from .client import _fetch, _list, COSMOS_RESUME_CONTAINER
from .helpers import validate_id, _as_dict, _as_list
from .formatters import _build_resume_text


def fetch_resume(resume_id: str) -> dict:
    """
    Fetch a resume document from Cosmos DB.

    Args:
        resume_id — the document id exactly as stored in Cosmos.
                    Example: "AJAY_BONGANE_9eeff9c6-720c-4e6e-ac29-f2f81e24f9ad"

    Schema (from your Cosmos container):
        doc["metadata"]["candidate_name"]
        doc["metadata"]["extracted_data"]["contact"]
        doc["metadata"]["extracted_data"]["skills"]
        doc["metadata"]["extracted_data"]["experience"]
        doc["metadata"]["extracted_data"]["education"]
        doc["metadata"]["extracted_data"]["projects"]
        doc["metadata"]["extracted_data"]["certifications"]
        doc["metadata"]["extracted_data"]["other"]
        doc["metadata"]["extracted_data"]["summary"]
        doc["metadata"]["extracted_data"]["total_experience_display"]

    Returns a JSON-serializable dict with all resume fields plus
    "resume_text" (formatted plain-text string for the AI interviewer).
    """
    doc_id   = validate_id(resume_id, "Resume ID")
    raw      = _fetch(COSMOS_RESUME_CONTAINER, doc_id)

    # metadata may be a nested dict OR a JSON string — _as_dict handles both
    metadata = _as_dict(raw.get("metadata", {}))
    exdata   = _as_dict(metadata.get("extracted_data", {}))

    candidate_name = metadata.get("candidate_name", "Unknown Candidate")
    contact        = _as_dict(exdata.get("contact", {}))
    skills         = _as_list(exdata.get("skills", []))
    experience     = _as_list(exdata.get("experience", []))
    education      = _as_list(exdata.get("education", []))
    projects       = _as_list(exdata.get("projects", []))
    certifications = _as_list(exdata.get("certifications", []))
    other          = _as_dict(exdata.get("other", {}))
    summary        = exdata.get("summary", "") or ""

    resume_text = _build_resume_text(
        name=candidate_name, contact=contact, summary=summary,
        skills=skills, experience=experience, education=education,
        projects=projects, certifications=certifications,
        exp_display=exdata.get("total_experience_display", ""),
    )

    print(f"[CosmosDB] Resume loaded  candidate='{candidate_name}'  "
          f"skills={len(skills)}  exp={len(experience)}  projects={len(projects)}")

    return {
        "id":                        raw.get("id", doc_id),
        "candidate_name":            candidate_name,
        "contact":                   contact,
        "summary":                   summary,
        "skills":                    skills,
        "experience":                experience,
        "education":                 education,
        "projects":                  projects,
        "certifications":            certifications,
        "languages":                 other.get("languages", []),
        "hobbies":                   other.get("hobbies", []),
        "total_experience_months":   exdata.get("total_experience_months", 0),
        "total_experience_years":    exdata.get("total_experience_years", 0.0),
        "total_experience_display":  exdata.get("total_experience_display", ""),
        "resume_text":               resume_text,
        "raw":                       raw,
    }


def list_all_resumes(limit: int = 100) -> list:
    """
    List all resume documents from Cosmos (up to `limit`).
    Returns: [ { "id", "candidate_name", "source_file" }, ... ]
    Use /api/debug/resumes to call this and see what IDs exist.
    """
    return [
        {
            "id":             d.get("id", ""),
            "candidate_name": _as_dict(d.get("metadata", {})).get("candidate_name", "Unknown"),
            "source_file":    _as_dict(d.get("metadata", {})).get("source_file", ""),
        }
        for d in _list(COSMOS_RESUME_CONTAINER, limit)
    ]
