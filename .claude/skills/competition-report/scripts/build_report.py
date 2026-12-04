#!/usr/bin/env python3
"""Render the entries (filled in by the AI) into the competition report PDF.

Sections: EU Court of Justice, General Court, Advocate General opinions, European Commission,
Konkurransetilsynet (Norway), Samkeppniseftirlitið (Iceland); then the routine merger clearances
table and "Checked and not included". Without authorities.json (fetch_authorities.py not run)
the report covers the EU courts only, as before.

Usage:
  python3 build_report.py work/2026-11-16_2026-11-29 [-o report.pdf] [--draft]

Reads from <workdir>: cases.json and/or authorities.json, entries/*.json, candidates/*.json
(each left there needs an exclusion_reason), routine.json, not_included.json.
Refuses to build if an entry still has an empty analytical field, a routine row has no
English description, a candidate is undecided, or report text looks non-English, unless --draft.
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
                     r"régime|der|die|das|und|nicht|Urteil|Beschluss|della|delle|sentenza|ordinanza|"
                     r"og|ikke|ekki|samruni|samruna|kaup|vedtak|avgjørelse|ákvörðun|úrskurður|gegn|"
                     r"konkurranseloven|samkeppnislaga|overtredelsesgebyr|foretakssammenslutning)\b",
                     re.IGNORECASE)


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
             "HU": "Hungarian", "IS": "Icelandic", "IT": "Italian", "LT": "Lithuanian", "LV": "Latvian", "MT": "Maltese", "NL": "Dutch", "NO": "Norwegian",
             "PL": "Polish", "PT": "Portuguese", "RO": "Romanian", "SK": "Slovak", "SL": "Slovenian", "SV": "Swedish"}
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


# -------------------------------------------------------------------------- sections

SECTIONS = [
    ("CJ", "EU – Court of Justice"),
    ("GC", "EU – General Court"),
    ("AG", "EU – Advocate General opinions"),
    ("COM", "European Commission"),
    ("NCA", "Norway – Konkurransetilsynet (Norwegian Competition Authority)"),
    ("ICA", "Iceland – Samkeppniseftirlitið (Icelandic Competition Authority), Competition Appeals Committee "
            "and courts"),
]
SOURCE_NAMES = {"COM": "European Commission", "NCA": "Konkurransetilsynet", "ICA": "Samkeppniseftirlitið",
                "EU": "EU courts"}
ACCENT = {"CJ": CJ, "GC": GC, "AG": CJ, "COM": colors.HexColor("#003399"), "NCA": colors.HexColor("#BA0C2F"),
          "ICA": colors.HexColor("#02529C")}
REQUIRED_AUTHORITY = ["case_name", "subject_areas", "proceeding", "referring_court_or_parties", "legal_basis",
                      "keywords", "summary"]


def section_of(e):
    if e.get("source"):
        return e["source"]
    if e.get("document_type") == "Opinion":
        return "AG"
    return "CJ" if e.get("court") == "Court of Justice" else "GC"


def is_eu(e):
    return not e.get("source")


def abbr(e):
    sec = section_of(e)
    if sec == "ICA":
        b = e.get("body") or ""
        return "IS appeal" if "Appeals" in b else ("IS court" if "Samkeppniseftirlitið" not in b else "ICA")
    if sec == "AG":
        return "AG"
    return sec


def short_date(iso):
    d = dt.date.fromisoformat(iso)
    return f"{d.day} {d.strftime('%b')} {d.year}"


def ref_of(e):
    return (e.get("case") or "").replace("Joined Cases ", "").replace("Case ", "") if is_eu(e) else (e.get("ref") or "")


def s_(n, w, pl=None):
    return f"{n} {w if n == 1 else (pl or w + 's')}"


# -------------------------------------------------------------------------- checks

def check(data):
    problems = []
    for e in data["entries"]:
        if is_eu(e):
            req = REQUIRED_OPINION if e.get("document_type") == "Opinion" else REQUIRED
        else:
            req = REQUIRED_AUTHORITY
        missing = [f for f in req if not e.get(f)]
        name = ref_of(e) or e.get("id")
        if missing:
            problems.append(f"{name}: missing {', '.join(missing)}")
        problems += [f"{name}: {p}" for p in language_problems(e)]
    for r in data["routine"]:
        if not r.get("title_en"):
            problems.append(f"routine clearance {r.get('ref')}: title_en (English description) is empty")
        elif r.get("source") != "COM" and FOREIGN.search(r["title_en"]):   # Commission titles are English already
            problems.append(f"routine clearance {r.get('ref')}: title_en looks non-English")
    for c in data["candidates"]:
        if c.get("source") in ("NCA", "ICA") and c.get("exclusion_reason") and not c.get("title_en"):
            problems.append(f"excluded candidate {c.get('title')}: title_en (English title) is empty")
        if not c.get("exclusion_reason"):
            problems.append(f"candidate {c.get('case') or c.get('title') or c.get('id')}: undecided - move it to "
                            "entries/ or give an exclusion_reason")
    for x in data["not_included"]:
        if not x.get("reason"):
            problems.append(f"not_included item {x.get('title')}: reason is empty")
        if x.get("source") in ("NCA", "ICA") and x.get("title") and not x.get("title_en"):
            problems.append(f"not_included item {x.get('title')}: title_en (English title) is empty")
    return problems


# -------------------------------------------------------------------------- coverage note

def coverage_note(data):
    d0, d1 = data["period_from"], data["period_to"]
    auth = data.get("authorities")
    lines = [f"<b>Sources checked for {period_label(d0, d1)}</b>"]
    if data.get("eu", True):
        sweep = data.get("sweep") or {}
        line = ("• <b>EU courts</b>: InfoCuria search of all competition subject headings (State aid excluded) – "
                "Court of Justice and General Court rulings in closed cases and all Advocate General opinions.")
        if sweep.get("documents_checked") is not None:
            flagged = len(sweep.get("candidates") or [])
            added = sum(1 for e in data["entries"] if e.get("found_by") == "completeness check")
            line += (f" Completeness check: all {sweep['documents_checked']} documents of the two Courts in the "
                     f"period were screened; {s_(flagged, 'document')} flagged and read, {added} added.")
        lines.append(line)
    else:
        lines.append("• <b>EU courts</b>: not covered in this report.")
    if auth is not None:
        src = auth.get("sources") or {}

        def unreachable(k, name):
            c = src.get(k)
            if c is None:
                return f"• <b>{name}</b>: not covered in this report."
            if not c.get("ok"):
                return f"• <b>{name}</b>: <b>not checked</b> – the website could not be reached ({escape(c.get('error', ''))})."
            return None
        c = src.get("COM") or {}
        lines.append(unreachable("COM", "European Commission") or
                     f"• <b>European Commission</b>: all {c.get('documents', 0)} press corner documents of the period "
                     f"({c.get('press_releases', 0)} press releases, {c.get('daily_news', 0)} Daily News) screened. "
                     "State aid, Foreign Subsidies Regulation and Digital Services Act items are left out. Commission "
                     "decisions are published weeks or months after the announcement, so these entries are based on "
                     "the press release (‡).")
        c = src.get("NCA") or {}
        lines.append(unreachable("NCA", "Konkurransetilsynet") or
                     f"• <b>Konkurransetilsynet</b>: decisions feed and news. {s_(c.get('decision_documents', 0), 'decision document')} "
                     "published in the period; case outcomes announced only by press release are marked ‡ (the "
                     "public version of a decision usually follows later).")
        lines.append("• <b>Not covered (Norway)</b>: Konkurranseklagenemnda (Competition Appeals Board) – its website "
                     "blocks automated access, so its decisions cannot be checked; Norwegian court rulings.")
        c = src.get("ICA") or {}
        lines.append(unreachable("ICA", "Samkeppniseftirlitið") or
                     "• <b>Samkeppniseftirlitið</b>: all decisions, opinions, Competition Appeals Committee rulings and "
                     "court rulings published in the period"
                     + (f"; {s_(c.get('pending', 0), 'merger')} still under review on the date of the report"
                        if c.get("pending") else "") + ".")
    if data.get("note"):
        lines.append(f"• <b>Scope</b>: {escape(data['note'])}")
    return "<br/>".join(lines)


# -------------------------------------------------------------------------- build

def build(data, out, draft=False, prepared_for=None):
    entries, routine, cands, notinc = data["entries"], data["routine"], data["candidates"], data["not_included"]
    multi = data.get("authorities") is not None
    problems = check(data)
    if problems and not draft:
        sys.exit("Entries are not ready:\n  " + "\n  ".join(problems)
                 + "\nFix them (all report text must be in English), or use --draft.")

    R, B, I = register_fonts()
    P = lambda name, **k: ParagraphStyle(name, fontName=k.pop("font", R), **k)
    st = {
        "title": P("title", font=B, fontSize=19, leading=23, textColor=NAVY),
        "sub": P("sub", fontSize=11, leading=15, textColor=MUTED),
        "body": P("body", fontSize=10, leading=13.6),
        "small": P("small", fontSize=8.5, leading=11, textColor=MUTED),
        "flag": P("flag", fontSize=8.5, leading=11, textColor=AMBER, backColor=AMBER_BG, borderColor=AMBER,
                  borderWidth=0.6, borderPadding=4, spaceBefore=6),
        "note": P("note", fontSize=8.8, leading=11.8, textColor=colors.HexColor("#333333"),
                  backColor=colors.HexColor("#F1F4F8"), borderColor=colors.HexColor("#C5CEDA"), borderWidth=0.6,
                  borderPadding=6, spaceBefore=4, spaceAfter=6),
        "h2": P("h2", font=B, fontSize=12.5, leading=16, textColor=NAVY, spaceBefore=4, spaceAfter=6),
        "h3": P("h3", font=B, fontSize=10.5, leading=14, textColor=NAVY, spaceBefore=6, spaceAfter=4),
        "case": P("case", fontSize=11.5, leading=15, textColor=LINK, spaceAfter=5),
        "label": P("label", font=B, fontSize=9.5, leading=12.6),
        "cell": P("cell", fontSize=9.5, leading=12.6, alignment=TA_LEFT),
        "tcell": P("tcell", fontSize=8.8, leading=11.2),
        "thead": P("thead", font=B, fontSize=8.8, leading=11.2, textColor=colors.white),
    }
    d0, d1 = data["period_from"], data["period_to"]
    period = period_label(d0, d1)
    checked = (data.get("generated") or dt.date.today().isoformat())[:10]
    wk = week_label(d0, d1)
    sections = [s for s in SECTIONS if multi or s[0] in ("CJ", "GC", "AG")]
    if not data.get("eu", True):
        sections = [s for s in sections if s[0] not in ("CJ", "GC", "AG")]
    hexc = lambda c: c.hexval().replace("0x", "#")

    def table_style(extra=()):
        return TableStyle([
            ("BACKGROUND", (0, 0), (-1, 0), NAVY),
            ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#F5F7FA")]),
            ("LINEBELOW", (0, 0), (-1, -1), 0.4, colors.HexColor("#D0D7E1")),
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ("TOPPADDING", (0, 0), (-1, -1), 3), ("BOTTOMPADDING", (0, 0), (-1, -1), 3)] + list(extra))

    def make_story():
        story = [Paragraph("Competition case law report", st["title"]), Spacer(1, 3)]
        if multi:
            sub = ("EU courts, European Commission, Norway and Iceland – judgments, decisions and Advocate General "
                   "opinions in competition cases" if data.get("eu", True) else
                   "European Commission, Norway and Iceland – decisions and rulings in competition cases")
        else:
            sub = ("Court of Justice and General Court – antitrust, abuse of dominance and merger control: "
                   "judgments, orders and Advocate General opinions")
        story.append(Paragraph(sub, st["sub"]))
        story.append(Paragraph(f"Period: {period}" + (f" ({wk})" if wk else ""), st["sub"]))
        if prepared_for:
            story.append(Paragraph(escape(prepared_for), st["sub"]))
        story.append(Spacer(1, 10))

        # ---- introduction
        when = f"for {wk}" if wk else f"for the period {period}"
        cnt = {k: sum(1 for e in entries if section_of(e) == k) for k, _ in SECTIONS}
        if multi:
            parts = []
            if data.get("eu", True):
                parts.append(f"{cnt['CJ'] + cnt['GC']} from the EU courts and {s_(cnt['AG'], 'Advocate General opinion')}")
            parts += [f"{cnt['COM']} from the European Commission", f"{cnt['NCA']} from Norway",
                      f"{cnt['ICA']} from Iceland"]
            intro = (f"Please find below a summary of the competition law rulings, decisions and opinions {when}: "
                     f"<b>{len(entries)}</b> entr{'y' if len(entries) == 1 else 'ies'} – " + ", ".join(parts[:-1])
                     + f" and {parts[-1]}. State aid is covered by a separate report.")
            if routine:
                nc = sum(1 for r in routine if r["source"] == "COM")
                ni = sum(1 for r in routine if r["source"] == "ICA")
                bits = ([f"{nc} by the Commission"] if nc else []) + ([f"{ni} by Samkeppniseftirlitið"] if ni else [])
                intro += (f" In addition, {s_(len(routine), 'routine merger clearance')} ({' and '.join(bits)}) "
                          'are listed in a <a href="#routine" color="#2E74B5"><u>table at the end</u></a>.')
        else:
            rulings = [e for e in entries if e["document_type"] != "Opinion"]
            n_op = cnt["AG"]
            intro = (f"Please find below a summary of the judgments and orders of the Court of Justice and the "
                     f"General Court, and of the opinions of the Advocates General, in competition cases (Articles "
                     f"101, 102 and 106 TFEU and merger control; State aid is covered by a separate report) {when}. ")
            if rulings:
                intro += (f"The report covers <b>{len(rulings)}</b> ruling{'s' if len(rulings) != 1 else ''} "
                          f"({cnt['CJ']} Court of Justice, {cnt['GC']} General Court)")
            else:
                intro += "No judgments or orders in competition cases were delivered in closed cases"
            intro += (f" and <b>{n_op}</b> Advocate General opinion{'s' if n_op != 1 else ''}." if n_op
                      else ", and no Advocate General opinion was delivered in a competition case.")
        story.append(Paragraph('<a name="overview"/>' + intro, st["body"]))
        story.append(Spacer(1, 6))
        story.append(Paragraph(coverage_note(data), st["note"]))

        # ---- overview table
        rows = [[Paragraph(h, st["thead"]) for h in ("Source", "Reference", "Name", "Document", "Date")]]
        sec_rows, empty_rows = [], []
        for key, title in sections:
            items = [(i, e) for i, e in enumerate(entries) if section_of(e) == key]
            if not items and not multi:
                continue
            sec_rows.append(len(rows))
            rows.append([Paragraph(f"<b>{escape(title)}</b>", st["tcell"]), "", "", "", ""])
            if not items:
                empty_rows.append(len(rows))
                rows.append([Paragraph("–", st["tcell"]),
                             Paragraph("<i>Nothing in the period</i>", st["tcell"]), "", "", ""])
                continue
            for i, e in items:
                def lk(text, color="#1A1A1A", i=i):
                    return Paragraph(f'<a href="#e{i}" color="{color}">{text}</a>', st["tcell"])
                doc = "AG Opinion" if section_of(e) == "AG" else e["document_type"].split(" – ")[0]
                mark = (" *" if e.get("found_by") == "completeness check" else "") + (" ‡" if e.get("press_only") else "")
                rows.append([lk(abbr(e)), lk(f"<u>{escape(ref_of(e))}</u>", "#2E74B5"),
                             lk(escape(e.get("case_name") or "") + mark),
                             lk(escape(doc) + (f' <font color="#9A5B00"><b>[{translated(e)}]</b></font>'
                                               if translated(e) else "")),
                             lk(nice_date(e["date"]))])
        if len(rows) > 1:
            t = Table(rows, colWidths=[17 * mm, 33 * mm, 64 * mm, 30 * mm, 26 * mm], repeatRows=1)
            t.setStyle(table_style(
                [c for r in sec_rows for c in (("SPAN", (0, r), (-1, r)), ("BACKGROUND", (0, r), (-1, r), LABEL_BG),
                                               ("TOPPADDING", (0, r), (-1, r), 6))]
                + [("SPAN", (1, r), (-1, r)) for r in empty_rows]))
            story += [t, Spacer(1, 4)]
        else:
            story.append(Paragraph("No ruling, decision or opinion in a competition case was found in the period.",
                                   st["body"]))
        langs = sorted({translated(e) for e in entries if translated(e)})
        if langs:
            marks = [f'<font color="#9A5B00"><b>[{l}]</b></font> ({LANGUAGES.get(l, l)})' for l in langs]
            marks = marks[0] if len(marks) == 1 else ", ".join(marks[:-1]) + " or " + marks[-1]
            story.append(Paragraph(
                f"Entries marked {marks} were summarised by AI from the original-language text, because no English "
                f"version was available on {nice_date(checked)}. They are not official translations.", st["small"]))
        legend = ["Click a row to go to the entry"]
        if any(e.get("found_by") == "completeness check" for e in entries):
            legend.append("* = added by the completeness check (not classified under competition in InfoCuria)")
        if any(e.get("press_only") for e in entries):
            legend.append("‡ = based on the press release; the decision itself had not been published on the date "
                          "of the report")
        if multi:
            legend.append("CJ = Court of Justice; GC = General Court; AG = Advocate General; COM = European "
                          "Commission; NCA = Konkurransetilsynet; ICA = Samkeppniseftirlitið; IS appeal = Icelandic "
                          "Competition Appeals Committee")
        story.append(Paragraph("; ".join(legend) + ".", st["small"]))
        story += [Spacer(1, 8), Paragraph(f"Generated on {nice_date(dt.date.today().isoformat())}.", st["small"])]

        # ---- entries
        current = None
        for i, e in enumerate(entries):
            block = []
            sec = section_of(e)
            if sec != current:
                current = sec
                block.append(Paragraph(escape(dict(SECTIONS)[sec]), st["h2"]))
            flows = block + entry_flowables(i, e)
            # Keep an entry on one page; an entry longer than a page starts where it is and splits
            # (KeepTogether would first throw a page break and could leave a blank page).
            height = sum(f.wrap(170 * mm, 10000)[1] for f in flows)
            if height < 250 * mm:
                story.append(KeepTogether(flows))
            else:  # no keepWithNext here: it would group heading and table and force a page break
                story.append(CondPageBreak(90 * mm))
                story += flows
            story.append(Spacer(1, 16))

        # ---- routine merger clearances
        if routine:
            story.append(Paragraph('<a name="routine"/>Routine merger clearances', st["h2"]))
            story.append(Paragraph("Mergers cleared without conditions and without an in-depth investigation. One "
                                   "line each; the link opens the announcement or the decision.", st["small"]))
            story.append(Spacer(1, 4))
            for src, title, head in (("COM", "European Commission", ("Case", "Transaction", "Procedure", "Date")),
                                     ("ICA", "Samkeppniseftirlitið (Iceland)", ("Decision", "Transaction",
                                                                                "Procedure", "Date"))):
                rs = [r for r in routine if r["source"] == src]
                if not rs:
                    continue
                story.append(Paragraph(f"{escape(title)} – {len(rs)}", st["h3"]))
                rows = [[Paragraph(h, st["thead"]) for h in head]]
                for r in sorted(rs, key=lambda r: (r["date"], r["ref"])):
                    proc = r.get("procedure") or ""
                    if src == "COM" and r.get("press_release"):
                        proc += " (press release)"
                    if src == "ICA" and r.get("published") and r["date"] < d0:
                        proc += f"; decided {nice_date(r['date'])}, published in the period"
                    rows.append([
                        Paragraph(f'<a href="{escape(r["url"])}" color="#2E74B5"><u>{escape(r["ref"])}</u></a>',
                                  st["tcell"]),
                        Paragraph(escape(r["title_en"]), st["tcell"]),
                        Paragraph(escape(proc), st["tcell"]),
                        Paragraph(short_date(r["date"]), st["tcell"])])
                t = Table(rows, colWidths=[26 * mm, 92 * mm, 32 * mm, 20 * mm], repeatRows=1)
                t.setStyle(table_style())
                story += [t, Spacer(1, 4)]
                if src == "ICA":
                    story.append(Paragraph("Transaction descriptions translated from Icelandic by AI.", st["small"]))
            story.append(Paragraph('<a href="#overview" color="#5B6573"><u>↑ Back to the list of cases</u></a>',
                                   st["small"]))
            story.append(Spacer(1, 16))

        # ---- checked and not included
        excl = []
        for c in cands:
            if is_eu(c):
                excl.append(("EU", f"{ref_of(c)} <i>{escape(c.get('case_name') or '')}</i>, "
                                   f"{escape('Opinion' if c.get('document_type') == 'Opinion' else c.get('document_type', ''))}"
                                   f", {nice_date(c['date'])}", c.get("exclusion_reason") or ""))
            else:
                excl.append((c["source"], f"{escape(c.get('ref') or '')} {escape(c.get('title_en') or c.get('title') or '')}"
                             + (f", {nice_date(c['date'])}" if c.get("date") else ""), c.get("exclusion_reason") or ""))
        for x in notinc:
            excl.append((x["source"], (f"{escape(x['ref'])} " if x.get("ref") else "")
                         + escape(x.get("title_en") or x.get("title") or "")
                         + (f", {nice_date(x['date'])}" if x.get("date") else ""), x.get("reason") or ""))
        if excl:
            flow = [Paragraph("Checked and not included", st["h2"])]
            names = {"EU": "EU courts (completeness check)", "COM": "European Commission", "NCA": "Norway",
                     "ICA": "Iceland"}
            for src in ("EU", "COM", "NCA", "ICA"):
                xs = [x for x in excl if x[0] == src]
                if xs:
                    flow.append(Paragraph(f"<b>{names[src]}</b><br/>" + "<br/>".join(
                        f"• {t} – {escape(r)}" for _, t, r in xs), st["body"]))
                    flow.append(Spacer(1, 6))
            if multi and (data.get("authorities") or {}).get("sources", {}).get("COM", {}).get("state_aid_items_skipped"):
                n = data["authorities"]["sources"]["COM"]["state_aid_items_skipped"]
                flow.append(Paragraph(f"Not listed: {s_(n, 'Commission State aid item')} (covered by the State aid "
                                      "report).", st["small"]))
            story.append(KeepTogether(flow[:3]))
            story += flow[3:]
        return story

    def entry_flowables(i, e):
        sec = section_of(e)
        is_op = e.get("document_type") == "Opinion"
        accent = ACCENT[sec]
        if is_eu(e):
            kind = {"Judgment": "judgment", "Order": "order", "Opinion": "opinion"}.get(e["document_type"], "document")
            url = e["eurlex_url"]
            head = f'{escape(e["case"])} – {escape(e["case_name"])} – {"Opinion" if is_op else e["document_type"]} of {nice_date(e["date"])}'
            line = escape(e["court"])
            if is_op:
                line += f' – Advocate General {escape(e.get("advocate_general") or "")}'.rstrip()
            first = (f'<font color="{hexc(accent)}"><b>{line}</b></font><br/>{escape(e["case"])}<br/>'
                     f'Date of {kind}: {nice_date(e["date"])}<br/>'
                     + (f'Case status: {"pending" if e.get("case_status") == "pending" else "closed"}<br/>' if is_op else "")
                     + f'<font size="8.5" color="#5B6573">{escape(e.get("ecli") or "")}</font>'
                     + ('<br/><font size="8.5" color="#8B1E3F">Added by the completeness check: not classified under '
                        'competition in InfoCuria.</font>' if e.get("found_by") == "completeness check" else ""))
            label = "Court, Advocate General, case no, date of opinion" if is_op else "Court, case no, date of judgment"
            link = (f'<a href="{escape(url)}" color="#2E74B5"><u>Open on EUR-Lex</u></a>'
                    f' <font size="8.5" color="#5B6573">(CELEX {escape(e.get("celex") or "")})</font>')
            if e.get("on_eurlex") is False:
                link += ("<br/><font size='8.5' color='#5B6573'>Not yet published on EUR-Lex on the date of this "
                         f"report. Full text on InfoCuria: </font><a href=\"{escape(e['curia_url'])}\" "
                         "color='#2E74B5'><font size='8.5'><u>link</u></font></a>")
            link_label = "EUR-Lex:"
        else:
            url = e["url"]
            doc = e["document_type"]
            head = f'{escape(e.get("ref") or "")} – {escape(e["case_name"])} – {escape(doc)} of {nice_date(e["date"])}'
            dl = e.get("date_label") or ("Date of announcement" if e.get("press_only") else
                                         {"Judgment": "Date of judgment", "Ruling": "Date of ruling",
                                          "Opinion": "Date of opinion"}.get(doc, "Date of decision"))
            first = (f'<font color="{hexc(accent)}"><b>{escape(e["body"])}</b></font><br/>'
                     + (f'{escape(e["ref"])}<br/>' if e.get("ref") else "")
                     + (f'<font size="8.5" color="#5B6573">{escape(e["ref_original"])}</font><br/>'
                        if e.get("ref_original") else "")
                     + f'{escape(doc)}<br/>{dl}: {nice_date(e["date"])}'
                     + (f'<br/>Published: {nice_date(e["published"])}' if e.get("published")
                        and e["published"] != e["date"] else "")
                     + ('<br/><font size="8.5" color="#8B1E3F">‡ Based on the press release: the decision had not '
                        'been published on the date of this report.</font>' if e.get("press_only") else "")
                     + ('<br/><font size="8.5" color="#8B1E3F">Decided before the period, published in it.</font>'
                        if e["date"] < d0 else ""))
            label = "Authority, reference, date" if sec != "ICA" or "Samkeppniseftirlitið" in e["body"] \
                else "Decision-maker, reference, date"
            link = f'<a href="{escape(url)}" color="#2E74B5"><u>{escape(e.get("url_label") or "Source")}</u></a>'
            if e.get("pdf_url"):
                link += (f'<br/><a href="{escape(e["pdf_url"])}" color="#2E74B5"><font size="8.5"><u>Decision (PDF)'
                         '</u></font></a>')
            link_label = "Source:"
        link += '<br/><a href="#overview" color="#5B6573"><font size="8.5"><u>↑ Back to the list of cases</u></font></a>'
        first_cell = [Paragraph(first, st["cell"])]
        if translated(e):
            first_cell.append(Paragraph(
                f"<b>Summarised by AI from the {LANGUAGES.get(translated(e), translated(e))} text</b> – no English "
                f"version was available on {nice_date(checked)}. Not an official translation.", st["flag"]))
        areas = e.get("subject_areas") or []
        areas = "; ".join(areas) if isinstance(areas, list) else str(areas)
        proc = f'<b>{escape(e.get("proceeding") or "")}</b>'
        if e.get("referring_court_or_parties"):
            proc += "<br/>" + escape(e["referring_court_or_parties"]).replace("\n", "<br/>")
        kw = e.get("keywords") or []
        kw = "; ".join(kw) if isinstance(kw, list) else str(kw)
        summary_cell = []
        for k, p in enumerate(para_text(e.get("summary")) or [""]):
            if k:
                summary_cell.append(Spacer(1, 4))
            summary_cell.append(Paragraph(p, st["cell"]))
        rows = [
            [Paragraph(label, st["label"]), first_cell],
            [Paragraph("Area:", st["label"]), Paragraph(escape(areas), st["cell"])],
            [Paragraph("Type of proceeding:", st["label"]), Paragraph(proc, st["cell"])],
            [Paragraph("Legal basis:", st["label"]), Paragraph(escape(e.get("legal_basis") or ""), st["cell"])],
            [Paragraph("Keywords:", st["label"]), Paragraph(escape(kw), st["cell"])],
            [Paragraph("Summary:", st["label"]), summary_cell],
            [Paragraph(link_label, st["label"]), Paragraph(link, st["cell"])],
        ]
        kwargs = {}
        try:
            Table([[""]], splitInRow=1)
            kwargs["splitInRow"] = 1
        except TypeError:
            pass
        t = Table(rows, colWidths=[52 * mm, 118 * mm], **kwargs)
        t.setStyle(TableStyle([
            ("GRID", (0, 0), (-1, -1), 0.6, GRID), ("BACKGROUND", (0, 0), (0, -1), LABEL_BG),
            ("LINEBEFORE", (0, 0), (0, -1), 3, accent), ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ("TOPPADDING", (0, 0), (-1, -1), 4), ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
            ("LEFTPADDING", (0, 0), (-1, -1), 6), ("RIGHTPADDING", (0, 0), (-1, -1), 6)]))
        return [Paragraph(f'<a name="e{i}"/><a href="{escape(url)}" color="#2E74B5"><u>{head}</u></a>', st["case"]), t]

    scope = (("EU, " if data.get("eu", True) else "") + "European Commission, Norway, Iceland · ") if multi else ""
    footer = f"Competition case law report · {scope}{period}"

    def make_doc(target):
        return SimpleDocTemplate(target, pagesize=A4, leftMargin=20 * mm, rightMargin=20 * mm,
                                 topMargin=18 * mm, bottomMargin=22 * mm,
                                 title=f"Competition case law report – {period}",
                                 author="Competition case law report",
                                 subject="Competition rulings, decisions and Advocate General opinions")

    # pass 1: count pages; pass 2: the real file with "Page X of Y"
    counter = {"n": 0}

    def count(canv, doc):
        counter["n"] = canv.getPageNumber()

    make_doc(io.BytesIO()).build(make_story(), onFirstPage=count, onLaterPages=count)
    paint = footer_painter(footer, R, counter["n"])
    make_doc(out).build(make_story(), onFirstPage=paint, onLaterPages=paint)
    if problems:
        print("DRAFT - incomplete entries:\n  " + "\n  ".join(problems), file=sys.stderr)
    print(f"Wrote {out} ({len(entries)} entr{'y' if len(entries) == 1 else 'ies'}, "
          f"{len(routine)} routine clearances, {counter['n']} pages)")


# -------------------------------------------------------------------------- load

def read_json_dir(folder):
    out = []
    for fn in sorted(glob.glob(os.path.join(folder, "*.json"))):
        with open(fn, encoding="utf-8") as fh:
            try:
                e = json.load(fh)
            except json.JSONDecodeError as ex:
                sys.exit(f"{fn} is not valid JSON: {ex}")
        e.setdefault("id", os.path.splitext(os.path.basename(fn))[0])
        out.append(e)
    return out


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
    auth = read_json(os.path.join(workdir, "authorities.json"), None)
    if meta is None and auth is None:
        sys.exit(f"{workdir} has neither cases.json nor authorities.json - run the fetch scripts first.")
    base = meta or auth
    entries = read_json_dir(os.path.join(workdir, "entries"))
    rank = {k: n for n, (k, _) in enumerate(SECTIONS)}
    entries.sort(key=lambda e: (rank[section_of(e)], e.get("date") or "", ref_of(e)))
    if meta:
        order = meta.get("order") or []
        ids = {e["id"] for e in entries}
        extra = [ref_of(e) for e in entries if is_eu(e) and e["id"] not in order]
        if extra:
            print("EU entries added after the search (completeness check or by hand): " + ", ".join(extra))
        missing = [i for i in order if i not in ids]
        if missing:
            print("WARNING: documents found by the search have no entry file: " + ", ".join(missing), file=sys.stderr)
    return {"period_from": base["period_from"], "period_to": base["period_to"], "entries": entries,
            "routine": read_json(os.path.join(workdir, "routine.json"), []),
            "not_included": read_json(os.path.join(workdir, "not_included.json"), []),
            "candidates": read_json_dir(os.path.join(workdir, "candidates")),
            "authorities": auth, "eu": meta is not None,
            "sweep": (meta or {}).get("sweep"), "note": (meta or {}).get("note"),
            "generated": base.get("generated")}


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("workdir", help="work directory produced by fetch_cases.py / fetch_authorities.py")
    ap.add_argument("-o", "--out", help="output PDF (default: <workdir>/Competition_report_<from>_<to>.pdf)")
    ap.add_argument("--prepared-for", default="", help="line shown under the title ('' to omit)")
    ap.add_argument("--draft", action="store_true", help="build even if entries are incomplete")
    ap.add_argument("--note", default=None,
                    help="scope note shown in the coverage box, e.g. for a custom request "
                         "('Commission only, at the request of ...'); overrides the note in cases.json")
    a = ap.parse_args()
    data = load(a.workdir)
    if a.note is not None:
        data["note"] = a.note
    out = a.out or os.path.join(a.workdir, f"Competition_report_{data['period_from']}_{data['period_to']}.pdf")
    build(data, out, draft=a.draft, prepared_for=a.prepared_for or None)


if __name__ == "__main__":
    main()
