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
