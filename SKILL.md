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
```

The separation that matters is `wiki/` against the other two. Pages are what the agent reasons over and cites, and a source sitting among them enters every search result and backlink panel for no gain. Keeping `raw/` and `ingest/` in the same vault is deliberate: you drop documents and read sources from Obsidian without a second window.

This checkout is itself a git repo, published as github.com/novasterling1337/wiki-skill. `git pull` inside it is the update path, and any machine installs it by cloning that repo into `${HERMES_HOME:-$HOME/.hermes}/skills/note-taking/wiki`.

With nothing set, both scripts fall back to those iCloud paths. Any directory that follows the layer contract below works: the skill carries no content of its own. Resolve the path and confirm it exists before the first write. `write_file` creates missing directories, so a wrong path silently produces a second empty vault that Obsidian never shows.

The vault's own `schema.md` is the contract. Read `schema.md` and `index.md` before writing anything. If this skill and `schema.md` disagree, `schema.md` wins and this skill is patched in the same pass.

## Layers

Orientation only, `schema.md` is authoritative.

| Path | Holds | Owner |
| --- | --- | --- |
| `raw/` | the source verbatim: `*.md` at its root, `assets/` for images embedded in them, `originals/` for binary documents, `duplicates/` for repeat drops | you, immutable |
| `ingest/` | the drop zone. Documents land here, the cron job empties it | you |
| `wiki/sources/` | one page per ingested source: what it establishes, what it does not cover | agent |
| `wiki/entities/` | named things: countries, agencies, people, products | agent |
| `wiki/concepts/` | mechanisms that outlive any one entity | agent |
| `wiki/ideas/` | business and product concepts, each with open questions | agent |
| `wiki/syntheses/` | answers worth keeping, filed back instead of left in chat | agent |
| `wiki/index.md`, `wiki/log.md`, `wiki/schema.md` | control: catalog, chronology, rules | agent |

Page paths below are relative to `wiki/`, which is what the linter is pointed at. Source citations are written from the vault root (`raw/<file>`), because that is how they read to a human opening the vault.

## Operations

### Ingest: "file this", "add to the wiki", "process this record"

1. Read `schema.md`, `index.md`, `log.md`, and one page from each layer you are about to touch. The last filing defines the local conventions and beats inventing a better one.
2. Get the source's own text. Fetch the original rather than working from a paste of it. When the paste is the artifact (your own note, a heuristic you wrote down), the paste is the source.
3. Write `raw/<date>-<slug>.md`: one provenance line, then the body verbatim, typos and all. This file is immutable from here on. A binary document (pdf, docx, xlsx, pptx, epub, or an image that is the document itself) is moved untouched to `raw/originals/` instead of being transcribed, and the source page points at the original.
4. Write `sources/<date> <Title>.md`: what it establishes, what it does not cover, how strong the provenance is.
5. Write or update every page the claims touch in `entities/`, `concepts/`, `ideas/`. Split by mechanism, not by the source's own headings.
6. Update `index.md`, one line per new page, and append `## [YYYY-MM-DD] ingest | <title>` to `log.md`.
7. Run the lint below on the pages you wrote, fix what it reports, then report what was filed as a small table by layer plus any delta found between the source and the paste.

Before the first ingest of a session, read `references/ingest.md`. It carries the procedures that decide whether the filing is right: recomputing arithmetic, `[?]` for an unsourced premise, commercial interest, moving a corpus of drafts in, retrieving a blocked source, provenance strength.

### Draining the drop zone (cron)

`scripts/wiki-ingest.sh` is the cron entry point: it scans `ingest/`, hashes each file, moves anything already recorded in `raw/manifest.tsv` to `raw/duplicates/`, and exits silently when nothing is waiting. Zero model spend on a quiet tick. When documents are waiting it starts one session with the file list and the rules above, so the same procedure runs whether a drop arrived at 3 a.m. or a source arrives in chat.

The script owns what must be deterministic: the 60-second settle window that stops it reading a half-copied file, the `*.icloud` placeholders it asks the daemon to download, the manifest dedupe, the per-run cap, and parking a file in `ingest/_stuck/` after three failed runs. The agent owns judgment: what the document is, which pages it touches, what it does not cover. Names starting with `_` or `.` are never ingested, which is how to park a file or leave a note in the folder.

Cron resolves script names under `${HERMES_HOME:-$HOME/.hermes}/scripts/` and the engine refuses paths outside it, so the deployed file is a real copy. After editing `scripts/wiki-ingest.sh`, run `scripts/install.sh`: it copies, compares sha256, and fails if the copy drifted. Ingesting by hand keeps the same contract: archive first, verify the archived copy byte for byte, delete the drop-zone file only after that, then write the pages.

### Repairing drift (cron, weekly)

`scripts/wiki-lint-weekly.sh`, Sundays 04:00. The ingest job lints only the pages it just wrote, so nothing audited the vault as a whole and drift accumulated unexamined. This job runs the full lint and, when it fails, starts one session that repairs what is mechanical and reports the delta.

A clean vault is silent and costs nothing: the linter exits 0, the script prints nothing, cron sends nothing. Findings that are reported but not fatal (`RAW_UNCITED`, the style survey) are exactly that: no session, no message.

The repair pass fixes frontmatter, type and status against the directory, title and `# H1` against the filename, date format, a missing `index.md` line, a dangling `index.md` line, a `sources:` path rewritten as a wikilink, a wikilink typo, a stale `updated` date, and an orphan given one inbound link from a related page. It refuses deletions, renames, edits to `raw/`, invented facts to make a red link resolve, and resolving a contradiction. Anything left is listed with a reason and the job exits 1.

It takes the ingest job's lock (`$STATE/wiki-ingest.lock.d`), so a repair pass never lands on pages a filing pass is writing, and it waits up to 15 minutes for an in-flight ingest rather than skipping the week. `--dry-run` lints and prints without starting a session.

### Query: "what do we know about X", "compare A and B"

1. `index.md` first, then the pages it points to. Do not grep the vault before reading the index. The index is the map and it is kept current.
2. Answer with citations by page name.
3. If the answer is worth keeping (a comparison, a synthesis, a connection found), file it in `syntheses/` with its index line and log entry. An answer that stays in chat does not compound.
4. Whatever the wiki does not support is said out loud, and marked `[?]` if it gets written.

### Lint: "lint the wiki", "health check"

```bash
python3 "${HERMES_HOME:-$HOME/.hermes}/skills/note-taking/wiki/scripts/wiki-lint.py"
```

Read the findings, fix what is unambiguous, ask about the rest. Report counts before and after. A clean run is a finding worth stating.

### Questions about the vault itself: "where does X live", "what is in here"

Read `index.md` and answer. Structure questions do not write.

### Moving a corpus in

A folder of drafts is its own job: inventory first, one `raw/` file per draft, one source page per piece, verify the copy before anything is deleted. `references/ingest.md` covers it. Deleting the source folder is the last step, after the copy is verified.

## Invariants

- `raw/` is immutable once written. Every correction lands on a wiki page, never on an archived source.
- Every source page's `sources:` is a wikilink to its archived note. An empty list or a path instead of a link is a lint finding, because Obsidian cannot follow either and the page then has no provenance in the graph.
- Nothing the agent writes lands outside `wiki/`. `raw/` and `ingest/` are yours to fill.
- Every write ends with three things: the page, its `index.md` line, its `log.md` entry. A page absent from the index is invisible to the next read.
- Frontmatter is `title, type, status, created, updated, sources, tags`. `type` matches the directory, `status` is `seed | growing | stable`, dates are `YYYY-MM-DD`.
- `sources` holds wikilinks. On a source page it points at the archived note, `"[[2026-11-28-tdac-official-faq]]"`, because the archive is inside the vault and Obsidian resolves it. On any other page it points at the source pages the claims rest on. A backticked `raw/<file>` is prose and never replaces this entry: it clicks nowhere, so the linter reports `SOURCE_NOT_LINK`.
- Wikilink the first mention of any page that exists or should exist. A red link is a to-do, not a mistake.
- Two pages disagreeing is information. Flag it on both with a `> [!warning] Contradiction` callout carrying the date it was left unresolved. Do not overwrite.
- Never invent a number, date, fee, or legal requirement. When a fact decides something and no source backs it, say that in the page and in the reply.

## Style

No em dashes, no semicolons, no hashtags, no closing line that explains why the fact mattered. Bold the term, then explain it. Tables for comparisons across cases. Older pages carry em dashes from before the rule: write new pages clean, do not retrofit the old ones.

## Verification

```bash
python3 "${HERMES_HOME:-$HOME/.hermes}/skills/note-taking/wiki/scripts/wiki-lint.py" \
  --vault "$WIKI_PAGES" --raw "$WIKI_RAW" \
  --new-page "sources/2026-11-28 Title.md" --new-page "concepts/Some Page.md"
```

Checks broken wikilinks, `[[?]]` markers, orphans, index drift, frontmatter and type mismatches, duplicate page names, pages citing a source newer than themselves, `raw/<file>` paths that are not on disk, source pages with no link to their document, `sources:` entries that are not wikilinks or resolve to nothing, and style counts on the pages you name. Exits 1 on anything except the style survey and the uncited-archive survey.

Two findings are expected and neither is a failure. An image embed inside an archived text (`![[cover.jpg]]`) now resolves from anywhere in the vault, so it only shows up if the asset is missing. `index.md` predates the em-dash rule and its bullet delimiter is an em dash.

## Pitfalls

- Do not name the schema file `AGENTS.md` or `CLAUDE.md`. Both are protected: `write_file` blocks on an approval prompt, and a protected write batched inside `execute_code` dies at the 300s timeout and loses the rest of the cell.
- Do not write pages into `raw/` or `ingest/`. The split only holds if `wiki/` is the sole output of a run, and a page filed among the sources will be re-read as a source by the next pass.
- Do not delete a drop-zone file before its archived copy is verified. For a few seconds there are two copies with the same hash, and that overlap is the only safe window to delete in.
- Do not run git inside the vault. It is an iCloud-synced tree and a `.git` directory there fights the sync daemon. If history is wanted, the worktree lives outside iCloud with `GIT_DIR` pointing at a bare repo there.
- This vault is the store on disk. Do not go looking for a sync service behind it, and do not read an error from a dead endpoint as "the store is empty".
- A digest is not a source. When a summary is pasted, fetch the original, compare, and report the drift while filing.
- Semicolons creep in through long parenthetical lists of tools or studies. Run the style check rather than eyeballing it.
