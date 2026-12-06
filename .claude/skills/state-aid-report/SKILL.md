---
name: state-aid-report
description: Produce the weekly (or any period) State aid case law report - a PDF with one entry per Court of Justice / General Court judgment or order in closed State aid cases and per Advocate General opinion in a State aid case (court, case number and date, type of proceeding, referring court or parties, legal basis, keywords, short summary weighted towards State aid, EUR-Lex link). Use whenever the user asks for the state aid report or the CJEU / General Court state aid rulings or AG opinions of last week or of a period.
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

In the PDF, rulings come first (Court of Justice, then General Court), then a separate
"Advocate General opinions" section. In these instructions "document" means a ruling or an
opinion.

`SKILL_DIR` below means the folder containing this file
(Claude Code: `.claude/skills/state-aid-report`; claude.ai: `/mnt/skills/user/state-aid-report`
or wherever the skill is mounted - check with `ls`).

## Hard rules

1. **Include every ruling and every opinion the searches return.** Never drop one because it
   is short, procedural, only available in French or another language, or looks marginal.
2. **The report is written entirely in English.** The source text may be French, Finnish,
   Portuguese, etc. - read it in that language and write the entry in English. Translate
   InfoCuria case names that contain French (e.g. "Commission v Germany (Aides à la
   cogénération)" -> "Commission v Germany (Aid for cogeneration)"). Party names and the
   original name of a national court stay as they are (add the English translation of a
   court's name in brackets as the Court itself does).
3. **Read the full text of each ruling and each opinion before writing its entry.** Do not
   summarise from the keyword line, the operative part or (for an opinion) the proposed answer
   alone. Opinions are long: read the whole text all the same, in parts if needed. Do not invent facts, case numbers or articles;
   everything must come from the text (or the pre-filled InfoCuria metadata). If you cite a
   case mentioned in the ruling, take its number from the ruling.
4. Do not change the pre-filled metadata fields (`court`, `case`, `document_type`, `date`,
   `ecli`, `celex`, `case_status`, `advocate_general`, URLs) unless the full text shows they
   are wrong. For opinions check two of them against the first lines of the text: the
   InfoCuria metadata may list only the lead case of joined cases (e.g. "Case C-890/24 P"
   where the opinion is in "Joined Cases C-890/24 P and C-891/24 P"), and `advocate_general`
   is read from the text by a pattern and must hold the AG's surname as printed (e.g. "Rantos",
   "Ćapeta").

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
`publications.europa.eu` to see whether each ruling is already on EUR-Lex.)

It prints one line per document and writes:
- `cases.json` - metadata and the order of entries (rulings first, then opinions)
- `entries/<id>.json` - one file per document, metadata pre-filled, analytical fields empty
- `text/<id>.txt` - full text (English if it exists, otherwise French or another language;
  on the day of delivery an opinion is often only available in the AG's language, French and
  the language of the case)

Tell the user how many rulings and how many opinions were found. If both are 0, still build
the report (it states that nothing was delivered). If the request fails with a network/403 error, stop and tell the
user that the environment must allow `infocuriaws.curia.europa.eu` (and ideally
`publications.europa.eu`) - see README.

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
(installs `reportlab` with pip if missing). The script refuses to build if a field is empty
or a field looks non-English; fix the entries and rerun. It writes
`work/.../State_aid_case_law_<from>_<to>.pdf`.

Check the result: the number of entries equals the number of rulings plus opinions found in
step 2;
optionally render a page with `pdftoppm -r 60 -png -f 1 -l 2 file.pdf /tmp/p` and look at it.

### 5. Deliver
- **Claude Code (repository checkout):** copy the PDF to `reports/`, commit
  (`Add State aid case law report <from> - <to>`) and push to the current branch, then give
  the user the path. Do not commit `work/`.
- **claude.ai:** copy the PDF to `/mnt/user-data/outputs/` and share it.
Finish with a short list of the rulings and opinions (case number, name, one line each) in
the chat.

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
