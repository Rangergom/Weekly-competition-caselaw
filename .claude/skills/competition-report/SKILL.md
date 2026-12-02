---
name: competition-report
description: Produce the competition case law report (by default for the last two weeks; any period or other custom scope on request) - a PDF with one entry per Court of Justice / General Court judgment or order in closed competition cases (Articles 101, 102 and 106 TFEU, merger control; State aid excluded) and per Advocate General opinion in such a case (court, case number and date, area, type of proceeding, referring court or parties, legal basis, keywords, short summary weighted towards competition law, EUR-Lex link). Use whenever the user asks for the competition report, the antitrust / cartel / abuse of dominance / merger case law report, or the CJEU / General Court competition rulings or AG opinions of the last two weeks, last week or any period.
---

# Competition case law report

This skill is the twin of the State aid case law report, for the rest of EU competition law:
agreements and concerted practices (Article 101 TFEU), abuse of a dominant position (Article
102 TFEU), merger control and public undertakings (Article 106 TFEU). It reproduces the
InfoCuria search for those subject matters, adds the Advocate General opinions delivered in
such cases, turns every document found into a report entry, then renders the PDF. Two scripts
do the mechanical work; **you** do the legal reading and writing.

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

In the PDF, rulings come first (Court of Justice, then General Court), then a separate
"Advocate General opinions" section. In these instructions "document" means a ruling or an
opinion.

`SKILL_DIR` below means the folder containing this file
(Claude Code: `.claude/skills/competition-report`; claude.ai: `/mnt/skills/user/competition-report`
or wherever the skill is mounted - check with `ls`).

## Hard rules

1. **Include every ruling and every opinion the searches return.** Never drop one because it
   is short, procedural (costs orders "DEP", removals from the register, interveners' orders),
   only available in French or another language, or looks marginal, or because the case
   seems to be mainly about something other than competition law (cases under the general
   `CONC` heading are sometimes procurement, free movement or sector-regulation cases with a
   competition angle: say what the competition angle is).
2. **The report is written entirely in English.** The source text may be French, Finnish,
   Portuguese, etc. - read it in that language and write the entry in English. Translate
   InfoCuria case names that contain French (e.g. "Groupama Asigurări (Échange d’informations
   sur les prix)" -> "Groupama Asigurări (Exchange of price information)"). Party names and the
   original name of a national court stay as they are (add the English translation of a
   court's name in brackets as the Court itself does).
3. **Say when you translated.** `text_language` records the language of the text the entry is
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
5. **Read the full text of each ruling and each opinion before writing its entry.** Do not
   summarise from the keyword line, the operative part or (for an opinion) the proposed answer
   alone. Judgments in Commission antitrust and merger cases are long (200k+ characters):
   read the whole text all the same, in parts. Do not invent facts, case numbers, fines or
   articles; everything must come from the text (or the pre-filled InfoCuria metadata). If you
   cite a case mentioned in the ruling, take its number from the ruling.
6. Do not change the pre-filled metadata fields (`court`, `case`, `document_type`, `date`,
   `ecli`, `celex`, `case_status`, `advocate_general`, `subject_areas`, `text_language`, URLs) unless the full
   text shows they are wrong. For opinions check two of them against the first lines of the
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
(to `fetch_cases.py`, which stores it, or to `build_report.py`, which overrides it).

### 2. Fetch
```bash
python3 SKILL_DIR/scripts/fetch_cases.py                     # default: last two full weeks
python3 SKILL_DIR/scripts/fetch_cases.py --from YYYY-MM-DD --to YYYY-MM-DD --out work/YYYY-MM-DD_YYYY-MM-DD
```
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

### 2b. Decide on the completeness-check candidates
The sweep over-includes on purpose; most candidates are false alarms ("dominant position" of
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
contains a preliminary ruling, a costs order in a merger case and one opinion).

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

If there are more than about 6 documents and you can run subagents (Claude Code `Agent`
tool), give each subagent a few entry files with these instructions and have it write the
files directly; then review every entry yourself for consistency. Long Commission-decision
judgments (Google, Booking, Intel-type cases) are best given one per subagent.

### 4. Build the PDF
```bash
python3 SKILL_DIR/scripts/build_report.py work/YYYY-MM-DD_YYYY-MM-DD
```
(installs `reportlab` with pip if missing). The script refuses to build if a field is empty
or a field looks non-English; fix the entries and rerun. It writes
`work/.../Competition_case_law_<from>_<to>.pdf`.

The first page lists every entry; a click anywhere on a row jumps to that entry, and each
entry ends with a "Back to the list of cases" link. Entries written from a non-English text carry the amber
language tag and translation note (Hard rule 3). Entries added by the completeness check
are marked with * in the list and with a note in the entry, and the introduction says how many
documents were screened and how many were added.

Check the result: the number of entries equals the number of rulings plus opinions found in
step 2 plus the candidates you included; optionally render a page with
`pdftoppm -r 60 -png -f 1 -l 2 file.pdf /tmp/p` and look at it.

### 5. Deliver
- **Claude Code (repository checkout):** copy the PDF to `reports/`, commit
  (`Add competition case law report <from> - <to>`) and push to the current branch, then give
  the user the path. Do not commit `work/`.
- **claude.ai:** copy the PDF to `/mnt/user-data/outputs/` and share it.
Finish with a short list of the rulings and opinions (case number, name, one line each) in
the chat, then the outcome of the completeness check (candidates included and excluded, with
the reason).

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
