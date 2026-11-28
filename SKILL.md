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

The vault path comes from `$WIKI_VAULT`. Set it once in `${HERMES_HOME:-$HOME/.hermes}/.env`:

```
WIKI_VAULT=$HOME/Library/Mobile Documents/com~apple~CloudDocs/Obsidian/Wiki
```

This checkout is itself a git repo, published as github.com/novasterling1337/wiki-skill. `git pull` inside it is the update path, and any machine installs it by cloning that repo into `${HERMES_HOME:-$HOME/.hermes}/skills/note-taking/wiki`.

With nothing set, `scripts/wiki-lint.py` falls back to that iCloud path. Any directory that follows the layer contract below works: the skill carries no content of its own. Resolve the path and confirm it exists before the first write. `write_file` creates missing directories, so a wrong path silently produces a second empty vault that Obsidian never shows.

The vault's own `schema.md` is the contract. Read `schema.md` and `index.md` before writing anything. If this skill and `schema.md` disagree, `schema.md` wins and this skill is patched in the same pass.

## Layers

Orientation only, `schema.md` is authoritative.

| Path | Holds | Owner |
| --- | --- | --- |
| `raw/` | the source verbatim, images in `raw/assets/` | you, immutable |
| `sources/` | one page per ingested source: what it establishes, what it does not cover | agent |
| `entities/` | named things: countries, agencies, people, products | agent |
| `concepts/` | mechanisms that outlive any one entity | agent |
| `ideas/` | business and product concepts, each with open questions | agent |
| `syntheses/` | answers worth keeping, filed back instead of left in chat | agent |
| `index.md`, `log.md`, `schema.md` | control: catalog, chronology, rules | agent |

## Operations

### Ingest: "file this", "add to the wiki", "process this record"

1. Read `schema.md`, `index.md`, `log.md`, and one page from each layer you are about to touch. The last filing defines the local conventions and beats inventing a better one.
2. Get the source's own text. Fetch the original rather than working from a paste of it. When the paste is the artifact (your own note, a heuristic you wrote down), the paste is the source.
3. Write `raw/<date>-<slug>.md`: one provenance line, then the body verbatim, typos and all. This file is immutable from here on.
4. Write `sources/<date> <Title>.md`: what it establishes, what it does not cover, how strong the provenance is.
5. Write or update every page the claims touch in `entities/`, `concepts/`, `ideas/`. Split by mechanism, not by the source's own headings.
6. Update `index.md`, one line per new page, and append `## [YYYY-MM-DD] ingest | <title>` to `log.md`.
7. Run the lint below on the pages you wrote, fix what it reports, then report what was filed as a small table by layer plus any delta found between the source and the paste.

Before the first ingest of a session, read `references/ingest.md`. It carries the procedures that decide whether the filing is right: recomputing arithmetic, `[?]` for an unsourced premise, commercial interest, moving a corpus of drafts in, retrieving a blocked source, provenance strength.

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

- `raw/` is immutable once written. Every correction lands on a wiki page, never on the raw file.
- Every write ends with three things: the page, its `index.md` line, its `log.md` entry. A page absent from the index is invisible to the next read.
- Frontmatter is `title, type, status, created, updated, sources, tags`. `type` matches the directory, `status` is `seed | growing | stable`, `sources` is a list of `"[[source page]]"` strings, dates are `YYYY-MM-DD`.
- Wikilink the first mention of any page that exists or should exist. A red link is a to-do, not a mistake.
- Two pages disagreeing is information. Flag it on both with a `> [!warning] Contradiction` callout carrying the date it was left unresolved. Do not overwrite.
- Never invent a number, date, fee, or legal requirement. When a fact decides something and no source backs it, say that in the page and in the reply.

## Style

No em dashes, no semicolons, no hashtags, no closing line that explains why the fact mattered. Bold the term, then explain it. Tables for comparisons across cases. Older pages carry em dashes from before the rule: write new pages clean, do not retrofit the old ones.

## Verification

```bash
python3 "${HERMES_HOME:-$HOME/.hermes}/skills/note-taking/wiki/scripts/wiki-lint.py" \
  --new-page "sources/2026-11-28 Title.md" --new-page "concepts/Some Page.md"
```

Checks broken wikilinks, `[[?]]` markers, orphans, index drift, frontmatter and type mismatches, duplicate page names, pages citing a source newer than themselves, and style counts on the pages you name. Exits 1 on anything except the style survey.

Two findings are expected and neither is a failure. An image embed in `raw/` (`![[cover.jpg]]`) resolves in Obsidian but not to a page name. `index.md` predates the em-dash rule and its bullet delimiter is an em dash.

## Pitfalls

- Do not name the schema file `AGENTS.md` or `CLAUDE.md`. Both are protected: `write_file` blocks on an approval prompt, and a protected write batched inside `execute_code` dies at the 300s timeout and loses the rest of the cell.
- Do not run git inside the vault. It is an iCloud-synced tree and a `.git` directory there fights the sync daemon. If history is wanted, the worktree lives outside iCloud with `GIT_DIR` pointing at a bare repo there.
- This vault is the store on disk. Do not go looking for a sync service behind it, and do not read an error from a dead endpoint as "the store is empty".
- A digest is not a source. When a summary is pasted, fetch the original, compare, and report the drift while filing.
- Semicolons creep in through long parenthetical lists of tools or studies. Run the style check rather than eyeballing it.
