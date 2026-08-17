"""Plain-text formatters that turn a parsed resume/JD into the strings the
AI interviewer prompts are built from."""


def _build_resume_text(name, contact, summary, skills, experience,
                       education, projects, certifications, exp_display) -> str:
    L = []
    L.append(name)
    if contact.get("email"):    L.append(f"Email    : {contact['email']}")
    if contact.get("phone"):    L.append(f"Phone    : {contact['phone']}")
    if contact.get("location"): L.append(f"Location : {contact['location']}")
    if contact.get("linkedin"): L.append(f"LinkedIn : {contact['linkedin']}")
    if exp_display:             L.append(f"Total Exp: {exp_display}")
    L.append("")
    if summary:
        L.append("Summary:")
        L.append(f"  {summary}")
        L.append("")
    if skills:
        L.append("Skills:")
        L.append("  " + ", ".join(skills))
        L.append("")
    if education:
        L.append("Education:")
        for e in education:
            line = f"  {e.get('degree','')}"
            if e.get("institution"):     line += f", {e['institution']}"
            if e.get("graduation_year"): line += f" ({e['graduation_year']})"
            if e.get("score_value") and e.get("score_type"):
                line += f" — {e['score_type']}: {e['score_value']}"
            L.append(line)
        L.append("")
    if experience:
        L.append("Experience:")
        for e in experience:
            end    = "Present" if e.get("is_present") else (e.get("end_date") or "")
            header = f"  {e.get('title','')}"
            if e.get("company"):          header += f" — {e['company']}"
            if e.get("start_date"):       header += f" ({e['start_date']}"
            if end:                       header += f" – {end}"
            if e.get("start_date"):       header += ")"
            if e.get("duration_display"): header += f" [{e['duration_display']}]"
            L.append(header)
            for desc in e.get("description", []):
                L.append(f"    • {desc}")
        L.append("")
    if projects:
        L.append("Projects:")
        for p in projects:
            L.append(f"  • {p.get('name','')}")
            if p.get("description"):  L.append(f"    {p['description']}")
            if p.get("technologies"): L.append(f"    Tech: {', '.join(p['technologies'])}")
        L.append("")
    if certifications:
        L.append("Certifications:")
        for c in certifications:
            if isinstance(c, dict):
                parts = [c.get("name","")]
                if c.get("issuer"): parts.append(c["issuer"])
                if c.get("year"):   parts.append(str(c["year"]))
                L.append("  • " + " — ".join(p for p in parts if p))
            else:
                L.append(f"  • {c}")
        L.append("")
    return "\n".join(L).strip()


def _build_jd_text(title, seniority, domain, location, required_skills,
                   nice_to_have, responsibilities, req_years, pref_years, edu_req) -> str:
    L = []
    L.append(title)
    if seniority: L.append(f"Seniority : {seniority}")
    if domain:    L.append(f"Domain    : {domain}")
    if location:  L.append(f"Location  : {location}")
    L.append("")
    if req_years is not None:
        exp = f"Required: {req_years} yrs"
        if pref_years: exp += f"  |  Preferred: {pref_years} yrs"
        L.append(f"Experience: {exp}")
    if edu_req: L.append(f"Education : {edu_req}")
    L.append("")
    if required_skills:
        L.append("Required Skills:")
        L.append("  " + ", ".join(required_skills))
        L.append("")
    if nice_to_have:
        L.append("Nice-to-Have:")
        L.append("  " + ", ".join(nice_to_have))
        L.append("")
    if responsibilities:
        L.append("Responsibilities:")
        for r in responsibilities:
            L.append(f"  • {r}")
        L.append("")
    return "\n".join(L).strip()
