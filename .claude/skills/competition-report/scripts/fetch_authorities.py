#!/usr/bin/env python3
"""Fetch the competition authorities' output for the report period.

Sources (all public pages and feeds, standard library only):
  COM  European Commission press corner: press releases (IP) and the Daily News (MEX)
       https://ec.europa.eu/commission/presscorner/api/search and /api/documents
  NCA  Konkurransetilsynet (Norwegian Competition Authority): decisions feed and news feed
       https://konkurransetilsynet.no/feed/?post_type=decisions | post
  ICA  Samkeppniseftirlitið (Icelandic Competition Authority): decisions, opinions,
       Competition Appeals Committee rulings and court rulings (WordPress REST API)
       https://www.samkeppni.is/wp-json/wp/v2/case | verdict

Not covered: Konkurranseklagenemnda (its website blocks automated access - never try to
get round that) and Norwegian court rulings (Lovdata is not used).

Usage:
  python3 fetch_authorities.py work/2026-11-16_2026-11-29            # period from cases.json
  python3 fetch_authorities.py work/X --from 2026-11-04 --to 2026-12-04 --sources COM,ICA
  python3 fetch_authorities.py work/X --with-commission-mergers   # also Commission merger decisions

By default European Commission merger items (conditional, Phase II and prohibition decisions,
routine clearances, mergers under review) are left out: they are recorded in not_included.json.

Writes into the work directory (the same one fetch_cases.py uses):
  entries/<id>.json      skeletons for substantive items (full report entries)
  candidates/<id>.json   items the script cannot classify - you decide (SKILL.md step 2c)
  routine.json           routine merger clearances (one table row each)
  other.json             other developments: mergers under review, advocacy, studies and surveys,
                         Commission policy steps (one table row each; complete title_en and note)
  not_included.json      items checked and left out, with the reason (recorded, not printed)
  authorities.json       what was checked per source (for the coverage note)
  text/<id>.txt          full text (press release, decision PDF, ...)
  pdf/<id>.pdf           decision PDFs
"""

import argparse
import datetime as dt
import html
import json
import os
import re
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

UA = "Mozilla/5.0 (compatible; competition-report/2.0)"
PAUSE = 0.4

# ------------------------------------------------------------------------------ helpers


def get(url, binary=False, tries=4):
    for k in range(tries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "*/*"})
            with urllib.request.urlopen(req, timeout=60) as r:
                data = r.read()
            time.sleep(PAUSE)
            return data if binary else data.decode("utf-8", "replace")
        except urllib.error.HTTPError as ex:
            if ex.code in (404, 410):
                return None
            err = ex
        except Exception as ex:  # network hiccup
            err = ex
        time.sleep(2 * (k + 1))
    print(f"  ! failed: {url} ({err})", file=sys.stderr)
    return None


def get_json(url):
    t = get(url)
    try:
        return json.loads(t) if t else None
    except json.JSONDecodeError:
        return None


def strip_html(h):
    h = re.sub(r"(?is)<(script|style).*?</\1>", " ", h or "")
    h = re.sub(r"(?i)<br\s*/?>|</p>|</li>|</h\d>|</tr>", "\n", h)
    t = html.unescape(re.sub(r"<[^>]+>", " ", h))
    t = re.sub(r"[ \t\xa0]+", " ", t)
    return re.sub(r"\n\s*\n+", "\n\n", t).strip()


def pdf_to_text(path):
    if shutil.which("pdftotext"):
        r = subprocess.run(["pdftotext", "-layout", path, "-"], capture_output=True, text=True)
        if r.returncode == 0 and r.stdout.strip():
            return re.sub(r" {2,}", " ", r.stdout)
    try:
        import pypdf
        return "\n".join((p.extract_text() or "") for p in pypdf.PdfReader(path).pages)
    except Exception:
        return ""


def slug(s):
    return re.sub(r"[^A-Za-z0-9]+", "_", s).strip("_")[:60]


IS_MONTHS = {m: i + 1 for i, m in enumerate("janúar febrúar mars apríl maí júní júlí ágúst september október "
                                             "nóvember desember".split())}
NO_MONTHS = {m: i + 1 for i, m in enumerate("januar februar mars april mai juni juli august september oktober "
                                             "november desember".split())}


def nice(iso):
    d = dt.date.fromisoformat(iso)
    return f"{d.day} {d.strftime('%B')} {d.year}"


def find_date(text, months):
    for d, m, y in re.findall(r"\b(\d{1,2})\.\s*([a-zA-ZáéíóúýæøåöðþÁ]+)\s+(\d{4})", text):
        if m.lower() in months:
            try:
                return dt.date(int(y), months[m.lower()], int(d)).isoformat()
            except ValueError:
                pass
    m = re.search(r"\b(\d{1,2})\.(\d{1,2})\.(\d{4})\b", text)
    if m:
        try:
            return dt.date(int(m.group(3)), int(m.group(2)), int(m.group(1))).isoformat()
        except ValueError:
            pass
    return None


class Out:
    def __init__(self, wd, d0, d1, with_com_mergers=False):
        self.wd, self.d0, self.d1 = wd, d0, d1
        self.with_com_mergers = with_com_mergers
        self.other = []
        for sub in ("entries", "candidates", "text", "pdf"):
            os.makedirs(os.path.join(wd, sub), exist_ok=True)
        self.routine, self.not_included, self.coverage = [], [], {}
        self.n_entries = self.n_candidates = 0

    def in_period(self, d):
        return d is not None and self.d0 <= d <= self.d1

    def text(self, id_, txt):
        if not txt:
            return None
        rel = f"text/{id_}.txt"
        with open(os.path.join(self.wd, rel), "w", encoding="utf-8") as fh:
            fh.write(txt)
        return rel

    def entry(self, e, candidate=False, why=None):
        e.setdefault("case_name", "")
        for f in ("subject_areas", "proceeding", "referring_court_or_parties", "legal_basis", "summary"):
            e.setdefault(f, "" if f != "subject_areas" else [])
        e.setdefault("keywords", [])
        if candidate:
            e["found_by"] = why or "authority screening"
            e["exclusion_reason"] = ""
        folder = "candidates" if candidate else "entries"
        path = os.path.join(self.wd, folder, f"{e['id']}.json")
        if os.path.exists(os.path.join(self.wd, "entries", f"{e['id']}.json")) and candidate:
            return  # already promoted by hand on an earlier run
        if os.path.exists(path):  # keep what was written on an earlier run
            old = json.load(open(path, encoding="utf-8"))
            for k, v in old.items():
                if v not in ("", [], None):
                    e[k] = v
        with open(path, "w", encoding="utf-8") as fh:
            json.dump(e, fh, ensure_ascii=False, indent=2)
        if candidate:
            self.n_candidates += 1
        else:
            self.n_entries += 1
        print(f"  {'candidate' if candidate else 'entry    '} {e['id']}: {e.get('title') or e.get('case_name')}")

    def other_item(self, source, kind, title, date, url, note="", title_en=""):
        """One row of the 'Other developments' table (title_en and note to be completed in English)."""
        self.other.append({"source": source, "kind": kind, "title": title, "title_en": title_en, "note": note,
                           "date": date, "url": url})
        print(f"  other     {source} {kind}: {title[:90]}")

    def skip(self, source, ref, title, date, reason, url=""):
        self.not_included.append({"source": source, "ref": ref, "title": title,
                                  "title_en": title if source == "COM" else "", "date": date,
                                  "reason": reason, "url": url})

    def save(self):
        def merge(name, new, key):
            path = os.path.join(self.wd, name)
            old = json.load(open(path, encoding="utf-8")) if os.path.exists(path) else []
            done = {key(x): x for x in old}
            for x in new:  # keep edits made by hand (e.g. title_en, reason)
                k = key(x)
                if k in done:
                    for f, v in x.items():
                        if done[k].get(f) in ("", None):
                            done[k][f] = v
                else:
                    done[k] = x
            rows = sorted(done.values(), key=lambda x: (x["source"], x.get("date") or "", x.get("ref") or ""))
            with open(path, "w", encoding="utf-8") as fh:
                json.dump(rows, fh, ensure_ascii=False, indent=2)
            return rows
        r = merge("routine.json", self.routine, lambda x: (x["source"], x["ref"], x["title"]))
        n = merge("not_included.json", self.not_included, lambda x: (x["source"], x["ref"], x["title"]))
        ot = merge("other.json", self.other, lambda x: (x["source"], x["url"], x["title"]))
        path = os.path.join(self.wd, "authorities.json")
        meta = json.load(open(path, encoding="utf-8")) if os.path.exists(path) else {}
        meta.update({"period_from": self.d0, "period_to": self.d1,
                     "generated": dt.datetime.now().isoformat(timespec="seconds")})
        meta.setdefault("sources", {}).update(self.coverage)
        with open(path, "w", encoding="utf-8") as fh:
            json.dump(meta, fh, ensure_ascii=False, indent=2)
        print(f"\n{self.n_entries} entries, {self.n_candidates} candidates, {len(r)} routine clearances, "
              f"{len(ot)} other developments, {len(n)} items checked and not included.")


# --------------------------------------------------------------------- European Commission

PC = "https://ec.europa.eu/commission/presscorner"
COMP_TITLE = re.compile(r"antitrust|cartel|merger|acquisition|joint venture|Digital Markets Act|\bDMA\b|competition|"
                        r"dominan|statement of objections|commitments|gatekeeper|fines?\b|block exemption|"
                        r"unannounced inspection", re.I)
STATE_AID = re.compile(r"State aid", re.I)
OTHER_REGIMES = [
    (re.compile(r"Foreign Subsidies", re.I), "Foreign Subsidies Regulation - not competition law in the report's sense"),
    (re.compile(r"Digital Services Act|\bDSA\b", re.I), "Digital Services Act - not competition law"),
]
DAWN_RAID = re.compile(r"unannounced inspections?|dawn raids?", re.I)
# Commission competition policy steps -> 'Other developments' (consultations, guidelines, block exemptions ...)
POLICY = re.compile(r"consultation|invites (comments|views|stakeholders)|seeks (feedback|views)|call for (evidence|"
                    r"contributions)|guidelines|block exemption|\bnotice\b|adopts (new|revised) (rules|regulation)|"
                    r"draft (guidelines|rules|regulation)|evaluation|review of", re.I)
MERGER = re.compile(r"Merger Regulation", re.I)
NOT_ROUTINE = re.compile(r"in-depth investigation (into|of)|following an in-depth|subject to (conditions|commitments)|"
                         r"\bconditional|commitments offered|prohibit|opens? (an )?(in-depth|investigation)|referr(al|ed)",
                         re.I)
BOILERPLATE = re.compile(r"\n\s*(Merger control rules and procedure|Companies and products|Background|"
                         r"Next steps|For More Information)\b", re.I)
CASE_NO = re.compile(r"\b(AT\. ?\d{5}|M\. ?\d{4,6}|DMA\. ?\d{5,6}|SA\. ?\d{5,6})\b")


def pc_url(ref):
    return f"{PC}/detail/en/{ref.lower().replace('/', '_')}"


def commission(o):
    print("European Commission - press corner")
    items, page = [], 1
    while page <= 60:
        d = get_json(f"{PC}/api/search?language=en&pagesize=100&pagenumber={page}")
        lst = (d or {}).get("docuLanguageListResources") or []
        if not lst:
            break
        items += [i for i in lst if o.in_period(i.get("eventDate"))]
        if min(i.get("eventDate") or "9999" for i in lst) < o.d0:
            break
        page += 1
    if d is None and not items:
        o.coverage["COM"] = {"ok": False, "error": "press corner not reachable"}
        print("  ! press corner not reachable", file=sys.stderr)
        return
    ips = [i for i in items if i["docutype"]["code"] == "IP"]
    mex = [i for i in items if i["docutype"]["code"] == "MEX"]
    print(f"  {len(items)} documents in the period: {len(ips)} press releases, {len(mex)} Daily News")
    n_sa = n_comp = n_merger = 0

    def doc(ref):
        d = get_json(f"{PC}/api/documents?reference={urllib.parse.quote(ref)}&language=en")
        return d or {}

    def handle(ref, title, date, txt, policies, url, from_mex):
        nonlocal n_sa, n_comp, n_merger
        comp = "COMPETY" in policies or COMP_TITLE.search(title)
        if not comp:
            return
        if STATE_AID.search(title) or (re.search(r"under EU State aid rules", txt) and not MERGER.search(txt)):
            n_sa += 1
            return
        if from_mex and not (MERGER.search(txt) or re.search(r"antitrust|cartel|Article 10[12]|Digital Markets Act|"
                                                              r"competition (rules|law|policy)", txt, re.I)):
            return  # Daily News item that only looks like competition from its title
        n_comp += 1
        for rx, why in OTHER_REGIMES:
            if rx.search(title):
                o.skip("COM", ref, title, date, why, url)
                return
        cases = sorted({c.replace(". ", ".") for c in CASE_NO.findall(txt)})
        core = BOILERPLATE.split(txt)[0]   # the standard procedure paragraphs mention Phase II etc. in every release
        is_merger = bool(MERGER.search(title + "\n" + core)) or (any(c.startswith("M.") for c in cases)
                                                                and not any(c.startswith("AT.") for c in cases))
        if is_merger and not o.with_com_mergers:
            n_merger += 1
            o.skip("COM", ", ".join(c for c in cases if c.startswith("M.")) or ref, title, date,
                   "European Commission merger - not covered in this version of the report", url)
            return
        if DAWN_RAID.search(title):
            id_ = "COM_" + slug(ref + ("_" + slug(title)[:20] if from_mex else ""))
            o.entry({"id": id_, "source": "COM", "body": "European Commission", "ref": ", ".join(cases) or ref,
                     "press_ref": ref, "title": title, "case_name": "", "document_type": "Dawn raid – investigation opened",
                     "date": date, "date_label": "Date of announcement", "url": url,
                     "url_label": f"Press release {ref}" if not from_mex else f"Daily News {ref}",
                     "text_language": "EN", "press_only": False, "text_file": o.text(id_, f"{title}\n\n{txt}")})
            return
        if POLICY.search(title) and not cases and not re.search(r"\b(fines?|closes?|opens?|accepts?|sends?)\b", title, re.I):
            o.other_item("COM", "Policy", title, date, url, title_en=title)
            return
        if is_merger and re.search(r"\b(clears?|approves?|approved|cleared)\b", title + " " + txt[:400], re.I) \
                and not NOT_ROUTINE.search(title + "\n" + core):
            simplified = bool(re.search(r"simplified", txt, re.I))
            o.routine.append({"source": "COM", "ref": ", ".join(c for c in cases if c.startswith("M.")) or ref,
                              "title": re.sub(r"^Commission (clears|approves|unconditionally approves)\s+", "",
                                              title).strip().rstrip("."),
                              "title_en": "", "date": date, "url": url, "press_ref": ref,
                              "procedure": "simplified procedure" if simplified else "Phase 1, no conditions",
                              "press_release": not from_mex})
            o.routine[-1]["title"] = o.routine[-1]["title"][:1].upper() + o.routine[-1]["title"][1:]
            o.routine[-1]["title_en"] = o.routine[-1]["title"]   # already English
            return
        id_ = "COM_" + slug(ref + ("_" + slug(title)[:20] if from_mex else ""))
        o.entry({"id": id_, "source": "COM", "body": "European Commission", "ref": ", ".join(cases) or ref,
                 "press_ref": ref, "title": title, "case_name": "", "document_type": "Press release",
                 "date": date, "url": url, "url_label": f"Press release {ref}" if not from_mex else
                 f"Daily News {ref}", "text_language": "EN", "press_only": True,
                 "text_file": o.text(id_, f"{title}\n\n{txt}")})

    for i in ips:
        d = doc(i["refCode"])
        r = d.get("docuLanguageResource") or {}
        pol = {p.get("code") for p in d.get("policiesResource") or []}
        handle(i["refCode"], i["title"], i["eventDate"], strip_html(r.get("htmlContent")), pol,
               pc_url(i["refCode"]), False)
    ip_titles = {re.sub(r"\W+", " ", i["title"]).strip().lower() for i in ips}
    for i in mex:
        h = (doc(i["refCode"]).get("docuLanguageResource") or {}).get("htmlContent") or ""
        parts = re.split(r"<p>\s*<strong>\s*<u>((?:(?!<p\b|</p>).)*?)</u>\s*</strong>\s*</p>", h, flags=re.S)
        for t, b in zip(parts[1::2], parts[2::2]):
            if re.sub(r"\W+", " ", strip_html(t)).strip().lower() in ip_titles:
                continue  # the same news also has its own press release
            handle(i["refCode"], strip_html(t), i["eventDate"], strip_html(b), set(), pc_url(i["refCode"]), True)
    o.coverage["COM"] = {"ok": True, "documents": len(items), "press_releases": len(ips), "daily_news": len(mex),
                         "competition_items": n_comp, "state_aid_items_skipped": n_sa,
                         "commission_merger_items_skipped": n_merger}


# ------------------------------------------------------------------- Konkurransetilsynet

KT = "https://konkurransetilsynet.no"
NO_CASE_NEWS = re.compile(r"gebyr|bot\b|forbud|forbyr|vedtak|avslutt|henlegg|tilsagn|godkjen|stans|pålegg|varsel|"
                          r"inngrep|oppkjøp|fusjon|bevissikring|samarbeid|misbruk|dominerende|meldeplikt|klage", re.I)


NO_DAWN_RAID = re.compile(r"bevissikring|uanmeldt (kontroll|tilsyn|besøk)", re.I)
NO_STUDY = re.compile(r"spørreundersøkelse|ny undersøkelse|markedsundersøkelse|markedsstudie|kartlegging|rapport\b|"
                      r"\banalyse\b", re.I)


def rss(url):
    x = get(url)
    if x is None:
        return None
    out = []
    for it in re.findall(r"<item>(.*?)</item>", x, re.S):
        g = lambda t: html.unescape(re.sub(r"<!\[CDATA\[|\]\]>", "", (re.search(rf"<{t}>(.*?)</{t}>", it, re.S)
                                                                      or [None, ""])[1])).strip()
        try:
            d = dt.datetime.strptime(g("pubDate")[:16], "%a, %d %b %Y").date().isoformat()
        except ValueError:
            d = None
        out.append({"title": g("title"), "link": g("link"), "date": d, "desc": strip_html(g("description")),
                    "content": strip_html(g("content:encoded"))})
    return out


def paged_feed(post_type, d0):
    items, page = [], 1
    while page <= 20:
        lst = rss(f"{KT}/feed/?post_type={post_type}" + (f"&paged={page}" if page > 1 else ""))
        if lst is None and page == 1:
            return None
        if not lst:
            break
        items += lst
        if min(i["date"] or "9999" for i in lst) < d0:
            break
        page += 1
    return items


def nca(o):
    print("Konkurransetilsynet - decisions and news feeds")
    dec = paged_feed("decisions", o.d0)
    news = paged_feed("post", o.d0)
    if dec is None and news is None:
        o.coverage["NCA"] = {"ok": False, "error": "konkurransetilsynet.no not reachable"}
        return
    dec = [i for i in dec or [] if o.in_period(i["date"])]
    news = [i for i in news or [] if o.in_period(i["date"])]
    print(f"  {len(dec)} items in the decisions feed, {len(news)} news items in the period")
    n_dec = 0
    for i in dec:
        t = i["title"]
        if re.match(r"Høringsuttalelse|Høringssvar|Høring", t, re.I):
            o.other_item("NCA", "Advocacy", t, i["date"], i["link"])
            continue
        m = re.match(r"(Vedtak|Avgjørelse)\s+([VA]\d{4}-\d+)", t)
        ref = m.group(2) if m else ""
        id_ = "NCA_" + slug(ref or t)
        page = get(i["link"]) or ""
        pdfs = list(dict.fromkeys(re.findall(r'href="([^"]+\.pdf)"', page)))
        txt, pdf_rel = "", None
        if pdfs:
            pdf = get(urllib.parse.urljoin(i["link"], pdfs[0]), binary=True)
            if pdf:
                pdf_rel = f"pdf/{id_}.pdf"
                with open(os.path.join(o.wd, pdf_rel), "wb") as fh:
                    fh.write(pdf)
                txt = pdf_to_text(os.path.join(o.wd, pdf_rel))
        txt = txt or strip_html(page)
        dd = find_date(txt[:3000], NO_MONTHS)
        n_dec += 1
        o.entry({"id": id_, "source": "NCA", "body": "Konkurransetilsynet (Norwegian Competition Authority)",
                 "ref": ref, "title": t, "case_name": "", "document_type": "Decision" if m and m.group(1) == "Vedtak"
                 else ("Decision (closure)" if m else "Decision"), "date": dd if dd and dd <= i["date"] else i["date"],
                 "published": i["date"], "url": i["link"], "url_label": "Decision on konkurransetilsynet.no",
                 "pdf_file": pdf_rel, "text_language": "NO", "press_only": False,
                 "text_file": o.text(id_, f"{t}\n\n{txt}"), "date_check": "check the date of decision in the text"})
    n_news = 0
    for i in news:
        head = i["title"] + " " + i["desc"]
        id_ = "NCA_news_" + slug(i["link"].rstrip("/").rsplit("/", 1)[-1])
        if NO_DAWN_RAID.search(i["title"]):   # the title: a closure can mention earlier raids in its text
            body = i["content"] or strip_html(get(i["link"]) or "")
            o.entry({"id": id_, "source": "NCA", "body": "Konkurransetilsynet (Norwegian Competition Authority)",
                     "ref": "", "title": i["title"], "case_name": "", "document_type": "Dawn raid – investigation opened",
                     "date": i["date"], "date_label": "Date of announcement", "url": i["link"],
                     "url_label": "Press release on konkurransetilsynet.no", "text_language": "NO",
                     "press_only": False, "text_file": o.text(id_, f"{i['title']}\n\n{body}")})
            continue
        if NO_STUDY.search(head):
            o.other_item("NCA", "Survey / study", i["title"], i["date"], i["link"])
            continue
        if not NO_CASE_NEWS.search(head):
            continue
        n_news += 1
        body = i["content"] or strip_html(get(i["link"]) or "")
        o.entry({"id": id_, "source": "NCA", "body": "Konkurransetilsynet (Norwegian Competition Authority)",
                 "ref": "", "title": i["title"], "case_name": "", "document_type": "Press release", "date": i["date"],
                 "url": i["link"], "url_label": "Press release on konkurransetilsynet.no", "text_language": "NO",
                 "press_only": True, "text_file": o.text(id_, f"{i['title']}\n\n{body}")},
                candidate=True, why="NCA news")
    o.coverage["NCA"] = {"ok": True, "decisions_feed_items": len(dec), "decision_documents": n_dec,
                         "news_items": len(news), "news_candidates": n_news}


# ------------------------------------------------------------------- Samkeppniseftirlitið

SKE = "https://www.samkeppni.is"
ROUTINE_IS = re.compile(r"án frekari rannsóknar|á fyrsta fasa|ekki forsendur til (að )?aðhafast|"
                        r"ekki (sé )?ástæða til að aðhafast", re.I)
NOT_ROUTINE_IS = re.compile(r"skilyrð|ógild|stjórnvaldssekt|sátt\b|sáttar|brot\b|bann", re.I)
COURTS = {"haestirettur": "Hæstiréttur Íslands (Supreme Court of Iceland)",
          "landsrettur": "Landsréttur (Court of Appeal)", "heradsdomur": "Héraðsdómur (District Court)"}


def ica(o):
    print("Samkeppniseftirlitið - decisions, opinions, appeals and court rulings")
    after = (dt.date.fromisoformat(o.d0) - dt.timedelta(days=60)).isoformat() + "T00:00:00"
    before = (dt.date.fromisoformat(o.d1) + dt.timedelta(days=1)).isoformat() + "T00:00:00"
    cases, page = [], 1
    while page <= 20:
        lst = get_json(f"{SKE}/wp-json/wp/v2/case?per_page=100&page={page}&after={after}&before={before}"
                       "&_fields=id,date,modified,title,link,type_cases")
        if not lst:
            break
        cases += lst
        if len(lst) < 100:
            break
        page += 1
    if not cases and page == 1 and get_json(f"{SKE}/wp-json/wp/v2/case?per_page=1") is None:
        o.coverage["ICA"] = {"ok": False, "error": "samkeppni.is not reachable"}
        return
    kinds = {7: "decision", 3: "opinion", 5: "appeal", 8: "report", 9: "consultation"}
    stats = {"decisions": 0, "routine": 0, "pending": 0, "opinions": 0, "appeals": 0, "court_rulings": 0}
    for c in cases:
        title = html.unescape(c["title"]["rendered"])
        posted = c["date"][:10]
        kind = next((kinds[t] for t in c.get("type_cases") or [] if t in kinds), "other")
        if kind == "consultation":
            if o.in_period(posted):
                o.other_item("ICA", "Advocacy", title, posted, c["link"])
            continue
        page_html = get(c["link"]) or ""
        pdfs = list(dict.fromkeys(re.findall(r'href="([^"]+\.pdf)"', page_html)))
        if not pdfs:
            if kind == "decision" and o.in_period(posted) and re.search(r"Til meðferðar", page_html):
                stats["pending"] += 1
                pt = re.sub(r"\s+", " ", strip_html(page_html))
                after = lambda label, n=60: pt[pt.find(label) + len(label):pt.find(label) + len(label) + n] \
                    if label in pt else ""
                received = find_date(after("fullnægjandi samrunatilkynningar"), IS_MONTHS)
                phase = (re.match(r"\s*(\d)", after("Fasi", 5)) or [None, None])[1]
                deadline = find_date(after("Lok frests á viðkomandi fasa"), IS_MONTHS)
                sector = after("Atvinnuvegir", 40).split(" Málefni")[0].strip()
                note = "; ".join(x for x in (
                    f"Complete notification received {nice(received)}" if received else "",
                    f"Phase {phase or 1} deadline {nice(deadline)}" if deadline else "") if x)
                o.other_item("ICA", "Merger under review", title, received or posted, c["link"],
                             note=(note + "." if note else ""))
                o.other[-1]["sector_is"] = sector or ""
            elif o.in_period(posted):
                o.skip("ICA", "", title, posted, "No decision document on the case page", c["link"])
            continue
        id_ = "ICA_" + slug(c["link"].rstrip("/").rsplit("/", 2)[-2] + "_" + c["link"].rstrip("/").rsplit("/", 1)[-1])
        pdf_rel = f"pdf/{id_}.pdf"
        pdf_path = os.path.join(o.wd, pdf_rel)
        if not os.path.exists(pdf_path):
            data = get(urllib.parse.urljoin(c["link"], pdfs[0]), binary=True)
            if not data:
                continue
            with open(pdf_path, "wb") as fh:
                fh.write(data)
        txt = pdf_to_text(pdf_path)
        head = txt[:2500]
        signed = re.findall(r"Reykjavík,?\s+(\d{1,2}\.\s*\w+\s+\d{4})", txt)   # appeal rulings: date at the end
        dd = find_date(signed[-1], IS_MONTHS) if signed else find_date(head, IS_MONTHS)
        lead = re.split(r"\n\s*1\.\s", head, maxsplit=1)[0]   # title block and summary box, before paragraph 1
        # in the report if decided in the period, or published in the period (decided shortly before)
        if not (o.in_period(dd) or (o.in_period(posted) and (dd is None or dd <= o.d1))):
            continue
        m = re.search(r"(Ákvörðun|Álit|Úrskurður)[^\n]{0,60}?nr\.\s*(\d+/\d{4})", head)
        ref_is = f"{m.group(1)} nr. {m.group(2)}" if m else ""
        num = m.group(2) if m else ""
        label = {"decision": "Decision", "opinion": "Opinion", "appeal": "Ruling", "report": "Report"}.get(kind, "Document")
        ref = f"{label} {num}".strip() if num else title
        if kind == "decision" and ROUTINE_IS.search(lead) and not NOT_ROUTINE_IS.search(lead):
            stats["routine"] += 1
            o.routine.append({"source": "ICA", "ref": ref, "ref_original": ref_is, "title": title, "title_en": "",
                              "date": dd or posted, "url": c["link"], "pdf_url": urllib.parse.urljoin(c["link"], pdfs[0]),
                              "procedure": "Phase 1, no further investigation", "text_file": o.text(id_, txt),
                              "published": posted})
            continue
        body = ("Áfrýjunarnefnd samkeppnismála (Competition Appeals Committee)" if kind == "appeal"
                else "Samkeppniseftirlitið (Icelandic Competition Authority)")
        stats[{"decision": "decisions", "opinion": "opinions", "appeal": "appeals"}.get(kind, "decisions")] += 1
        e = {"id": id_, "source": "ICA", "body": body, "ref": ref, "ref_original": ref_is, "title": title,
             "case_name": "", "document_type": label, "date": dd or posted, "published": posted, "url": c["link"],
             "url_label": "Case page on samkeppni.is", "pdf_url": urllib.parse.urljoin(c["link"], pdfs[0]),
             "text_language": "IS", "press_only": False, "text_file": o.text(id_, txt)}
        if kind == "report":
            o.other_item("ICA", "Report / study", title, dd or posted, c["link"])
        elif kind == "other":
            o.entry(e, candidate=True, why=f"ICA {kind}")
        else:
            o.entry(e)
    # court rulings the authority adds to its site (mostly archive backfill of old judgments)
    vs = get_json(f"{SKE}/wp-json/wp/v2/verdict?per_page=100&after={o.d0}T00:00:00&before={before}"
                  "&_fields=id,date,title,link,type_verdicts") or []
    year0 = int(o.d0[:4])
    n_old = 0
    for v in vs:
        title = html.unescape(v["title"]["rendered"])
        yrs = [int(y) for y in re.findall(r"/(\d{4})\b", title)]
        if yrs and max(yrs) < year0 - 1:
            n_old += 1
            continue
        court = next((name for k, name in COURTS.items() if f"/{k}" in v["link"]), "Court")
        id_ = "ICA_verdict_" + slug(v["link"].rstrip("/").rsplit("/", 1)[-1])
        page_html = get(v["link"]) or ""
        stats["court_rulings"] += 1
        o.entry({"id": id_, "source": "ICA", "body": court, "ref": title, "title": title, "case_name": "",
                 "document_type": "Judgment", "date": v["date"][:10], "published": v["date"][:10], "url": v["link"],
                 "url_label": "Ruling on samkeppni.is", "text_language": "IS", "press_only": False,
                 "text_file": o.text(id_, strip_html(page_html)),
                 "date_check": "the date is the date the ruling was added to samkeppni.is: find the date of the "
                               "ruling; exclude it if that is outside the period"},
                candidate=True, why="ICA court ruling")
    if n_old:
        o.skip("ICA", "", f"{n_old} older court judgments added to the authority's case-law archive", "",
               "Archive additions, not new rulings")
        o.not_included[-1]["title_en"] = o.not_included[-1]["title"]
    stats.update({"ok": True, "case_pages": len(cases), "court_pages": len(vs), "archive_judgments": n_old})
    o.coverage["ICA"] = stats


# ------------------------------------------------------------------------------- main

def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("workdir", help="work directory (normally the one fetch_cases.py wrote)")
    ap.add_argument("--from", dest="d0")
    ap.add_argument("--to", dest="d1")
    ap.add_argument("--sources", default="COM,NCA,ICA", help="comma-separated subset of COM,NCA,ICA")
    ap.add_argument("--with-commission-mergers", action="store_true",
                    help="also cover European Commission merger items (left out by default)")
    a = ap.parse_args()
    d0, d1 = a.d0, a.d1
    meta_path = os.path.join(a.workdir, "cases.json")
    if not (d0 and d1) and os.path.exists(meta_path):
        meta = json.load(open(meta_path, encoding="utf-8"))
        d0, d1 = d0 or meta["period_from"], d1 or meta["period_to"]
    if not (d0 and d1):
        sys.exit("No period: run fetch_cases.py first or pass --from and --to.")
    os.makedirs(a.workdir, exist_ok=True)
    o = Out(a.workdir, d0, d1, with_com_mergers=a.with_commission_mergers)
    print(f"Period {d0} - {d1}")
    srcs = {s.strip().upper() for s in a.sources.split(",")}
    for name, fn in (("COM", commission), ("NCA", nca), ("ICA", ica)):
        if name in srcs:
            try:
                fn(o)
            except Exception as ex:  # one source failing must not lose the others
                print(f"  ! {name} failed: {ex}", file=sys.stderr)
                o.coverage[name] = {"ok": False, "error": str(ex)[:200]}
    o.save()


if __name__ == "__main__":
    main()
