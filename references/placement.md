# Placement

Which layer a page belongs to, and what to do when one layer has outgrown being flat. Read this during a structural review, and during an ingest when a page could plausibly be filed twice.

## The layer fit test

Each layer answers a different question. Ask the layer's question about the page, not about the source it came from.

| Layer | Question the page must answer | Misplaced when |
| --- | --- | --- |
| `sources/` | what does this document establish, and what does it not cover | it argues a position the document never took |
| `entities/` | what is this named thing | the page is about how a class of things behaves, not about one named thing |
| `concepts/` | how does this mechanism or category work across cases | the page works through one source and its claims, or composes several pages into one answer |
| `ideas/` | what could be built, and what is unknown about it | the page has no build and no open questions, only a mechanism |
| `syntheses/` | what is the answer to a question that was asked | the page is a restatement of one source |

The entity and concept line goes wrong in both directions. A category of reported beings filed as an entity is the common one, and so is a named doctrine filed as a concept. When schema.md settles it, follow that sentence. When it does not, say the line is blurred and propose the sentence rather than filing both ways.

## Misfile shapes to look for

- **The one-source leaf.** One `sources:` entry, no outbound link except that source, no inbound link except `index.md`. This is an analysis of a note. It is real work and worth keeping, but it is not a mechanism that outlives anything, so `concepts/` flatters it and the graph never uses it.
- **The split source.** Four or more pages sharing an identical `sources:` list, each mapping to one bullet of the source page's own "what it establishes" section. This is one teaching or one argument cut into siblings. The fix is a parent page or a MOC, not more siblings.
- **The synthesis in disguise.** A page that composes three concepts into one answer and is described as a synthesis in its own index line. It belongs in `syntheses/`, and an empty `syntheses/` next to a full `concepts/` is the tell.
- **The procedure in a knowledge layer.** Steps, worked conversion tables, or a setup sequence with a "recompute, do not reuse" warning. A knowledge page compounds, a procedure expires, so a procedure that instructs the reader to rebuild it every time belongs in a skill or a project note.
- **The unsourced category page.** `sources: []` with named third-party facts in the body. The linter reports this now (`SOURCES_EMPTY`), and the fix is still either cite something or mark the claims `[?]` inline.

## When a layer has outgrown flat

Three options, and the choice is the user's. Give the cost of each instead of a verdict.

| Option | What it buys | What it costs |
| --- | --- | --- |
| Topic subfolders under each layer | Browsable in the file tree | The same axis has to be mirrored in every layer or the vault is asymmetric, and Obsidian's graph, search and backlinks ignore folders, so the hierarchy earns nothing from the tool |
| A topic field in frontmatter plus one MOC page per topic | A page can sit in two topics, which folders cannot express. Works with a page that straddles two domains | Every page carries a second metadata axis, and the MOC pages need the same maintenance as `index.md` |
| Leave it flat | Nothing to maintain | Stops working at a few domains, and each new source adds a sibling nobody browses |

A MOC is also the fix for a split source: it becomes the parent the siblings lack, and its annotated link list replaces five `index.md` lines with one.

## What this vault adopted

The second option, taken on 2026-11-29 once `concepts/` reached 22 pages across six unrelated domains. The mechanics, so a later review does not re-derive them:

- `topics:` in frontmatter is a list. One page can name Travel and Identity at once.
- `wiki/maps/<Topic>.md` holds one page per topic, with `type: map` and `topics: [<Topic>]`, and lists its pages by layer with a line of reason on each.
- The linter enforces all three edges: `TOPIC_MISSING`, `TOPIC_NO_MAP`, `MAP_MISSING`.
- Maps are excluded from both sides of the orphan check. Otherwise a hub page that lists everything would make every page look linked, and the orphan signal would disappear.
- No folder changed. `Human Interface Hypothesis` moved from `concepts/` to `syntheses/` because it composes the corpus rather than naming a mechanism, and the wikilinks followed by name. The single-source leaves stayed where they were: their isolation was the complaint, and the topic axis answers it without churning five pages that are each mechanism-shaped on their own.

## Moving a page

Moving a page between layers is cheap, and the reasons are worth knowing before you promise it.

- The linter takes the layer from the first path segment and globs the tree recursively, so a nested folder under a layer still types correctly and no script changes.
- Wikilinks resolve by page name across the vault, so a move breaks no link and `index.md` keeps working. `sources:` entries and backlinks survive it.
- What a move does not fix is the claim. Re-filing a page that argues the wrong thing into the right folder leaves the argument where it was.
