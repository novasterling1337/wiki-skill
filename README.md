# wiki-skill

A [Hermes Agent](https://github.com/NousResearch/hermes-agent) skill that turns Karpathy's [llm-wiki](https://gist.github.com/karpathy/442a6bf555914893e9891c11519de94f) pattern into a working procedure, plus a deterministic health check for the vault it maintains.

The idea it encodes: the wiki is a persistent, compounding artifact that the agent writes and maintains. Raw sources stay immutable, every claim traces to a source page, and an answer worth keeping gets filed instead of dying in chat.

## What is in here

| Path | What it is |
| --- | --- |
| `SKILL.md` | the skill: triggers, vault contract, ingest / query / lint operations, invariants, style |
| `references/ingest.md` | the long ingest procedure: digest vs source, recomputing arithmetic, `[?]` premises, corpus moves, blocked sources |
| `scripts/wiki-lint.py` | the health check, stdlib only, no network, no LLM |
| `scripts/wiki-ingest.sh` | cron entry point that drains the drop zone: hash, dedupe, one agent session, verify |
| `tests/selftest.py` | builds throwaway vaults and asserts every check fires |

## Install

Any of these, into `${HERMES_HOME:-$HOME/.hermes}/skills/`:

```bash
# git checkout, easiest to keep current
git clone https://github.com/novasterling1337/wiki-skill \
  "${HERMES_HOME:-$HOME/.hermes}/skills/note-taking/wiki"

# or from the raw URL (public repos only), then verify the files landed
hermes skills install https://raw.githubusercontent.com/novasterling1337/wiki-skill/main/SKILL.md
ls "${HERMES_HOME:-$HOME/.hermes}/skills/note-taking/wiki"/{scripts,references}
```

Then in a session: `/wiki file this`, `/wiki what do we know about X`, `/wiki lint the wiki`. The description also triggers on plain requests.

## Configure

Three paths, in `${HERMES_HOME:-$HOME/.hermes}/.env`:

```
WIKI_VAULT=$HOME/Library/Mobile Documents/com~apple~CloudDocs/Obsidian/Wiki
WIKI_RAW=$HOME/Library/Mobile Documents/com~apple~CloudDocs/Obsidian/Wiki Raw
WIKI_INGEST=$HOME/Library/Mobile Documents/com~apple~CloudDocs/Obsidian/Wiki Ingest
```

The skill carries no content of its own. Point it at any directory that follows the layer contract: `sources/`, `entities/`, `concepts/`, `ideas/`, `syntheses/`, plus `index.md`, `log.md`, `schema.md`.

The archive and the drop zone live *outside* the vault on purpose. Sources read once do not belong in the graph, the search index and the backlink panel of every page built from them. `Wiki Raw/` holds the sources verbatim, `Wiki Ingest/` is where documents are dropped for the cron job to file.

## The health check

```bash
python3 "${HERMES_HOME:-$HOME/.hermes}/skills/note-taking/wiki/scripts/wiki-lint.py" \
  [--vault PATH] [--raw PATH] [--new-page REL_PATH ...] [--json]
```

| Section | Reports |
| --- | --- |
| links | `[[Page]]` with no page behind it |
| markers | `[[?]]` written as a link instead of plain text |
| index: page not listed | a page the index never mentions |
| index: entry with no page | an index line pointing at nothing |
| orphans | a page with no inbound link from another page |
| schema | frontmatter keys, `type` vs directory, title vs filename vs H1, status vocabulary, date format |
| duplicate page names | the same concept written twice in two layers |
| stale | a page whose `updated` predates a source it cites |
| raw: cited but missing | a page pointing at `Wiki Raw/<file>` when no such file is on disk |
| raw: archived but never cited | an archived source no page refers to (reported, not fatal) |
| raw: archive inside the vault | a `raw/` directory in the vault, which defeats the separation |
| style | em dash, semicolon and hashtag counts on the pages you name with `--new-page` |

Exit 1 on anything except the style survey over pre-existing pages and the uncited-archive survey. The raw checks are skipped unless `--raw` is passed.

Pages are indexed by path, not by name, so two pages sharing a name are both checked and reported rather than one silently shadowing the other. Wikilinks resolve by name, the way Obsidian resolves them.

Two findings are expected and neither is a failure: an image embed inside an archived text resolves only when the archive is opened as a vault, and older `index.md` files predate the em-dash rule.

### Prove it works

```bash
python3 tests/selftest.py
```

Builds a clean vault (must report 0 findings) and a vault with ten planted faults (must report all ten and exit 1).

## Why lint is a script and not a prompt

Asking a model to health-check a wiki is how you get plausible findings that do not exist and miss the ones that do. Broken links, index drift and duplicate names are string comparisons. Keep them deterministic, reserve the model for judgment calls the script cannot make.

## Provenance

The pattern is Karpathy's, the procedure here is what survived contact with a real vault: filings that drifted from their sources, a digest that promoted a paraphrase to evidence, drafts whose revision order contradicted mtime. The linter follows the example of `lnk stale --wiki` and similar work in the gist's comment thread.

## License

MIT. See `LICENSE`.
