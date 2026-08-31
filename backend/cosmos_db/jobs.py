"""Job description reads."""
from .client import _fetch, _list, COSMOS_JD_CONTAINER
from .helpers import validate_id, _as_dict, _as_list
from .formatters import _build_jd_text


def fetch_jd(jd_id: str) -> dict:
    """
    Fetch a JD document from Cosmos DB.

    Args:
        jd_id — the document id exactly as stored in Cosmos.
                 Example: "Data_Scientist_007da85d-73a5-45d9-ad90-311769687924"

    Returns a JSON-serializable dict with all JD fields plus
    "jd_text" (formatted string for the AI interviewer).
    """
    doc_id   = validate_id(jd_id, "JD ID")
    raw      = _fetch(COSMOS_JD_CONTAINER, doc_id)
    # metadata may be a nested dict OR a JSON string — _as_dict handles both
    metadata = _as_dict(raw.get("metadata", {}))

    job_title        = metadata.get("title", "Open Position") or "Open Position"
    raw_text         = metadata.get("raw_text", "") or ""
    required_skills  = _as_list(metadata.get("required_skills", []))
    nice_to_have     = _as_list(metadata.get("nice_to_have_skills", []))
    responsibilities = _as_list(metadata.get("responsibilities", []))
    req_years        = metadata.get("required_years_experience")
    pref_years       = metadata.get("preferred_years_experience")
    seniority        = metadata.get("seniority", "") or ""
    domain           = metadata.get("domain", "") or ""
    edu_req          = metadata.get("education_requirement", "") or ""
    location         = metadata.get("location", "") or ""

    jd_text = (raw_text.strip() if raw_text and raw_text.strip()
               else _build_jd_text(
                   title=job_title, seniority=seniority, domain=domain,
                   location=location, required_skills=required_skills,
                   nice_to_have=nice_to_have, responsibilities=responsibilities,
                   req_years=req_years, pref_years=pref_years, edu_req=edu_req,
               ))

    # recruiter_comments is a top-level optional field on the JD document.
    # It is None when the recruiter left no comment at upload time.
    recruiter_comments = raw.get("recruiter_comments") or None

    avatar = raw.get("avatar") or {}

    print(f"[CosmosDB] JD loaded  title='{job_title}'  "
          f"required_skills={len(required_skills)}  "
          f"recruiter_comments={'yes' if recruiter_comments else 'none'}")

    return {
        "id":                         raw.get("id", doc_id),
        "job_title":                  job_title,
        "seniority":                  seniority,
        "domain":                     domain,
        "location":                   location,
        "required_years_experience":  req_years,
        "preferred_years_experience": pref_years,
        "education_requirement":      edu_req,
        "required_skills":            required_skills,
        "nice_to_have_skills":        nice_to_have,
        "responsibilities":           responsibilities,
        "raw_text":                   raw_text,
        "jd_text":                    jd_text,
        "recruiter_comments":         recruiter_comments,
        "avatar":                     avatar,
        "raw":                        raw,
    }


def list_all_jds(limit: int = 100) -> list:
    """
    List all JD documents from Cosmos (up to `limit`).
    Returns: [ { "id", "title", "source_file" }, ... ]
    Use /api/debug/jds to call this and see what IDs exist.
    """
    return [
        {
            "id":          d.get("id", ""),
            "title":       _as_dict(d.get("metadata", {})).get("title", "Unknown"),
            "source_file": _as_dict(d.get("metadata", {})).get("source_file", ""),
        }
        for d in _list(COSMOS_JD_CONTAINER, limit)
    ]
