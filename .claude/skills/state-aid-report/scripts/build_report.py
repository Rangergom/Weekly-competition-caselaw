#!/usr/bin/env python3
"""Render the entries (filled in by the AI) into the State aid case law PDF report.

Rulings (judgments and orders) come first, grouped by court; Advocate General
opinions follow in their own section, then the European Commission's State aid decisions (if
fetch_commission.py was run), then the "Routine approvals" table and the "Other developments"
table, each on a new page. Page 1 has a clickable list of cases; every entry links back to it.

How the report was made (completeness check, candidates and exclusions) is not
printed: it stays in the work folder (cases.json, completeness.json, candidates/,
commission.json, not_included.json)
and is summarised on the console for the chat.

Usage:
  python3 build_report.py work/2026-11-23_2026-11-29 [-o report.pdf] [--note "..."]

Reads <workdir>/cases.json (period, order), <workdir>/entries/*.json and
<workdir>/candidates/*.json. Refuses to build if an entry still has an empty
analytical field (proceeding, referring_court_or_parties, legal_basis, keywords,
summary), if report text appears not to be in English or talks about database
classification, or if a completeness-check candidate is undecided, unless --draft.
"""

import argparse
import datetime as dt
import glob
import io
import json
import os
import re
import subprocess
import sys
from xml.sax.saxutils import escape

try:
    import reportlab  # noqa: F401
except ImportError:  # Claude Code cloud images do not ship reportlab
    subprocess.run([sys.executable, "-m", "pip", "install", "-q", "reportlab"], check=False)

from reportlab.lib import colors
from reportlab.lib.enums import TA_LEFT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import (CondPageBreak, KeepTogether, PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table,
                                TableStyle)

REQUIRED = ["proceeding", "referring_court_or_parties", "legal_basis", "keywords", "summary"]
REQUIRED_OPINION = REQUIRED + ["advocate_general"]
REQUIRED_COM = ["case_name"] + REQUIRED
COM_ACCENT = colors.HexColor("#003399")


def section_of(e):
    if e.get("source") == "COM":
        return "European Commission"
    return "Advocate General opinions" if e.get("document_type") == "Opinion" else e.get("court")


def ref_of(e):
    if e.get("source") == "COM":
        return e.get("ref") or ""
    return (e.get("case") or "").replace("Joined Cases ", "").replace("Case ", "")


def short_date(iso):
    d = dt.date.fromisoformat(iso)
    return f"{d.day} {d.strftime('%b')} {d.year}"
# Fields that must be written in English (party and court names in
# referring_court_or_parties may keep their original form).
ENGLISH_FIELDS = ["case_name", "proceeding", "legal_basis", "keywords", "summary"]
# Tell-tale French/German/Italian function words; a hit means the text was
# probably copied from a non-English ruling instead of written in English.
FOREIGN = re.compile(r"\b(le|la|les|des|du|une|aux|est|sont|arrêt|ordonnance|recours|pourvoi|aides?\s+d|"
                     r"régime|der|die|das|und|nicht|Urteil|Beschluss|della|delle|sentenza|ordinanza)\b",
                     re.IGNORECASE)
# The report is about the law, not about the search: a summary must not explain how InfoCuria
# classified the case (say why it matters for State aid instead).
# A court entry must rest on State aid law: its legal basis has to cite a State aid provision or act (or an
# SA number). A case InfoCuria files under State aid that applies only other law is excluded, not given
# an invented "State aid angle".
SA_BASIS = re.compile(r"\b10[78](?:\s*\(\d\))?(?:\s*\([a-e]\))?\s*(?:TFEU|TFUE|AEUV)|\b8[78](?:\s*\(\d\))?\s+(?:EC|CE|EG)\b|"
                      r"\b6[12](?:\s*\(\d\))?\s+(?:of\s+the\s+)?EEA|\b2015/1589\b|\b659/1999\b|\b651/2014\b|\b800/2008\b|"
                      r"\b1407/2013\b|\b2023/283[12]\b|\b2012/21\b|\b360/2012\b|\bSA\.\s?\d{5,6}\b|Protocol 3|State aid|"
                      r"\bGBER\b|\bCEEAG\b|Altmark|\b106\s*\(2\)\s*TFEU", re.I)
# Wording that stretches a case into the report ("the State aid relevance is indirect").
STRETCH = re.compile(r"\bindirect(?:ly)?\b[^.]{0,60}\b(?:relevan|link|connect|State aid)|relevance[^.]{0,40}\bindirect|"
                     r"State aid (?:angle|dimension|relevance)|\bmirrors?\b[^.]{0,80}State aid", re.I)
CLASSIFICATION = re.compile(r"InfoCuria|classif(ied|ies|ication) (it )?(under|as)|subject[- ]matter heading", re.I)


def language_problems(e):
    out = []
    for f in ENGLISH_FIELDS:
        v = e.get(f) or ""
        v = " ".join(v) if isinstance(v, list) else str(v)
        # ignore quoted titles/names in parentheses or quotes, which may legitimately be foreign
        probe = re.sub(r"[‘'\"“][^’'\"”]{0,80}[’'\"”]", " ", v)
        hits = sorted({m.group(0) for m in FOREIGN.finditer(probe)})
        if len(hits) >= (1 if f in ("case_name", "proceeding", "keywords") else 3):
            out.append(f"{f} looks non-English ({', '.join(hits[:6])})")
    return out

NAVY = colors.HexColor("#1F3864")
LINK = colors.HexColor("#2E74B5")
GRID = colors.HexColor("#9AA5B1")
LABEL_BG = colors.HexColor("#EEF2F7")
SEC_BG = colors.HexColor("#D3DEEC")      # section rows of the list of cases
MUTED = colors.HexColor("#5B6573")
CJ = colors.HexColor("#8B1E3F")   # Court of Justice accent (InfoCuria uses red)
GC = colors.HexColor("#1F4E79")   # General Court accent (InfoCuria uses blue)


# ------------------------------------------------------------------------- fonts

def register_fonts():
    """Use a TTF with full Latin Extended coverage (Č, ő, ł ...); fall back to Helvetica."""
    candidates = [
        ("LiberationSans-Regular.ttf", "LiberationSans-Bold.ttf",
         "LiberationSans-Italic.ttf", "LiberationSans-BoldItalic.ttf"),
        ("DejaVuSans.ttf", "DejaVuSans-Bold.ttf", "DejaVuSans-Oblique.ttf", "DejaVuSans-BoldOblique.ttf"),
        ("arial.ttf", "arialbd.ttf", "ariali.ttf", "arialbi.ttf"),
    ]
    roots = ["/usr/share/fonts", "/usr/local/share/fonts", os.path.expanduser("~/.fonts"),
             "/Library/Fonts", "C:/Windows/Fonts"]

    def find(name):
        for r in roots:
            hits = glob.glob(os.path.join(r, "**", name), recursive=True)
            if hits:
                return hits[0]
        return None

    for names in candidates:
        paths = [find(n) for n in names]
        if all(paths):
            for style, p in zip(["R", "B", "I", "BI"], paths):
                pdfmetrics.registerFont(TTFont(f"Rep-{style}", p))
            pdfmetrics.registerFontFamily("Rep", normal="Rep-R", bold="Rep-B",
                                          italic="Rep-I", boldItalic="Rep-BI")
            return "Rep-R", "Rep-B", "Rep-I"
    return "Helvetica", "Helvetica-Bold", "Helvetica-Oblique"


# ------------------------------------------------------------------------ helpers

def nice_date(iso):
    d = dt.date.fromisoformat(iso)
    return f"{d.day} {d.strftime('%B')} {d.year}"


def period_label(d0, d1):
    a, b = dt.date.fromisoformat(d0), dt.date.fromisoformat(d1)
    if a.year == b.year:
        first = f"{a.day} {a.strftime('%B')}" if a.month != b.month else f"{a.day}"
        return f"{first} – {nice_date(d1)}"
    return f"{nice_date(d0)} – {nice_date(d1)}"


def week_label(d0, d1):
    a, b = dt.date.fromisoformat(d0), dt.date.fromisoformat(d1)
    days = (b - a).days + 1
    if a.weekday() == 0 and days % 7 == 0:
        first, last = a.isocalendar()[1], b.isocalendar()[1]
        return f"week {first}" if first == last else f"weeks {first}–{last}"
    return None


LANGUAGES = {"BG": "Bulgarian", "CS": "Czech", "DA": "Danish", "DE": "German", "EL": "Greek", "EN": "English",
             "ES": "Spanish", "ET": "Estonian", "FI": "Finnish", "FR": "French", "GA": "Irish", "HR": "Croatian",
             "HU": "Hungarian", "IT": "Italian", "LT": "Lithuanian", "LV": "Latvian", "MT": "Maltese", "NL": "Dutch",
             "PL": "Polish", "PT": "Portuguese", "RO": "Romanian", "SK": "Slovak", "SL": "Slovenian", "SV": "Swedish",
             "NO": "Norwegian", "IS": "Icelandic"}
AMBER = colors.HexColor("#9A5B00")
AMBER_BG = colors.HexColor("#FFF4DC")


def translated(e):
    """Source language code if the entry was written from a non-English text, else None."""
    lang = (e.get("text_language") or "").upper()
    return lang if lang and lang != "EN" else None


def para_text(s):
    """Escape user text; keep paragraph breaks."""
    s = (s or "").strip()
    return [escape(p.strip()).replace("\n", "<br/>") for p in s.split("\n\n") if p.strip()]


def footer_painter(text, font, total):
    """onPage callback: running footer and 'Page X of Y'.

    The page count comes from a first build pass. (A canvas that defers showPage() to
    count pages, the usual ReportLab recipe, makes every internal link point to the
    same page, so it must not be used.)
    """
    def paint(canv, doc):
        canv.saveState()
        canv.setFont(font, 8)
        canv.setFillColor(MUTED)
        w, _ = A4
        canv.drawString(20 * mm, 12 * mm, text)
        n = canv.getPageNumber()
        canv.drawRightString(w - 20 * mm, 12 * mm, f"Page {n} of {total}" if total else f"Page {n}")
        canv.setStrokeColor(colors.HexColor("#D0D7E1"))
        canv.line(20 * mm, 16 * mm, w - 20 * mm, 16 * mm)
        canv.restoreState()
    return paint


# -------------------------------------------------------------------------- build

def build(data, out, draft=False, prepared_for=None):
    entries = data["entries"]
    problems = []
    routine, other = data.get("routine") or [], data.get("other") or []
    for e in entries:
        req = (REQUIRED_COM if e.get("source") == "COM" else
               REQUIRED_OPINION if e.get("document_type") == "Opinion" else REQUIRED)
        name = e.get("case") or e.get("ref") or e.get("id")
        missing = [f for f in req if not e.get(f)]
        if missing:
            problems.append(f"{name}: missing {', '.join(missing)}")
        problems += [f"{name}: {p}" for p in language_problems(e)]
        if e.get("source") != "COM" and e.get("legal_basis") and not SA_BASIS.search(e["legal_basis"]):
            problems.append(f"{name}: the legal basis cites no State aid provision - if State aid law is not at "
                            "issue, exclude the document (move it to candidates/ with an exclusion_reason); never "
                            "invent a State aid angle")
        if STRETCH.search(" ".join(str(e.get(f) or "") for f in ("summary", "proceeding", "keywords"))):
            problems.append(f"{name}: the text stretches the case into State aid law ('indirect relevance', "
                            "'State aid angle' ...) - if there is no real State aid issue, exclude it")
        if CLASSIFICATION.search(" ".join(str(e.get(f) or "") for f in ("summary", "proceeding", "keywords"))):
            problems.append(f"{name}: talks about database classification (InfoCuria) - "
                            "explain the State aid relevance instead")
    for r in routine:
        for f in ("title_en", "basis", "url", "date"):
            if not r.get(f):
                problems.append(f"routine approval {r.get('ref')}: {f} is empty")
    for o in other:
        for f in ("kind", "title_en", "note", "url", "date"):
            if not o.get(f):
                problems.append(f"other.json item {o.get('title_en') or o.get('title')}: {f} is empty")
    for c in data.get("candidates") or []:
        if not c.get("exclusion_reason"):
            problems.append(f"candidate {c.get('case') or c.get('id')}: undecided - move it to entries/ "
                            "(and delete it from candidates/) or give an exclusion_reason")
    if problems and not draft:
        sys.exit("Entries are not ready:\n  " + "\n  ".join(problems)
                 + "\nFix them (all report text must be in English), or use --draft.")
    summary = workfolder_summary(data)
    if summary:
        print("For the chat (not printed in the report):\n" + summary)

    R, B, I = register_fonts()
    st = {
        "title": ParagraphStyle("title", fontName=B, fontSize=19, leading=23, textColor=NAVY),
        "sub": ParagraphStyle("sub", fontName=R, fontSize=11, leading=15, textColor=MUTED),
        "body": ParagraphStyle("body", fontName=R, fontSize=10, leading=13.6),
        "small": ParagraphStyle("small", fontName=R, fontSize=8.5, leading=11, textColor=MUTED),
        "flag": ParagraphStyle("flag", fontName=R, fontSize=8.5, leading=11, textColor=AMBER,
                               backColor=AMBER_BG, borderColor=AMBER, borderWidth=0.6, borderPadding=4,
                               spaceBefore=6),
        "h2": ParagraphStyle("h2", fontName=B, fontSize=12.5, leading=16, textColor=NAVY,
                             spaceBefore=4, spaceAfter=6),
        "case": ParagraphStyle("case", fontName=R, fontSize=11.5, leading=15, textColor=LINK,
                               spaceAfter=5),
        "label": ParagraphStyle("label", fontName=B, fontSize=9.5, leading=12.6),
        "cell": ParagraphStyle("cell", fontName=R, fontSize=9.5, leading=12.6, alignment=TA_LEFT),
        "tcell": ParagraphStyle("tcell", fontName=R, fontSize=8.8, leading=11.2),
        "sechead": ParagraphStyle("sechead", fontName=B, fontSize=10, leading=13, textColor=NAVY),
        "h3": ParagraphStyle("h3", fontName=B, fontSize=10.5, leading=14, textColor=NAVY, spaceBefore=6,
                             spaceAfter=4),
        "thead": ParagraphStyle("thead", fontName=B, fontSize=8.8, leading=11.2, textColor=colors.white),
    }

    d0, d1 = data["period_from"], data["period_to"]
    period = period_label(d0, d1)
    checked = (data.get("generated") or dt.date.today().isoformat())[:10]   # date the texts were fetched
    wk = week_label(d0, d1)
    com = data.get("commission")
    courts = data.get("courts", True)

    def make_story():
        story = []

        # ---- cover block
        story.append(Paragraph("State aid case law report", st["title"]))
        story.append(Spacer(1, 3))
        story.append(Paragraph(
            "European Commission – State aid decisions" if not courts else
            "Court of Justice, General Court and European Commission – judgments, orders, Advocate General opinions "
            "and Commission decisions" if com is not None else
            "Court of Justice and General Court – judgments, orders and Advocate General opinions", st["sub"]))
        story.append(Paragraph(f"Period: {period}" + (f" ({wk})" if wk else ""), st["sub"]))
        if prepared_for:
            story.append(Paragraph(escape(prepared_for), st["sub"]))
        story.append(Spacer(1, 10))

        coms = [e for e in entries if e.get("source") == "COM"]
        rulings = [e for e in entries if e["document_type"] != "Opinion" and e.get("source") != "COM"]
        opinions = [e for e in entries if e["document_type"] == "Opinion"]
        n_cj = sum(1 for e in rulings if e["court"] == "Court of Justice")
        n_gc = sum(1 for e in rulings if e["court"] == "General Court")
        n_j = sum(1 for e in rulings if e["document_type"] == "Judgment")
        n_o = sum(1 for e in rulings if e["document_type"] == "Order")
        n_op = len(opinions)
        when = f"for {wk}" if wk else f"for the period {period}"
        s_ = lambda n, w: f"{n} {w}{'s' if n != 1 else ''}"
        intro = (f"Please find below a summary of the judgments and orders of the Court of Justice and the "
                 f"General Court, and of the opinions of the Advocates General, concerning State aid {when}. ")
        if rulings:
            intro += (f"The report covers <b>{len(rulings)}</b> ruling{'s' if len(rulings) != 1 else ''}"
                      f"{'' if any(e.get('case_status') == 'pending' for e in rulings) else ' in closed cases'} ({n_cj} Court of Justice, {n_gc} General Court; {s_(n_j, 'judgment')}, "
                      f"{s_(n_o, 'order')})")
        else:
            intro += ("No judgments or orders of the Court of Justice or the General Court concerning State aid "
                      "were delivered in closed cases")
        if opinions:
            intro += (f" and <b>{n_op}</b> Advocate General opinion{'s' if n_op != 1 else ''}"
                      f"{' (listed after the rulings)' if rulings else ''}.")
        else:
            intro += (", and no Advocate General opinion was delivered." if rulings
                      else ", and no Advocate General opinion was delivered in a State aid case.")
        if not courts:
            intro = f"Please find below a summary of the European Commission's State aid decisions {when}."
        if com is not None:
            intro += ((" From the European Commission, the report covers" if courts else " The report covers")
                      + f" <b>{len(coms)}</b> State aid decision{'s' if len(coms) != 1 else ''} announced in the "
                      "period")
            extra = []
            if routine:
                extra.append(f'{s_(len(routine), "routine approval")} {"is" if len(routine) == 1 else "are"} listed in a '
                             '<a href="#routine" color="#2E74B5"><u>table at the end</u></a>')
            if other:
                ks = list(dict.fromkeys(o["kind"].lower() for o in other))
                extra.append(f'{s_(len(other), "other development")} ({", ".join(ks)}) under '
                             '<a href="#other" color="#2E74B5"><u>Other developments</u></a>')
            intro += ("; in addition, " + " and ".join(extra) + "." if extra else ".")
        story.append(Paragraph('<a name="overview"/>' + intro, st["body"]))
        if data.get("note"):   # a custom scope, e.g. "Court of Justice only, at the request of ..."
            story.append(Spacer(1, 6))
            story.append(Paragraph(escape(data["note"]), st["body"]))
        story.append(Spacer(1, 10))

        # ---- overview table
        if entries or routine or other:
            rows = [[Paragraph(h, st["thead"]) for h in (("Source" if com is not None else "Court"),
                                                         "Case", "Name", "Document", "Date")]]
            section_rows, link_rows = [], []
            prev = None
            for i, e in enumerate(entries):
                sec = section_of(e)
                if sec != prev:
                    prev = sec
                    section_rows.append(len(rows))
                    rows.append([Paragraph(escape(sec), st["sechead"]), "", "", "", ""])
                # every cell of the row links to the entry, so a click anywhere on the row jumps there
                def lk(text, color="#1A1A1A", i=i):
                    return Paragraph(f'<a href="#e{i}" color="{color}">{text}</a>', st["tcell"])
                if e.get("source") == "COM":
                    doc = e["document_type"].split(" – ")[0]
                    doc = {"Decision not to raise objections": "Approval",
                           "Decision to open the formal investigation procedure": "In-depth investigation opened",
                           "Decision finding no aid": "No aid"}.get(doc, doc)
                    src = "COM"
                else:
                    doc = "AG Opinion" if e["document_type"] == "Opinion" else e["document_type"]
                    src = "CJ" if e["court"] == "Court of Justice" else "GC"
                rows.append([
                    lk(src),
                    lk(f'<u>{escape(ref_of(e))}</u>', "#2E74B5"),
                    lk(escape(e["case_name"]) + (" ‡" if e.get("press_only") else "")),
                    lk(escape(doc) + (f' <font color="#9A5B00"><b>[{translated(e)}]</b></font>'
                                      if translated(e) else "")),
                    lk(short_date(e["date"])),
                ])
            if courts and com is not None and not (rulings or opinions):   # show that the Courts were checked
                section_rows = [1] + [r + 2 for r in section_rows]
                link_rows = [2] + [r + 2 for r in link_rows]
                rows[1:1] = [[Paragraph("Court of Justice and General Court", st["sechead"]), "", "", "", ""],
                             [Paragraph("–", st["tcell"]),
                              Paragraph("<i>No State aid judgment, order or Advocate General opinion in the "
                                        "period</i>", st["tcell"]), "", "", ""]]
            for anchor, title, n, what in (("routine", "Routine approvals", len(routine),
                                            "routine approval" + ("s" if len(routine) != 1 else "")),
                                           ("other", "Other developments", len(other),
                                            "other development" + ("s" if len(other) != 1 else ""))):
                if not n:
                    continue
                section_rows.append(len(rows))
                rows.append([Paragraph(f'<a href="#{anchor}" color="#1F3864">{title}</a>', st["sechead"]),
                             "", "", "", ""])
                link_rows.append(len(rows))
                rows.append([Paragraph(f'<a href="#{anchor}" color="#1A1A1A">COM</a>', st["tcell"]),
                             Paragraph(f'<a href="#{anchor}" color="#2E74B5"><u>Go to the table of {n} {what}'
                                       '</u></a>', st["tcell"]), "", "", ""])
            t = Table(rows, colWidths=[17 * mm, 38 * mm, 65 * mm, 28 * mm, 22 * mm], repeatRows=1)
            t.setStyle(TableStyle([
                ("BACKGROUND", (0, 0), (-1, 0), NAVY),
                ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#F5F7FA")]),
                ("LINEBELOW", (0, 0), (-1, -1), 0.4, colors.HexColor("#D0D7E1")),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("TOPPADDING", (0, 0), (-1, -1), 3), ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
            ] + [c for r in section_rows for c in (
                ("SPAN", (0, r), (-1, r)), ("BACKGROUND", (0, r), (-1, r), SEC_BG),
                ("LINEABOVE", (0, r), (-1, r), 1.2, NAVY),
                ("TOPPADDING", (0, r), (-1, r), 5), ("BOTTOMPADDING", (0, r), (-1, r), 5))]
              + [("SPAN", (1, r), (-1, r)) for r in link_rows]))
            story.append(t)
            story.append(Spacer(1, 4))
            if any(translated(e) for e in entries):
                langs = sorted({translated(e) for e in entries if translated(e)})
                marks = [f'<font color="#9A5B00"><b>[{l}]</b></font> ({LANGUAGES.get(l, l)})' for l in langs]
                marks = marks[0] if len(marks) == 1 else ", ".join(marks[:-1]) + " or " + marks[-1]
                story.append(Paragraph(
                    f"Entries marked {marks} were summarised by AI from the original-language text, because no "
                    f"English version was available on {nice_date(checked)}. They are not official translations.",
                    st["small"]))
            legend = ["Click a row to go to the entry"]
            if any(e.get("press_only") for e in entries):
                legend.append("‡ = based on the Commission's press release; the decision itself had not been "
                              "published on the date of the report")
            if com is not None:
                legend.append("CJ = Court of Justice; GC = General Court; COM = European Commission")
            story.append(Paragraph("; ".join(legend) + ".", st["small"]))
            story.append(Spacer(1, 12))

        # ---- generated on date (kept on the cover page so it never ends up alone on a last page)
        story.append(Spacer(1, 4))
        story.append(Paragraph(f"Generated on {nice_date(dt.date.today().isoformat())}.", st["small"]))

        # ---- entries
        label_w, val_w = 52 * mm, 118 * mm
        current_court = None
        for i, e in enumerate(entries):
            block = []
            is_op = e["document_type"] == "Opinion"
            is_com = e.get("source") == "COM"
            section = section_of(e)
            if section != current_court:
                current_court = section
                block.append(Paragraph(escape(current_court), st["h2"]))
            kind = {"Judgment": "judgment", "Order": "order", "Opinion": "opinion"}.get(e["document_type"], "document")
            if is_com:
                url = e.get("decision_url") or e["url"]
                heading = (f'<a name="e{i}"/><a href="{escape(url)}" color="#2E74B5">'
                           f'<u>{escape(e.get("ref") or "")} – {escape(e["case_name"])} – '
                           f'{escape(e["document_type"].split(" – ")[0])} of {nice_date(e["date"])}</u></a>')
            else:
                heading = (f'<a name="e{i}"/><a href="{escape(e["eurlex_url"])}" color="#2E74B5">'
                           f'<u>{escape(e["case"])} – {escape(e["case_name"])} – '
                           f'{"Opinion" if is_op else e["document_type"]} of {nice_date(e["date"])}</u></a>')
            block.append(Paragraph(heading, st["case"]))

            accent = COM_ACCENT if is_com else CJ if e["court"] == "Court of Justice" else GC
            court_line = escape(e.get("court") or "")
            if is_op:
                court_line += f' – Advocate General {escape(e.get("advocate_general") or "")}'.rstrip()
            first = (f'<font color="{accent.hexval().replace("0x", "#")}"><b>{court_line}</b></font><br/>'
                     f'{escape(e["case"])}<br/>'
                     f'Date of {kind}: {nice_date(e["date"])}<br/>'
                     + (f'Case status: {"pending" if e.get("case_status") == "pending" else "closed"}<br/>'
                        if is_op else "")
                     + f'<font size="8.5" color="#5B6573">{escape(e.get("ecli") or "")}</font>') if not is_com else (
                f'<font color="{COM_ACCENT.hexval().replace("0x", "#")}"><b>European Commission</b></font><br/>'
                + (f'{escape(e["ref"])}<br/>' if e.get("ref") else "")
                + f'{escape(e["document_type"])}<br/>'
                + f'{e.get("date_label") or "Date of decision"}: {nice_date(e["date"])}'
                + ('<br/><font size="8.5" color="#8B1E3F">‡ Based on the press release: the decision had not been '
                   'published on the date of this report.</font>' if e.get("press_only") else ""))
            first_cell = [Paragraph(first, st["cell"])]
            if translated(e):
                lang = LANGUAGES.get(translated(e), translated(e))
                first_cell.append(Paragraph(
                    f"<b>Summarised by AI from the {lang} text</b> – no English version was available on "
                    f"{nice_date(checked)}. Not an official translation.", st["flag"]))
            proc = f'<b>{escape(e.get("proceeding") or "")}</b>'
            if e.get("referring_court_or_parties"):
                proc += "<br/>" + escape(e["referring_court_or_parties"]).replace("\n", "<br/>")
            kw = e.get("keywords") or []
            kw = "; ".join(kw) if isinstance(kw, list) else str(kw)
            if is_com:
                link = f'<a href="{escape(e["url"])}" color="#2E74B5"><u>{escape(e.get("url_label") or "Source")}</u></a>'
                if e.get("decision_url"):
                    link = (f'<a href="{escape(e["decision_url"])}" color="#2E74B5"><u>'
                            f'{escape(e.get("decision_label") or "Decision")}</u></a><br/>' + link)
            else:
                link = (f'<a href="{escape(e["eurlex_url"])}" color="#2E74B5"><u>Open on EUR-Lex</u></a>'
                        f' <font size="8.5" color="#5B6573">(CELEX {escape(e.get("celex") or "")})</font>')
            if not is_com and e.get("on_eurlex") is False:
                link += ("<br/><font size='8.5' color='#5B6573'>Not yet published on EUR-Lex on the date of this "
                         f"report. Full text on InfoCuria: </font><a href=\"{escape(e['curia_url'])}\" "
                         "color='#2E74B5'><font size='8.5'><u>link</u></font></a>")
            link += ('<br/><a href="#overview" color="#5B6573"><font size="8.5"><u>↑ Back to the list of cases'
                     '</u></font></a>')
            summary = [Paragraph(p, st["cell"]) for p in para_text(e.get("summary"))] or [Paragraph("", st["cell"])]
            summary_cell = []
            for k, p in enumerate(summary):
                if k:
                    summary_cell.append(Spacer(1, 4))
                summary_cell.append(p)

            rows = [
                [Paragraph("Authority, case no, date" if is_com else
                           "Court, Advocate General, case no, date of opinion" if is_op
                           else "Court, case no, date of judgment", st["label"]), first_cell],
                [Paragraph("Type of proceeding:", st["label"]), Paragraph(proc, st["cell"])],
                [Paragraph("Legal basis:", st["label"]), Paragraph(escape(e.get("legal_basis") or ""), st["cell"])],
                [Paragraph("Keywords:", st["label"]), Paragraph(escape(kw), st["cell"])],
                [Paragraph("Summary:", st["label"]), summary_cell],
                [Paragraph("Source:" if is_com else "EUR-Lex:", st["label"]), Paragraph(link, st["cell"])],
            ]
            kwargs = {}
            try:
                Table([[""]], splitInRow=1)
                kwargs["splitInRow"] = 1
            except TypeError:
                pass
            t = Table(rows, colWidths=[label_w, val_w], **kwargs)
            t.setStyle(TableStyle([
                ("GRID", (0, 0), (-1, -1), 0.6, GRID),
                ("BACKGROUND", (0, 0), (0, -1), LABEL_BG),
                ("LINEBEFORE", (0, 0), (0, -1), 3, accent),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("TOPPADDING", (0, 0), (-1, -1), 4), ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
                ("LEFTPADDING", (0, 0), (-1, -1), 6), ("RIGHTPADDING", (0, 0), (-1, -1), 6),
            ]))
            # Keep an entry (court heading, case heading and table) on one page; an entry longer than a
            # page starts where it is and splits (KeepTogether would first throw a page break and could
            # leave a blank page).
            flows = block + [t]
            if sum(f.wrap(170 * mm, 10000)[1] for f in flows) < 250 * mm:
                story.append(KeepTogether(flows))
            else:  # no keepWithNext here: it would group heading and table and force a page break
                story.append(CondPageBreak(90 * mm))
                story += flows
            if i < len(entries) - 1:  # no trailing spacer: it can push an empty last page
                story.append(Spacer(1, 16))

        def back():
            return Paragraph('<a href="#overview" color="#5B6573"><u>↑ Back to the list of cases</u></a>',
                             st["small"])

        def table(rows, widths):
            t = Table(rows, colWidths=widths, repeatRows=1)
            t.setStyle(TableStyle([
                ("BACKGROUND", (0, 0), (-1, 0), NAVY),
                ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#F5F7FA")]),
                ("LINEBELOW", (0, 0), (-1, -1), 0.4, colors.HexColor("#D0D7E1")),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("TOPPADDING", (0, 0), (-1, -1), 3), ("BOTTOMPADDING", (0, 0), (-1, -1), 3)]))
            return t

        # ---- routine approvals (Daily News only, no press release of their own)
        if routine:
            story += [PageBreak(), Paragraph('<a name="routine"/>Routine approvals – European Commission', st["h2"]),
                      Paragraph("State aid approved by the Commission without an in-depth investigation and announced "
                                "only in the Daily News. One line each; the link opens the announcement.",
                                st["small"]), Spacer(1, 4)]
            rows = [[Paragraph(h, st["thead"]) for h in ("Case", "Measure", "Legal basis / framework", "Date")]]
            for r in sorted(routine, key=lambda r: (r["date"], r["ref"])):
                rows.append([Paragraph(f'<a href="{escape(r["url"])}" color="#2E74B5"><u>{escape(r["ref"])}</u></a>',
                                       st["tcell"]),
                             Paragraph(escape(r["title_en"]), st["tcell"]),
                             Paragraph(escape(r.get("basis") or ""), st["tcell"]),
                             Paragraph(short_date(r["date"]), st["tcell"])])
            story += [table(rows, [30 * mm, 80 * mm, 40 * mm, 20 * mm]), Spacer(1, 4), back()]

        # ---- other developments (policy steps, consultations ...)
        if other:
            story += [PageBreak(), Paragraph('<a name="other"/>Other developments – European Commission', st["h2"]),
                      Paragraph("Consultations, new or prolonged frameworks and guidelines, evaluations and similar "
                                "items of the period. These are not decisions; one line each, the link opens the "
                                "source.", st["small"]), Spacer(1, 4)]
            rows = [[Paragraph(h, st["thead"]) for h in ("Type", "Item", "Status / content", "Date")]]
            for o in sorted(other, key=lambda o: o["date"]):
                rows.append([Paragraph(escape(o["kind"]), st["tcell"]),
                             Paragraph(f'<a href="{escape(o["url"])}" color="#2E74B5"><u>{escape(o["title_en"])}</u>'
                                       '</a>', st["tcell"]),
                             Paragraph(escape(o.get("note") or ""), st["tcell"]),
                             Paragraph(short_date(o["date"]), st["tcell"])])
            story += [table(rows, [22 * mm, 62 * mm, 66 * mm, 20 * mm]), Spacer(1, 4), back()]
        return story

    scope = ("European Commission · " if not courts else
             "EU courts and European Commission · " if com is not None else "")
    footer = f"State aid case law report · {scope}{period}"

    def make_doc(target):
        return SimpleDocTemplate(target, pagesize=A4, leftMargin=20 * mm, rightMargin=20 * mm,
                                 topMargin=18 * mm, bottomMargin=22 * mm,
                                 title=f"State aid case law report – {period}",
                                 author="State aid case law report",
                                 subject="State aid rulings, Advocate General opinions and Commission decisions")

    # pass 1: count pages; pass 2: the real file with "Page X of Y"
    counter = {"n": 0}

    def count(canv, doc):
        counter["n"] = canv.getPageNumber()

    make_doc(io.BytesIO()).build(make_story(), onFirstPage=count, onLaterPages=count)
    paint = footer_painter(footer, R, counter["n"])
    make_doc(out).build(make_story(), onFirstPage=paint, onLaterPages=paint)
    if problems:
        print("DRAFT - incomplete entries:\n  " + "\n  ".join(problems), file=sys.stderr)
    print(f"Wrote {out} ({len(entries)} entr{'y' if len(entries) == 1 else 'ies'}, {len(routine)} routine "
          f"approvals, {len(other)} other developments, {counter['n']} pages)")


def read_json(path, default):
    if not os.path.exists(path):
        return default
    with open(path, encoding="utf-8") as fh:
        try:
            return json.load(fh)
        except json.JSONDecodeError as ex:
            sys.exit(f"{path} is not valid JSON: {ex}")


def load(workdir):
    meta = read_json(os.path.join(workdir, "cases.json"), None)
    if meta is None:   # Commission only (fetch_cases.py not run)
        meta = read_json(os.path.join(workdir, "commission.json"), None)
        if meta is None:
            sys.exit(f"{workdir} has neither cases.json nor commission.json - run the fetch scripts first.")
        meta = {"period_from": meta["period_from"], "period_to": meta["period_to"], "order": [],
                "generated": meta.get("generated"), "courts_not_covered": True}
    edir = os.path.join(workdir, "entries")
    by_id = {}
    for fn in sorted(glob.glob(os.path.join(edir, "*.json"))):
        with open(fn, encoding="utf-8") as fh:
            try:
                e = json.load(fh)
            except json.JSONDecodeError as ex:
                sys.exit(f"{fn} is not valid JSON: {ex}")
        by_id[e.get("id") or os.path.splitext(os.path.basename(fn))[0]] = e
    order = meta.get("order") or []
    rank = {"Court of Justice": 0, "General Court": 1, "Advocate General opinions": 2, "European Commission": 3}
    entries = sorted(by_id.values(), key=lambda e: (rank.get(section_of(e), 9), e.get("date") or "", ref_of(e)))
    extra = [e["case"] for e in entries if e.get("id") not in order and e.get("source") != "COM"]
    if extra:
        print("Entries added after the search (completeness check or by hand): " + ", ".join(extra))
    cand_ids = {os.path.splitext(os.path.basename(f))[0] for f in glob.glob(os.path.join(workdir, "candidates", "*.json"))}
    missing = [i for i in order if i not in by_id and i not in cand_ids]
    if missing:
        print("WARNING: documents found by the search have no entry file: " + ", ".join(missing), file=sys.stderr)
    candidates = []
    for fn in sorted(glob.glob(os.path.join(workdir, "candidates", "*.json"))):
        with open(fn, encoding="utf-8") as fh:
            try:
                c = json.load(fh)
            except json.JSONDecodeError as ex:
                sys.exit(f"{fn} is not valid JSON: {ex}")
        if c.get("id") in by_id:   # moved to entries/ and the copy left behind
            continue
        candidates.append(c)
    return {"period_from": meta["period_from"], "period_to": meta["period_to"], "entries": entries,
            "candidates": candidates,
            "commission": read_json(os.path.join(workdir, "commission.json"), None),
            "routine": read_json(os.path.join(workdir, "routine.json"), []),
            "other": read_json(os.path.join(workdir, "other.json"), []),
            "not_included": read_json(os.path.join(workdir, "not_included.json"), []),
            "courts": not meta.get("courts_not_covered"),
            "sweep": meta.get("sweep"), "note": meta.get("note"), "generated": meta.get("generated")}


def workfolder_summary(data):
    """How the report was made - for the chat, not for the PDF."""
    lines = []
    sweep = data.get("sweep") or {}
    if not data.get("courts", True):
        lines.append("EU courts: not covered (fetch_cases.py not run).")
    elif sweep.get("documents_checked") is not None:
        added = [e["case"] for e in data["entries"] if e.get("found_by") == "completeness check"]
        lines.append(f"Completeness check: {sweep['documents_checked']} documents of the two Courts in the period, "
                     f"{sweep.get('screened', 0)} screened, {len(sweep.get('candidates') or [])} flagged, "
                     f"{len(added)} added" + (f" ({', '.join(added)})" if added else "") + ".")
    else:
        lines.append("Completeness check: NOT RUN (fetch_cases.py --no-sweep or --no-text).")
    for c in data.get("candidates") or []:
        lines.append(f"  excluded candidate: {c.get('case')} {c.get('case_name')} ({c.get('document_type')}, "
                     f"{c.get('date')}) - {c.get('exclusion_reason') or 'UNDECIDED'}")
    com = data.get("commission")
    if com is None:
        lines.append("European Commission: not covered (fetch_commission.py not run).")
    elif not com.get("ok"):
        lines.append(f"European Commission: NOT CHECKED - {com.get('error')}")
    else:
        lines.append(f"European Commission: {com['documents']} press corner documents of the period, "
                     f"{com['state_aid_items']} State aid items -> "
                     f"{sum(1 for e in data['entries'] if e.get('source') == 'COM')} entries "
                     f"({sum(1 for e in data['entries'] if e.get('press_only'))} from the press release only), "
                     f"{len(data.get('routine') or [])} routine, {len(data.get('other') or [])} other.")
    for x in data.get("not_included") or []:
        lines.append(f"  not included: {x.get('ref')} {x.get('title')} - {x.get('reason')}")
    return "\n".join(lines)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("workdir", help="work directory produced by fetch_cases.py (contains cases.json and entries/)")
    ap.add_argument("-o", "--out", help="output PDF (default: <workdir>/State_aid_case_law_<from>_<to>.pdf)")
    ap.add_argument("--prepared-for", default="",
                    help="line shown under the title ('' to omit)")
    ap.add_argument("--draft", action="store_true", help="build even if entries are incomplete")
    ap.add_argument("--note", default=None,
                    help="scope note printed under the introduction, e.g. for a custom request "
                         "('General Court only, at the request of ...'); overrides the note in cases.json")
    a = ap.parse_args()
    data = load(a.workdir)
    if a.note is not None:
        data["note"] = a.note
    out = a.out or os.path.join(a.workdir, f"State_aid_case_law_{data['period_from']}_{data['period_to']}.pdf")
    build(data, out, draft=a.draft, prepared_for=a.prepared_for or None)


if __name__ == "__main__":
    main()
