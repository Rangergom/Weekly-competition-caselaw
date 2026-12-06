---
name: state-aid-report
description: Produce the weekly (or any period, or custom scope) State aid case law report - a PDF with one entry per Court of Justice / General Court judgment or order in closed State aid cases and per Advocate General opinion in a State aid case, including State aid cases that InfoCuria does not classify under State aid (found by a completeness check). Each entry gives court, case number and date, type of proceeding, referring court or parties, legal basis, keywords, a short summary weighted towards State aid and the EUR-Lex link; page 1 has a clickable list of cases. Use whenever the user asks for the state aid report or the CJEU / General Court state aid rulings or AG opinions of last week or of a period.
---

# State aid case law report

This skill reproduces the manual InfoCuria search the State aid unit runs, adds the Advocate
General opinions delivered in State aid cases, and turns every document found into a report
entry, then renders the PDF. Two scripts do the mechanical work; **you** do the legal reading
and writing.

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

## Layout of the PDF

Page 1: title, period, introduction (counts), a scope line if `--note` is given, and a
clickable list of all cases by section (Court of Justice, General Court, Advocate General
opinions) - a click on a row jumps to the entry, and every entry ends with "↑ Back to the list
of cases". Then one entry per document: rulings first (Court of Justice, then General Court),
then "Advocate General opinions". An entry is kept on one page; a very long entry starts where
it is and splits.

**The PDF says nothing about how the report was made.** No completeness-check figures, no
marker on entries the check added, no list of excluded candidates. That information stays in
the work folder (`cases.json`, `completeness.json`, `candidates/`), is printed on the console
by `build_report.py` ("For the chat ...") and is reported **in the chat** (step 5). What the
PDF does keep, because it says something about the information itself: the [FR] (etc.) tags
and "Summarised by AI from the ... text" notes, "Not yet published on EUR-Lex ... Full text on
InfoCuria", and "Generated on <date>". In these instructions "document" means a ruling or an
opinion.

`SKILL_DIR` below means the folder containing this file
(Claude Code: `.claude/skills/state-aid-report`; claude.ai: `/mnt/skills/user/state-aid-report`
or wherever the skill is mounted - check with `ls`).

## Hard rules

1. **Include every ruling and every opinion the searches return**, and every completeness-check
   candidate in which State aid is a real issue (step 2b). Never drop one because it is short,
   procedural, only available in French or another language, or looks marginal.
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

### 2b. Decide on the completeness-check candidates
The sweep over-includes on purpose; many candidates are false alarms (a passing reference to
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

If there are more than about 6 rulings and you can run subagents (Claude Code `Agent`
tool), give each subagent a few entry files with these instructions and have it write the
files directly; then review every entry yourself for consistency.

### 4. Build the PDF
```bash
python3 SKILL_DIR/scripts/build_report.py work/YYYY-MM-DD_YYYY-MM-DD
```
(installs `reportlab` with pip if missing). The script refuses to build if a field is empty,
a field looks non-English, an entry talks about InfoCuria or classification, or a candidate is
undecided; fix the entries and rerun. It writes `work/.../State_aid_case_law_<from>_<to>.pdf`
and prints, "For the chat", the completeness check figures and the excluded candidates.

Check the result: the number of entries equals the number of rulings plus opinions found in
step 2 plus the candidates you included;
optionally render a page with `pdftoppm -r 60 -png -f 1 -l 2 file.pdf /tmp/p` and look at it.

### 5. Deliver
- **Claude Code (repository checkout):** copy the PDF to `reports/`, commit
  (`Add State aid case law report <from> - <to>`) and push to the current branch, then give
  the user the path. Do not commit `work/`.
- **claude.ai:** copy the PDF to `/mnt/user-data/outputs/` and share it.
Finish **in the chat** (none of this is in the PDF) with:
1. a short list of the rulings and opinions (case number, name, one line each);
2. the outcome of the completeness check: documents screened, candidates included and
   excluded, with a few words on why for each (from the "For the chat" lines of the build);
3. anything not covered (a missing text, `--no-sweep`, a source that could not be reached).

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
