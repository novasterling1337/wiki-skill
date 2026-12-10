---
name: wiki
description: "Use when filing, querying or linting the LLM wiki vault."
version: 1.0.0
author: Nova Sterling
license: MIT
platforms: [macos]
metadata:
  hermes:
    tags: [wiki, obsidian, llm-wiki, knowledge-base, ingest, query, lint]
    related_skills: [obsidian]
---

# Wiki

The LLM-maintained wiki, built on Karpathy's llm-wiki pattern. You source, direct and ask. The agent writes every page, keeps the cross-references, and owns the bookkeeping. The value is that a page read once never has to be re-derived.

This skill exists so a wiki request never needs re-explaining: which vault, which layer a record belongs to, and what has to be true before the filing counts as done.

## When to Use

Any request about the wiki vault, whether or not the word wiki is said:

- `/wiki <instruction>`, "file this", "add this to the wiki", "process this record", "ingest this"
- "what do we know about X", "compare A and B", "pull together everything on Y"
- "lint the wiki", "health check", "what's missing"
- "where does X live", "what is in this vault"
- a source, link or note arrives with "put this somewhere" and the wiki is its home

Not this skill: the `Work` vault (tasks, essays, writings) is `obsidian` and `pm-tasks`. Obsidian mechanics on any vault (resolving a path, registering a vault, moving folders) stay in `obsidian`.

## Vault

One Obsidian vault, three folders inside it. Four paths come from the environment, set once in `${HERMES_HOME:-$HOME/.hermes}/.env`:

```
WIKI_ROOT=$HOME/Library/Mobile Documents/com~apple~CloudDocs/Obsidian/Wiki
WIKI_PAGES=$HOME/Library/Mobile Documents/com~apple~CloudDocs/Obsidian/Wiki/wiki
WIKI_RAW=$HOME/Library/Mobile Documents/com~apple~CloudDocs/Obsidian/Wiki/raw
WIKI_INGEST=$HOME/Library/Mobile Documents/com~apple~CloudDocs/Obsidian/Wiki/ingest
```

```
Wiki/            the vault, opened in Obsidian
  ingest/        drop zone, documents wait here
  raw/           sources, verbatim and immutable
  wiki/          the agent's pages
    maps/        one entry point per topic
```

The separation that matters is `wiki/` against the other two. Pages are what the agent reasons over and cites, and a source sitting among them enters every search result and backlink panel for no gain. Keeping `raw/` and `ingest/` in the same vault is deliberate: you drop documents and read sources from Obsidian without a second window.

This checkout is itself a git repo, published as github.com/novasterling1337/wiki-skill. `git pull` inside it is the update path, and any machine installs it by cloning that repo into `${HERMES_HOME:-$HOME/.hermes}/skills/note-taking/wiki`.

The same repo is cloned on more than one machine and the vault between them is iCloud-synced, so pages sync and the skill does not. The cron jobs run on macmini's Hermes. Editing the skill here leaves the jobs that actually fire on the old prompt and the old linter, which shows up later as pages with no `topics:` and no complaint until a full lint. `references/maintenance.md` carries the sequence: syntax gate, dry-run both entry points, deploy with `install.sh`, prove it by comparing script hashes on both hosts, and, when he asks for a commit or a push, commit locally and carry the bundle to macmini, whose SSH key is the only one that can push.

With nothing set, both scripts fall back to those iCloud paths. Resolve the vault before the first write rather than trusting the fallback: Obsidian's own iCloud storage (`~/Library/Mobile Documents/iCloud~md~obsidian/Documents/<Vault>`) is the common container, and the `com~apple~CloudDocs` fallback is often absent, which points the scripts at a directory nobody opens. `obsidian` carries the two-container table. Any directory that follows the layer contract below works: the skill carries no content of its own. Confirm it exists before the first write. `write_file` creates missing directories, so a wrong path silently produces a second empty vault that Obsidian never shows.

The vault's own `schema.md` is the contract. Read `schema.md` and `index.md` before writing anything. If this skill and `schema.md` disagree, `schema.md` wins and this skill is patched in the same pass.

## Layers

Orientation only, `schema.md` is authoritative.

| Path | Holds | Owner |
| --- | --- | --- |
| `raw/` | the source verbatim: `*.md` at its root, `assets/` for images embedded in them, `originals/` for binary documents, `duplicates/` for repeat drops | you, immutable |
| `ingest/` | the drop zone. Documents land here, the cron job empties it | you |
| `wiki/sources/` | one page per ingested source: what it establishes, what it does not cover | agent |
| `wiki/entities/` | named things: countries, agencies, people, products, named beings | agent |
| `wiki/concepts/` | mechanisms and categories: one page per idea, durable across sources. A single-source concept page is normal | agent |
| `wiki/ideas/` | business and product concepts, each with open questions | agent |
| `wiki/syntheses/` | compositions whose subject is a question or a comparison: the integrated position, an analysis, an answer worth keeping | agent |
| `wiki/maps/` | one page per topic, the entry point a human browses | agent |
| `wiki/index.md`, `wiki/log.md`, `wiki/schema.md` | control: catalog, chronology, rules | agent |

Two axes, and only one of them is a folder. The folder encodes page type and the linter enforces it. The topic is metadata (`topics:`) resolved against `wiki/maps/`, so a page can belong to Travel and Identity at once and splitting a topic moves no files.

Page paths below are relative to `wiki/`, which is what the linter is pointed at. Source citations are written from the vault root (`raw/<file>`), because that is how they read to a human opening the vault.

## Operations

### Ingest: "file this", "add to the wiki", "process this record"

1. Read `schema.md`, `index.md`, `log.md`, and one page from each layer you are about to touch. The last filing defines the local conventions and beats inventing a better one.
2. Get the source's own text. Fetch the original rather than working from a paste of it. When the paste is the artifact (your own note, a heuristic you wrote down), the paste is the source.
3. Write `raw/<date>-<slug>.md`: one provenance line, then the body verbatim, typos and all. Append its row to `raw/manifest.tsv` in the same step, `sha256 <tab> original name <tab> date <tab> archived path`, hashing the file as written. A binary document (pdf, docx, xlsx, pptx, epub, or an image that is the document itself) is moved untouched to `raw/originals/` instead of being transcribed, and the source page points at the original. This file is immutable from here on, and a row is the only thing that ever reads it back.
4. Write `sources/<date> <Title>.md`: what it establishes, what it does not cover, how strong the provenance is.
5. Write or update every page the claims touch in `entities/`, `concepts/`, `ideas/`. Split by mechanism, not by the source's own headings.
6. Set `topics:` on every page you wrote or touched, then add each one to each named map with a one-line reason. If the topic has no map yet, create `maps/<Topic>.md` in this same pass: an orientation line, the pages by layer, and what the topic is still missing. A topic without a map is a lint failure, and so is a page its own map does not list.
7. Update `index.md`, one line per new page, and append `## [YYYY-MM-DD] ingest | <title>` to `log.md`.
8. Run the lint below on the pages you wrote, fix what it reports, then report what was filed as a small table by layer plus any delta found between the source and the paste.

Before the first ingest of a session, read `references/ingest.md`. It carries the procedures that decide whether the filing is right: recomputing arithmetic, `[?]` for an unsourced premise, commercial interest, moving a corpus of drafts in, retrieving a blocked source, provenance strength.

### Apple Notes as a source

Mario's standing convention: every note filed from Apple Notes gets the text `#wikid` appended to its body, so he can see at a glance which notes have been processed. Do it as the last step of the filing, after the pages and the lint, and verify with `note.body().indexOf('#wikid') >= 0`.

- Append, never rewrite. `n.body = n.body() + '<div>#wikid</div>'` preserves the title line, so the derived note name does not change. Setting a body without the title line renames the note.
- Notes re-serialises the HTML on write, so the body grows by a few hundred characters. Diff the plaintext before and after, not the byte count, and confirm the tables (`<object>`) survive.
- His `Wiki'd` folder is a **smart folder**, not a container. Notes cannot be moved into it (`move` trashes them), and its query is not exposed to scripting: adding `#wikid` does not make the folder list a note. Do not treat the folder's contents as the record of what has been filed. The tag text and `log.md` are the record.
- Never archive his identifying details. When a note carries a company name, phone number, address, or a question written for a named person, file a redacted copy with each removal marked inline, and say on the source page and in the reply that the archived copy is not verbatim.

### Draining the drop zone (cron)

`scripts/wiki-ingest.sh` is the cron entry point: it scans `ingest/`, hashes each file, moves anything already recorded in `raw/manifest.tsv` to `raw/duplicates/`, and exits silently when nothing is waiting. Zero model spend on a quiet tick. When documents are waiting it starts one session with the file list and the rules above, so the same procedure runs whether a drop arrived at 3 a.m. or a source arrives in chat.

The split is by judgement, and it decides what the agent can do. The script does everything mechanical before any session starts: the 60-second settle window that stops it reading a half-copied file, the `*.icloud` placeholders it asks the daemon to download, the manifest dedupe, the credential and identity scan, the archiving, the byte-for-byte verification of the archived copy, the manifest row, and the deletion of the drop-zone file. The agent writes pages and nothing else, because it is started with `-t file,skills,todo`: no terminal, no code execution, no network. "Nothing lands outside `wiki/`" is a property of the toolset rather than a sentence in a prompt.

`HERMES_WRITE_SAFE_ROOT` does not help here and should not be added: a session started from the CLI still executes its file tools inside the already-running gateway process, which never sees an environment variable set on the invoking command. Tested by setting the variable to exclude the vault and writing to it anyway, twice, with two different roots. So the second half is a check rather than a fence: after the session the script looks for files newer than a marker in the directories where a stray write would matter and where nothing else routinely writes, `~/Documents`, `~/Desktop`, `~/Downloads`, `~/.ssh`, `~/.dotfiles` and `~/Source`, and fails the run if it finds one. Hermes state is excluded because the gateway writes its own logs and skill caches there, and the Work vault is logged rather than failed because Obsidian and its task plugins rewrite files constantly. The first version of that check watched whole trees and produced ten false positives in a single run, which is worse than no check.

The scan runs before the per-run cap, so a parked file never takes one of the four slots. A file matching a credential pattern (private keys, GitHub and OpenAI style tokens, Slack, AWS, Google, Telegram bot tokens, 1Password secret keys, extended private keys, WIF keys, passport MRZ, card and Taiwan ID numbers) is moved to `ingest/_flagged/` and never archived: a key in `raw/` is a key in iCloud forever. A filename that reads like a personal document (`passport`, `arc`, `statement`, `invoice`, `medical`, and the like) only raises a warning, because the content scan is what catches the numbers and an article about banks is not a bank statement.

The linter is the script's job too, since the agent has no shell to run it. After the session it stamps the derived keys, runs the lint, and on any finding hands them back for exactly one repair pass with the findings in the prompt. A run that still fails exits 1 with the findings on stdout, so a broken filing shows up in cron history instead of passing silently.

Success is a page, not a claim. A document archived without a `sources/` page stays in `state/wiki-ingest-pending.tsv` and is reported on every run until the page exists. A document that cannot be read still gets its page, saying what it is and what could not be read, because the bytes are already in the archive and the page is the only record that they exist.

Names starting with `_` or `.` are never ingested, which is how to park a file or leave a note in the folder.

Cron resolves script names under `${HERMES_HOME:-$HOME/.hermes}/scripts/` and the engine refuses paths outside it, so the deployed file is a real copy. After editing `scripts/wiki-ingest.sh`, run `scripts/install.sh`: it copies, compares sha256, and fails if the copy drifted. Ingesting by hand keeps the same contract: archive first, verify the archived copy byte for byte, delete the drop-zone file only after that, then write the pages.

### Repairing drift (cron, weekly)

`scripts/wiki-lint-weekly.sh`, Sundays 04:00. The ingest job lints only the pages it just wrote, so nothing audited the vault as a whole and drift accumulated unexamined. This job runs the full lint and, when it fails, starts one session that repairs what is mechanical and reports the delta.

A clean vault is silent and costs nothing: the linter exits 0, the script prints nothing, cron sends nothing. Findings that are reported but not fatal (`RAW_UNCITED`, the style survey) are exactly that: no session, no message.

The repair pass runs without a shell (`-t file,skills,todo`), just like ingest. Before the exit check (and again after any repair pass), the script runs `--stamp --sync-index` deterministically so pure `index.md` drift and derived frontmatter keys resolve at zero model cost. The repair pass fixes frontmatter, type against the directory, title and `# H1` against the filename, date format, a `sources:` path rewritten as a wikilink, a `status` that the evidence arithmetic contradicts, a one-sided `supersedes:`/`superseded_by:` or `contradicts:` pair, a contested page missing from its map's `## Open contradictions`, a `> [!warning]` label that is not `Contradiction` or `Evidence`, and an orphan given one inbound link from a related page. It refuses deletions, renames, edits to `raw/`, bumping `updated` on a stale page without re-reading the new source, invented facts to make a red link resolve, and resolving a contradiction. Anything left is listed with a reason and the job exits 1.

It also rotates the log. `scripts/wiki-log-rotate.py` moves the oldest entries out of `log.md` into `wiki/log/YYYY-MM.md` once the log passes 20,000 characters, keeping the last ten entries in place whatever the size. Rotation runs before the lint, so the repair session reads a bounded log. A quiet rotation moves nothing and prints nothing.

It takes the ingest job's lock (`$STATE/wiki-ingest.lock.d`), so a repair pass never lands on pages a filing pass is writing, and it waits up to 15 minutes for an in-flight ingest rather than skipping the week. `--dry-run` lints and prints without starting a session.

### Query: "what do we know about X", "compare A and B"

1. `index.md` first, then the pages it points to. Do not grep the vault before reading the index. The index catalogs by type and it is kept current.
2. For a domain question, open the topic's map next. The map holds the whole topic in one place and ends with its gaps, so read it before drilling into pages.
3. Answer with citations by page name.
4. If the answer is worth keeping (a comparison, a synthesis, a connection found), file it in `syntheses/` with its index line, its `topics:`, its lines in every map it names, and a log entry. An answer that stays in chat does not compound.
5. Whatever the wiki does not support is said out loud, and marked `[?]` if it gets written.

### Lint: "lint the wiki", "health check"

```bash
python3 "${HERMES_HOME:-$HOME/.hermes}/skills/note-taking/wiki/scripts/wiki-lint.py"
```

Read the findings, fix what is unambiguous, ask about the rest. Report counts before and after. A clean run is a finding worth stating.

Placement is part of what it checks, because nothing else can: a page with no `topics:`, a topic with no map, a page its own map does not list, a map entry whose page does not name that topic, and a concept, entity, idea or synthesis that cites no source.

The map check runs both ways because both mistakes are silent. A page missing from its own map is invisible to whoever browses the topic. A map listing a page that never names the topic is the ghost of a topic that was folded away: the map file survives, no `topics:` value points at it, and nothing but the index notices.

Two numbers in a clean run are worth reading rather than skipping. The stale check follows `sources:` to the raw document, so it catches a concept page written before the document behind it, and a source page corrected after the pages resting on it. The gap survey counts `[?]` markers per page: those are the premises the vault itself says it cannot back, and the count is the only coverage measure it has.

### Questions about the vault itself: "where does X live", "what is in here"

Read `index.md` and answer. Structure questions do not write.

A question answered from pages does write one log line: the question, the pages read, the pages cited, the number of raw documents opened. It costs nothing and it is the only record of which pages an answer actually used, so a page that exists but never gets read becomes visible instead of inferred. Three or more raw documents in one answer is a synthesis the vault should keep, not a question it finished.

### Structural review: "is this the right folder", "should the structure be different"

Analyze only. A structure question is answered, not acted on, and no page moves until the user picks an option. The question is placement and the lint cannot answer it.

1. Read `schema.md` and `index.md`. The layer definitions in the schema are the standard every page is judged against, not a taxonomy you invent for the review.
2. Run the full lint. A clean vault is the normal starting state for this question, because the lint checks form and never placement. Report it in one line and move on instead of treating zero findings as an answer.
3. Build the link graph before forming an opinion. Count inbound links per page, and outbound links excluding its own source page. A page whose only outbound edge is its source and whose only inbound edge is `index.md` is a leaf, and a single-source leaf is an analysis of that source rather than a shared concept. That distinction decides most placement calls, and it is invisible in the page text.
4. Group the pages by domain by hand, then count pages and words per domain. A layer holding several unrelated domains in one flat folder is the finding, and the counts are how it gets shown rather than asserted.
5. Check the signals the lint ignores: an `index.md` line describing a page as "the synthesis" while it sits in `concepts/`, headings like `The numbers, checked` or `Why it survives anyway`, an identical `sources:` list repeated across four or more pages, a layer that is empty while an obvious member sits elsewhere. Each is a page filed by shape rather than by claim.
6. Answer with the verdict first, then a per-page keep, move, merge or retype table, then the structural options with the cost of each. Close on the single decision that unblocks the rest, because a structure review that ends in an open question leaves every page where it was.

`references/typefold.md` carries the Wiki vault's Typefold settings, the quit-edit-relaunch sequence that survives Obsidian's in-memory settings, and the `folderNotes: "none"` rule that stops it writing folder cards into the page folders.

`references/placement.md` carries the layer fit test, the misfile shapes to look for, and the structural options for a folder that has outgrown being flat.

### Moving a corpus in

A folder of drafts is its own job: inventory first, one `raw/` file per draft, one source page per piece, verify the copy before anything is deleted. `references/ingest.md` covers it. Deleting the source folder is the last step, after the copy is verified.

## Invariants

- `raw/` is immutable once written. Every correction lands on a wiki page, never on an archived source.
- Every source page's `sources:` is a wikilink to its archived note. A path instead of a link is a lint finding, because Obsidian cannot follow it. An empty list on a concept, entity, idea or synthesis page is now a finding too (`SOURCES_EMPTY`), because that page asserts without provenance. Maps are exempt.
- Nothing the agent writes lands outside `wiki/`. `raw/` and `ingest/` are yours to fill.
- Every write ends with four things: the page, its `index.md` line, its line in every map its `topics:` names, its `log.md` entry. A page absent from the index is invisible to the next read, and a page absent from its map is invisible to a human browsing.
- A folder means page type and nothing else. Topic never becomes a folder, because a page can sit in two topics and a folder cannot hold it in both.
- Frontmatter is `title, type, status, created, updated, sources, tags, topics`. `type` matches the directory, `status` is `seed | growing | stable`, dates are `YYYY-MM-DD`, `topics` names at least one entry in `maps/`.
- `sources` holds wikilinks. On a source page it points at the archived note, `"[[2026-11-28-tdac-official-faq]]"`, because the archive is inside the vault and Obsidian resolves it. On any other page it points at the source pages the claims rest on. A backticked `raw/<file>` is prose and never replaces this entry: it clicks nowhere, so the linter reports `SOURCE_NOT_LINK`.
- Wikilink the first mention of any page that exists or should exist. A red link is a to-do, not a mistake.
- Two pages disagreeing is information. Flag it on both with a `> [!warning] Contradiction` callout carrying the date it was left unresolved, name the other page in `contradicts:`, and list the pair under `## Open contradictions` in the topic map. Do not overwrite. The only other warning label is `Evidence`: the label is the key that finds every disagreement in the vault, so a free-form one is a lint finding.
- `status` is arithmetic, not judgement: one source is `seed`, two is `growing`, three or more with no `[?]` is `stable`, and a page whose evidence drops below the bar drops with it. `sources/`, `ideas/` and maps are exempt because their completeness is not a count.
- The vault does not hold personal documents by default. A passport, a residence permit, a bank or medical record is not a wiki source: if one arrives, park it in `ingest/_flagged/`, archive nothing, and ask. Pages that predate the rule (`Taiwan ARC`, the Bitcoin inheritance note) stay, since removing them is the owner's call and not a cleanup. The ingest scan enforces the credential half automatically and warns on the filename half.
- Never invent a number, date, fee, or legal requirement. When a fact decides something and no source backs it, say that in the page and in the reply.
- A precise number stays in the document that carries it, named by its `raw/<file>` locator, not copied into the page. The copy is the version nobody re-checks.
- Quote before you claim. Every finding names a file and quotes the sentence it rests on verbatim. A quote that is not in the file is a finding you do not make, and this rule is what keeps a plausible-sounding report from being a fabricated one.

## Style

No em dashes, no semicolons, no hashtags, no closing line that explains why the fact mattered. Bold the term, then explain it. Tables for comparisons across cases. Older pages carry em dashes from before the rule: write new pages clean, do not retrofit the old ones.

## Verification

```bash
python3 "${HERMES_HOME:-$HOME/.hermes}/skills/note-taking/wiki/scripts/wiki-lint.py" \
  --vault "$WIKI_PAGES" --raw "$WIKI_RAW" --stamp --sync-index \
  --new-page "sources/2026-11-28 Title.md" --new-page "concepts/Some Page.md"
```

`--stamp` writes five derived keys into the frontmatter of every content page whose values changed: `evidence` (newest document under the page, followed through `sources:` to the `raw/` date), `stale`, `drift`, `gaps`, `cited`. Frontmatter only, never the body, and never `updated`, because a stamp that moved `updated` would make every page look freshly reviewed and the staleness check meaningless. `--sync-index` deterministically regenerates `index.md` from page frontmatter in the schema's catalogue format, eliminating status/topic drift between pages and the index. Both writes are diffs, so a run that changes nothing writes nothing. Maps are skipped by `--stamp`. Both cron jobs run `--stamp --sync-index` deterministically.

Checks broken wikilinks, `[[?]]` markers, orphans, index presence and metadata drift (`INDEX_DRIFT`), stray markdown files outside the six layers (`STRAY_FILE`), frontmatter and type mismatches, duplicate page names, pages older than the evidence under them (followed through the source pages they cite to the raw document), `raw/<file>` paths that are not on disk, source pages with no link to their document, `sources:` entries that are not wikilinks or resolve to nothing, pages with no `topics:`, topics with no map, pages missing from their own map, map entries whose page does not name the topic (`MAP_ENTRY_OFFTOPIC`), concept, entity, idea and synthesis pages with an empty `sources:`, archived sources whose content no longer matches the manifest hash, archived files that no manifest row records (`RAW_NO_ROW`, fatal: a row is the only thing that ever reads the bytes back), `status` that the evidence arithmetic contradicts (including `stable` pages that still carry `[?]`), a `supersedes:` entry that resolves to nothing or is recorded on one side only, a one-sided `contradicts:` entry (`CONTRADICTION_ONESIDED`), a contested page that is not under `## Open contradictions` in its map, a warning callout labelled anything other than `Contradiction` or `Evidence`, the one-source-to-three-concept-pages fanout, `[?]` counts per page, and style counts on the pages you name. A wikilink resolves against an archived binary too, so a pdf or an epub in `raw/originals/` is a citation like any other. Exits 1 on anything except the style survey, the uncited-archive survey, the manifest-drift survey and the gap survey.

The manifest hashes the dropped document, and an archive is allowed to carry one provenance paragraph above it. The check strips that paragraph when it opens with `Source:` or `Dropped into`, so a reconcile means the body is byte-identical; any other difference is reported as drift. One archive in this vault carried exactly such a header, 171 bytes, and the body under it hashed to the manifest value.

Drift walks manifest to disk, so it only asks whether a recorded file still hashes. Coverage walks the other way and is fatal: every file under `raw/` needs its own row except `assets/` (images inside a text whose row covers the document), `duplicates/` (repeat drops the first row hashes), and names starting with `_` or `.`. Without it an archive filed by hand was invisible to every check, which is how one kit sat unrowed through a string of clean runs.

Two findings are expected and neither is a failure. An image embed inside an archived text (`![[cover.jpg]]`) now resolves from anywhere in the vault, so it only shows up if the asset is missing. `index.md` predates the em-dash rule and its bullet delimiter is an em dash.

## Pitfalls

- Do not hand-edit the derived keys (`evidence`, `stale`, `drift`, `gaps`, `cited`). They are written by the linter, and a hand-written value is a claim nothing re-checks. If a page's health is wrong, fix the page.
- Do not name the schema file `AGENTS.md` or `CLAUDE.md`. Both are protected: `write_file` blocks on an approval prompt, and a protected write batched inside `execute_code` dies at the 300s timeout and loses the rest of the cell.
- Do not write pages into `raw/` or `ingest/`. The split only holds if `wiki/` is the sole output of a run, and a page filed among the sources will be re-read as a source by the next pass. A folder-note plugin will happily drop a card there: `ingest/ingest.md` is picked up by the cron, because it ingests every file whose name does not start with `_` or `.` and has no size floor, so a 0-byte card becomes an archived source. Exempt `raw` and `ingest` as folders in any such plugin, following the folder-note-plugins reference in the `obsidian` skill.
- Do not delete a drop-zone file before its archived copy is verified. For a few seconds there are two copies with the same hash, and that overlap is the only safe window to delete in.
- Do not archive a document by hand without appending its manifest row in the same pass. Drift only reads rows, so an unrowed archive is a file nothing verifies while every page citing it looks checked, and the run now fails with `RAW_NO_ROW` until the row exists.
- Do not run git inside the vault. It is an iCloud-synced tree and a `.git` directory there fights the sync daemon. If history is wanted, the worktree lives outside iCloud with `GIT_DIR` pointing at a bare repo there.
- This vault is the store on disk. Do not go looking for a sync service behind it, and do not read an error from a dead endpoint as "the store is empty".
- A digest is not a source. When a summary is pasted, fetch the original, compare, and report the drift while filing.
- Do not add a page without adding it to its map in the same pass. The weekly job will find it, but the repair session costs a model run to do what a single line would have done.
- The linter's `--vault` is the **pages root** (`wiki/`), not the directory that contains it. Point it one level too high and every page's layer falls outside `CONTENT_DIRS`, so every content check prints "none" and the run reports a clean vault it never read. Confirm with the `pages:` line: it must show non-zero counts per layer. A run whose layer counts are all 0 is a false clean.
- Any markdown file under `wiki/` outside the six layer directories, the three control files, and `log/` is reported as `STRAY_FILE`. Non-markdown stray files (`.txt`, `.base`) are still outside the linter's walk, so check the root directory when tidying.
- Do not rename a map file. The filename is the topic's identity: every page says `topics: [Travel]`, and renaming `maps/Travel.md` turns each of them into `TOPIC_NO_MAP`. Change the pages and the map together, or not at all.
- Do not put content in `maps/`. A map is an index with reasons, not a place to argue. Content goes in a concept, an idea or a synthesis, and the map links to it.
- Do not name a page or a source after the folder that holds it. `concepts/concepts.md` is an Obsidian folder card from a folder-note plugin, not a page, and `wiki-lint.py` skips any note whose stem matches its parent directory on both the pages walk and the raw walk, so the skip holds wherever the plugin regenerates one. A real page with that name would vanish from every check.
- Never let a folder-note plugin fold `index.md`, `log.md` or `schema.md` into same-named folders. The skip above then swallows the control files themselves: the run reports fewer pages, `SCHEMA: index.md not found`, and every index-drift check goes inert instead of failing loudly. After installing Folder Nodes or Folder Note Revamped, put those three names in the plugin's leaf exemptions. Undo a fold with file moves (note back to `wiki/`, then `rmdir` the folder), then confirm the page count and a zero-finding lint before calling it repaired.
- Do not invoke the repo copy of a script until it is executable. `install.sh` chmods the deployed copy, so the cron job works while a manual `scripts/wiki-lint-weekly.sh --dry-run` dies with permission denied, which reads like a broken script rather than a missing mode bit.
- Semicolons creep in through long parenthetical lists of tools or studies. Run the style check rather than eyeballing it.
