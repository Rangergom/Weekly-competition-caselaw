---
name: state-aid-report
description: Produce the weekly (or any period, or custom scope) State aid report - a PDF with one entry per Court of Justice / General Court judgment or order in closed State aid cases and per Advocate General opinion in a State aid case (including cases InfoCuria does not classify under State aid, found by a completeness check), and one entry per significant European Commission State aid decision (in-depth investigations, negative and recovery decisions, no-aid findings, major approvals), plus tables of routine Commission approvals and other developments (consultations, frameworks, evaluations). Each entry gives the court or authority, case number and date, type of proceeding, parties or Member State and beneficiary, legal basis, keywords, a short summary weighted towards State aid and a link. Use whenever the user asks for the state aid report, or for the State aid rulings, AG opinions or Commission State aid decisions of last week or of a period.
---

# State aid case law report

This skill reproduces the manual InfoCuria search the State aid unit runs, adds the Advocate
General opinions delivered in State aid cases and the European Commission's State aid
decisions, and turns every document found into a report entry, then renders the PDF. Three
scripts do the mechanical work; **you** do the legal reading and writing.

## EU courts (fetch_cases.py)

Searches run (InfoCuria > Cases > Advanced search), both with Court = Court of Justice +
General Court, Subject matter = Competition > State aid, document date in the period:
1. **Rulings**: Case status = Closed cases; Document type = Judgment + Order. Test: 1 July -
   30 September 2026 returns 12 rulings.
2. **Advocate General opinions**: Document type = Opinion; Case status = any (an opinion is
   nearly always delivered while the case is still pending). Test: 16 - 22 November 2026
   returns 1 opinion (C-890/24 P, European Food, AG Rantos).

3. **Completeness check (sweep).** InfoCuria's subject classification is not a reliable net:
   a State aid case can be classified only under another heading (procedure, access to
   documents, non-contractual liability, taxation, public procurement, agriculture ...) or
   not classified yet. The script therefore lists **every** judgment, order and opinion of
   the two Courts in the period, whatever the subject, downloads the text of each one the
   searches above did not return, and scores it for State aid markers (Articles 107/108 TFEU
   and 87/88 EC, Articles 61/62 EEA, Regulations 2015/1589 and 659/1999, GBER, de minimis,
   SGEI / Altmark, SA. numbers, "State aid" / "aide d'État" / "staatliche Beihilfe", selective
   advantage, recovery, formal investigation procedure, Protocol 3 SCA / ESA ...). Documents
   scoring 6 or more are written to `candidates/` for you to decide on (step 2b); all scores
   are in `completeness.json`. Test: 9 - 15 November 2026: the searches return nothing, the
   check screens 47 documents and flags 1, the Opinion of AG Ćapeta in C-362/25 P Kargins v
   Commission (an action for damages about the Commission's observations to a national court
   under Article 29(2) of Regulation 2015/1589, not classified under State aid).

## European Commission (fetch_commission.py)

The script reads the Commission press corner (press releases `IP` and the Daily News `MEX`)
for the period and keeps every State aid item. It sorts them; you check the sorting (step 2c):

| Kind of item | Goes to | Test 30 Nov - 6 Dec 2026 |
|---|---|---|
| Any decision with its own press release (the Commission issues one for significant cases); and any Daily News item that opens or extends an in-depth investigation, orders recovery, finds aid incompatible, finds that a measure is not aid, follows a complaint, concerns rescue or restructuring aid or an IPCEI, or refers a Member State to the Court | a full **entry** in the "European Commission" section, marked ‡ while it rests on the press release | 4: Finnish CISAF tax credit (SA.122579), Dutch Invest-NL scale-ups (SA.119006), airBaltic rescue aid and earlier loan (SA.123270, SA.125281), DE/LU/AT eSAF auction (SA.124104) |
| Other approvals announced only in the Daily News | one row in the **Routine approvals** table (case, measure, legal basis / framework, date) | 2: Italian floating LNG terminals (SA.117328), Dutch renewable hydrogen (SA.118585) |
| Policy steps: consultations, new, amended or prolonged frameworks and guidelines, evaluations | one row in **Other developments** (type, item, status / content, date) | 1: evaluation of the Broadcasting Communication |
| Competition (antitrust, merger) items that only carry a State aid tag | `not_included.json` - they belong to the competition report | - |

Commission decisions are published in the State aid register weeks after the press release.
The Caselaw Search Assistant (CSA search) holds decisions not to raise objections (and other
Commission decisions) once published: if it has the decision of an entry, write the entry from
the decision instead of the press release (step 2c). Mergers, antitrust and the Foreign
Subsidies Regulation are not covered (the competition report covers the first two).

## Layout of the PDF

Page 1: title, period, introduction (counts, with links to the two tables), a scope line if
`--note` is given, and a clickable list of all cases by section (Court of Justice, General
Court, Advocate General opinions, European Commission - or one "Court of Justice and General
Court: nothing in the period" row), ending with a "Routine approvals" row and an "Other
developments" row that link to the tables. A click on a row jumps to the entry, and every
entry ends with "↑ Back to the list of cases". Then one entry per document: rulings first
(Court of Justice, then General Court), then "Advocate General opinions", then "European
Commission"; then **Routine approvals** (new page); then **Other developments** (new page). An
entry is kept on one page; a very long entry starts where it is and splits. Without
`commission.json` (fetch_commission.py not run) the report covers the EU courts only, as before.

**The PDF says nothing about how the report was made.** No completeness-check figures, no
marker on entries the check added, no list of excluded candidates. That information stays in
the work folder (`cases.json`, `completeness.json`, `candidates/`), is printed on the console
by `build_report.py` ("For the chat ...") and is reported **in the chat** (step 5); the same
goes for `commission.json` and `not_included.json`. What the PDF does keep, because it says
something about the information itself: ‡ and its note ("Based on the press release: the
decision had not been published on the date of this report"), the [FR] (etc.) tags and
"Summarised by AI from the ... text" notes, "Not yet published on EUR-Lex ... Full text on
InfoCuria", and "Generated on <date>". In these instructions "document" means a ruling or an
opinion.

`SKILL_DIR` below means the folder containing this file
(Claude Code: `.claude/skills/state-aid-report`; claude.ai: `/mnt/skills/user/state-aid-report`
or wherever the skill is mounted - check with `ls`).

## Hard rules

1. **Only State aid law goes in - and all of it.** A court document belongs in the report when
   the Court actually applies or interprets State aid law (Articles 107/108 TFEU, 61/62 EEA, the
   procedural, block exemption and de minimis regulations, the guidelines, SGEI/Altmark - the
   full test is in step 2b). Include every such ruling and opinion, even if it is short,
   procedural, only available in French or another language, or looks marginal; every
   completeness-check candidate in which State aid is a real issue; and every Commission item
   the script found (as an entry, a routine row or an other-developments row - step 2c).
   **InfoCuria's subject classification is not proof**: a document the State aid search returns
   can be misfiled. `fetch_cases.py` puts a search result whose text has no State aid markers in
   `candidates/` instead of `entries/`, but check every document the same way: if State aid law
   is not actually at issue, **exclude it** (move it to `candidates/` with an `exclusion_reason`)
   and tell the user in the chat. **Never invent a State aid angle** to keep a document ("the
   State aid relevance is indirect" and the like). The build refuses a court entry whose legal
   basis cites no State aid provision, and summaries with that kind of stretching.
2. **The report is written entirely in English.** The source text may be French, Finnish,
   Portuguese, etc. - read it in that language and write the entry in English. Translate
   InfoCuria case names that contain French (e.g. "Commission v Germany (Aides à la
   cogénération)" -> "Commission v Germany (Aid for cogeneration)"). Party names and the
   original name of a national court stay as they are (add the English translation of a
   court's name in brackets as the Court itself does).
3. **Say when you translated.** `text_language` records the language of the text the entry is
   written from (the script takes English whenever InfoCuria has it). When it is not `EN`, the
   PDF flags the entry automatically: an amber language tag such as **[FR]** next to the
   document type in the page-1 list, with the legend "Entries marked [FR] (French) were
   summarised by AI from the original-language text, because no English version was available
   on <date>. They are not official translations.", and an amber note in the entry:
   "Summarised by AI from the French text – no English version was available on <date>. Not an
   official translation." Never change `text_language` to hide this. Whenever you quote words
   from a non-English text, put "(our translation)" after the quotation; when a party, court or
   case name is translated, give the original too. If you rebuild a report later, rerun the
   fetch first: if an English version has appeared since, update `text_language` and
   `text_file` and check the entry against the English text.
4. **Never name Claude in the report.** Nothing in the PDF or in the entry fields may say that
   Claude did something; where the report has to say that a text was summarised, translated
   or screened automatically, it says "AI" (e.g. "summarised by AI", "AI translation").
5. **Write for the reader, not about the search.** Entry text must not mention database
   classification or how a document was found (e.g. "InfoCuria classifies this under
   non-contractual liability", "found by the completeness check"); explain instead why the case
   matters for State aid. The build refuses entries that mention InfoCuria or a classification.
   If you cannot explain the State aid relevance without stretching, the document does not
   belong in the report: exclude it under rule 1 - do not rephrase it.
6. **Read the full text of each ruling and each opinion before writing its entry.** Do not
   summarise from the keyword line, the operative part or (for an opinion) the proposed answer
   alone. Opinions are long: read the whole text all the same, in parts if needed. Do not invent facts, case numbers or articles;
   everything must come from the text (or the pre-filled InfoCuria metadata). If you cite a
   case mentioned in the ruling, take its number from the ruling.
7. Do not change the pre-filled metadata fields (`court`, `case`, `document_type`, `date`,
   `ecli`, `celex`, `case_status`, `advocate_general`, URLs) unless the full text shows they
   are wrong. For opinions check two of them against the first lines of the text: the
   InfoCuria metadata may list only the lead case of joined cases (e.g. "Case C-890/24 P"
   where the opinion is in "Joined Cases C-890/24 P and C-891/24 P"), and `advocate_general`
   is read from the text by a pattern and must hold the AG's surname as printed (e.g. "Rantos",
   "Ćapeta").

## Steps

### 1. Period and scope
- User gives dates -> use them (inclusive).
- "Last week" / no dates -> previous Monday to Sunday (the script's default).
- Any other custom instruction: see **Custom requests** below.
- Tell the user the period and, if it is not the default, the scope you are using.

### Custom requests
The user's instructions always win over the defaults in this file. Map them to options where
one exists, and otherwise follow them when writing the entries or the report:

| The user asks for ... | Do |
|---|---|
| another period | `--from YYYY-MM-DD --to YYYY-MM-DD`, or `--weeks N` (the last N full weeks) |
| one court only | `--courts CJ` or `--courts GC` |
| no AG opinions | `--no-opinions` |
| also rulings in pending cases (interim measures, interventions, partial judgments) | `--include-pending` |
| leave out a kind of document (e.g. costs orders) | run normally, then delete those entry files and say so in the scope note |
| a specific case added (e.g. one outside the period, or one the user knows of) | fetch it with a run whose `--from`/`--to` covers its date into a separate folder and copy its entry and text in, or write the entry by hand with the same fields |
| a different length or emphasis of summaries, a "prepared for" line | follow it; `build_report.py --prepared-for "..."` |
| no Commission decisions (courts only, the original report) | do not run `fetch_commission.py` |
| Commission only | do not run `fetch_cases.py`; `fetch_commission.py work/X --from ... --to ...`; the PDF then has the Commission part only |
| no routine approvals table, or no Other developments table | empty `routine.json` or `other.json` (`[]`) and say so in the scope note |
| a language other than English | follow it, and build with `--draft` (the English check would otherwise refuse) |

Whenever the scope differs from the default, pass a one-line scope note so the reader knows,
e.g. `--note "General Court only, at the request of the litigation team."` (to
`fetch_cases.py`, which stores it, or to `build_report.py`, which overrides it). The note is
printed under the introduction on page 1. Do not use it for the default scope.

### 2. Fetch
```bash
python3 SKILL_DIR/scripts/fetch_cases.py --out work/YYYY-MM-DD_YYYY-MM-DD   # default: last week
python3 SKILL_DIR/scripts/fetch_cases.py --from YYYY-MM-DD --to YYYY-MM-DD --out work/YYYY-MM-DD_YYYY-MM-DD
```
Use a fresh work folder per report (the script keeps entry files an earlier run wrote).
(Standard library only. It queries `infocuriaws.curia.europa.eu` and, optionally,
`publications.europa.eu` to see whether each ruling is already on EUR-Lex.)

It prints one line per document and writes:
- `cases.json` - metadata and the order of entries (rulings first, then opinions)
- `entries/<id>.json` - one file per document, metadata pre-filled, analytical fields empty
- `text/<id>.txt` - full text (English if it exists, otherwise French or another language;
  on the day of delivery an opinion is often only available in the AG's language, French and
  the language of the case)
- `candidates/<id>.json` and `completeness.json` - the completeness check (see above). It
  downloads every document of the period, so it takes a few minutes for a week; `--no-sweep`
  skips it (not recommended - say so in the chat if you use it).

Tell the user how many rulings and how many opinions were found. If both are 0, still build
the report (it states that nothing was delivered). If the request fails with a network/403 error, stop and tell the
user that the environment must allow `infocuriaws.curia.europa.eu` (and ideally
`publications.europa.eu`) - see README. (InfoCuria's firewall sometimes answers 403 to a
quick series of requests; the script waits and retries, so only a lasting 403 is a block.)

Then, in the same folder:
```bash
python3 SKILL_DIR/scripts/fetch_commission.py work/YYYY-MM-DD_YYYY-MM-DD   # reads the period from cases.json
```
It queries `ec.europa.eu/commission/presscorner` (public API, a minute or two) and writes
`entries/COM_<ref>.json` (with the press text in `text/`), `routine.json`, `other.json`,
`not_included.json` and `commission.json`. Tell the user how many Commission items it found.

### 2b. Decide on the candidates
`candidates/` holds two kinds of documents: those the completeness check flagged (`found_by`
"completeness check") and those the State aid search returned but whose text has no State aid
markers (`found_by` "subject search - no State aid markers in the text"; InfoCuria may have
misfiled them). Decide on both the same way. The sweep over-includes on purpose; many candidates are false alarms (a passing reference to
State aid case law, "State resources" in another sense, a tax or procurement case that only
cites Article 107 TFEU as background). For **each** file in `candidates/`, look at the marker
examples (`sweep_markers`), then read the document (at least the keyword line, the subject of
the dispute, the questions or pleas and the operative part; the whole text if it is relevant)
and decide:

- **Include** when EU (or EEA) State aid law is a real issue in the case, i.e. the Court
  interprets or applies it, even if the case is classified elsewhere. Typical examples:
  actions for damages against the Union over a State aid decision or a Commission step in a
  State aid matter (e.g. C-362/25 P Kargins); access to documents in State aid files;
  national proceedings on recovery, standstill (Article 108(3) TFEU) or the GBER / de minimis
  conditions; tax, energy, agriculture, fisheries or procurement cases in which the Court
  rules on whether a measure is State aid or on its compatibility; SGEI compensation
  (Altmark); staff or procedural cases that turn on a State aid procedure.
- **Exclude** when State aid is only mentioned in passing, as background, by analogy, or in
  another sense of the words; and pure competition cases under Articles 101/102 TFEU or merger
  control (they belong to the competition report). Foreign Subsidies Regulation cases: exclude
  by default, but mention them to the user.
- When in doubt, include it and write the entry so the State aid point is clear.

To include a candidate, move its file from `candidates/` to `entries/` (keep `found_by` for the
record; delete `sweep_score`, `sweep_markers` and `subject_areas`) and write it like any other
entry. The PDF does not mark it. Also glance down `completeness.json` for documents just below
the threshold whose markers look substantive, and treat any that are relevant the same way.

**Excluded candidates stay in `candidates/`** with a short English `exclusion_reason` (e.g.
"Article 102 TFEU case - belongs in the competition report") and an English `case_name`
(translate French InfoCuria names). They are not printed in the PDF; the build refuses while
a candidate has neither been moved nor given a reason, and you report them in the chat.

If the Caselaw Search Assistant connector (`search` tool) is available, run one more
cross-check: search it for State aid judgments, orders and opinions of the period (e.g. "State
aid judgment <month year>", "Article 107 TFEU <month year>", "recovery of aid General Court
<month year>") and compare with what you have.

### 2c. Commission: check the sorting and look for the decisions
1. **Sorting.** Read every Commission entry text and every routine and other row. Move a
   routine row to a full entry if the text shows something more than a standard approval (an
   in-depth investigation, a complaint, a novel point, a very large or unusual measure; write
   the skeleton by copying a neighbouring `COM_` entry and its fields), and the other way round
   for an entry that is a plain standard approval with no point of interest. Check
   `document_type`: the script guesses it from the title ("Decision not to raise objections –
   aid approved", "Decision to open the formal investigation procedure", "Negative decision –
   recovery ordered", "Decision finding no aid", "Final decision after formal investigation –
   aid approved", "Referral to the Court of Justice"); where one press release covers two
   decisions, name both (e.g. "Decision not to raise objections – rescue aid approved;
   decision finding no aid (earlier loan)").
2. **The decision itself.** For every entry, search CSA search for its SA number(s) (several
   numbers in one `search` call with `queries`). If the decision is there, read it, write the
   entry from it, set `press_only` to false and add `decision_url` (the CSA or EUR-Lex link)
   and `decision_label` (e.g. "Decision C(2026) 1234 final"); `date` then becomes the date of
   the decision with `date_label` "Date of decision". Otherwise keep `press_only: true` (the
   PDF marks the entry ‡). Decisions usually reach the register weeks after the press release.
3. **`routine.json`**: check `basis` (the script's guess of the Treaty basis and framework,
   e.g. "Article 107(3)(c) TFEU; CEEAG") against the text, and make `title_en` a one-line
   description of the measure (amount, Member State, purpose, beneficiary if named).
4. **`other.json`**: set `kind` (e.g. "Consultation", "Framework", "Evaluation", "Guidance"),
   a clear `title_en` and a one- or two-sentence `note` (what it is, deadlines, what comes
   next), from the press text.
5. **`not_included.json`**: check the reasons; add anything else you left out. Not printed.

Tell the user, in the chat, what you moved and why, and which decisions CSA search already had.

### 3. Write each entry
For every file in `entries/`, read the whole matching `text/` file, then fill in these
fields in the JSON (keep it valid JSON - edit with a small Python snippet or the Edit tool):

| Field | What to write |
|---|---|
| `case_name` | Short English case name (translate any French in the InfoCuria name). |
| `proceeding` | Type of proceeding and outcome in one line, e.g. "Reference for a preliminary ruling (Article 267 TFEU)", "Appeal against the judgment of the General Court of 24 January 2024, Germany v Commission (T-409/21, EU:T:2024:34) - appeal dismissed", "Action for annulment (Article 263 TFEU) - action dismissed", "Action for failure to act (Article 265 TFEU) - order declaring the action inadmissible", "Taxation of costs". |
| `referring_court_or_parties` | Preliminary rulings: "Referring court: <name> (<English name>, <country>). Parties to the main proceedings: A v B." Direct actions/appeals: "Applicant: ... Defendant: ... (supported by ...)" / "Appellant: ... Other party: ...". |
| `legal_basis` | The provisions the ruling interprets or applies: Treaty articles, regulations (with number and short name), guidelines (with points), the contested Commission decision and SA number. Semicolon-separated. |
| `keywords` | JSON list of 6-14 English keywords, starting with "State aid", mixing the Court's own keyword line (translated) and the concepts that matter for State aid practice. |
| `summary` | **Short**: about 100-200 words (procedural orders 60-130), two paragraphs separated by a blank line. Paragraph 1: the measure, the facts and the question or claim. Paragraph 2: what the Court held and why, then one closing sentence starting "Key takeaway:" with the point that matters for State aid practice (weight the summary towards State aid; for EEA relevance you may mention the EEA equivalent, e.g. Article 61 EEA, where natural). Plain prose, no bullet points, no markdown. |

Look at `SKILL_DIR/reference/example_entries.json` for the expected style and length (it
contains rulings and one opinion).

**Advocate General opinions** get the same fields, the same length and the same care, adapted
as follows:

| Field | What to write for an opinion |
|---|---|
| `proceeding` | Type of proceeding, then "Opinion of Advocate General <name>", then the AG's proposal, e.g. "Appeal against the judgment of the General Court of 2 October 2024, European Food and Others v Commission (T-624/15 RENV, EU:T:2024:659) – Opinion of Advocate General Rantos – proposes that the appeals be dismissed", "Reference for a preliminary ruling (Article 267 TFEU) – Opinion of Advocate General Rantos". |
| `referring_court_or_parties` | As for rulings. |
| `legal_basis` | As for rulings. |
| `keywords` | As for rulings, starting with "State aid" and including "Advocate General opinion". |
| `summary` | Paragraph 1: the measure, the facts and the question or claim. Paragraph 2: what the Advocate General proposes and why (his or her reasoning on the State aid points), then the closing "Key takeaway:" sentence. Make clear that this is a proposal to the Court, not the Court's ruling, and that the case is still pending where that is so. |
| `advocate_general` | Pre-filled; check it (Hard rule 4). |

**European Commission entries** (`source: "COM"`) get the same care, adapted as follows. Do not
change `ref`, `press_ref`, `url` and `title`.

| Field | What to write for a Commission decision |
|---|---|
| `case_name` | Short English name: Member State(s) – measure (– beneficiary), e.g. "Latvia – rescue aid for airBaltic and earlier State loan". |
| `proceeding` | The kind of measure and procedure and the outcome, e.g. "Notified scheme – approved under the CISAF", "Notified rescue aid – approved; complaint about an earlier State loan – no aid found", "Formal investigation procedure opened". |
| `referring_court_or_parties` | "Member State: ...", then "Beneficiary: ..." / "Beneficiaries: ..." and, where relevant, "Granting body: ..." or "Complaint: ...", one per line. |
| `legal_basis` | Treaty basis and framework, as stated in the text (e.g. "Article 107(3)(c) TFEU; CEEAG 2022, section 4.1"). |
| `keywords` | 6-10 English keywords starting with "State aid". |
| `summary` | Same length and two-paragraph form as for rulings, ending with "Key takeaway:". Paragraph 1: the measure (amount, form of aid, beneficiaries, duration) and its purpose. Paragraph 2: the Commission's assessment and outcome. Write only what the text says; an entry written from a press release must not present the press release's wording as the decision's reasoning beyond what it reports. |

See `SKILL_DIR/reference/example_commission_entry.json`.

If there are more than about 6 rulings and you can run subagents (Claude Code `Agent`
tool), give each subagent a few entry files with these instructions and have it write the
files directly; then review every entry yourself for consistency.

### 4. Build the PDF
```bash
python3 SKILL_DIR/scripts/build_report.py work/YYYY-MM-DD_YYYY-MM-DD
```
(installs `reportlab` with pip if missing). The script refuses to build if a field is empty,
a field looks non-English, an entry talks about InfoCuria or classification, or a candidate is
undecided; fix the entries and rerun. It also refuses a routine row without `title_en` or `basis`, and an other-developments row
without `kind`, `title_en` or `note`. It writes `work/.../State_aid_case_law_<from>_<to>.pdf`
and prints, "For the chat", the completeness check figures, the excluded candidates and the
Commission figures and items not included.

Check the result: the number of entries equals the number of rulings plus opinions found in
step 2 plus the candidates you included plus the Commission entries;
optionally render a page with `pdftoppm -r 60 -png -f 1 -l 2 file.pdf /tmp/p` and look at it.

### 5. Deliver
- **Claude Code (repository checkout):** copy the PDF to `reports/`, commit
  (`Add State aid case law report <from> - <to>`) and push to the current branch, then give
  the user the path. Do not commit `work/`.
- **claude.ai:** copy the PDF to `/mnt/user-data/outputs/` and share it.
Finish **in the chat** (none of this is in the PDF) with:
1. a short list of the rulings, opinions and Commission entries (case number, name, one line
   each), and the number of routine approvals and other developments;
2. the outcome of the completeness check: documents screened, candidates included and
   excluded, with a few words on why for each (from the "For the chat" lines of the build);
3. Commission: how many State aid items, which entries are ‡ (press release only) and which
   were written from the decision found in CSA search, what you moved between entry, routine
   and other, and the items not included;
4. anything not covered (a missing text, `--no-sweep`, the press corner not reachable). The
   EFTA Surveillance Authority and the EFTA Court are not covered.

## Notes
- Same-day rulings: the full text is sometimes published a little later than the metadata;
  if a text file is missing, retry later or tell the user which entry lacks a text.
- Short orders removing a case from the register are still rulings in the search and get an
  entry (say briefly why the case was removed and any wider significance).
- Opinions in the same case as a ruling in the same period (rare) get their own entry.
- The opinion search includes opinions in closed cases too (e.g. an opinion and the judgment
  both delivered in the period); there is no case-status filter on opinions.
- EUR-Lex links use the CELEX number. If `on_eurlex` is false the PDF adds a note and an
  InfoCuria link, since very recent or unpublished orders may not be on EUR-Lex yet.
