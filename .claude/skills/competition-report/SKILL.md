---
name: competition-report
description: Produce the weekly (or any period) competition case law report - a PDF with one entry per Court of Justice / General Court judgment or order in closed competition cases (Articles 101, 102 and 106 TFEU, merger control; State aid excluded) and per Advocate General opinion in such a case (court, case number and date, area, type of proceeding, referring court or parties, legal basis, keywords, short summary weighted towards competition law, EUR-Lex link). Use whenever the user asks for the competition report, the antitrust / cartel / abuse of dominance / merger case law report, or the CJEU / General Court competition rulings or AG opinions of last week or of a period.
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

Test: 1 July - 30 September 2026 returns 18 rulings (10 Court of Justice, 8 General Court)
and 2 opinions (C-357/25 Groupama Asigurări, AG Rantos; C-285/25 Lurdos, AG Kokott).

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
3. **Read the full text of each ruling and each opinion before writing its entry.** Do not
   summarise from the keyword line, the operative part or (for an opinion) the proposed answer
   alone. Judgments in Commission antitrust and merger cases are long (200k+ characters):
   read the whole text all the same, in parts. Do not invent facts, case numbers, fines or
   articles; everything must come from the text (or the pre-filled InfoCuria metadata). If you
   cite a case mentioned in the ruling, take its number from the ruling.
4. Do not change the pre-filled metadata fields (`court`, `case`, `document_type`, `date`,
   `ecli`, `celex`, `case_status`, `advocate_general`, `subject_areas`, URLs) unless the full
   text shows they are wrong. For opinions check two of them against the first lines of the
   text: the InfoCuria metadata may list only the lead case of joined cases, and
   `advocate_general` is read from the text by a pattern and must hold the AG's surname as
   printed (e.g. "Kokott", "Rantos", "Ćapeta").

## Steps

### 1. Period
- User gives dates -> use them (inclusive).
- "Last week" / no dates -> previous Monday to Sunday (the script's default `--last-week`).
- Tell the user the period you are using.

### 2. Fetch
```bash
python3 SKILL_DIR/scripts/fetch_cases.py --from YYYY-MM-DD --to YYYY-MM-DD --out work/YYYY-MM-DD_YYYY-MM-DD
```
(Standard library only. It queries `infocuriaws.curia.europa.eu` and, optionally,
`publications.europa.eu` to see whether each ruling is already on EUR-Lex. It runs 10
searches, one per subject code and document type, with short pauses; InfoCuria's firewall
sometimes answers a burst of requests with 403, which the script retries with back-off.)

It prints the number of cases per subject code, one line per document, and writes:
- `cases.json` - metadata and the order of entries (rulings first, then opinions)
- `entries/<id>.json` - one file per document, metadata (including `subject_areas`)
  pre-filled, analytical fields empty
- `text/<id>.txt` - full text (English if it exists, otherwise French or another language;
  on the day of delivery an opinion is often only available in the AG's language, French and
  the language of the case)

Tell the user how many rulings and how many opinions were found. If both are 0, still build
the report (it states that nothing was delivered). If the request keeps failing with a
network/403 error, wait a minute and rerun (entries already written are kept); if it still
fails, stop and tell the user that the environment must allow `infocuriaws.curia.europa.eu`
(and ideally `publications.europa.eu`).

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
| `advocate_general` | Pre-filled; check it (Hard rule 4). |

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

Check the result: the number of entries equals the number of rulings plus opinions found in
step 2; optionally render a page with `pdftoppm -r 60 -png -f 1 -l 2 file.pdf /tmp/p` and
look at it.

### 5. Deliver
- **Claude Code (repository checkout):** copy the PDF to `reports/`, commit
  (`Add competition case law report <from> - <to>`) and push to the current branch, then give
  the user the path. Do not commit `work/`.
- **claude.ai:** copy the PDF to `/mnt/user-data/outputs/` and share it.
Finish with a short list of the rulings and opinions (case number, name, one line each) in
the chat.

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
