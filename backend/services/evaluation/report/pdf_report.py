"""
Renders an evaluation dict into the candidate's PDF evaluation report.
Every private class/function/colour this needs lives in helper.py — this
file keeps only the public surface: PHASE_LABELS, get_recommendation(), and
build_pdf() itself.
"""
import logging
import os

from reportlab.lib.pagesizes import A4
from reportlab.lib import colors
from reportlab.lib.units import mm
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.enums import TA_CENTER, TA_RIGHT
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table

from services.evaluation.report.helper import (
    _DARK_NAVY, _ACCENT_BLUE, _SUCCESS, _WARNING, _DANGER, _NEUTRAL,
    _LIGHT_GRAY, _MID_GRAY, _TEXT_DARK, _WHITE,
    _SectionHeader, _pdf_styles, _score_card, _duration_card, _swi_block, _skill_table,
    _integrity_table, _integrity_clean_card, _integrity_terminal_card,
)

logger = logging.getLogger(__name__)

# =============================================================================
# PHASE LABELS  (human-readable names for the Q&A transcript section)
# =============================================================================
PHASE_LABELS = {
    "GREETING":             "Greeting",
    "ROLE_CONFIRMATION":    "Role Confirmation",
    "EXPERIENCE_DEEP_DIVE": "Experience Deep Dive",
    "PROJECTS_DISCUSSION":  "Projects Discussion",
    "SKILLS_COVERAGE":      "Skills Coverage",
    "JD_ALIGNMENT":         "JD Alignment",
    "BEHAVIORAL":           "Behavioural",
    "CANDIDATE_QUESTIONS":  "Candidate Questions",
    "CLOSING":              "Closing",
}


def get_recommendation(score):
    """Map an overall score to a (label, colour) hiring-recommendation pair.
    Used both for the PDF badge here and for the LLM prompt tone in orchestrator.py."""
    if score >= 85: return "Strong Hire",             _SUCCESS
    if score >= 70: return "Hire",                    _SUCCESS
    if score >= 45: return "Consider with Reservations", _WARNING
    return "Do Not Hire",                             _DANGER

# =============================================================================
# MAIN BUILDER
# =============================================================================
def build_pdf(data: dict, output_path: str) -> str:
    """Render the evaluation dict to a PDF. Returns output_path."""
    os.makedirs(os.path.dirname(output_path) if os.path.dirname(output_path) else ".", exist_ok=True)
    L = R = 18 * mm; T = B = 15 * mm
    CONTENT_W = A4[0] - L - R
    doc   = SimpleDocTemplate(output_path, pagesize=A4, leftMargin=L, rightMargin=R, topMargin=T, bottomMargin=B)
    S     = _pdf_styles()
    story = []
    cd    = data["candidateData"]
    date  = data.get("evaluation_date", "")[:10]

    dur_fmt = data.get("interview_duration_formatted") or "N/A"
    def _hhmm(ts):
        if not ts: return ""
        p = str(ts).split(" "); return p[-1][:5] if len(p) > 1 else str(ts)[:5]
    time_range = (f"{_hhmm(data.get('interview_start'))} – {_hhmm(data.get('interview_end'))}"
                  if data.get("interview_start") else "")

    # Header banner
    story.append(Table([[
        Paragraph('<font color="#FFFFFF"><b>INTERVIEW EVALUATION REPORT</b></font>',
                  ParagraphStyle("hdr", fontName="Helvetica-Bold", fontSize=16, textColor=_WHITE, leading=20)),
        Paragraph(
            f'<font color="#E8F4FD"><b>{cd["name"]}</b></font><br/>'
            f'<font color="#BDC3C7">{cd["jobRole"]}</font><br/>'
            f'<font color="#BDC3C7">{cd.get("email","")}'
            + (f'  |  {cd.get("location","")}' if cd.get("location") else '') + '</font><br/>'
            f'<font color="#BDC3C7">Date: {date}'
            + (f'  |  Duration: {dur_fmt}' if dur_fmt != "N/A" else '') + '</font>',
            ParagraphStyle("hdr2", fontName="Helvetica", fontSize=9, textColor=_WHITE, leading=13, alignment=TA_RIGHT)
        ),
    ]], colWidths=[CONTENT_W*0.45, CONTENT_W*0.55], style=[
        ("BACKGROUND",(0,0),(-1,-1),_DARK_NAVY), ("VALIGN",(0,0),(-1,-1),"MIDDLE"),
        ("LEFTPADDING",(0,0),(-1,-1),12), ("RIGHTPADDING",(0,0),(-1,-1),12),
        ("TOPPADDING",(0,0),(-1,-1),14), ("BOTTOMPADDING",(0,0),(-1,-1),14),
    ]))
    story.append(Spacer(1, 10))

    # Score cards
    cw = (CONTENT_W - 12) / 4
    story.append(Table([[
        _score_card("OVERALL SCORE",  data["overall_score"],       cw),
        _score_card("TECHNICAL",      data["technical_average"],   cw),
        _score_card("SOFT SKILLS",    data["soft_skills_average"], cw),
        _duration_card(dur_fmt,       time_range,                  cw),
    ]], colWidths=[cw]*4, style=[("LEFTPADDING",(0,0),(-1,-1),4),("RIGHTPADDING",(0,0),(-1,-1),4)]))
    story.append(Spacer(1, 12))

    # Technical skills
    BAR_W = CONTENT_W * 0.52; SCORE_W = 28; NAME_W = CONTENT_W - BAR_W - SCORE_W - 8
    story += [_SectionHeader("Technical Skills Assessment", CONTENT_W), Spacer(1,6),
              _skill_table(data["technicalSkills"], BAR_W, NAME_W, SCORE_W, "sc1", S), Spacer(1,10),
              _swi_block(data["technicalStrengths"], data["technicalWeaknesses"], data["technicalImprovements"], CONTENT_W, S),
              Spacer(1,12)]

    # Soft skills
    story += [_SectionHeader("Soft Skills Assessment", CONTENT_W), Spacer(1,6),
              _skill_table(data["softSkills"], BAR_W, NAME_W, SCORE_W, "sc2", S), Spacer(1,10),
              _swi_block(data["softStrengths"], data["softWeaknesses"], data["softImprovements"], CONTENT_W, S),
              Spacer(1,12)]

    # Positive observations (strengths from both blocks combined)
    positives = (
        data.get("technicalStrengths", []) +
        data.get("softStrengths", [])
    )
    if positives:
        story += [
            _SectionHeader("Positive Observations", CONTENT_W, bg=_SUCCESS),
            Spacer(1, 6),
            Table(
                [[Paragraph(f'<font color="#27AE60"><b>&#10003;</b></font>  {obs}', S["bullet"])]
                 for obs in positives],
                colWidths=[CONTENT_W],
                style=[
                    ("BACKGROUND",    (0,0),(-1,-1), colors.HexColor("#EAF9EF")),
                    ("BOX",           (0,0),(-1,-1), 0.5, colors.HexColor("#A9DFBF")),
                    ("TOPPADDING",    (0,0),(-1,-1), 5),
                    ("BOTTOMPADDING", (0,0),(-1,-1), 5),
                    ("LEFTPADDING",   (0,0),(-1,-1), 10),
                ]
            ),
            Spacer(1, 12),
        ]

    # Negative observations (no "Red Flags" in heading)
    negatives = data.get("negativeObservations", [])
    if negatives:
        story += [
            _SectionHeader("Negative Observations", CONTENT_W, bg=_DANGER),
            Spacer(1, 6),
            Table(
                [[Paragraph(f'<font color="#C0392B"><b>&#9888;</b></font>  {obs}', S["bullet"])]
                 for obs in negatives],
                colWidths=[CONTENT_W],
                style=[
                    ("BACKGROUND",    (0,0),(-1,-1), colors.HexColor("#FDF2F2")),
                    ("BOX",           (0,0),(-1,-1), 0.5, colors.HexColor("#E8A0A0")),
                    ("TOPPADDING",    (0,0),(-1,-1), 5),
                    ("BOTTOMPADDING", (0,0),(-1,-1), 5),
                    ("LEFTPADDING",   (0,0),(-1,-1), 10),
                ]
            ),
            Spacer(1, 12),
        ]

    # Hiring recommendation badge + recommendation sentence directly below
    rec_text, rec_color = get_recommendation(data["overall_score"])
    story.append(Table([[Paragraph(
        f'<font color="#FFFFFF"><b>HIRING RECOMMENDATION:  {rec_text}</b></font>',
        ParagraphStyle("badge", fontName="Helvetica-Bold", fontSize=10,
                       textColor=_WHITE, alignment=TA_CENTER)
    )]], colWidths=[CONTENT_W], style=[
        ("BACKGROUND",    (0,0),(-1,-1), rec_color),
        ("TOPPADDING",    (0,0),(-1,-1), 10),
        ("BOTTOMPADDING", (0,0),(-1,-1), 10),
        ("ALIGN",         (0,0),(-1,-1), "CENTER"),
    ]))

    # Split overallResult: last paragraph (the Recommendation sentence) sits
    # directly under the badge; remaining paragraphs go under the section title.
    overall_paras = [p.strip() for p in data.get("overallResult","").split("\n\n") if p.strip()]
    rec_para   = data.get("hiringRecommendation") or (overall_paras[-1] if overall_paras else "")
    body_paras = overall_paras

    if rec_para:
        story.append(Spacer(1, 6))
        story.append(Paragraph(rec_para, S["narrative"]))

    story.append(Spacer(1, 10))

    # Overall Evaluation Summary — remaining paragraphs
    story.append(_SectionHeader("Overall Evaluation Summary", CONTENT_W))
    story.append(Spacer(1, 6))
    for para in body_paras:
        story.append(Paragraph(para, S["narrative"]))
    story.append(Spacer(1, 14))

    # Interview Integrity Flags (Option C — right before Q&A Transcript)
    integrity_events = data.get("integrity_events", [])
    story.append(_SectionHeader("Interview Integrity Flags", CONTENT_W, bg=colors.HexColor("#2C3E50")))
    story.append(Spacer(1, 6))
    if integrity_events:
        # Show prominent terminal card if any event is an auto-end
        terminal_event = next((e for e in integrity_events if e.get("is_auto_end")), None)
        if terminal_event:
            story.append(_integrity_terminal_card(terminal_event, CONTENT_W, S))
            story.append(Spacer(1, 6))
        story.append(_integrity_table(integrity_events, CONTENT_W, S))
    else:
        story.append(_integrity_clean_card(CONTENT_W, S))
    story.append(Spacer(1, 14))

    # Q&A transcript
    qa_by_phase = data.get("qa_by_phase", {})
    if qa_by_phase:
        story += [_SectionHeader("Interview Q&A Transcript", CONTENT_W, bg=colors.HexColor("#2C3E50")), Spacer(1,8)]
        Q_ST  = ParagraphStyle("qs", fontName="Helvetica-Bold", fontSize=8.5, leading=13, textColor=_DARK_NAVY)
        A_ST  = ParagraphStyle("as", fontName="Helvetica",      fontSize=8.5, leading=13, textColor=_TEXT_DARK, leftIndent=10)
        TS_ST = ParagraphStyle("ts", fontName="Helvetica",      fontSize=7,   textColor=_NEUTRAL)
        PH_ST = ParagraphStyle("ph", fontName="Helvetica-Bold", fontSize=9,   textColor=_WHITE)
        NEG_KW = ["don't know", "i don't know", "sorry", "never faced", "no idea"]

        for phase_key, pairs in qa_by_phase.items():
            story.append(Table([[Paragraph(PHASE_LABELS.get(phase_key, phase_key.replace("_"," ").title()), PH_ST)]],
                               colWidths=[CONTENT_W], style=[
                                   ("BACKGROUND",(0,0),(-1,-1),_ACCENT_BLUE),
                                   ("TOPPADDING",(0,0),(-1,-1),4), ("BOTTOMPADDING",(0,0),(-1,-1),4),
                                   ("LEFTPADDING",(0,0),(-1,-1),8),
                               ]))
            story.append(Spacer(1, 4))
            for idx, pair in enumerate(pairs):
                q_text  = pair.get("question", "")
                a_text  = pair.get("answer") or "—"
                ts_text = pair.get("timestamp", "")
                is_neg  = any(kw in a_text.lower() for kw in NEG_KW)
                row_bg  = colors.HexColor("#FDF2F2") if is_neg else (_WHITE if idx % 2 == 0 else _LIGHT_GRAY)
                a_color = "#C0392B" if is_neg else "#2C3E50"
                q_cell  = [Paragraph(f'<font color="#1B6CA8"><b>Q:</b></font>  {q_text}', Q_ST)]
                if ts_text: q_cell.append(Paragraph(ts_text, TS_ST))
                story.append(Table([[
                    q_cell,
                    [Paragraph(f'<font color="{a_color}"><b>A:</b></font>  <font color="{a_color}">{a_text}</font>', A_ST)]
                ]], colWidths=[CONTENT_W*0.46, CONTENT_W*0.54], style=[
                    ("BACKGROUND",(0,0),(-1,-1),row_bg), ("VALIGN",(0,0),(-1,-1),"TOP"),
                    ("TOPPADDING",(0,0),(-1,-1),5), ("BOTTOMPADDING",(0,0),(-1,-1),5),
                    ("LEFTPADDING",(0,0),(-1,-1),6), ("RIGHTPADDING",(0,0),(-1,-1),6),
                    ("LINEBELOW",(0,0),(-1,-1),0.3,_MID_GRAY),
                ]))
            story.append(Spacer(1, 10))
        story.append(Spacer(1, 6))

    # Footer
    story.append(Table([[Paragraph(
        f'<font color="#7F8C8D" size="7">Generated by AI Evaluation Pipeline  |  '
        f'Candidate: {cd["name"]}  |  Role: {cd["jobRole"]}  |  {date}</font>',
        ParagraphStyle("footer", fontName="Helvetica", fontSize=7, textColor=_NEUTRAL, alignment=TA_CENTER)
    )]], colWidths=[CONTENT_W], style=[
        ("TOPPADDING",(0,0),(-1,-1),8), ("LINEABOVE",(0,0),(-1,0),0.5,_MID_GRAY),
    ]))

    doc.build(story)
    logger.info("PDF saved: %s", output_path)
    return output_path
