# Ingesting into the wiki vault

The vault's `schema.md` is the contract. Read it, plus `index.md`, plus one page from each layer you are about to touch, before writing anything.

## Order of operations

1. **Read** `schema.md`, `index.md`, `log.md`, and one existing page from each layer you are about to touch. Matching the house format beats inventing a better one, and the previous filing defines the local conventions.
2. **Get the source text.** Fetch the original. If the publisher blocks fetching, use an archive API rather than working from the digest (see below). If the pasted text is itself the source (your own note, a heuristic you wrote down), the paste is the artifact and step 3 files it as-is.
3. **Do not write `raw/`.** When the run came from the drop zone, the script has already put the document in `raw/` with its provenance header, verified it byte for byte, and recorded it in the manifest. The archived copy is the artifact. Writing a second copy of the source text is how a page stops matching its own evidence.
4. **Write `sources/<date> <Title>.md`.** Sections: what it establishes, what it does not cover, notes. Bullet the claims and keep each traceable to a line in `raw/`, cited as `` `raw/<file>` `` from the vault root rather than as a wikilink, which would compete with a same-named page.
5. **Write or update the wiki pages** the source touches (`entities/`, `concepts/`, `ideas/`). Split by mechanism, not by section heading: a playbook becomes one concept page, and each durable sub-idea becomes its own page if it outlives this source.
6. **Update `index.md`** (every new page, one line: `- [[Page]] · type · status · topics`) and append to `log.md` under `## [YYYY-MM-DD] ingest | <title>`.
7. **Do not lint.** The script runs the linter after the session and hands the findings back once if anything fails. A second guess from the page you just wrote is worth less than the finding.

## What this session cannot do

The ingest session runs with the file, skills and todo toolsets only. No terminal, no code execution, no network, no browser. That is deliberate: the script does the mechanical work, so there is nothing here that needs a shell.

- Arithmetic, unit conversion and time zones are out of reach. Say what needs checking under `## Open questions` and mark the number `[?]`. Do not recompute from memory.
- A source behind a bot wall cannot be fetched. File what you were given and mark the gap.
- Nothing outside the vault is yours to write. The run is audited against the directories where a stray write would matter.

## A document arrives in the drop zone

The cron job hands you a file list, and the archive is the only durable copy of what was dropped. The script has already done the mechanical half before the session starts: it waited for the file to settle, downloaded it out of iCloud if needed, hashed it, scanned it, archived it under the manifest, verified the copy byte for byte and removed it from the drop zone. What is left is judgement.

- **Read the archived copy, not a re-typed version.** The provenance header at the top of the `raw/` file is written by the script and records the original filename and the archive date. Do not edit it, and do not add a second provenance line underneath.
- **Text is filed verbatim. Binaries are not transcribed.** A pdf, docx, xlsx, pptx or epub sits in `raw/originals/<date>-<slug>.<ext>` untouched and the source page names it by stem. Extracted text is a lossy artifact dressed as a source, so if the content matters enough to index, the extraction belongs on the source page where it can be marked as a reading aid.
- **Name the box it came in.** A drop zone loses provenance: no URL, no author, no date. Record what you can see, mark the rest `[?]`, and do not invent an origin because the filename hints at one.
- **A flagged document is parked, not filed.** The scan parks anything that looks like a credential or an identity document in `ingest/_flagged/` and the script tells you its name. Do not write pages for it, do not copy its contents into a page, and do not paraphrase around the finding.
- **Batch the pages, not the sources.** Four documents that share a mechanism earn one concept page updated four times, not four page pairs. The ratio between sources and pages is a quality signal: one source per new page means nothing is being synthesised.

## When the pasted text is the source itself

The working case where the paste is the source: a note, a checklist, a heuristic assembled while reading around. "File this into wiki, rewrite for grammar" is two instructions that land on two layers.

- `raw/` gets the paste verbatim, including emoji headers, inconsistent bullets, the trailing personal aside, and the typos. Tidying it destroys the only record of what was actually written.
- The rewrite lands on the wiki page: `concepts/` when it is a reusable mechanism, `sources/` when it is one author's assertion. Say in the reply which layer holds the cleaned version, because the rewrite is what was asked for.
- Mark a personal aside as an observation with `[?]`. "My experience: start at 5-6 PM" is one case, and it reads as data the moment it sits in a table.

### Recompute arithmetic before repeating it

This needs a shell, so it belongs to a manual session, not the ingest run. A note that converts units, time zones, dates, or prices carries claims that are checkable in seconds and wrong often enough to matter. Script the check.

- Time zones: `zoneinfo` with a real date. `datetime(2026, 12, 1, tzinfo=ZoneInfo("America/New_York")) + timedelta(hours=8)`, then `.astimezone(ZoneInfo("Asia/Taipei"))`. A fixed offset is correct for one daylight-saving state only. Taipei has no DST, so every US and European conversion in a winter-written note moves one hour for roughly seven months of the year, and the weeks where the US and EU switch on different dates are off by an hour relative to both tables.
- Range labels are where the errors hide: "same day", "next day", "late morning". Compute both endpoints and check the label describes the whole span. A band that runs 11 p.m. to 2 a.m. starts on one calendar day and ends on the next, and a band described as reaching "late morning" may reach early afternoon.
- Report every delta in the reply and fix it on the wiki page, never in the archive. When the arithmetic holds, say so in one line: "all twenty conversions recomputed and correct" is a finding, and it is the part that earns trust in the table.

### An unsourced premise is a `[?]`, not a fact

A working note's core assumption (when people scroll, the price threshold, the "best day") usually arrives with no citation. Do one external check for whether anything backs it, record what that check says and how thin it is, then mark the premise `[?]` and repeat the question under `## Open questions`. Separate the halves explicitly: the arithmetic is verified, the premise is not. A page that blurs them teaches the next reader to cite an assumption as evidence.

When the external check contradicts the note, say so plainly. A benchmark aggregate that peaks on Monday and Wednesday is evidence against a note that claims Tuesday to Thursday, and recording that disagreement is worth more than softening it.

## Moving a corpus of your own drafts in from another vault

A folder of essays is a different job from a single pasted note. Several drafts of one piece, no publication dates, and the folder is about to be deleted, so the filing becomes the only copy.

- **Inventory before reading.** `find . -type f` with size and mtime. Draft families show up as clusters of similar size under different headings, and the sizes tell you which cut is last before you open anything.
- **One `raw/` file per draft, never one merged file.** Suffix the revisions (`...-a.md`, `...-b.md`) and keep every version. The prose that got cut is the record of what was decided against. Put the provenance line directly under the draft's own H1 and leave the body verbatim.
- **Verify the copy with a substring check, not a byte count.** Read the source, strip its H1 line, and assert the remaining text appears inside the destination. A filed copy that is longer is correct when the difference is the provenance line, and a byte comparison cannot separate that from corruption.
- **One `sources/` page per piece, not per draft.** The page carries a lineage table: raw filename, word count, heading, what that pass adds, and which copy to quote. Without it the next reader cites an early cut as if it were the finished argument.
- **Do not take revision order from mtime.** Compare the drafts. Tighter paragraph merging and fewer export-style line breaks mark the edited pass, and mtime can point the other way when the folder was assembled by copying. Say which copy reads as later, mark it `[?]`, and name the one to cite.
- **A contradiction between two of your own pieces is not an error to smooth over.** When one essay tests a figure and concludes it is a ruler while another treats the same figure as a mask, flag it on both pages in a `[!warning]` callout carrying the date it was left unresolved. The schema already holds that two pages disagreeing is information, and this is that case.
- **Apply the commercial-interest rule to your own drafts.** An affiliate shortlink in the essay is a monetised recommendation and gets the same `[?]` sentence an external source would.
- **Carry the author-versus-extension split onto the entity page.** A draft that says its wider chain is an extension and not the cited author's published claim is telling you exactly where attribution stops. That sentence is worth more than any single claim in the corpus, because it is the only thing stopping the wiki from laundering your synthesis into someone else's position.

Nothing deletes until the destination is verified: inventory the tree, verify every document byte-for-byte against its filed copy (images by sha256), archive the non-document contents, and only then delete.

## Filenames and dates

- `sources/` pages and `raw/` files carry a date prefix. Use the document's own date when it has one you can establish, otherwise the filing date. A corpus of drafts is read in the order it was written, so one filename per document preserves that sequence, and dating a whole batch to the day it was moved flattens it.
- A file mtime is a proxy for that date, not a statement of it. Using it is fine, but say so on the page with `[?]`, because mtime and prose disagree often enough to matter. A folder assembled by copying carries the copy order, not the writing order.
- Record the source's own publication date in the body. A page filed today can carry a source published months ago, and that gap is often the point: an old post filed late has had time to be proven wrong.

## What goes on the source page beyond the claims

- **Provenance strength.** Upvote and comment counts, single-author vs institutional, whether anyone ever audited the method. The wiki will later cite this page, so the page has to carry how thin the evidence was at filing time.
- **Author interest.** A source that recommends the product its own example celebrates gets a `[?]` marker and a sentence. Do not drop the recommendation, do not launder it as neutral.
- **Assertions vs measurements.** A heuristic like "10x the weight" or "an hour once set up" is an assertion. Keep it, label it, and repeat it under open questions. Never let it read as a finding.
- **Markers.** `[?]` inline for anything the source does not actually back, repeated under `## Open questions`.

## Style for wiki prose

- No em dashes, no semicolons, no hashtags, no CTAs, no closing verdict line that restates why the fact mattered.
- Existing `index.md`, `log.md`, and older pages use em dashes. Do not retrofit them on a filing pass. Write the new pages clean and leave the rest alone.
- Bold the term, then explain it. Tables for comparisons across cases.
- A parenthetical list of studies, tools, or figures pulls semicolons out of nowhere. Use commas inside the parens and run the style scan in `scripts/wiki-lint.py` rather than eyeballing it.
- Wikilink the first mention of any page that exists or should exist. A red link is a to-do, not a mistake.

## Retrieving a source the platform blocks

Manual sessions only, since the ingest run has no network. Reddit answers 403 to `web_extract` and to `curl` with a browser user agent, on both the HTML and the `.json` endpoint. The body is still available through the PullPush archive, which indexes submissions and comments:

```bash
curl -sS "https://api.pullpush.io/reddit/search/submission/?ids=<BASE36_ID>" -o pp.json
```

Fields worth taking: `title`, `author`, `created_utc` (convert with `date -r <epoch> -u`), `selftext` (the body with markdown intact), `score`, `num_comments`, `subreddit`, `permalink`. The base36 id is the segment after `/comments/` in the URL. Parse with `json.load` and print the fields rather than grepping the payload.

When a fetch fails, an archive body is the real text and the score it reports is evidence about how much the post was vetted. Paraphrasing from general knowledge is not an acceptable substitute.

## Reporting back

Lead with what was filed and where (a small table by layer reads well), then the corrections found while checking the source against the digest. The deltas are the valuable part: an added tool, a sharpened claim, a date that moves the source out of the present. Say which page carries each correction.
