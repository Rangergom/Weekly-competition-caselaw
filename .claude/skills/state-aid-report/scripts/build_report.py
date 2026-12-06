#!/usr/bin/env python3
"""Render the entries (filled in by the AI) into the State aid case law PDF report.

Rulings (judgments and orders) come first, grouped by court; Advocate General
opinions follow in their own section. Page 1 has a clickable list of cases; every
entry links back to it.

How the report was made (completeness check, candidates and exclusions) is not
printed: it stays in the work folder (cases.json, completeness.json, candidates/)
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
from reportlab.platypus import (CondPageBreak, KeepTogether, Paragraph, SimpleDocTemplate, Spacer, Table,
                                TableStyle)

REQUIRED = ["proceeding", "referring_court_or_parties", "legal_basis", "keywords", "summary"]
REQUIRED_OPINION = REQUIRED + ["advocate_general"]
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
    for e in entries:
        missing = [f for f in (REQUIRED_OPINION if e.get("document_type") == "Opinion" else REQUIRED)
                   if not e.get(f)]
        if missing:
            problems.append(f"{e.get('case')}: missing {', '.join(missing)}")
        problems += [f"{e.get('case')}: {p}" for p in language_problems(e)]
        if CLASSIFICATION.search(" ".join(str(e.get(f) or "") for f in ("summary", "proceeding", "keywords"))):
            problems.append(f"{e.get('case')}: talks about database classification (InfoCuria) - "
                            "explain the State aid relevance instead")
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
        "thead": ParagraphStyle("thead", fontName=B, fontSize=8.8, leading=11.2, textColor=colors.white),
    }

    d0, d1 = data["period_from"], data["period_to"]
    period = period_label(d0, d1)
    checked = (data.get("generated") or dt.date.today().isoformat())[:10]   # date the texts were fetched
    wk = week_label(d0, d1)
    def make_story():
        story = []

        # ---- cover block
        story.append(Paragraph("State aid case law report", st["title"]))
        story.append(Spacer(1, 3))
        story.append(Paragraph("Court of Justice and General Court – judgments, orders and Advocate General "
                               "opinions", st["sub"]))
        story.append(Paragraph(f"Period: {period}" + (f" ({wk})" if wk else ""), st["sub"]))
        if prepared_for:
            story.append(Paragraph(escape(prepared_for), st["sub"]))
        story.append(Spacer(1, 10))

        rulings = [e for e in entries if e["document_type"] != "Opinion"]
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
        story.append(Paragraph('<a name="overview"/>' + intro, st["body"]))
        if data.get("note"):   # a custom scope, e.g. "Court of Justice only, at the request of ..."
            story.append(Spacer(1, 6))
            story.append(Paragraph(escape(data["note"]), st["body"]))
        story.append(Spacer(1, 10))

        # ---- overview table
        if entries:
            rows = [[Paragraph(h, st["thead"]) for h in ("Court", "Case", "Name", "Document", "Date")]]
            section_rows = []
            prev = None
            for i, e in enumerate(entries):
                sec = "Advocate General opinions" if e["document_type"] == "Opinion" else e["court"]
                if sec != prev:
                    prev = sec
                    section_rows.append(len(rows))
                    rows.append([Paragraph(escape(sec), st["sechead"]), "", "", "", ""])
                # every cell of the row links to the entry, so a click anywhere on the row jumps there
                def lk(text, color="#1A1A1A", i=i):
                    return Paragraph(f'<a href="#e{i}" color="{color}">{text}</a>', st["tcell"])
                rows.append([
                    lk("CJ" if e["court"] == "Court of Justice" else "GC"),
                    lk(f'<u>{escape(e["case"].replace("Joined Cases ", "").replace("Case ", ""))}</u>', "#2E74B5"),
                    lk(escape(e["case_name"])),
                    lk(("AG Opinion" if e["document_type"] == "Opinion" else e["document_type"])
                       + (f' <font color="#9A5B00"><b>[{translated(e)}]</b></font>' if translated(e) else "")),
                    lk(nice_date(e["date"])),
                ])
            t = Table(rows, colWidths=[14 * mm, 38 * mm, 62 * mm, 22 * mm, 34 * mm], repeatRows=1)
            t.setStyle(TableStyle([
                ("BACKGROUND", (0, 0), (-1, 0), NAVY),
                ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#F5F7FA")]),
                ("LINEBELOW", (0, 0), (-1, -1), 0.4, colors.HexColor("#D0D7E1")),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("TOPPADDING", (0, 0), (-1, -1), 3), ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
            ] + [c for r in section_rows for c in (
                ("SPAN", (0, r), (-1, r)), ("BACKGROUND", (0, r), (-1, r), SEC_BG),
                ("LINEABOVE", (0, r), (-1, r), 1.2, NAVY),
                ("TOPPADDING", (0, r), (-1, r), 5), ("BOTTOMPADDING", (0, r), (-1, r), 5))]))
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
            story.append(Paragraph("Click a row to go to the entry.", st["small"]))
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
            section = "Advocate General opinions" if is_op else e["court"]
            if section != current_court:
                current_court = section
                block.append(Paragraph(escape(current_court), st["h2"]))
            kind = {"Judgment": "judgment", "Order": "order", "Opinion": "opinion"}.get(e["document_type"], "document")
            heading = (f'<a name="e{i}"/><a href="{escape(e["eurlex_url"])}" color="#2E74B5">'
                       f'<u>{escape(e["case"])} – {escape(e["case_name"])} – '
                       f'{"Opinion" if is_op else e["document_type"]} of {nice_date(e["date"])}</u></a>')
            block.append(Paragraph(heading, st["case"]))

            accent = CJ if e["court"] == "Court of Justice" else GC
            court_line = escape(e["court"])
            if is_op:
                court_line += f' – Advocate General {escape(e.get("advocate_general") or "")}'.rstrip()
            first = (f'<font color="{accent.hexval().replace("0x", "#")}"><b>{court_line}</b></font><br/>'
                     f'{escape(e["case"])}<br/>'
                     f'Date of {kind}: {nice_date(e["date"])}<br/>'
                     + (f'Case status: {"pending" if e.get("case_status") == "pending" else "closed"}<br/>'
                        if is_op else "")
                     + f'<font size="8.5" color="#5B6573">{escape(e.get("ecli") or "")}</font>')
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
            link = (f'<a href="{escape(e["eurlex_url"])}" color="#2E74B5"><u>Open on EUR-Lex</u></a>'
                    f' <font size="8.5" color="#5B6573">(CELEX {escape(e.get("celex") or "")})</font>')
            if e.get("on_eurlex") is False:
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
                [Paragraph("Court, Advocate General, case no, date of opinion" if is_op
                           else "Court, case no, date of judgment", st["label"]), first_cell],
                [Paragraph("Type of proceeding:", st["label"]), Paragraph(proc, st["cell"])],
                [Paragraph("Legal basis:", st["label"]), Paragraph(escape(e.get("legal_basis") or ""), st["cell"])],
                [Paragraph("Keywords:", st["label"]), Paragraph(escape(kw), st["cell"])],
                [Paragraph("Summary:", st["label"]), summary_cell],
                [Paragraph("EUR-Lex:", st["label"]), Paragraph(link, st["cell"])],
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
        return story

    footer = f"State aid case law report · {period}"

    def make_doc(target):
        return SimpleDocTemplate(target, pagesize=A4, leftMargin=20 * mm, rightMargin=20 * mm,
                                 topMargin=18 * mm, bottomMargin=22 * mm,
                                 title=f"State aid case law report – {period}",
                                 author="State aid case law report",
                                 subject="CJEU State aid rulings and Advocate General opinions")

    # pass 1: count pages; pass 2: the real file with "Page X of Y"
    counter = {"n": 0}

    def count(canv, doc):
        counter["n"] = canv.getPageNumber()

    make_doc(io.BytesIO()).build(make_story(), onFirstPage=count, onLaterPages=count)
    paint = footer_painter(footer, R, counter["n"])
    make_doc(out).build(make_story(), onFirstPage=paint, onLaterPages=paint)
    if problems:
        print("DRAFT - incomplete entries:\n  " + "\n  ".join(problems), file=sys.stderr)
    print(f"Wrote {out} ({len(entries)} entr{'y' if len(entries) == 1 else 'ies'})")


def load(workdir):
    with open(os.path.join(workdir, "cases.json"), encoding="utf-8") as fh:
        meta = json.load(fh)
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
    court_rank = {"Court of Justice": 0, "General Court": 1}
    entries = sorted(by_id.values(), key=lambda e: (
        e.get("document_type") == "Opinion",
        0 if e.get("document_type") == "Opinion" else court_rank.get(e.get("court"), 9),
        e.get("date") or "", e.get("case") or ""))
    extra = [e["case"] for e in entries if e.get("id") not in order]
    if extra:
        print("Entries added after the search (completeness check or by hand): " + ", ".join(extra))
    missing = [i for i in order if i not in by_id]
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
            "sweep": meta.get("sweep"), "note": meta.get("note"), "generated": meta.get("generated")}


def workfolder_summary(data):
    """How the report was made - for the chat, not for the PDF."""
    lines = []
    sweep = data.get("sweep") or {}
    if sweep.get("documents_checked") is not None:
        added = [e["case"] for e in data["entries"] if e.get("found_by") == "completeness check"]
        lines.append(f"Completeness check: {sweep['documents_checked']} documents of the two Courts in the period, "
                     f"{sweep.get('screened', 0)} screened, {len(sweep.get('candidates') or [])} flagged, "
                     f"{len(added)} added" + (f" ({', '.join(added)})" if added else "") + ".")
    else:
        lines.append("Completeness check: NOT RUN (fetch_cases.py --no-sweep or --no-text).")
    for c in data.get("candidates") or []:
        lines.append(f"  excluded candidate: {c.get('case')} {c.get('case_name')} ({c.get('document_type')}, "
                     f"{c.get('date')}) - {c.get('exclusion_reason') or 'UNDECIDED'}")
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
