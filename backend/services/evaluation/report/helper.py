"""
Private building blocks for pdf_report.py: colours, small Flowable classes,
and every function prefixed with `_` (score cards, the skill table, the
strengths/weaknesses block, etc). Nothing here is meant to be imported
outside the report/ package except by pdf_report.py itself.
"""
from reportlab.lib import colors
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.enums import TA_CENTER, TA_RIGHT
from reportlab.platypus import Paragraph, Spacer, Table, TableStyle, Flowable

# =============================================================================
# COLOURS
# =============================================================================
_DARK_NAVY   = colors.HexColor("#0D1B2A")
_ACCENT_BLUE = colors.HexColor("#1B6CA8")
_LIGHT_BLUE  = colors.HexColor("#E8F4FD")
_SUCCESS     = colors.HexColor("#27AE60")
_WARNING     = colors.HexColor("#E67E22")
_DANGER      = colors.HexColor("#C0392B")
_NEUTRAL     = colors.HexColor("#7F8C8D")
_LIGHT_GRAY  = colors.HexColor("#F5F6FA")
_MID_GRAY    = colors.HexColor("#BDC3C7")
_TEXT_DARK   = colors.HexColor("#2C3E50")
_WHITE       = colors.white

# =============================================================================
# FLOWABLES
# =============================================================================
class _ScoreBar(Flowable):
    def __init__(self, score, width=310, height=10):
        super().__init__()
        self.score = score; self.width = width; self.height = height

    def draw(self):
        self.canv.setFillColor(_MID_GRAY)
        self.canv.roundRect(0, 0, self.width, self.height, 4, fill=1, stroke=0)
        bar_color = _SUCCESS if self.score >= 75 else (_WARNING if self.score >= 55 else _DANGER)
        self.canv.setFillColor(bar_color)
        self.canv.roundRect(0, 0, (self.score / 100) * self.width, self.height, 4, fill=1, stroke=0)

    def wrap(self, aW, aH): return self.width, self.height


class _SectionHeader(Flowable):
    def __init__(self, text, doc_width, bg=None, fg=None):
        super().__init__()
        self.text = text; self.doc_width = doc_width
        self.bg = bg or _ACCENT_BLUE; self.fg = fg or _WHITE; self.height = 22

    def draw(self):
        self.canv.setFillColor(self.bg)
        self.canv.roundRect(0, 0, self.doc_width, self.height, 4, fill=1, stroke=0)
        self.canv.setFillColor(self.fg)
        self.canv.setFont("Helvetica-Bold", 10)
        self.canv.drawString(8, 6, self.text.upper())

    def wrap(self, aW, aH): return self.doc_width, self.height

# =============================================================================
# BUILDER HELPERS
# =============================================================================
def _pdf_styles():
    return {
        "bullet":      ParagraphStyle("bullet",      fontName="Helvetica", fontSize=9,   leading=13, leftIndent=10, textColor=_TEXT_DARK),
        "narrative":   ParagraphStyle("narrative",   fontName="Helvetica", fontSize=9,   leading=15, textColor=_TEXT_DARK, spaceAfter=6),
        "score_label": ParagraphStyle("score_label", fontName="Helvetica", fontSize=8.5, leading=11, textColor=_TEXT_DARK),
    }

def _hex(score):
    if score >= 75: return "#27AE60"  # Strong
    if score >= 55: return "#E67E22"  # Moderate
    return "#C0392B"                  # Needs Work

def _score_card(label, score, width):
    c = _hex(score)
    return Table([[Paragraph(
        f'<font color="#7F8C8D" size="8">{label}</font><br/>'
        f'<font color="{c}" size="14"><b>{score:.1f}</b></font>'
        f'<font color="#7F8C8D" size="9">/100</font>',
        ParagraphStyle("card", fontName="Helvetica", fontSize=9, leading=14, alignment=TA_CENTER)
    )]], colWidths=[width], style=[
        ("BACKGROUND",(0,0),(-1,-1),_LIGHT_GRAY), ("BOX",(0,0),(-1,-1),0.5,_MID_GRAY),
        ("TOPPADDING",(0,0),(-1,-1),10), ("BOTTOMPADDING",(0,0),(-1,-1),10), ("ALIGN",(0,0),(-1,-1),"CENTER"),
    ])

def _duration_card(duration, time_range, width):
    return Table([[Paragraph(
        f'<font color="#7F8C8D" size="8">INTERVIEW DURATION</font><br/>'
        f'<font color="#1B6CA8" size="13"><b>{duration}</b></font>'
        + (f'<br/><font color="#7F8C8D" size="7">{time_range}</font>' if time_range else ''),
        ParagraphStyle("dcrd", fontName="Helvetica", fontSize=9, leading=14, alignment=TA_CENTER)
    )]], colWidths=[width], style=[
        ("BACKGROUND",(0,0),(-1,-1),_LIGHT_BLUE), ("BOX",(0,0),(-1,-1),0.5,_ACCENT_BLUE),
        ("TOPPADDING",(0,0),(-1,-1),10), ("BOTTOMPADDING",(0,0),(-1,-1),10), ("ALIGN",(0,0),(-1,-1),"CENTER"),
    ])

def _swi_block(strengths, weaknesses, improvements, content_w, S):
    """3-column Strengths / Weaknesses / Scope of Improvement table."""
    COL = (content_w - 8) / 3
    def hdr(text, bg):
        return Paragraph(f'<font color="#FFFFFF"><b>{text}</b></font>',
                         ParagraphStyle("ch", fontName="Helvetica-Bold", fontSize=8, textColor=_WHITE, alignment=TA_CENTER))
    def items(lst, color):
        cell = []
        for item in lst:
            cell.append(Paragraph(f'<font color="{color}"><b>&#8226;</b></font>  {item}',
                                  ParagraphStyle("ci", fontName="Helvetica", fontSize=8, leading=12, textColor=_TEXT_DARK, leftIndent=4)))
            cell.append(Spacer(1, 2))
        return cell or [Paragraph("None noted.", ParagraphStyle("none", fontName="Helvetica", fontSize=8, textColor=_NEUTRAL))]

    tbl = Table(
        [[hdr("Strengths", _SUCCESS), hdr("Weaknesses", _DANGER), hdr("Scope of Improvement", _ACCENT_BLUE)],
         [items(strengths,"#27AE60"), items(weaknesses,"#C0392B"), items(improvements,"#1B6CA8")]],
        colWidths=[COL, COL, COL]
    )
    tbl.setStyle(TableStyle([
        ("BACKGROUND",(0,0),(0,0),_SUCCESS), ("BACKGROUND",(1,0),(1,0),_DANGER), ("BACKGROUND",(2,0),(2,0),_ACCENT_BLUE),
        ("TOPPADDING",(0,0),(-1,0),5), ("BOTTOMPADDING",(0,0),(-1,0),5), ("ALIGN",(0,0),(-1,0),"CENTER"),
        ("BACKGROUND",(0,1),(0,1),colors.HexColor("#EAF9EF")),
        ("BACKGROUND",(1,1),(1,1),colors.HexColor("#FDEDEC")),
        ("BACKGROUND",(2,1),(2,1),colors.HexColor("#EBF5FB")),
        ("VALIGN",(0,1),(-1,1),"TOP"),
        ("TOPPADDING",(0,1),(-1,-1),6), ("BOTTOMPADDING",(0,1),(-1,-1),6),
        ("LEFTPADDING",(0,1),(-1,-1),6), ("RIGHTPADDING",(0,1),(-1,-1),6),
        ("BOX",(0,0),(-1,-1),0.5,_MID_GRAY), ("INNERGRID",(0,0),(-1,-1),0.3,_MID_GRAY),
    ]))
    return tbl

def _score_label_pill(score: int) -> str:
    """Return (text, hex_bg) for the coloured label pill beside a skill score."""
    if score >= 75: return "Strong",   "#27AE60"
    if score >= 55: return "Moderate", "#E67E22"
    return "Needs Work",               "#C0392B"


def _skill_table(skills, bar_w, name_w, score_w, style_name, S):
    """
    Enhanced skill table:
      Col 0  — skill name + 75-word summary below
      Col 1  — score bar with colour label pill (Strong / Moderate / Needs Work)
      Col 2  — numeric score
    """
    SUMMARY_STYLE = ParagraphStyle(
        "sk_summary", fontName="Helvetica", fontSize=7.5, leading=11,
        textColor=_NEUTRAL, spaceAfter=0, spaceBefore=3
    )
    PILL_STYLE = ParagraphStyle(
        "pill", fontName="Helvetica-Bold", fontSize=7, leading=9, alignment=TA_CENTER
    )
    NAME_STYLE = ParagraphStyle(
        "sk_name", fontName="Helvetica-Bold", fontSize=9, leading=12, textColor=_TEXT_DARK
    )

    rows = []
    for sk in skills:
        sc      = sk["score"]
        summary = sk.get("summary", "")
        label, pill_bg = _score_label_pill(sc)
        hex_c   = _hex(sc)

        # Left cell: name + summary
        name_cell = [Paragraph(sk["name"], NAME_STYLE)]
        if summary:
            name_cell.append(Paragraph(summary, SUMMARY_STYLE))

        # Middle cell: bar on top row, colour pill on bottom row
        bar_cell = [
            _ScoreBar(sc, width=int(bar_w)),
            Spacer(1, 3),
            Table([[Paragraph(
                f'<font color="#FFFFFF"><b>{label}</b></font>',
                PILL_STYLE
            )]], colWidths=[bar_w],
                style=[
                    ("BACKGROUND",    (0,0),(-1,-1), colors.HexColor(pill_bg)),
                    ("TOPPADDING",    (0,0),(-1,-1), 2),
                    ("BOTTOMPADDING", (0,0),(-1,-1), 2),
                    ("LEFTPADDING",   (0,0),(-1,-1), 4),
                    ("RIGHTPADDING",  (0,0),(-1,-1), 4),
                    ("ALIGN",         (0,0),(-1,-1), "CENTER"),
                ]),
        ]

        # Right cell: numeric score
        score_cell = [Paragraph(
            f'<font color="{hex_c}"><b>{sc}</b></font>',
            ParagraphStyle(style_name, fontName="Helvetica-Bold", fontSize=11,
                           alignment=TA_RIGHT, textColor=_TEXT_DARK)
        )]

        rows.append([name_cell, bar_cell, score_cell])

    tbl = Table(rows, colWidths=[name_w, bar_w, score_w])
    tbl.setStyle(TableStyle([
        ("VALIGN",        (0,0),(-1,-1), "TOP"),
        ("LEFTPADDING",   (0,0),(-1,-1), 4),
        ("RIGHTPADDING",  (0,0),(-1,-1), 4),
        ("TOPPADDING",    (0,0),(-1,-1), 6),
        ("BOTTOMPADDING", (0,0),(-1,-1), 6),
        ("ROWBACKGROUNDS",(0,0),(-1,-1), [_WHITE, _LIGHT_GRAY]),
        ("LINEBELOW",     (0,0),(-1,-1), 0.3, _MID_GRAY),
    ]))
    return tbl


# =============================================================================
# INTEGRITY REPORT HELPERS
# =============================================================================
def _integrity_pill(category: str) -> Table:
    """Renders a colored badge pill for an integrity category."""
    cat_lower = category.lower()
    if "camera" in cat_lower:
        fg, bg = "#B9770E", "#FDEBD0"
    elif "tab" in cat_lower:
        fg, bg = "#C0392B", "#FADBD8"
    elif "refresh" in cat_lower or "reconnect" in cat_lower:
        fg, bg = "#6C3483", "#E8DAEF"
    elif "closed" in cat_lower or "auto" in cat_lower or "end" in cat_lower:
        fg, bg = "#922B21", "#FDEDEC"
    else:
        fg, bg = "#2C3E50", "#EAECEE"

    style = ParagraphStyle(
        f"cat_pill_{category.replace(' ', '_')}",
        fontName="Helvetica-Bold",
        fontSize=7.5,
        leading=9,
        alignment=TA_CENTER,
    )
    return Table(
        [[Paragraph(f'<font color="{fg}"><b>{category}</b></font>', style)]],
        style=[
            ("BACKGROUND",    (0, 0), (-1, -1), colors.HexColor(bg)),
            ("TOPPADDING",    (0, 0), (-1, -1), 2),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 2),
            ("LEFTPADDING",   (0, 0), (-1, -1), 4),
            ("RIGHTPADDING",  (0, 0), (-1, -1), 4),
            ("ALIGN",         (0, 0), (-1, -1), "CENTER"),
        ],
    )


def _integrity_table(events: list, content_w: float, S: dict) -> Table:
    """
    Unified chronological table of anti-cheating / integrity events:
      Col 0: Timestamp (Elapsed) e.g. 12:51:43 (01:15)
      Col 1: Category pill (Camera, Tab, Page Refresh, Interview Closed)
      Col 2: Flag / Event & Reason
      Col 3: Interview Phase
    """
    col_w_ts    = content_w * 0.22
    col_w_cat   = content_w * 0.18
    col_w_flag  = content_w * 0.44
    col_w_phase = content_w * 0.16

    hdr_style = ParagraphStyle(
        "int_hdr", fontName="Helvetica-Bold", fontSize=8, leading=10, textColor=_WHITE
    )
    ts_style = ParagraphStyle(
        "int_ts", fontName="Helvetica", fontSize=8, leading=11, textColor=_TEXT_DARK
    )
    flag_style = ParagraphStyle(
        "int_flag", fontName="Helvetica", fontSize=8, leading=11, textColor=_TEXT_DARK
    )
    flag_bold_style = ParagraphStyle(
        "int_flag_bold", fontName="Helvetica-Bold", fontSize=8, leading=11, textColor=colors.HexColor("#922B21")
    )
    phase_style = ParagraphStyle(
        "int_phase", fontName="Helvetica", fontSize=8, leading=11, textColor=_TEXT_DARK
    )

    rows = [[
        Paragraph("<b>TIMESTAMP (ELAPSED)</b>", hdr_style),
        Paragraph("<b>CATEGORY</b>", hdr_style),
        Paragraph("<b>FLAG / EVENT</b>", hdr_style),
        Paragraph("<b>PHASE</b>", hdr_style),
    ]]

    table_style = [
        ("BACKGROUND",    (0, 0), (-1, 0), colors.HexColor("#2C3E50")),
        ("TOPPADDING",    (0, 0), (-1, 0), 5),
        ("BOTTOMPADDING", (0, 0), (-1, 0), 5),
        ("LEFTPADDING",   (0, 0), (-1, -1), 6),
        ("RIGHTPADDING",  (0, 0), (-1, -1), 6),
        ("VALIGN",        (0, 0), (-1, -1), "MIDDLE"),
        ("LINEBELOW",     (0, 0), (-1, -1), 0.3, _MID_GRAY),
        ("BOX",           (0, 0), (-1, -1), 0.5, _MID_GRAY),
    ]

    for idx, ev in enumerate(events):
        row_idx     = idx + 1
        is_auto_end = ev.get("is_auto_end", False) or ev.get("category") == "Interview Closed"
        ts_display  = ev.get("timestamp_display") or ev.get("timestamp", "")
        cat_name    = ev.get("category", "General")
        flag_text   = ev.get("flag", "")
        phase_name  = ev.get("phase", "—")

        f_style = flag_bold_style if is_auto_end else flag_style

        rows.append([
            Paragraph(f"<b>{ts_display}</b>" if is_auto_end else ts_display, ts_style),
            _integrity_pill(cat_name),
            Paragraph(flag_text, f_style),
            Paragraph(phase_name, phase_style),
        ])

        if is_auto_end:
            table_style.append(("BACKGROUND", (0, row_idx), (-1, row_idx), colors.HexColor("#FDEDEC")))
            table_style.append(("LINEBEFORE", (0, row_idx), (0, row_idx), 2, colors.HexColor("#C0392B")))
        elif idx % 2 == 1:
            table_style.append(("BACKGROUND", (0, row_idx), (-1, row_idx), _LIGHT_GRAY))
        else:
            table_style.append(("BACKGROUND", (0, row_idx), (-1, row_idx), _WHITE))

        table_style.append(("TOPPADDING", (0, row_idx), (-1, row_idx), 5))
        table_style.append(("BOTTOMPADDING", (0, row_idx), (-1, row_idx), 5))

    tbl = Table(rows, colWidths=[col_w_ts, col_w_cat, col_w_flag, col_w_phase])
    tbl.setStyle(TableStyle(table_style))
    return tbl


def _integrity_clean_card(content_w: float, S: dict) -> Table:
    """Card shown when 0 integrity flags occurred."""
    style = ParagraphStyle(
        "clean_text",
        fontName="Helvetica",
        fontSize=8.5,
        leading=13,
        textColor=colors.HexColor("#196F3D"),
    )
    tbl = Table(
        [[Paragraph(
            '<font color="#27AE60"><b>&#10003; Interview Integrity Verified:</b></font> '
            'No camera, tab switch, or page refresh violations detected during this interview. Full compliance with anti-cheating guidelines.',
            style
        )]],
        colWidths=[content_w],
        style=[
            ("BACKGROUND",    (0, 0), (-1, -1), colors.HexColor("#EAF9EF")),
            ("BOX",           (0, 0), (-1, -1), 0.5, colors.HexColor("#A9DFBF")),
            ("TOPPADDING",    (0, 0), (-1, -1), 8),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 8),
            ("LEFTPADDING",   (0, 0), (-1, -1), 10),
            ("RIGHTPADDING",  (0, 0), (-1, -1), 10),
        ]
    )
    return tbl


def _integrity_terminal_card(event: dict, content_w: float, S: dict) -> Table:
    """Prominent card shown when the interview was terminated by integrity policy enforcement."""
    style = ParagraphStyle(
        "term_note",
        fontName="Helvetica",
        fontSize=8.5,
        leading=13,
        textColor=colors.HexColor("#922B21"),
    )
    flag_text = event.get("flag", "Interview automatically closed by system policy.")
    ts = event.get("timestamp_display") or event.get("timestamp", "")
    return Table(
        [[Paragraph(
            f'<font color="#C0392B"><b>&#9888; Integrity Note — Session Terminated Early:</b></font> '
            f'{flag_text} at {ts}. Candidate could not rejoin.',
            style
        )]],
        colWidths=[content_w],
        style=[
            ("BACKGROUND",    (0, 0), (-1, -1), colors.HexColor("#FDEDEC")),
            ("BOX",           (0, 0), (-1, -1), 0.75, colors.HexColor("#E6B0AA")),
            ("TOPPADDING",    (0, 0), (-1, -1), 8),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 8),
            ("LEFTPADDING",   (0, 0), (-1, -1), 10),
            ("RIGHTPADDING",  (0, 0), (-1, -1), 10),
        ]
    )

