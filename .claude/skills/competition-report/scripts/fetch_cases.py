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

def build_query(date_from, date_to, page, size, opinions=False, code="CONC.ENTE"):
    def f(field, values, **extra):
        d = {"field": field, "values": values, "valuesWithFullHierarchy": values}
        d.update(extra)
        return d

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
        "advancedFiltersValue": [
            f("matCode", [code], isMatchAll=False),          # one Competition subject code
            f("jurisdiction", ["C", "T"]),                    # Court of Justice, General Court
            f("docDate", [date_from, date_to]),               # document date in period
        ] + ([
            f("typeDoc", ["CONCL"]),                          # Opinion of the Advocate General (any case status)
        ] if opinions else [
            f("affstate", ["CLOTPUB"]),                       # Closed cases
            f("typeDoc", ["ARRET", "ORD"]),                   # Judgment, Order
        ]),
        "isSearchExact": True,
        "searchSources": ["document", "metadata"],
    }


def search_code(date_from, date_to, code, opinions=False):
    hits, page, size, total = [], 0, 50, None
    while True:
        raw = _request(SEARCH_URL, build_query(date_from, date_to, page, size, opinions, code))
        res = json.loads(raw)
        total = res.get("totalHits", 0)
        hits.extend(res.get("searchHits", []))
        if len(hits) >= total or not res.get("searchHits"):
            break
        page += 1
        time.sleep(1)
    return total, hits


def search(date_from, date_to, opinions=False):
    """One search per subject code; returns (per-code totals, hits tagged with their code)."""
    totals, hits = {}, []
    for code in SUBJECTS:
        totals[code], h = search_code(date_from, date_to, code, opinions)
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


def to_records(hits, opinions=False):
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
            if opinions != d.get("docTypeCode", "").startswith("CONCL"):
                continue  # each search keeps only its own document type
            docid = d["logicDocId"].replace("id_", "")
            area = SUBJECTS[h["_subject"]]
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
    labels = list(SUBJECTS.values())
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


def last_week(today=None):
    today = today or dt.date.today()
    monday = today - dt.timedelta(days=today.weekday() + 7)
    return monday, monday + dt.timedelta(days=6)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--from", dest="date_from", help="start date YYYY-MM-DD (inclusive)")
    ap.add_argument("--to", dest="date_to", help="end date YYYY-MM-DD (inclusive)")
    ap.add_argument("--last-week", action="store_true",
                    help="previous Monday-Sunday (default if no dates are given)")
    ap.add_argument("--out", help="output directory (default work/<from>_<to>)")
    ap.add_argument("--no-text", action="store_true", help="only list the cases")
    a = ap.parse_args()

    if a.date_from and a.date_to and not a.last_week:
        d0, d1 = dt.date.fromisoformat(a.date_from), dt.date.fromisoformat(a.date_to)
    elif a.date_from or a.date_to:
        ap.error("give both --from and --to, or --last-week")
    else:
        d0, d1 = last_week()
    if d1 < d0:
        ap.error("--to is before --from")

    out = a.out or os.path.join("work", f"{d0}_{d1}")
    os.makedirs(os.path.join(out, "text"), exist_ok=True)
    os.makedirs(os.path.join(out, "entries"), exist_ok=True)

    print(f"Searching InfoCuria: competition (State aid excluded), CJ + GC, {d0} to {d1}")
    total, hits = search(d0.isoformat(), d1.isoformat())
    rulings = to_records(hits)
    print(f"  rulings (closed cases, judgments + orders): InfoCuria reports "
          + ", ".join(f"{c} {n}" for c, n in total.items()) + f" case(s); {len(rulings)} ruling(s) found.")
    total_op, hits_op = search(d0.isoformat(), d1.isoformat(), opinions=True)
    opinions = sorted(to_records(hits_op, opinions=True), key=lambda r: (r["date"], r["case_number"]))
    print(f"  Advocate General opinions (any case status): InfoCuria reports "
          + ", ".join(f"{c} {n}" for c, n in total_op.items()) + f" case(s); {len(opinions)} opinion(s) found.")
    recs = rulings + opinions
    check_eurlex(recs)

    entries = []
    for r in recs:
        fn, lang = None, None
        if not a.no_text:
            lang, text = fetch_text(r)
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
        entries.append(skeleton(r, fn, lang))
        size = os.path.getsize(os.path.join(out, fn)) if fn else 0
        print(f"  {r['court']:<16} {r['case_number']:<16} {r['document_type']:<8} {r['date']}  "
              f"{r['case_name'][:55]:<55} text:{lang or 'MISSING'} {size // 1000}k"
              + ("" if r.get("on_eurlex", True) else "  [not yet on EUR-Lex]"))

    meta = {"period_from": d0.isoformat(), "period_to": d1.isoformat(),
            "generated": dt.datetime.now().isoformat(timespec="seconds"),
            "infocuria_total": total, "infocuria_total_opinions": total_op,
            "order": [e["id"] for e in entries], "rulings": rulings, "opinions": opinions}
    with open(os.path.join(out, "cases.json"), "w", encoding="utf-8") as fh:
        json.dump(meta, fh, ensure_ascii=False, indent=2)

    kept = 0
    for e in entries:
        ep = os.path.join(out, "entries", e["id"] + ".json")
        if os.path.exists(ep):  # never overwrite work already done
            kept += 1
            continue
        with open(ep, "w", encoding="utf-8") as fh:
            json.dump(e, fh, ensure_ascii=False, indent=1)
    print(f"\nWrote {out}/cases.json, {len(entries)} entry file(s) in {out}/entries/"
          + (f" ({kept} existing kept)" if kept else "")
          + f" and {len([e for e in entries if e['text_file']])} text file(s) in {out}/text/.")
    missing = [e["case"] for e in entries if not e["text_file"] and not a.no_text]
    if missing:
        print("WARNING: no full text for: " + ", ".join(missing), file=sys.stderr)


if __name__ == "__main__":
    main()
