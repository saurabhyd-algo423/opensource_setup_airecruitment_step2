"""
Flatten Cosmos resume/JD documents into plain text for LLM prompts.

Note: evaluator.py used to define transform_resume_to_text and
transform_jd_to_text TWICE — the first pair was silently shadowed by the
second and never ran. This file keeps only the one copy that was actually
live (the second pair).
"""
import logging
from typing import Any, Dict

logger = logging.getLogger(__name__)


def transform_resume_to_text(resume_doc: Dict[str, Any]) -> str:
    """Flatten a resume Cosmos document into plain text for LLM input."""
    try:
        metadata = resume_doc.get("metadata", {})
        data = metadata.get("extracted_data", {})
        contact = data.get("contact", {})
        lines = []
        lines.append(f"Candidate Name: {contact.get('name', 'Unknown')}")
        if contact.get("email"):
            lines.append(f"Email: {contact.get('email')}")
        if contact.get("location"):
            lines.append(f"Location: {contact.get('location')}")
        lines.append("")
        if data.get("summary"):
            lines.append("### SUMMARY")
            lines.append(str(data.get("summary")))
            lines.append("")
        skills = data.get("skills", [])
        if skills:
            lines.append("### SKILLS")
            lines.append(", ".join(skills) if isinstance(skills, list) else str(skills))
            lines.append("")
        experience = data.get("experience", [])
        if experience:
            lines.append("### EXPERIENCE")
            for exp in experience:
                if not isinstance(exp, dict):
                    continue
                lines.append(f"Title: {exp.get('title', 'N/A')}")
                lines.append(f"Company: {exp.get('company', 'N/A')}")
                lines.append(f"Duration: {exp.get('duration_display', 'N/A')}")
                bullets = exp.get("description", [])
                if isinstance(bullets, list):
                    for b in bullets:
                        lines.append(f"  - {b}")
                elif isinstance(bullets, str):
                    lines.append(f"  - {bullets}")
                tech = exp.get("technologies", [])
                if tech and isinstance(tech, list):
                    lines.append(f"  Technologies: {', '.join(tech)}")
                lines.append("")
        projects = data.get("projects", [])
        if projects:
            lines.append("### PROJECTS")
            for proj in projects:
                if not isinstance(proj, dict):
                    continue
                lines.append(f"Name: {proj.get('name', 'N/A')}")
                lines.append(f"Description: {proj.get('description', 'N/A')}")
                tech = proj.get("technologies", [])
                if tech and isinstance(tech, list):
                    lines.append(f"Technologies: {', '.join(tech)}")
                lines.append("")
        education = data.get("education", [])
        if education:
            lines.append("### EDUCATION")
            for edu in education:
                if isinstance(edu, dict):
                    degree = edu.get("degree", "N/A")
                    institution = edu.get("institution", "N/A")
                    year = edu.get("graduation_year", "N/A")
                    lines.append(f"- {degree} from {institution} ({year})")
                else:
                    lines.append(f"- {str(edu)}")
            lines.append("")
        return "\n".join(lines).strip()
    except Exception as e:
        logger.error("Error transforming resume: %s", e)
        return ""


def transform_jd_to_text(jd_doc: Dict[str, Any]) -> str:
    """Flatten a JD Cosmos document into plain text for LLM input."""
    try:
        metadata = jd_doc.get("metadata", {})
        lines = []
        title = metadata.get("title", "Unknown Role")
        lines.append(f"Role Title: {title}")
        lines.append("")
        req_skills = metadata.get("required_skills", [])
        if req_skills:
            lines.append("### REQUIRED SKILLS")
            lines.append(", ".join(req_skills))
            lines.append("")
        nice_skills = metadata.get("nice_to_have_skills", [])
        if nice_skills:
            lines.append("### NICE TO HAVE SKILLS")
            lines.append(", ".join(nice_skills))
            lines.append("")
        responsibilities = metadata.get("responsibilities", [])
        if responsibilities:
            lines.append("### RESPONSIBILITIES")
            for resp in responsibilities:
                lines.append(f"- {resp}")
            lines.append("")
        return "\n".join(lines).strip()
    except Exception as e:
        logger.error("Error transforming JD: %s", e)
        return ""
