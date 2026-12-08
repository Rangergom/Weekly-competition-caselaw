#!/usr/bin/env python3
"""Fetch every Court of Justice / General Court competition law ruling (antitrust,
abuse of dominance, mergers, public undertakings - State aid excluded) and every
Advocate General opinion in such a case for a period.

Runs two InfoCuria advanced searches
(https://infocuria.curia.europa.eu/tabs/affair?lang=en):

  1. Rulings:
       Court: Court of Justice + General Court; Case status: Closed cases;
       Document type: Judgment + Order; Subject matter: Competition, every
       sub-heading except State aid (see SUBJECTS); document date within the period.
  2. Advocate General opinions:
       same court, subject matter and period; Document type: Opinion (CONCL);
       Case status: any (opinions are nearly always delivered in pending cases).

InfoCuria matches subject codes exactly (a case classified only under the
heading "Competition" is not found by the sub-heading codes, and vice versa), so
one search is run per subject code and the results are merged; each document
records the subject area(s) it was found under.

The full text of every document found is downloaded. Rulings come first in the
output (Court of Justice, then General Court, each by date), then opinions by date.

Output (in --out, default work/<from>_<to>/):
  cases.json        metadata for every document, as returned by InfoCuria
  entries/<id>.json one report entry per document; metadata pre-filled, the
                    analytical fields left empty for Claude to fill in (in English)
  text/<id>.txt     full text of each document (English if available, else French
                    or another available language)

Standard library only, so it runs in Claude Code and in claude.ai.
"""

import argparse
import datetime as dt
import html
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from html.parser import HTMLParser

SEARCH_URL = "https://infocuriaws.curia.europa.eu/elastic-connector/search"
DOC_URL = "https://infocuriaws.curia.europa.eu/blob/download-file/{docid}/{lang}/html"
SPARQL_URL = "https://publications.europa.eu/webapi/rdf/sparql"
CURIA_DOC_LINK = "https://infocuria.curia.europa.eu/tabs/document?source=document&docid={docid}&doclang={lang}"
EURLEX_LINK = "https://eur-lex.europa.eu/legal-content/EN/TXT/?uri=CELEX:{celex}"
UA = "Mozilla/5.0 (compatible; competition-report/1.0)"

# InfoCuria subject-matter codes searched (Competition, without State aid = CONC.AIDE).
# Labels are used in the report ("Area" row) and in the order given here.
SUBJECTS = {
    "CONC.ENTE": "Agreements, decisions and concerted practices (Article 101 TFEU)",
    "CONC.PODO": "Abuse of a dominant position (Article 102 TFEU)",
    "CONC.MERG": "Concentrations (merger control)",
    "CONC.EPU": "Public undertakings and services of general economic interest (Article 106 TFEU)",
    "CONC": "Competition (general heading, no sub-heading)",
}

# Area given to documents that only the completeness check found.
SWEEP_AREA = "Not classified under Competition in InfoCuria (found by the completeness check)"

COURTS = {"C": "Court of Justice", "T": "General Court", "F": "Civil Service Tribunal"}
# Order of preference when the English text is not available.
LANG_PREFERENCE = ["EN", "FR", "DE", "IT", "ES", "NL", "PT", "PL", "DA", "SV", "FI"]


# --------------------------------------------------------------------------- http

def _request(url, data=None, accept="application/json", retries=5, timeout=90):
    headers = {"User-Agent": UA, "Accept": accept}
    if data is not None:
        headers["Content-Type"] = "application/json; charset=UTF-8"
        data = json.dumps(data).encode("utf-8")
    req = urllib.request.Request(url, data=data, headers=headers)
    delay = 2
    for attempt in range(retries + 1):
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return r.read()
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return None
            # InfoCuria's firewall sporadically answers 403 to quick series of
            # requests; it clears after a pause, so 403 is retried like 429.
            if attempt == retries or e.code < 500 and e.code not in (403, 429):
                raise
        except (urllib.error.URLError, TimeoutError, ConnectionError):
            if attempt == retries:
                raise
        time.sleep(delay)
        delay = min(delay * 2, 30)


# ------------------------------------------------------------------------- search

def build_query(date_from, date_to, page, size, opinions=False, code="CONC.ENTE", courts=("C", "T"),
                closed_only=None, doc_types=None):
    """InfoCuria advanced-search body. code=None searches every subject matter (completeness check)."""
    def f(field, values, **extra):
        d = {"field": field, "values": values, "valuesWithFullHierarchy": values}
        d.update(extra)
        return d

    if doc_types is None:
        doc_types = ["CONCL"] if opinions else ["ARRET", "ORD"]   # Opinion / Judgment + Order
    if closed_only is None:
        closed_only = not opinions                                 # opinions: any case status
    filters = []
    if code:
        filters.append(f("matCode", [code], isMatchAll=False))     # one Competition subject code
    filters += [f("jurisdiction", list(courts)),                   # C = Court of Justice, T = General Court
                f("docDate", [date_from, date_to])]                # document date in period
    if closed_only:
        filters.append(f("affstate", ["CLOTPUB"]))                 # Closed cases
    filters.append(f("typeDoc", doc_types))
    return {
        "searchTerm": "",
        "multiSearchTerms": [],
        "sortTermList": [{"sortDirection": "DESC", "sortTerm": "SCORE"}],
        "pagination": {"pageNumber": page, "pageSize": size,
                       "from": page * size + 1, "to": (page + 1) * size},
        "language": "EN",
        "tabName": "affair",
        "isAllTabsRequest": False,
        "ecli": "", "publishedId": "", "usualName": "", "logicDocId": "",
        "repJurExpand": True,
        "advancedFiltersValue": filters,
        "isSearchExact": True,
        "searchSources": ["document", "metadata"],
    }


def search_code(date_from, date_to, code, opinions=False, **kw):
    hits, page, size, total = [], 0, 50, None
    while True:
        raw = _request(SEARCH_URL, build_query(date_from, date_to, page, size, opinions, code, **kw))
        res = json.loads(raw)
        total = res.get("totalHits", 0)
        hits.extend(res.get("searchHits", []))
        if len(hits) >= total or not res.get("searchHits"):
            break
        page += 1
        time.sleep(1)
    return total, hits


def search(date_from, date_to, opinions=False, codes=None, **kw):
    """One search per subject code; returns (per-code totals, hits tagged with their code)."""
    totals, hits = {}, []
    for code in codes or SUBJECTS:
        totals[code], h = search_code(date_from, date_to, code, opinions, **kw)
        for x in h:
            x["_subject"] = code
        hits.extend(h)
        time.sleep(1)
    return totals, hits


def _ml(names, lang):
    flat = {k: v for item in names or [] for k, v in item.items()}
    return flat.get(lang) or flat.get("en") or flat.get("fr") or next(iter(flat.values()), "")


def _ids(refs):
    """'C/0504/25/...#C-504/25' -> 'C-504/25'"""
    return [r.split("#", 1)[-1] for r in refs or []]


def doc_kind(code):
    if code.startswith("ARRET"):
        return "Judgment"
    if code.startswith("ORD"):
        return "Order"
    if code.startswith("CONCL"):
        return "Opinion"
    return code


def to_records(hits, opinions=False, keep=None):
    """keep(doc_content, case_content) -> bool overrides the default document-type filter."""
    recs, seen = [], {}
    for h in hits:
        c = h["content"]
        inner = h.get("innerHits", {}).get("document", {})
        docs = inner.get("searchHits", [])
        if inner.get("totalHits", len(docs)) > len(docs):
            print(f"WARNING: {c.get('publishedId')}: only {len(docs)} of "
                  f"{inner.get('totalHits')} documents returned", file=sys.stderr)
        for dh in docs:
            d = dh["content"]
            if keep is not None:
                if not keep(d, c):
                    continue
            elif opinions != d.get("docTypeCode", "").startswith("CONCL"):
                continue  # each search keeps only its own document type
            docid = d["logicDocId"].replace("id_", "")
            area = SUBJECTS.get(h.get("_subject"), SWEEP_AREA)
            if docid in seen:  # same document under two subject codes or two case numbers
                if area not in seen[docid]["subject_areas"]:
                    seen[docid]["subject_areas"].append(area)
                continue
            langs = sorted({g["docLang"] for g in d.get("groupByLogicalId", [])})
            joined = _ids(c.get("joinAffairs"))
            recs.append({
                "case_number": c["publishedId"],
                "joined_cases": joined,
                "case_name": _ml(c.get("usualNameML"), "en"),
                "case_name_fr": _ml(c.get("usualNameML"), "fr"),
                "court": COURTS.get(c.get("jurisdictionCode"), c.get("jurisdiction")),
                "court_code": c.get("jurisdictionCode"),
                "document_type": doc_kind(d.get("docTypeCode", "")),
                "document_type_code": d.get("docTypeCode"),
                "date": d.get("docDate"),
                "ecli": d.get("ecli"),
                "celex": d.get("celex"),
                "docid": docid,
                "available_languages": langs,
                "published_in_ecr": d.get("published") == "yes",
                "case_status": "pending" if c.get("affairStateCode") == "ENC" else "closed",
                "lodged": c.get("introductionDate"),
                "closed": c.get("closeDate"),
                "appeal_against": _ids(c.get("originPourvoiIds")),
                "eurlex_url": EURLEX_LINK.format(celex=urllib.parse.quote(d.get("celex", ""), safe="")),
                "curia_url": CURIA_DOC_LINK.format(docid=docid, lang="EN"),
                "subject_areas": [area],
            })
            seen[docid] = recs[-1]
    labels = list(SUBJECTS.values()) + [SWEEP_AREA]
    for r in recs:
        r["subject_areas"].sort(key=labels.index)
        if len(r["subject_areas"]) > 1:  # the general heading adds nothing next to a sub-heading
            r["subject_areas"] = [a for a in r["subject_areas"] if a != SUBJECTS["CONC"]]
    court_order = {"C": 0, "T": 1}
    recs.sort(key=lambda r: (court_order.get(r["court_code"], 9), r["date"], r["case_number"]))
    return recs


AG_INTRO = re.compile(r"(?:ADVOCATE\s+GENERAL|AVOCAT\s+G[ÉE]N[ÉE]RAL|GENERALANW[AÄ]LT(?:IN)?|AVVOCATO\s+GENERALE)"
                      r"(?P<name>.{1,80}?)\s(?:delivered|présentées|vom|presentate)\b", re.IGNORECASE | re.DOTALL)
AG_TITLES = re.compile(r"\b(?:M|Mme|Mr|Mrs|Ms|Sig|Sig\.ra|Herr|Frau|SIG)\.?(?=\s)|\b[A-ZÀ-Ý]\.(?=\s)", re.IGNORECASE)
# Surnames of Advocates General as they appear in citations; matched case-insensitively at the end of
# the name printed on the opinion ("M. ATHANASIOS RANTOS" -> "Rantos", "A. BIONDI" -> "Biondi").
KNOWN_AGS = ["Rantos", "Biondi", "Kokott", "Szpunar", "Campos Sánchez-Bordona", "Ćapeta", "Collins", "Emiliou",
             "Medina", "Richard de la Tour", "Pikamäe", "Spielmann", "Norkus", "Martín y Pérez de Nanclares",
             "Tanchev", "Bobek", "Hogan", "Pitruzzella", "Saugmandsgaard Øe", "Wathelet", "Wahl", "Bot",
             "Mengozzi", "Sharpston", "Jääskinen", "Cruz Villalón"]


def advocate_general(text):
    """Surname of the Advocate General as printed at the top of the opinion (best effort; check it).

    'OPINION OF ADVOCATE GENERAL RANTOS delivered on ...'       -> 'Rantos'
    'CONCLUSIONS DE L'AVOCAT GÉNÉRAL M. ATHANASIOS RANTOS présentées le ...' -> 'Rantos'
    Unknown names are returned in full, in title case, for Claude to check.
    """
    m = AG_INTRO.search(text[:4000] if text else "")
    if not m:
        return ""
    name = " ".join(AG_TITLES.sub(" ", m.group("name")).split()).strip(" ,.")
    if not name:
        return ""
    for ag in sorted(KNOWN_AGS, key=len, reverse=True):
        if name.casefold() == ag.casefold() or name.casefold().endswith(" " + ag.casefold()):
            return ag
    return " ".join(w if not w.isupper() else ("-".join(p.capitalize() for p in w.split("-"))) for w in name.split())


# --------------------------------------------------------------------- full text

class _TextExtractor(HTMLParser):
    BLOCK = {"p", "div", "br", "tr", "li", "h1", "h2", "h3", "h4", "table"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts, self.skip = [], 0

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style", "head"):
            self.skip += 1
        elif tag in self.BLOCK:
            self.parts.append("\n")

    def handle_endtag(self, tag):
        if tag in ("script", "style", "head"):
            self.skip = max(0, self.skip - 1)
        elif tag in self.BLOCK:
            self.parts.append("\n")

    def handle_data(self, data):
        if not self.skip:
            self.parts.append(data)


def html_to_text(raw):
    p = _TextExtractor()
    p.feed(raw)
    text = html.unescape("".join(p.parts)).replace("\xa0", " ").replace("‑", "-")
    lines = [re.sub(r"[ \t]+", " ", ln).strip() for ln in text.splitlines()]
    out, blank = [], False
    for ln in lines:
        if not ln:
            blank = True
            continue
        if blank and out:
            out.append("")
        out.append(ln)
        blank = False
    return "\n".join(out).strip() + "\n"


def fetch_text(rec):
    avail = rec["available_languages"]
    order = [l for l in LANG_PREFERENCE if l in avail] + [l for l in avail if l not in LANG_PREFERENCE]
    if not order:
        order = LANG_PREFERENCE[:2]
    for lang in order:
        raw = _request(DOC_URL.format(docid=rec["docid"], lang=lang), accept="text/html")
        if raw:
            return lang, html_to_text(raw.decode("utf-8", errors="replace"))
        time.sleep(0.3)
    return None, None


def slug(case_number, docid):
    return re.sub(r"[^A-Za-z0-9]+", "_", case_number).strip("_") + f"_{docid}"


# ---------------------------------------------------------------- EUR-Lex check

def check_eurlex(recs):
    """Mark which CELEX numbers are already in Cellar (i.e. on EUR-Lex). Best effort."""
    xs = "http://www.w3.org/2001/XMLSchema#string"
    values = " ".join(f'"{r["celex"]}"^^<{xs}>' for r in recs if r.get("celex"))
    if not values:
        return
    q = ("PREFIX cdm: <http://publications.europa.eu/ontology/cdm#>\n"
         f"SELECT DISTINCT ?c WHERE {{ VALUES ?c {{ {values} }} ?w cdm:resource_legal_id_celex ?c }}")
    body = urllib.parse.urlencode({"query": q, "format": "text/csv"}).encode()
    try:
        req = urllib.request.Request(SPARQL_URL, data=body, headers={"User-Agent": UA})
        with urllib.request.urlopen(req, timeout=60) as r:
            found = {ln.strip().strip('"') for ln in r.read().decode().splitlines()[1:]}
    except Exception as e:  # network policy may block publications.europa.eu
        print(f"(EUR-Lex availability check skipped: {e})", file=sys.stderr)
        return
    for r in recs:
        r["on_eurlex"] = r["celex"] in found


# ----------------------------------------------------------------------- entries

def skeleton(rec, text_file, text_lang):
    if rec["joined_cases"]:
        nums = [rec["case_number"]] + rec["joined_cases"]
        case_label = "Joined Cases " + ", ".join(nums[:-1]) + " and " + nums[-1]
    else:
        case_label = "Case " + rec["case_number"]
    return {
        # ---- pre-filled from InfoCuria (check, do not invent) ----
        "id": slug(rec["case_number"], rec["docid"]),
        "court": rec["court"],
        "case": case_label,
        "case_name": rec["case_name"],
        "document_type": rec["document_type"],
        "date": rec["date"],
        "case_status": rec.get("case_status"),
        "ecli": rec["ecli"],
        "celex": rec["celex"],
        "eurlex_url": rec["eurlex_url"],
        "on_eurlex": rec.get("on_eurlex"),
        "curia_url": rec["curia_url"],
        "subject_areas": rec["subject_areas"],
        "text_file": text_file,
        "text_language": text_lang,
        **({"advocate_general": rec.get("advocate_general", "")} if rec["document_type"] == "Opinion" else {}),
        # ---- to be filled in by Claude after reading the full text ----
        "proceeding": "",
        "referring_court_or_parties": "",
        "legal_basis": "",
        "keywords": [],
        "summary": "",
    }


# ------------------------------------------------------------ completeness check
#
# InfoCuria's subject classification is not a reliable net: a case about competition law can be
# classified under another heading only (procedure, access to documents, non-contractual
# liability, staff cases, approximation of laws ...), or not classified yet. The sweep lists
# EVERY judgment, order and opinion of the two Courts in the period, whatever the subject,
# downloads the text of each document not already found, and scores it for competition-law
# content. Documents above the threshold become candidates that Claude reads and decides on.

# (weight, pattern, label). Case-insensitive. English, French and German, since a document
# may only exist in French or the language of the case. State aid markers are deliberately absent.
MARKERS = [
    (6, r"(?:^|\(\s*|–\s*)(?:competition|concurrence|wettbewerb)\s*–", "keyword line starts with 'Competition –'"),
    (4, r"\barticles?\s+101(?:\s*\(\d\))?\s+(?:and\s+102\s+)?(?:TFEU|TFUE)|\bart(?:ikel|\.)\s*101\s+AEUV",
     "Article 101 TFEU"),
    (4, r"\barticles?\s+102(?:\s*\(\w\))?\s+(?:TFEU|TFUE)|\bart(?:ikel|\.)\s*102\s+AEUV", "Article 102 TFEU"),
    (3, r"\barticles?\s+8[12](?:\s*\(\d\))?\s+(?:EC|CE|EG)\b", "Article 81/82 EC"),
    (4, r"\b(?:regulation|règlement|verordnung)\b[^.;]{0,25}?\b1/2003\b", "Regulation 1/2003"),
    (3, r"\b773/2004\b", "Regulation 773/2004 (antitrust procedure)"),
    (4, r"\b139/2004\b|\b4064/89\b", "Merger Regulation"),
    (3, r"\b2014/104\b", "Damages Directive 2014/104"),
    (3, r"\b2019/1\b(?!\d)", "ECN+ Directive 2019/1"),
    (3, r"\b2022/1925\b", "Digital Markets Act"),
    (2, r"\b2022/2560\b", "Foreign Subsidies Regulation"),
    (3, r"\b(?:AT|COMP)\.\s?\d{5}\b|\bCOMP/[A-Z]?\.?\d", "antitrust case number (AT./COMP/)"),
    (3, r"\bM\.\s?\d{4,5}\b", "merger case number (M.)"),
    (3, r"\barticles?\s+5[34]\s+of\s+the\s+(?:EEA\s+Agreement|Agreement\s+on\s+the\s+European\s+Economic\s+Area)",
     "Article 53/54 EEA"),
    (2, r"\bconcerted\s+practices?\b|\bpratiques?\s+concertées?\b|\babgestimmte[n]?\s+verhaltensweise",
     "concerted practice"),
    (2, r"\bdominant\s+position\b|\bposition\s+dominante\b|\bbeherrschende[n]?\s+stellung", "dominant position"),
    (2, r"\bcartels?\b|\bKartell", "cartel"),
    (2, r"\bcompetition\s+authorit|\bautorité\s+(?:nationale\s+)?de\s+(?:la\s+)?concurrence|\bwettbewerbsbehörde"
        r"|\bBundeskartellamt|\bAutorità\s+garante\s+della\s+concorrenza|\bCNMC\b", "competition authority"),
    (2, r"\bleniency\b|\bclémence\b|\bKronzeugen", "leniency"),
    (2, r"\bhearing\s+officer\b|\bconseiller-auditeur", "Hearing Officer"),
    (2, r"(?<!general\s)\bblock\s+exemption", "block exemption (not GBER)"),
    (1, r"\bconcentrations?\b|\bmergers?\b|\bfusions?\b|\bZusammenschl", "concentration / merger"),
    (1, r"\barticle\s+106\s*\(\d\)\s+(?:TFEU|TFUE)", "Article 106 TFEU"),
]
_MARKERS = [(w, re.compile(rx, re.IGNORECASE | re.MULTILINE), label) for w, rx, label in MARKERS]
SWEEP_THRESHOLD = 6


def score_text(text):
    """Weighted count of competition markers (each marker counted at most 3 times)."""
    score, found = 0, []
    for w, rx, label in _MARKERS:
        ms = list(rx.finditer(text))
        if not ms:
            continue
        score += w * min(len(ms), 3)
        m = ms[0]
        snippet = " ".join(text[max(0, m.start() - 90): m.end() + 90].split())
        found.append({"marker": label, "count": len(ms), "example": snippet})
    return score, found


def sweep(d0, d1, captured, out, courts=("C", "T"), include_pending=False):
    """Screen every document of the period that the subject searches did not return."""
    print(f"\nCompleteness check: every judgment, order and opinion of the period, any subject")
    _, hits = search_code(d0, d1, None, doc_types=["ARRET", "ORD", "CONCL"], closed_only=False, courts=courts)

    def keep(d, c):
        code = d.get("docTypeCode", "")
        if code.startswith("CONCL") or code.startswith("ARRET"):
            return True        # opinions any status; judgments even if InfoCuria still shows the case pending
        return code.startswith("ORD") and (c.get("affairStateCode") != "ENC" or include_pending)

    every = to_records(hits, keep=keep)
    # State aid documents belong to the State aid report: not screened here.
    state_aid = set()
    for op in (False, True):
        _, h = search_code(d0, d1, "CONC.AIDE", opinions=op, closed_only=False, courts=courts)
        state_aid |= {r["docid"] for r in to_records(h, opinions=op, keep=lambda d, c: True)}
    todo = [r for r in every if r["docid"] not in captured and r["docid"] not in state_aid]
    print(f"  {len(every)} document(s) in the period: {len(captured)} already found by the subject searches, "
          f"{len([r for r in every if r['docid'] in state_aid and r['docid'] not in captured])} State aid, "
          f"{len(todo)} to screen")
    os.makedirs(os.path.join(out, "candidates"), exist_ok=True)
    screened, candidates = [], []
    for r in todo:
        lang, text = fetch_text(r)
        time.sleep(0.3)
        sc, found = score_text(text or "")
        row = {"case": r["case_number"], "name": r["case_name"], "document_type": r["document_type"],
               "date": r["date"], "case_status": r["case_status"], "docid": r["docid"],
               "text_language": lang, "score": sc, "markers": found, "candidate": sc >= SWEEP_THRESHOLD}
        if text is None:
            row["note"] = "no text available - check by hand"
            row["candidate"] = True
        screened.append(row)
        if row["candidate"]:
            fn = None
            if text:
                fn = os.path.join("text", slug(r["case_number"], r["docid"]) + ".txt")
                header = (f"{r['court']} - {r['document_type']} of {r['date']} - {r['case_number']} "
                          f"{r['case_name']} - {r['ecli']} - CELEX {r['celex']} - text language {lang}\n\n")
                with open(os.path.join(out, fn), "w", encoding="utf-8") as fh:
                    fh.write(header + text)
            if r["document_type"] == "Opinion":
                r["advocate_general"] = advocate_general(text)
            e = skeleton(r, fn, lang)
            e["found_by"] = "completeness check"
            e["sweep_score"], e["sweep_markers"] = sc, found
            cp = os.path.join(out, "candidates", e["id"] + ".json")
            if not os.path.exists(cp):
                with open(cp, "w", encoding="utf-8") as fh:
                    json.dump(e, fh, ensure_ascii=False, indent=1)
            candidates.append(row)
    screened.sort(key=lambda x: -x["score"])
    with open(os.path.join(out, "completeness.json"), "w", encoding="utf-8") as fh:
        json.dump({"documents_in_period": len(every), "state_aid_documents": len(state_aid),
                   "threshold": SWEEP_THRESHOLD, "screened": screened}, fh, ensure_ascii=False, indent=1)
    for x in screened:
        if x["score"] or x.get("note"):
            print(f"  {'CANDIDATE' if x['candidate'] else '         '} {x['score']:>3}  {x['case']:<16} "
                  f"{x['document_type']:<8} {x['date']}  {x['name'][:45]:<45} "
                  + (x.get("note") or ", ".join(m["marker"] for m in x["markers"][:4])))
    print(f"  {len(candidates)} candidate(s) written to {out}/candidates/ (score >= {SWEEP_THRESHOLD}); "
          f"all scores in {out}/completeness.json")
    return {"documents_checked": len(every), "screened": len(todo), "candidates": [c["case"] for c in candidates]}


def last_weeks(n=2, today=None):
    """The n full Monday-Sunday weeks before the current week."""
    today = today or dt.date.today()
    monday = today - dt.timedelta(days=today.weekday() + 7 * n)
    return monday, monday + dt.timedelta(days=7 * n - 1)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--from", dest="date_from", help="start date YYYY-MM-DD (inclusive)")
    ap.add_argument("--to", dest="date_to", help="end date YYYY-MM-DD (inclusive)")
    ap.add_argument("--weeks", type=int, default=2,
                    help="if no dates are given: the last N full Monday-Sunday weeks (default 2)")
    ap.add_argument("--last-week", action="store_true", help="same as --weeks 1")
    ap.add_argument("--courts", default="CJ,GC", help="CJ, GC or CJ,GC (default both)")
    ap.add_argument("--areas", default=",".join(SUBJECTS),
                    help="subject codes to search, comma-separated (default all: " + ",".join(SUBJECTS) + ")")
    ap.add_argument("--no-opinions", action="store_true", help="leave out Advocate General opinions")
    ap.add_argument("--include-pending", action="store_true",
                    help="also judgments and orders in cases still pending (interim measures, interventions, "
                         "partial judgments ...)")
    ap.add_argument("--no-sweep", action="store_true", help="skip the completeness check (not recommended)")
    ap.add_argument("--note", default="", help="scope note printed in the report (custom requests)")
    ap.add_argument("--out", help="output directory (default work/<from>_<to>)")
    ap.add_argument("--no-text", action="store_true", help="only list the cases")
    a = ap.parse_args()

    if a.date_from and a.date_to:
        d0, d1 = dt.date.fromisoformat(a.date_from), dt.date.fromisoformat(a.date_to)
    elif a.date_from or a.date_to:
        ap.error("give both --from and --to, or none (then the last --weeks weeks)")
    else:
        d0, d1 = last_weeks(1 if a.last_week else a.weeks)
    if d1 < d0:
        ap.error("--to is before --from")
    court_map = {"CJ": "C", "GC": "T", "C": "C", "T": "T"}
    try:
        courts = tuple(court_map[c.strip().upper()] for c in a.courts.split(",") if c.strip())
    except KeyError:
        ap.error("--courts takes CJ, GC or CJ,GC")
    codes = [c.strip() for c in a.areas.split(",") if c.strip()]
    bad = [c for c in codes if c not in SUBJECTS]
    if bad:
        ap.error(f"unknown subject code(s) {bad}; use {list(SUBJECTS)}")

    out = a.out or os.path.join("work", f"{d0}_{d1}")
    os.makedirs(os.path.join(out, "text"), exist_ok=True)
    os.makedirs(os.path.join(out, "entries"), exist_ok=True)

    names = {"C": "CJ", "T": "GC"}
    print(f"Searching InfoCuria: competition (State aid excluded), {' + '.join(names[c] for c in courts)}, "
          f"{d0} to {d1}" + (" (pending cases included)" if a.include_pending else ""))
    closed = False if a.include_pending else None
    total, hits = search(d0.isoformat(), d1.isoformat(), codes=codes, courts=courts, closed_only=closed)
    rulings = to_records(hits)
    print(f"  rulings ({'all cases' if a.include_pending else 'closed cases'}, judgments + orders): InfoCuria reports "
          + ", ".join(f"{c} {n}" for c, n in total.items()) + f" case(s); {len(rulings)} ruling(s) found.")
    opinions, total_op = [], {}
    if not a.no_opinions:
        total_op, hits_op = search(d0.isoformat(), d1.isoformat(), opinions=True, codes=codes, courts=courts)
        opinions = sorted(to_records(hits_op, opinions=True), key=lambda r: (r["date"], r["case_number"]))
        print(f"  Advocate General opinions (any case status): InfoCuria reports "
              + ", ".join(f"{c} {n}" for c, n in total_op.items()) + f" case(s); {len(opinions)} opinion(s) found.")
    recs = rulings + opinions
    check_eurlex(recs)

    entries, low = [], set()
    for r in recs:
        fn, lang, sc, found = None, None, None, []
        if not a.no_text:
            lang, text = fetch_text(r)
            if text:
                sc, found = score_text(text)
            if r["document_type"] == "Opinion":
                r["advocate_general"] = advocate_general(text)
            if text:
                fn = os.path.join("text", slug(r["case_number"], r["docid"]) + ".txt")
                header = (f"{r['court']} - {r['document_type']} of {r['date']} - {r['case_number']} "
                          f"{r['case_name']} - {r['ecli']} - CELEX {r['celex']} - text language {lang}\n\n")
                with open(os.path.join(out, fn), "w", encoding="utf-8") as fh:
                    fh.write(header + text)
            r["text_file"], r["text_language"] = fn, lang
            time.sleep(0.3)
        e = skeleton(r, fn, lang)
        if sc is not None and sc < SWEEP_THRESHOLD:
            # InfoCuria's subject classification is sometimes wrong. A document with no competition markers in
            # its text is not put straight into the report: it goes to candidates/ for a decision.
            e["found_by"] = "subject search - no competition markers in the text"
            e["sweep_score"], e["sweep_markers"] = sc, found
            low.add(e["id"])
        entries.append(e)
        size = os.path.getsize(os.path.join(out, fn)) if fn else 0
        print(f"  {r['court']:<16} {r['case_number']:<16} {r['document_type']:<8} {r['date']}  "
              f"{r['case_name'][:55]:<55} text:{lang or 'MISSING'} {size // 1000}k"
              + ("" if r.get("on_eurlex", True) else "  [not yet on EUR-Lex]")
              + (f"  [NO competition MARKERS (score {sc}) - written to candidates/, decide on it]"
                 if entries[-1]["id"] in low else ""))

    meta = {"period_from": d0.isoformat(), "period_to": d1.isoformat(),
            "generated": dt.datetime.now().isoformat(timespec="seconds"),
            "infocuria_total": total, "infocuria_total_opinions": total_op,
            "order": [e["id"] for e in entries], "rulings": rulings, "opinions": opinions,
            "options": {"courts": list(courts), "areas": codes, "opinions": not a.no_opinions,
                        "include_pending": a.include_pending}, "note": a.note}
    with open(os.path.join(out, "cases.json"), "w", encoding="utf-8") as fh:
        json.dump(meta, fh, ensure_ascii=False, indent=2)

    kept = 0
    os.makedirs(os.path.join(out, "candidates"), exist_ok=True)
    for e in entries:
        ep = os.path.join(out, "candidates" if e["id"] in low else "entries", e["id"] + ".json")
        if e["id"] in low and os.path.exists(os.path.join(out, "entries", e["id"] + ".json")):
            kept += 1   # already decided and moved to entries/ on an earlier run
            continue
        if os.path.exists(ep):  # never overwrite work already done
            kept += 1
            continue
        with open(ep, "w", encoding="utf-8") as fh:
            json.dump(e, fh, ensure_ascii=False, indent=1)
    if low:
        print(f"\n{len(low)} document(s) returned by the subject search have no competition markers in their text "
              f"and were written to {out}/candidates/ instead of entries/: " + ", ".join(sorted(low)))
    print(f"\nWrote {out}/cases.json, {len(entries) - len(low)} entry file(s) in {out}/entries/"
          + (f" ({kept} existing kept)" if kept else "")
          + f" and {len([e for e in entries if e['text_file']])} text file(s) in {out}/text/.")
    missing = [e["case"] for e in entries if not e["text_file"] and not a.no_text]
    if missing:
        print("WARNING: no full text for: " + ", ".join(missing), file=sys.stderr)

    if not a.no_sweep and not a.no_text:
        meta["sweep"] = sweep(d0.isoformat(), d1.isoformat(), {r["docid"] for r in recs}, out,
                              courts=courts, include_pending=a.include_pending)
        with open(os.path.join(out, "cases.json"), "w", encoding="utf-8") as fh:
            json.dump(meta, fh, ensure_ascii=False, indent=2)


if __name__ == "__main__":
    main()
