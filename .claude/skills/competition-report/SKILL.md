---
name: competition-report
description: Produce the competition report (by default the last two weeks; any period or custom scope on request) - a PDF with one entry per competition ruling, decision or opinion from (1) the Court of Justice and General Court (closed cases) and Advocate General opinions (Articles 101, 102, 106 TFEU, merger control; State aid excluded), (2) the European Commission (antitrust, cartel, merger and DMA decisions and steps, from its press releases), (3) Konkurransetilsynet (Norway) and (4) Samkeppniseftirlitið, the Competition Appeals Committee and courts (Iceland), plus tables of routine merger clearances and other developments (mergers under review, advocacy, studies). By default European Commission merger decisions are left out. Use whenever the user asks for the competition report, the antitrust / cartel / abuse of dominance / merger report, or the competition rulings, decisions or AG opinions of the EU courts, the Commission, Norway or Iceland for any period.
---

# Competition report

This skill is the twin of the State aid case law report, for the rest of competition law:
agreements and concerted practices (Article 101 TFEU / Article 53 EEA and the national
equivalents), abuse of a dominant position (Article 102 TFEU / Article 54 EEA), merger control,
public undertakings (Article 106 TFEU) and the Digital Markets Act. It covers four sources:

| Section of the report | Source | Script |
|---|---|---|
| EU – Court of Justice, General Court, Advocate General opinions | InfoCuria | `fetch_cases.py` |
| European Commission | press corner: press releases (IP) and Daily News (MEX) | `fetch_authorities.py` |
| Norway – Konkurransetilsynet | decisions feed and news feed of konkurransetilsynet.no | `fetch_authorities.py` |
| Iceland – Samkeppniseftirlitið, Competition Appeals Committee, courts | samkeppni.is (WordPress API, decision PDFs) | `fetch_authorities.py` |

**Not covered** (you say so in the chat when you deliver the report; the PDF does not): Konkurranseklagenemnda (the
Norwegian Competition Appeals Board) - its website sits behind bot protection; never try to get
round it. Norwegian court rulings - Lovdata is not used. Do not add either source.

The scripts do the mechanical work; **you** do the legal reading, the deciding and the writing.

## What goes in, and how

**Default version: without European Commission merger decisions.** Every Commission merger
item is left out - conditional, Phase II and prohibition decisions, routine clearances and
mergers under review - and page 1 says "This version does not cover European Commission merger
decisions." EU court rulings and AG opinions in merger cases stay in, and so do all Norwegian
and Icelandic merger items. To get Commission mergers back, pass `--with-commission-mergers`
to both `fetch_authorities.py` and `build_report.py`.

| Kind of item | Treatment |
|---|---|
| EU court rulings (closed cases) and AG opinions, including merger cases | full entry |
| Commission: cartel and antitrust decisions (fines, commitments), closures of investigations, statements of objections, openings of formal proceedings, opinions on agreements (e.g. Article 210a CMO), DMA decisions | full entry, marked ‡ (based on the press release - the decision text is published much later or never) |
| Dawn raids / unannounced inspections announced by any of the three authorities | full entry, `document_type` "Dawn raid – investigation opened", **no ‡** (`press_only: false` - no decision is to come), `date_label` "Date of announcement"; the summary must say that the raid is not a finding of infringement (model: `reference/example_dawn_raid_entry.json`) |
| Commission merger items (any kind) | left out by default (recorded in `not_included.json`); with `--with-commission-mergers`: Phase II / conditional / prohibited -> full entry ‡, unconditional Phase 1 -> routine table |
| Konkurransetilsynet: decisions (Vedtak V20xx-n, Avgjørelse A20xx-n) | full entry from the decision PDF |
| Konkurransetilsynet: case outcomes announced by press release before the decision is published (fines, closures, merger interventions) | full entry, marked ‡; when the public decision appears later, write a new entry from it in that later report |
| Samkeppniseftirlitið: decisions on infringements, conditional or prohibited mergers, Phase 2 mergers; opinions (álit); Competition Appeals Committee rulings; court rulings | full entry from the PDF |
| Samkeppniseftirlitið: merger cleared in phase 1 without conditions ("lauk málinu án frekari rannsóknar á fyrsta fasa") | one row in the **Routine merger clearances** table (English description required) |
| Mergers still under review (Iceland; case page "Til meðferðar"), comments on draft legislation and other advocacy (høringsuttalelser, umsagnir), market studies, reports and surveys published in the period, Commission competition policy steps (public consultations, new guidelines, block exemption regulations) | one row in the **Other developments** table (`other.json`) |
| State aid, Foreign Subsidies Regulation, Digital Services Act, speeches, old judgments added to an archive, orders in pending EU cases | left out; recorded in `not_included.json` (State aid only as a count), **not printed** |

Iceland publishes a decision for every merger, the Commission and Norway do not; the routine
table keeps the routine Icelandic clearances visible without letting them crowd out the
substantive cases.

## EU courts (fetch_cases.py)

Searches run (InfoCuria > Cases > Advanced search), both with Court = Court of Justice +
General Court, document date in the period, and Subject matter = Competition, **every
sub-heading except State aid**:

| InfoCuria code | Subject matter | "Area" shown in the report |
|---|---|---|
| `CONC.ENTE` | Competition > Agreements, decisions and concerted practices | Article 101 TFEU |
| `CONC.PODO` | Competition > Dominant position | Article 102 TFEU |
| `CONC.MERG` | Competition > Concentrations | Merger control |
| `CONC.EPU` | Competition > Public undertakings | Article 106 TFEU |
| `CONC` | Competition, with no sub-heading | Competition (general heading) |

1. **Rulings**: Case status = Closed cases; Document type = Judgment + Order.
2. **Advocate General opinions**: Document type = Opinion; Case status = any (an opinion is
   nearly always delivered while the case is still pending).

InfoCuria matches subject codes exactly: a case classified only under the heading
"Competition" (`CONC`) is not found by the sub-heading codes (e.g. T-1139/23 Booking
Holdings v Commission, a merger prohibition, is classified only under `CONC`). The script
therefore runs one search per code and merges the results; a case under two codes (e.g. 101
and 102) gets one entry that lists both areas. State aid (`CONC.AIDE`) is left out: it has its
own report (`state-aid-report` skill).

3. **Completeness check (sweep).** The subject classification is not a reliable net: a case
   can be about competition law and still be classified only under another heading
   (procedure, access to documents, non-contractual liability of the Union, staff cases,
   approximation of laws, transport ...) or not be classified yet. (The State aid report once
   missed Kargins v Commission this way: about State aid procedure, not classified as State
   aid.) So the script also lists **every** judgment, order and opinion of the two Courts in
   the period, whatever the subject, downloads each one not already found (State aid
   documents excepted), scores its text for competition-law markers (Articles 101/102 TFEU,
   Regulations 1/2003, 773/2004 and 139/2004, the Damages and ECN+ Directives, the DMA,
   AT./M. case numbers, cartel, dominant position, competition authority ... in English,
   French and German) and writes the documents above the threshold to `candidates/`.
   **You** then decide on each candidate (step 2b).

Tests: 1 July - 30 September 2026: the subject searches return 18 rulings (10 Court of
Justice, 8 General Court) and 2 opinions (C-357/25 Groupama Asigurări, AG Rantos; C-285/25
Lurdos, AG Kokott). 16 - 29 November 2026: the subject searches return 1 ruling (T-240/25
FBSZ Egyesület v Commission); the sweep screens 61 other documents and proposes 3
candidates (C-543/25, C-592/25 Aroma Obst, C-757/25 Fidelidade II).

## Authorities (fetch_authorities.py)

- **Commission**: lists every press corner document of the period (newest first, 100 a page),
  reads each press release (IP) and each Daily News (MEX) item through the press corner's
  public `api/documents` endpoint (the same JSON the website loads; no key needed - never
  extract or use any API key from the site's code), keeps the items tagged with the
  Competition policy or with a competition title (speeches are not read), and sorts them:
  State aid -> counted and skipped; FSR, DSA -> `not_included.json`; merger items ->
  `not_included.json` (default) or, with `--with-commission-mergers`, unconditional Phase 1
  clearances -> `routine.json` and the rest -> `entries/`; unannounced inspections ->
  `entries/` (dawn-raid entry); consultations, guidelines, block exemptions and similar policy
  steps -> `other.json`; the rest -> `entries/` (press-release entries, ‡). A Daily News item
  that also has its own press release is taken once.
- **Konkurransetilsynet**: decisions feed (`/feed/?post_type=decisions`, paged) -> each
  decision page and its PDF -> `entries/` (Norwegian text); consultation responses
  (høringsuttalelser) -> `other.json` ("Advocacy"). News items in the period: dawn raids
  (bevissikring) -> `entries/` (dawn-raid entry); surveys, studies and reports -> `other.json`
  ("Survey / study"); other items that look like case news -> `candidates/` (you decide).
- **Samkeppniseftirlitið**: `wp-json/wp/v2/case` (decisions, opinions, appeal rulings,
  consultation responses, reports) and `wp-json/wp/v2/verdict` (court rulings). The WordPress
  date is the date the case page was created, **not** the decision date: the script reads
  the decision number and date from the first lines of the PDF (appeal rulings: the
  "Reykjavík, <date>" line at the end) and keeps a document if it was decided in the period,
  or published in the period having been decided shortly before (the PDF marks this). Merger
  pages created in the period without a PDF ("Til meðferðar") are mergers under review ->
  `other.json`, with the date the complete notification was received and the phase deadline
  read from the case page; phase-1 clearances -> `routine.json`; consultation responses
  (umsagnir) -> `other.json` ("Advocacy"); reports (skýrslur) -> `other.json` ("Report / study",
  check the publication date in the PDF, not the WordPress date); court rulings that are not
  old archive additions -> `candidates/` (check the date of the ruling).
  The ICA's own news is not read: if you learn of an ICA dawn raid (húsleit), write a
  dawn-raid entry by hand.

`other.json` rows (format: `reference/other_example.json`): `source` (COM, NCA, ICA), `kind`
("Merger under review", "Advocacy", "Survey / study", "Report / study", "Policy"), `title`
(original), `title_en`, `note`, `date`, `url`. The script fills what it can; **you** write
`title_en` (English; Commission rows already are) and `note`: for a merger under review, the
notification date and phase deadline (pre-filled from the case page) plus the sector if
useful; for advocacy, one sentence on the position taken; for a study or survey, the main
findings in one or two sentences; for a policy step, what is proposed or adopted and any
deadline for comments.

Test: 4 November - 4 December 2026 gives, from the authorities (default version): 6
Commission entries (fragrance cartel EUR 471.9m, PPC supplementary SO, Coca-Cola Europacific
Partners opening, NS closure, Tohatsu closure, Bordeaux wine Article 210a opinion; the
AkzoNobel/Axalta conditional clearance and 34 Commission routine clearances are left out),
the SAS/Norwegian dawn raid entry, 3 Norwegian news candidates (2 included: driving-school
cartel fines, used-car investigation closed), 2 Icelandic entries (Appeals Committee 4/2025
Landsvirkjun; Opinion 1/2026 on central securities depositories), 7 Icelandic routine
clearances and 7 other developments (3 Icelandic mergers under review, 3 advocacy items, 1
Norwegian survey). With the 3 EU documents that makes 14 entries. The whole run takes about
3-4 minutes.

## Layout of the PDF

Page 1: title, introduction (counts per source; "State aid is covered by a separate report";
links to the routine table and to Other developments with the kinds of items in it), the line
"This version does not cover European Commission merger decisions." (default version), a
custom scope line if `--note` is given, and a clickable list of all entries by section (EU
Court of Justice, General Court, Advocate General opinions, European Commission, Norway,
Iceland), ending with a "Routine merger clearances" row and an "Other developments" row that
link to the two tables. Then one entry per item; then **Routine merger clearances** (new page);
then **Other developments** (new page), grouped by authority with the columns Type | Item |
Status / content | Date.

**The PDF says nothing about how the report was made.** No coverage box, no document counts,
no completeness-check figures or * markers, no "Checked and not included" list, nothing about
websites that could not be checked. That information is kept in the work folder
(`cases.json`, `completeness.json`, `candidates/`, `not_included.json`, `authorities.json`),
printed on the console by `build_report.py`, and reported **in the chat** (step 5). What the
PDF does keep, because it says something about the information itself: ‡ and its note, the
[FR]/[IS]/[NO] tags and "Summarised by AI from the ... text" notes, "Not yet published on
EUR-Lex ... Full text on InfoCuria", "Decided before the period, published in it",
"Transaction descriptions translated from Icelandic by AI", the AI-translation note under
Other developments, and "Generated on <date>". In these instructions "document" means a
ruling, opinion or decision.

`SKILL_DIR` below means the folder containing this file
(Claude Code: `.claude/skills/competition-report`; claude.ai: `/mnt/skills/user/competition-report`
or wherever the skill is mounted - check with `ls`).

## Hard rules

1. **Only competition law goes in - and all of it.** A document belongs in the report when the
   Court (or the authority) actually applies or interprets competition law: Articles 101, 102 or
   106 TFEU (or 53/54 EEA, or a national competition act applied in parallel), merger control,
   Regulation 1/2003 / 773/2004 procedure, the Damages Directive, the ECN+ Directive or the DMA
   (the full test is in step 2b). Include every such ruling and opinion, even if it is short,
   procedural (costs orders "DEP", removals from the register, interveners' orders), only
   available in French or another language, or looks marginal; and every authority entry the
   script puts in `entries/` (you may move one to the routine table or to `not_included.json`
   only for a reason in the "What goes in" table, and you say so).
   **InfoCuria's subject classification is not proof.** A document the subject search returns
   can be misfiled: C-394/24 *Commission v Italy* (3 December 2026), a Late Payment Directive
   infringement case, is filed under Article 101. `fetch_cases.py` puts a search result whose
   text has no competition markers in `candidates/` instead of `entries/`, but check every
   document the same way: if competition law is not actually at issue, **exclude it** (move it
   to `candidates/` with an `exclusion_reason` such as "No competition-law issue: Late Payment
   Directive infringement case, filed under Article 101 in InfoCuria") and tell the user in the
   chat. **Never invent a competition angle** to justify keeping a document: no "the competition
   relevance is indirect", no "mirrors competition law", no "Competition" keyword the text does
   not support. The build refuses an EU entry whose legal basis cites no competition provision,
   and summaries with that kind of stretching.
2. **The report is written entirely in English.** The source text may be French, Finnish,
   Portuguese, etc. - read it in that language and write the entry in English. Translate
   InfoCuria case names that contain French (e.g. "Groupama Asigurări (Échange d’informations
   sur les prix)" -> "Groupama Asigurări (Exchange of price information)"). Party names and the
   original name of a national court stay as they are (add the English translation of a
   court's name in brackets as the Court itself does).
3. **Say when you translated.** Norwegian (`NO`) and Icelandic (`IS`) texts are flagged the
   same way as French ones: "Summarised by AI from the Norwegian text ...". `text_language` records the language of the text the entry is
   written from (the script takes English whenever InfoCuria has it). When it is not `EN`,
   the PDF flags the entry automatically: an amber language tag such as **[FR]** next to the
   document type in the page-1 list, with the legend "Entries marked [FR] (French) were
   summarised by AI from the original-language text, because no English version was available
   on <date>. They are not official translations.", and an amber note in the entry:
   "Summarised by AI from the French text – no English version was available on <date>. Not an
   official translation." Never change
   `text_language` to hide this. In addition, whenever you quote words from a non-English text,
   put "(our translation)" after the quotation; and when a party, court or case name is
   translated, give the original too. If you rebuild a report later, rerun the fetch first:
   if an English version has appeared since, update `text_language` and `text_file` and check
   the entry against the English text.
4. **Never name Claude in the report.** Nothing in the PDF or in the entry fields may say that
   Claude did something; where the report has to say that a text was summarised, translated
   or screened automatically, it says "AI" (e.g. "summarised by AI", "AI translation").
5. **Write for the reader, not about the search.** Entry text must not mention database
   classification or how a document was found (e.g. "InfoCuria classifies this under Article
   101", "found by the completeness check"); explain instead why the case matters for
   competition law. The build refuses entries that mention InfoCuria or a classification. If you
   cannot explain the competition relevance without stretching, the document does not belong in
   the report: exclude it under rule 1 - do not rephrase it.
6. **Read the full text of each ruling and each opinion before writing its entry.** Do not
   summarise from the keyword line, the operative part or (for an opinion) the proposed answer
   alone. Judgments in Commission antitrust and merger cases are long (200k+ characters):
   read the whole text all the same, in parts. Do not invent facts, case numbers, fines or
   articles; everything must come from the text (or the pre-filled InfoCuria metadata). If you
   cite a case mentioned in the ruling, take its number from the ruling.
7. **Press-release entries are marked ‡ and say so.** `press_only: true` makes the PDF print
   the ‡ and the note "Based on the press release: the decision had not been published on the
   date of this report". Write such an entry only from the press release; do not present
   it as the decision's reasoning, and do not guess fines, articles or case numbers the
   release does not give.
8. **Authority dates.** `date` is the date of the decision (Iceland: from the PDF; Norway:
   check the date of the decision in the text - `date_check` reminds you; press-release entries:
   the date of the announcement). `published` is the publication date where it differs. Do not
   replace the decision date with the publication date.
9. Do not change the pre-filled metadata fields (`court`, `case`, `document_type`, `date`,
   `ecli`, `celex`, `case_status`, `advocate_general`, `text_language`, URLs) unless the full
   text shows they are wrong. `subject_areas` ("Area") is pre-filled from InfoCuria's subject
   code: correct it to the area the ruling actually applies (e.g. a case filed under Article 101
   that is about abuse of dominance becomes "Abuse of a dominant position (Article 102 TFEU)");
   never keep an Area the legal basis does not support. For opinions check two of them against the first lines of the
   text: the InfoCuria metadata may list only the lead case of joined cases, and
   `advocate_general` is read from the text by a pattern and must hold the AG's surname as
   printed (e.g. "Kokott", "Rantos", "Ćapeta").

## Steps

### 1. Period and scope
- **Default (no dates given): the last two full weeks**, i.e. the two Monday-Sunday weeks
  before the current week (the script's default, `--weeks 2`). On Wednesday 2 December 2026
  that is 16 - 29 November 2026.
- User gives dates -> `--from` / `--to` (inclusive). "Last week" -> `--last-week`;
  "last N weeks" -> `--weeks N`; "this month", "Q3" etc. -> the matching dates.
- Any other custom instruction: see **Custom requests** below.
- Tell the user the period and, if it is not the default, the scope you are using.

### Custom requests
The user's instructions always win over the defaults in this file. Map them to options where
one exists, and otherwise follow them when writing the entries or the report:

| The user asks for ... | Do |
|---|---|
| another period | `--from YYYY-MM-DD --to YYYY-MM-DD`, `--weeks N` or `--last-week` |
| Commission merger decisions included | `--with-commission-mergers` on both `fetch_authorities.py` and `build_report.py` (Commission merger entries ‡ and Commission rows in the routine table come back; the "does not cover" line disappears) |
| EU courts only (the original report) | run only `fetch_cases.py`; the PDF then has the EU sections only |
| authorities only, or some of them (e.g. "only Norway and Iceland", "only the Commission") | do not run `fetch_cases.py`; `fetch_authorities.py work/X --from ... --to ... --sources NCA,ICA` |
| no routine clearances table | build normally after emptying `routine.json` (`[]`) and say so in the scope note |
| no Other developments table | empty `other.json` (`[]`) |
| one court only | `--courts CJ` or `--courts GC` |
| only some areas (e.g. only mergers, only cartels) | `--areas CONC.MERG` / `--areas CONC.ENTE,CONC` (codes in the table above; the sweep still runs, keep only candidates in that area) |
| no AG opinions | `--no-opinions` |
| also rulings in pending cases (interim measures, interventions, partial judgments) | `--include-pending` |
| leave out a kind of document (e.g. costs orders) | run normally, then delete those entry files and say so in the scope note |
| a specific case added (e.g. one outside the period, or one the user knows of) | fetch it with a run whose `--from`/`--to` covers its date into a separate folder and copy its entry and text in, or write the entry by hand with the same fields |
| a different length or emphasis of summaries, extra field content, a "prepared for" line | follow it; `build_report.py --prepared-for "..."` |
| a language other than English | follow it, and build with `--draft` (the English check would otherwise refuse) |

Whenever the scope differs from the default, pass a one-line scope note so the reader knows,
e.g. `--note "Court of Justice only, mergers only, at the request of the merger unit."`
(to `fetch_cases.py`, which stores it, or to `build_report.py`, which overrides it). The note
is printed as one line under the introduction on page 1. Do not use it for the default scope.

### 2. Fetch
```bash
python3 SKILL_DIR/scripts/fetch_cases.py --out work/YYYY-MM-DD_YYYY-MM-DD   # default: last two full weeks
python3 SKILL_DIR/scripts/fetch_cases.py --from YYYY-MM-DD --to YYYY-MM-DD --out work/YYYY-MM-DD_YYYY-MM-DD
python3 SKILL_DIR/scripts/fetch_authorities.py work/YYYY-MM-DD_YYYY-MM-DD   # same folder; reads the period from cases.json
                                             # add --with-commission-mergers for the version with Commission mergers
```
Always use a fresh work folder per report (both scripts keep what an earlier run in the same
folder wrote). `fetch_authorities.py --sources COM,NCA,ICA` limits the authorities;
`--from/--to` give the period when `fetch_cases.py` was not run.
(Standard library only. It queries `infocuriaws.curia.europa.eu` and, optionally,
`publications.europa.eu` to see whether each ruling is already on EUR-Lex. It runs 10
searches, one per subject code and document type, then the completeness sweep, with short
pauses; InfoCuria's firewall sometimes answers a burst of requests with 403, which the script
retries with back-off. Two weeks take about 2 minutes, a quarter about 10 - run it with a
long timeout.)

It prints the number of cases per subject code, one line per document, and writes:
- `cases.json` - metadata and the order of entries (rulings first, then opinions)
- `entries/<id>.json` - one file per document, metadata (including `subject_areas`)
  pre-filled, analytical fields empty
- `text/<id>.txt` - full text (English if it exists, otherwise French or another language;
  on the day of delivery an opinion is often only available in the AG's language, French and
  the language of the case)
- `candidates/<id>.json` - entry skeletons for the documents the sweep flagged, with
  `found_by: "completeness check"`, the score and the marker hits with an example sentence
  each; their texts are in `text/` too
- `completeness.json` - every screened document with its score and markers (also the ones
  below the threshold)

Tell the user how many rulings and how many opinions were found. If both are 0, still build
the report (it states that nothing was delivered). If the request keeps failing with a
network/403 error, wait a minute and rerun (entries already written are kept); if it still
fails, stop and tell the user that the environment must allow `infocuriaws.curia.europa.eu`
(and ideally `publications.europa.eu`).

`fetch_authorities.py` prints one line per item and writes, into the same folder
(`other.json` too):
`entries/COM_*.json`, `entries/NCA_*.json`, `entries/ICA_*.json` (skeletons with `source`,
`body`, `ref`, `title` in the original language, `document_type`, `date`, `url`, `pdf_url`,
`text_language`, `press_only`), `candidates/` (NCA news, ICA court rulings),
`routine.json`, `other.json`, `not_included.json`, `authorities.json` (what was checked, for the chat),
`text/` and `pdf/`. It also needs `ec.europa.eu`, `konkurransetilsynet.no` and
`www.samkeppni.is`. If one source cannot be reached the others still run and `build_report.py` prints
"NOT CHECKED" for it; tell the user (the PDF does not say it). Decision PDFs are
converted with `pdftotext` (or `pypdf`); if neither is available, read the PDF in `pdf/`.

### 2b. Decide on the candidates
`candidates/` holds two kinds of documents: those the completeness check flagged (`found_by`
"completeness check") and those the subject search returned but whose text has no competition
markers (`found_by` "subject search - no competition markers in the text"; InfoCuria may have
misfiled them). Decide on both the same way. The sweep over-includes on purpose; most candidates are false alarms ("dominant position" of
a majority shareholder, "concentration" of capital, a sector regulator, a passing reference
to Article 101 case law). For **each** file in `candidates/`, look at the marker examples,
then read the document (at least the keyword line, the subject of the dispute, the questions
or pleas and the operative part; the whole text if it is relevant) and decide:

- **Include** when EU (or EEA) competition law is a real issue in the case, i.e. the Court
  interprets or applies it, even if the case is classified elsewhere. Typical examples:
  Articles 101, 102 or 106 TFEU or their national equivalents applied in parallel; merger
  control; Regulation 1/2003 or 773/2004 procedure (inspections, requests for information,
  access to file, Hearing Officer, commitments, limitation, fines); access to documents in
  competition files (Regulation 1049/2001 + antitrust/merger files); damages actions for
  competition infringements (Damages Directive, follow-on claims); actions against the Union
  for damages caused by a competition investigation or decision; national competition
  authorities and their independence (ECN+ Directive); the Digital Markets Act; staff or
  procedural cases that turn on a competition procedure (the competition counterpart of
  Kargins).
- **Exclude** when competition law is only mentioned in passing, as background, by analogy,
  or in another sense of the words; and State aid cases (they belong to the State aid report).
  Foreign Subsidies Regulation cases: exclude by default, but mention them to the user.
- When in doubt, include it and say why in the entry.

To include a candidate, move its file from `candidates/` to `entries/` (keep `found_by`; you
may delete `sweep_score` and `sweep_markers`) and write it like any other entry; it gets the
"Area" *Not classified under Competition in InfoCuria* - replace that with the real area(s)
from the table above (e.g. "Agreements, decisions and concerted practices (Article 101 TFEU)")
and keep `found_by`, so the report marks the entry as added by the check. Also glance down
`completeness.json` for documents just below the threshold whose markers look substantive,
and treat any that are relevant the same way (copy the skeleton from a candidate file, or
write one by hand).

If the Caselaw Search Assistant connector (`search` tool) is available, run one more
cross-check: search it for competition judgments, orders and opinions of the period (e.g.
"Article 101 TFEU judgment <month year>", "abuse of dominant position <month year>",
"merger control General Court <month year>") and compare with what you have.

Tell the user, in the chat, which candidates you included and which you excluded, with a few
words on why for each.

**Excluded candidates stay in `candidates/`** with a short English `exclusion_reason`
(e.g. "State aid - belongs in the State aid report"); give each an English `case_name` too
(translate French InfoCuria names). They are not printed in the PDF, but the build refuses
while a candidate has neither been moved nor given a reason, and you report them in the chat.
An entry added by the completeness check keeps `found_by` in its file (for the record); the PDF
does not mark it.

### 2c. Authorities: candidates, routine table, other developments, not included
1. **`candidates/` from the authorities.** For each NCA news item: read the text. Include it
   (move it to `entries/`, delete `found_by` and `exclusion_reason`, give it a short `ref`
   such as "Driving schools, Kristiansund" or the case number if the release gives one, and
   a `document_type` such as "Infringement decision – fines", "Investigation closed",
   "Merger – intervention") when it announces a case outcome or a formal step (fine, closure,
   prohibition, conditions, commitments, statement of objections). A dawn raid the script
   missed also becomes an entry (see the dawn-raid row above). A survey, study, report or
   consultation response goes to `other.json` (add a row, delete the candidate file). Exclude
   anything else (events, general news) with an `exclusion_reason` and an English `title_en`.
   If the same case also has a decision document in `entries/` in this period, exclude the
   news item ("covered by the decision entry"). For each ICA court ruling: find the date of
   the ruling in the text; include it only if that date is in the period (or it was published
   in the period and is recent), otherwise exclude it ("ruling of <date>, added to the archive").
2. **Check the automatic sorting.** Glance at every entry the script created and every row
   of `routine.json` and `other.json`. Move an Icelandic merger from the routine table to a
   full entry if the text shows conditions, a Phase 2 investigation, a prohibition or a novel
   point (write a skeleton by copying the fields of a neighbouring entry), and the other way
   round for an entry that is a plain unconditional clearance. Move a Commission entry to
   `not_included.json` if it is not about competition law (the keyword filter can catch e.g. a
   "competitiveness" item), and **check that no Commission merger item is left in `entries/`**
   (default version) - move any to `not_included.json`.
3. **`routine.json`**: every Icelandic row needs `title_en`, a short English description of
   the transaction from the PDF's summary box, e.g. "Acquisition of Phoenix Seafood ehf. by
   Eðalfang ehf." (keep company names as they are, translate the rest; add the sector or a
   vertical link in brackets where the decision mentions it). Read the first page of each
   Icelandic decision to confirm it was cleared in phase 1 without conditions.
4. **`other.json`**: write `title_en` and `note` for every row (see "Authorities" above), in
   English, from the case page or the full text. Check that each row belongs to the period
   (studies and reports: the publication date). Leave out Commission mergers under review.
5. **`not_included.json`**: every Norwegian and Icelandic item needs `title_en`; check that
   the `reason` is right. Add anything else you saw and left out. It is not printed.

Tell the user, in the chat, what you moved and why.

### 3. Write each entry
For every file in `entries/`, read the whole matching `text/` file, then fill in these
fields in the JSON (keep it valid JSON - edit with a small Python snippet or the Edit tool):

| Field | What to write |
|---|---|
| `case_name` | Short English case name (translate any French in the InfoCuria name). |
| `proceeding` | Type of proceeding and outcome in one line, e.g. "Reference for a preliminary ruling (Article 267 TFEU)", "Appeal against the judgment of the General Court of 14 September 2022, Google and Alphabet v Commission (Google Android) (T-604/18, EU:T:2022:541) - appeal dismissed", "Action for annulment (Article 263 TFEU) - action dismissed", "Action for annulment and for reduction of the fine (Articles 263 and 261 TFEU) - fine reduced", "Taxation of costs (Article 170 of the Rules of Procedure of the General Court) - recoverable costs fixed at EUR ...". |
| `referring_court_or_parties` | Preliminary rulings: "Referring court: <name> (<English name>, <country>). Parties to the main proceedings: A v B." Direct actions/appeals: "Applicant: ... Defendant: ... (supported by ...)" / "Appellant: ... Other party: ...". |
| `legal_basis` | The provisions the ruling interprets or applies: Treaty articles, regulations (Regulation 1/2003, EUMR 139/2004, block exemption regulations, Regulation 2019/1150, DMA etc., with number and short name), directives (e.g. Damages Directive 2014/104, ECN+ Directive 2019/1), guidelines and notices (with points), the contested Commission decision and case number (AT.xxxxx, M.xxxxx), and national provisions where central. Semicolon-separated. |
| `keywords` | JSON list of 6-14 English keywords, starting with "Competition", mixing the Court's own keyword line (translated) and the concepts that matter for competition practice (e.g. restriction by object, single and continuous infringement, parental liability, fines guidelines, as-efficient-competitor test, self-preferencing, SIEC, Article 22 referral, private enforcement, rights of defence). |
| `summary` | **Short**: about 100-200 words (procedural orders 60-130), two paragraphs separated by a blank line. Paragraph 1: the conduct or transaction, the decision or national proceedings, and the question or claim (mention the fine where relevant). Paragraph 2: what the Court held and why, then one closing sentence starting "Key takeaway:" with the point that matters for competition practice (weight the summary towards competition law; for EEA relevance you may mention the EEA equivalent, e.g. Article 53 or 54 EEA, where natural). Plain prose, no bullet points, no markdown. |

Look at `SKILL_DIR/reference/example_entries.json` for the expected style and length (it
contains a preliminary ruling, a costs order in a merger case and one opinion), and at
`SKILL_DIR/reference/example_authority_entries.json` for a Commission press-release entry,
a Norwegian press-release entry and an Icelandic appeal ruling,
`SKILL_DIR/reference/example_dawn_raid_entry.json` for a dawn raid, and
`SKILL_DIR/reference/other_example.json` for the Other developments rows.

**Advocate General opinions** get the same fields, the same length and the same care, adapted
as follows:

| Field | What to write for an opinion |
|---|---|
| `proceeding` | Type of proceeding, then "Opinion of Advocate General <name>", then the AG's proposal where it is an appeal or direct action, e.g. "Appeal against the judgment of the General Court of ... (T-.../.., EU:T:....:...) – Opinion of Advocate General Kokott – proposes that the appeal be dismissed", "Reference for a preliminary ruling (Article 267 TFEU) – Opinion of Advocate General Rantos". |
| `referring_court_or_parties` | As for rulings. |
| `legal_basis` | As for rulings. |
| `keywords` | As for rulings, starting with "Competition" and including "Advocate General opinion". |
| `summary` | Paragraph 1: the conduct or transaction, the facts and the question or claim. Paragraph 2: what the Advocate General proposes and why (his or her reasoning on the competition points), then the closing "Key takeaway:" sentence. Make clear that this is a proposal to the Court, not the Court's ruling, and that the case is still pending where that is so. |
| `advocate_general` | Pre-filled; check it (Hard rule 6). |

**Authority entries** (`source` COM, NCA or ICA) use these fields:

| Field | What to write |
|---|---|
| `case_name` | Short English name: "Fragrances cartel (Firmenich, Givaudan, IFF)", "AkzoNobel / Axalta", "Landsvirkjun v Icelandic Competition Authority". Translate Icelandic and Norwegian titles; keep company names. |
| `ref` | Case number where there is one: AT.xxxxx / M.xxxxx / DMA.xxxxx (the script takes it from the text; check it), V2026-n, "Decision 38/2026", "Case 4/2025"; otherwise the press release number or a short label. |
| `document_type` | e.g. "Cartel decision – fines (settlement)", "Merger decision – conditional clearance (Phase I)", "Supplementary Statement of Objections", "Opening of formal proceedings", "Closure of preliminary investigation", "Infringement decision – fines", "Ruling", "Opinion". |
| `subject_areas` | List: "Agreements, decisions and concerted practices (Article 101 TFEU)", "Abuse of a dominant position (Article 102 TFEU)", "Merger control", "Digital Markets Act"; for Norway and Iceland name the national provision and its EEA counterpart, e.g. "Restrictive agreements (Section 10 Competition Act / Article 53 EEA)", "Abuse of a dominant position (Article 11 Competition Act / Article 54 EEA)". |
| `proceeding` | Type and outcome in one line, e.g. "Merger control (EU Merger Regulation) – cleared in Phase I subject to commitments", "Administrative appeal against decision No 29/2025 – decision annulled and case remitted". |
| `referring_court_or_parties` | The undertakings concerned (with the fine per undertaking where given), notifying parties, appellant and respondent, complainant. |
| `legal_basis` | As for rulings: Treaty and EEA articles, Regulation 1/2003, EUMR, guidelines and notices, national provisions (Norwegian Competition Act sections, Icelandic Competition Act No 44/2005 articles). |
| `keywords` | 6-14, starting with "Competition". |
| `summary` | Same length and shape as for rulings: paragraph 1 the conduct or transaction and the procedure, paragraph 2 the outcome and the reasons, then "Key takeaway:". For ‡ entries, write only what the release says (it is fine to say "according to the press release"). |

Read the whole text: for decisions the PDF in `text/`, for ‡ entries the press release in
`text/` (it is short). Iceland and Norway: summarise from the Icelandic or Norwegian text
(the PDF flags this automatically).

If there are more than about 6 documents and you can run subagents (Claude Code `Agent`
tool), give each subagent a few entry files with these instructions and have it write the
files directly; then review every entry yourself for consistency. Long Commission-decision
judgments (Google, Booking, Intel-type cases) are best given one per subagent.

### 4. Build the PDF
```bash
python3 SKILL_DIR/scripts/build_report.py work/YYYY-MM-DD_YYYY-MM-DD
python3 SKILL_DIR/scripts/build_report.py work/YYYY-MM-DD_YYYY-MM-DD --with-commission-mergers   # version with Commission mergers
```
(installs `reportlab` with pip if missing). It writes `work/.../Competition_report_<from>_<to>.pdf`
(the same name for both versions). If `authorities.json` is absent (only `fetch_cases.py` was
run), the report covers the EU courts only.

The script refuses to build (fix and rerun) while:
- an entry field is empty, or entry text looks non-English or mentions InfoCuria / database
  classification;
- an Icelandic routine row has no English `title_en`;
- an `other.json` row has no `title_en` or no `note` (or looks non-English);
- a candidate is undecided (neither moved to `entries/` nor given an `exclusion_reason`), or an
  excluded Norwegian or Icelandic candidate or `not_included` item has no `title_en`, or a
  `not_included` item has no reason.
By default it drops any Commission merger entry or Commission routine row that is still in the
folder and prints what it dropped. After the PDF it prints, for the chat, what was checked and
left out (the work-folder summary).

The first page lists every entry; a click anywhere on a row jumps to that entry, and each
entry ends with a "Back to the list of cases" link. Entries written from a non-English text carry the amber
language tag and translation note (Hard rule 3).

Check the result: the number of entries equals the number of rulings plus opinions found in
step 2, plus the authority entries, plus the candidates you included (minus Commission merger
items in the default version); render pages 1-2 and the last pages with
`pdftoppm -r 60 -png -f 1 -l 2 file.pdf /tmp/p` and look at them.

### 5. Deliver
- **Claude Code (repository checkout):** copy the PDF to `reports/`, commit
  (`Add competition case law report <from> - <to>`) and push to the current branch, then give
  the user the path. Do not commit `work/`.
- **claude.ai:** copy the PDF to `/mnt/user-data/outputs/` and share it.
Finish **in the chat** (none of this is in the PDF) with:
1. a short list of the entries (reference, name, one line each), grouped by source, and the
   number of routine clearances and other developments;
2. the outcome of the EU completeness check (documents screened, candidates included and
   excluded, with the reason);
3. the authority candidates included and excluded, with the reason, and the main items in
   `not_included.json` (State aid only as a count; Commission merger items left out);
4. anything that could not be checked: Konkurranseklagenemnda (the Norwegian Competition
   Appeals Board - its website blocks automated access) and Norwegian court rulings are never
   covered; say so, plus any source the script reported as not reachable.

## Notes
- Same-day rulings: the full text is sometimes published a little later than the metadata;
  if a text file is missing, retry later or tell the user which entry lacks a text.
- Costs orders (case numbers ending "DEP") are frequent after big antitrust and merger
  litigation (e.g. the Illumina/Grail and airfreight cartel series); each gets its own short
  entry stating the amount claimed, the amount fixed and the reason for the reduction.
- Short orders removing a case from the register are still rulings in the search and get an
  entry (say briefly why the case was removed and any wider significance).
- Opinions in the same case as a ruling in the same period (rare) get their own entry.
- The opinion search includes opinions in closed cases too; there is no case-status filter
  on opinions.
- A case also classified under State aid is in both reports; that is expected.
- EUR-Lex links use the CELEX number. If `on_eurlex` is false the PDF adds a note and an
  InfoCuria link, since very recent or unpublished orders may not be on EUR-Lex yet.
