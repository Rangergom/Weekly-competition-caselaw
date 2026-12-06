#!/usr/bin/env python3
"""Fetch the European Commission's State aid decisions and policy steps for the report period.

Source: the Commission press corner (public API, standard library only)
  https://ec.europa.eu/commission/presscorner/api/search      - list of press releases (IP) and
                                                                Daily News (MEX) by date
  https://ec.europa.eu/commission/presscorner/api/documents   - full text of each

Every State aid item of the period is sorted into one of four places:
  entries/COM_<ref>.json  a full report entry (marked ‡ in the PDF while it rests on the press
                          release): every item with its own press release (IP) - the Commission
                          issues one for significant cases - and every Daily News item that opens
                          an in-depth investigation, orders recovery, finds aid incompatible, finds
                          that a measure is not State aid, follows a complaint, or concerns rescue
                          or restructuring aid or an IPCEI
  routine.json            one table row per other approval announced only in the Daily News
  other.json              one table row per policy step (consultations, new or prolonged
                          frameworks and guidelines, evaluations ...)
  not_included.json       items checked and left out, with the reason (not printed)
  commission.json         what was checked (for the chat)
  text/COM_<ref>.txt      the press text of each entry

The AI then decides on the sorting, completes the entries (and, where CSA search has the
decision itself, writes the entry from the decision) - see SKILL.md step 2c.

Usage:
  python3 fetch_commission.py work/2026-11-30_2026-12-06            # period from cases.json
  python3 fetch_commission.py work/X --from 2026-11-01 --to 2026-11-30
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

UA = "Mozilla/5.0 (compatible; state-aid-report/2.0)"
PAUSE = 0.4
PC = "https://ec.europa.eu/commission/presscorner"


# ------------------------------------------------------------------------------ helpers

def get(url, tries=4):
    err = None
    for k in range(tries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/json"})
            with urllib.request.urlopen(req, timeout=60) as r:
                data = r.read()
            time.sleep(PAUSE)
            return data.decode("utf-8", "replace")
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


def slug(s):
    return re.sub(r"[^A-Za-z0-9]+", "_", s).strip("_")[:60]


def norm(t):
    return re.sub(r"\W+", " ", t or "").strip().lower()


def pc_url(ref):
    return f"{PC}/detail/en/{ref.lower().replace('/', '_')}"


# ------------------------------------------------------------------------- classification

STATE_AID = re.compile(r"State aid|aid scheme|\bIPCEI\b|Important Projects? of Common European Interest", re.I)
# Competition items with a State aid policy tag (cartels, mergers ...) belong to the competition report.
COMPETITION = re.compile(r"\bcartel|antitrust|\bfines?\b|Merger Regulation|acquisition of|statement of objections|"
                         r"Digital Markets Act|Foreign Subsidies", re.I)
DECISION = re.compile(r"\b(approves?|clears?|authori[sz]es?|opens? (an? )?(\w+ )?investigation|orders?|recover|finds?\b.*\b(not|no)\b.*\baid|"
                      r"does not (constitute|involve)|incompatible|unlawful|illegal|closes?|extends? .*investigation|"
                      r"refers? .*Court of Justice|takes? .* to (the )?Court)", re.I)
POLICY = re.compile(r"consultation|framework|guidelines?|\bnotice\b|communication|block exemption|\bGBER\b|"
                    r"evaluation|fitness check|remain relevant|review|revision|prolong|scoreboard|report\b|"
                    r"invites? (comments|views|stakeholders)|call for (evidence|contributions)", re.I)
NOT_ROUTINE = re.compile(r"in-depth investigation|formal investigation|opens? (an? )?(\w+ )?investigation|recover|incompatible|negative decision|"
                         r"(does not|do not) (constitute|involve) (State )?aid|no State aid|not State aid|complaint|"
                         r"\bIPCEI\b|Important Projects? of Common European Interest|rescue|restructuring|"
                         r"Court of Justice|infringement|suspension injunction", re.I)
SA_NO = re.compile(r"\bSA\.\s?\d{5,6}\b")
FRAMEWORKS = [
    (r"Climate, Energy and Environmental|\bCEEAG\b", "CEEAG"),
    (r"Clean Industrial Deal State Aid Framework|\bCISAF\b", "CISAF"),
    (r"Middle East crisis|Middle East Temporary", "Middle East Temporary Crisis Framework"),
    (r"Temporary Crisis and Transition Framework|\bTCTF\b", "Temporary Crisis and Transition Framework"),
    (r"Regional Aid Guidelines|regional aid", "Regional aid guidelines"),
    (r"Research, Development and Innovation|\bR&D&I\b", "R&D&I Framework"),
    (r"Risk Finance Guidelines|risk finance", "Risk finance guidelines"),
    (r"rescue and restructuring", "Rescue and restructuring guidelines"),
    (r"agricultural|forestry|rural areas", "Agricultural guidelines"),
    (r"fishery|fisheries|aquaculture", "Fisheries and aquaculture guidelines"),
    (r"broadband", "Broadband guidelines"),
    (r"airports? and airlines|Aviation Guidelines", "Aviation guidelines"),
    (r"railway|rail transport", "Railway guidelines"),
    (r"IPCEI|Important Projects? of Common European Interest", "IPCEI Communication"),
    (r"services of general economic interest|\bSGEI\b", "SGEI rules"),
]
ARTICLE = re.compile(r"Article\s+107\s*\(\s*([23])\s*\)\s*\(\s*([a-e])\s*\)|Article\s+106\s*\(\s*2\s*\)")


def basis_of(txt):
    """Best-effort 'legal basis / framework' for a routine row (the AI checks it)."""
    arts = []
    for m in ARTICLE.finditer(txt):
        a = f"Article 107({m.group(1)})({m.group(2)}) TFEU" if m.group(1) else "Article 106(2) TFEU"
        if a not in arts:
            arts.append(a)
    fw = [label for rx, label in FRAMEWORKS if re.search(rx, txt, re.I)]
    return "; ".join(arts[:2] + fw[:2])


def doc_type(title, txt):
    t = title + "\n" + txt[:800]
    if re.search(r"opens? (an )?in-depth|formal investigation", t, re.I):
        return "Decision to open the formal investigation procedure"
    if re.search(r"extends? .*in-depth investigation", t, re.I):
        return "Decision to extend the formal investigation procedure"
    if re.search(r"recover|incompatible|negative decision|unlawful", title, re.I):
        return "Negative decision" + (" – recovery ordered" if re.search(r"recover", t, re.I) else "")
    if re.search(r"(does not|do not) (constitute|involve) (State )?aid|no State aid|not State aid", title, re.I):
        return "Decision finding no aid"
    if re.search(r"Court of Justice|refers? .*Court|takes? .* to (the )?Court", title, re.I):
        return "Referral to the Court of Justice"
    if re.search(r"following an in-depth|after an in-depth|concludes in-depth", t, re.I):
        return "Final decision after formal investigation – aid approved"
    if re.search(r"\bapproves?|clears?|authori[sz]es?", title, re.I):
        return "Decision not to raise objections – aid approved"
    return "Press release"


class Out:
    def __init__(self, wd, d0, d1):
        self.wd, self.d0, self.d1 = wd, d0, d1
        for sub in ("entries", "text"):
            os.makedirs(os.path.join(wd, sub), exist_ok=True)
        self.routine, self.other, self.not_included = [], [], []
        self.n_entries = 0

    def entry(self, e, txt):
        path = os.path.join(self.wd, "entries", f"{e['id']}.json")
        rel = f"text/{e['id']}.txt"
        with open(os.path.join(self.wd, rel), "w", encoding="utf-8") as fh:
            fh.write(txt)
        e["text_file"] = rel
        for f in ("case_name", "proceeding", "referring_court_or_parties", "legal_basis", "summary"):
            e.setdefault(f, "")
        e.setdefault("keywords", [])
        if os.path.exists(path):  # keep what was written on an earlier run
            old = json.load(open(path, encoding="utf-8"))
            for k, v in old.items():
                if v not in ("", [], None):
                    e[k] = v
        with open(path, "w", encoding="utf-8") as fh:
            json.dump(e, fh, ensure_ascii=False, indent=1)
        self.n_entries += 1
        print(f"  entry     {e['ref']:<22} {e['document_type'][:40]:<40} {e['title'][:70]}")

    def save(self, coverage):
        def merge(name, new, key):
            path = os.path.join(self.wd, name)
            old = json.load(open(path, encoding="utf-8")) if os.path.exists(path) else []
            done = {key(x): x for x in old}
            for x in new:  # keep edits made by hand
                if key(x) in done:
                    for f, v in x.items():
                        if done[key(x)].get(f) in ("", None):
                            done[key(x)][f] = v
                else:
                    done[key(x)] = x
            rows = sorted(done.values(), key=lambda x: (x.get("date") or "", x.get("ref") or ""))
            with open(path, "w", encoding="utf-8") as fh:
                json.dump(rows, fh, ensure_ascii=False, indent=1)
            return rows
        r = merge("routine.json", self.routine, lambda x: (x["ref"], x["title"]))
        ot = merge("other.json", self.other, lambda x: (x["url"], x["title"]))
        n = merge("not_included.json", self.not_included, lambda x: (x["ref"], x["title"]))
        coverage.update({"period_from": self.d0, "period_to": self.d1,
                         "generated": dt.datetime.now().isoformat(timespec="seconds")})
        with open(os.path.join(self.wd, "commission.json"), "w", encoding="utf-8") as fh:
            json.dump(coverage, fh, ensure_ascii=False, indent=1)
        print(f"\n{self.n_entries} entries, {len(r)} routine approvals, {len(ot)} other developments, "
              f"{len(n)} items checked and not included.")


def commission(o):
    print(f"European Commission press corner, {o.d0} to {o.d1}")
    items, page, d = [], 1, None
    while page <= 60:
        d = get_json(f"{PC}/api/search?language=en&pagesize=100&pagenumber={page}")
        lst = (d or {}).get("docuLanguageListResources") or []
        if not lst:
            break
        items += [i for i in lst if o.d0 <= (i.get("eventDate") or "") <= o.d1]
        if min(i.get("eventDate") or "9999" for i in lst) < o.d0:
            break
        page += 1
    if not items and d is None:
        print("  ! press corner not reachable", file=sys.stderr)
        return {"ok": False, "error": "press corner not reachable"}
    ips = [i for i in items if i["docutype"]["code"] == "IP"]
    mex = [i for i in items if i["docutype"]["code"] == "MEX"]
    print(f"  {len(items)} documents in the period: {len(ips)} press releases, {len(mex)} Daily News")

    def doc(ref):
        return get_json(f"{PC}/api/documents?reference={urllib.parse.quote(ref)}&language=en") or {}

    seen_titles, seen_sa, n_sa = set(), set(), 0

    def handle(ref, title, date, txt, policies, from_mex):
        nonlocal n_sa
        url = pc_url(ref)
        if not (STATE_AID.search(title) or STATE_AID.search(txt[:500]) or "STATAID" in policies):
            return
        cases = sorted({c.replace(" ", "") for c in SA_NO.findall(txt)})
        if COMPETITION.search(title) and not STATE_AID.search(title):
            o.not_included.append({"ref": ref, "title": title, "date": date, "url": url,
                                   "reason": "competition (antitrust/merger) item - belongs to the competition report"})
            return
        if not (STATE_AID.search(title) or STATE_AID.search(txt[:500])):
            return   # only the policy tag; nothing about State aid in the text
        if from_mex and (norm(title) in seen_titles or (cases and set(cases) <= seen_sa)):
            return   # the same news also has its own press release
        n_sa += 1
        if POLICY.search(title) and not DECISION.search(title):
            o.other.append({"source": "COM", "kind": "Policy", "title": title, "title_en": title, "note": "",
                            "date": date, "url": url, "ref": ref})
            print(f"  other     {ref:<22} {'Policy':<40} {title[:70]}")
            return
        if from_mex and not NOT_ROUTINE.search(title + "\n" + txt[:1500]):
            what = re.sub(r"^Commission (approves|clears|authori[sz]es)\s+", "", title).strip().rstrip(".")
            o.routine.append({"source": "COM", "ref": ", ".join(cases) or ref, "title": title,
                              "title_en": what[:1].upper() + what[1:], "basis": basis_of(txt),
                              "date": date, "url": url, "press_ref": ref})
            print(f"  routine   {(', '.join(cases) or ref)[:22]:<22} {'':<40} {title[:70]}")
            return
        id_ = "COM_" + slug(ref + ("_" + slug(title)[:24] if from_mex else ""))
        o.entry({"id": id_, "source": "COM", "body": "European Commission", "ref": ", ".join(cases) or ref,
                 "press_ref": ref, "title": title, "document_type": doc_type(title, txt), "date": date,
                 "date_label": "Date of announcement", "url": url,
                 "url_label": f"Daily News {ref}" if from_mex else f"Press release {ref}",
                 "text_language": "EN", "press_only": True}, f"{title}\n\n{txt}")

    for i in ips:
        d = doc(i["refCode"])
        r = d.get("docuLanguageResource") or {}
        pol = {p.get("code") for p in d.get("policiesResource") or []}
        txt = strip_html(r.get("htmlContent"))
        before = o.n_entries + len(o.other) + len(o.routine)
        handle(i["refCode"], i["title"].strip(), i["eventDate"], txt, pol, False)
        if o.n_entries + len(o.other) + len(o.routine) > before:
            seen_titles.add(norm(i["title"]))
            seen_sa.update(c.replace(" ", "") for c in SA_NO.findall(txt))
    for i in mex:
        h = (doc(i["refCode"]).get("docuLanguageResource") or {}).get("htmlContent") or ""
        parts = re.split(r"<p>\s*<strong>\s*<u>((?:(?!<p\b|</p>).)*?)</u>\s*</strong>\s*</p>", h, flags=re.S)
        for t, b in zip(parts[1::2], parts[2::2]):
            handle(i["refCode"], strip_html(t), i["eventDate"], strip_html(b), set(), True)
    return {"ok": True, "documents": len(items), "press_releases": len(ips), "daily_news": len(mex),
            "state_aid_items": n_sa}


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("workdir", help="work directory (normally the one fetch_cases.py wrote)")
    ap.add_argument("--from", dest="d0")
    ap.add_argument("--to", dest="d1")
    a = ap.parse_args()
    d0, d1 = a.d0, a.d1
    meta_path = os.path.join(a.workdir, "cases.json")
    if not (d0 and d1) and os.path.exists(meta_path):
        meta = json.load(open(meta_path, encoding="utf-8"))
        d0, d1 = d0 or meta["period_from"], d1 or meta["period_to"]
    if not (d0 and d1):
        sys.exit("No period: run fetch_cases.py first or pass --from and --to.")
    os.makedirs(a.workdir, exist_ok=True)
    o = Out(a.workdir, d0, d1)
    try:
        cov = commission(o)
    except Exception as ex:  # report it; the EU part of the report can still be built
        print(f"  ! Commission failed: {ex}", file=sys.stderr)
        cov = {"ok": False, "error": str(ex)[:200]}
    o.save(cov)


if __name__ == "__main__":
    main()
