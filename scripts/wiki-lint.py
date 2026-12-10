#!/usr/bin/env python3
"""Health check for the LLM wiki vault. Deterministic, stdlib only, no network.

usage:
  wiki-lint.py [--vault PAGES_ROOT] [--raw RAW_DIR] [--new-page REL_PATH ...] [--json]

  --vault is the pages root (the wiki/ directory itself), not the vault that
  contains it. Point it one level too high and every page gets a layer outside
  CONTENT_DIRS, so every content check reports "none" and the run looks clean.
  --new-page paths are relative to that pages root.

Checks
  links      [[Page]] with no page behind it, and [[?]] markers
  index      content pages absent from index.md; index entries with no page
  orphans    content pages with no inbound wikilink from another page
  schema     frontmatter keys, type vs directory, title vs filename vs H1,
             status vocabulary, date format, duplicate page names
  stale      a page whose `updated` predates the newest evidence under it,
             followed through the source pages it cites down to the raw
             documents, so a corrected source page re-dates what rests on it
  gaps       `[?]` markers per page, the premises a page flags as unsourced:
             a survey, never fatal, and the only coverage number the vault has
  raw        `raw/<file>` cited by a page but absent from the archive,
             archived files that no page cites, archived files whose
             content no longer matches the sha256 in manifest.tsv (both
             reported, not fatal: neither is an agent's to repair), and
             archived files that no manifest row records at all (fatal:
             no row means nothing ever reads those bytes back)
  status     `status` disagrees with the source count under the page, in the
             layers where status means how many documents stand behind a claim
  lineage    a `supersedes:`/`superseded_by:` entry that is not a resolvable
             wikilink, or a supersession recorded on one page of the pair
  disagree   a page carrying a Contradiction callout or `contradicts:` that its
             topic map does not list under `## Open contradictions`
  fanout     one source page carrying three or more concept pages: a survey of
             concept inflation, never fatal
  sources    a source page with no link to its document, a `sources:` entry that
             is a backticked path rather than a wikilink, or a wikilink that
             resolves to neither a page nor an archived note
  style      em dash, semicolon and hashtag counts; the survey always runs,
             the pass/fail gate only covers pages named with --new-page

Pages are indexed by path, not by name, so two pages sharing a name are both
checked and reported as duplicates instead of one silently shadowing the other.
Wikilinks resolve by name, the way Obsidian resolves them.

The vault layout is one Obsidian vault with three folders: wiki/ (pages, pass
this as --vault), raw/ (the archive, pass as --raw) and ingest/ (the drop zone).
Paths inside pages are written from the vault root, so a citation reads
`raw/<file>` even though the page sits in wiki/.

With no --raw flag the raw checks are skipped.

Expected false positive: index.md predates the em-dash rule.

Exit 1 when anything other than the style survey is reported.
"""

import argparse
import glob
import hashlib
import json
import os
import re
import sys
from datetime import date

CONTENT_DIRS = {
    "sources": "source",
    "entities": "entity",
    "concepts": "concept",
    "ideas": "idea",
    "syntheses": "synthesis",
    "maps": "map",
}
CONTROL_FILES = {"index.md", "log.md", "schema.md"}
ILLUSTRATIVE = {"schema.md"}
REQUIRED_KEYS = ("title", "type", "status", "created", "updated", "sources", "tags", "topics")
STATUS = ("seed", "growing", "stable")
ASSET_EXT = (
    ".jpg", ".jpeg", ".png", ".gif", ".svg", ".webp", ".pdf",
    ".mp3", ".mp4", ".m4a", ".wav", ".canvas", ".zip",
)

LINK_RE = re.compile(r"\[\[([^\]|#]+)(?:#[^\]|]*)?(?:\|[^\]]*)?\]\]")
LINK_ALIAS_RE = re.compile(r"\[\[([^\]|]+)\|([^\]]*)\]\]")
MARKER_LINK_RE = re.compile(r"\[\[\s*\?\s*\]\]")
HASHTAG_RE = re.compile(r"(?<!\w)#\w")
FM_RE = re.compile(r"^---\r?\n(.*?)\r?\n---\r?\n", re.S)
H1_RE = re.compile(r"^#\s+(.+?)\s*$", re.M)
DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
DATE_PREFIX_RE = re.compile(r"^\d{4}-\d{2}-\d{2}[- ]+")
RAW_REF_RE = re.compile(r"`raw/([^`\n]+)`")
GAP_RE = re.compile(r"(?<!\[)\[\?\](?!\])")
OPEN_QUESTIONS_RE = re.compile(r"^##\s+Open questions\b", re.M | re.I)
TOP_SOURCE_RE = re.compile(r"^Source:\s*", re.M)
HYGIENE_LAYERS = ("concepts", "entities", "ideas", "syntheses")

SECTIONS = [
    ("LINK", "links"),
    ("LINK_ALIAS", "links: corrupted wikilink alias"),
    ("MARKER", "markers"),
    ("INDEX_MISSING", "index: page not listed"),
    ("INDEX_DANGLING", "index: entry with no page"),
    ("INDEX_DRIFT", "index: metadata disagrees with frontmatter"),
    ("TOPIC_MISSING", "topics: page has none"),
    ("TOPIC_NO_MAP", "topics: no such map"),
    ("MAP_MISSING", "maps: page missing from its own map"),
    ("MAP_ENTRY_OFFTOPIC", "maps: entry whose page does not name the topic"),
    ("ORPHAN", "orphans"),
    ("SCHEMA", "schema"),
    ("STRAY_FILE", "stray files outside the six layers"),
    ("DUPLICATE", "duplicate page names"),
    ("STALE", "stale: page older than the evidence under it"),
    ("RAW_MISSING", "raw: cited but missing"),
    ("RAW_UNCITED", "raw: archived but never cited"),
    ("RAW_DRIFT", "raw: content no longer matches the manifest"),
    ("RAW_NO_ROW", "raw: archived file with no manifest row"),
    ("SOURCE_UNLINKED", "sources: page carries no link to its document"),
    ("SOURCE_NOT_LINK", "sources: entry is not a [[wikilink]]"),
    ("SOURCE_DANGLING", "sources: link resolves to nothing"),
    ("SOURCES_EMPTY", "sources: page asserts with none"),
    ("STATUS_PROMOTION", "status: does not match the evidence under the page"),
    ("SUPERSEDES_INVALID", "supersession: entry that resolves to nothing"),
    ("SUPERSEDES_ONESIDED", "supersession: recorded on one page only"),
    ("CONTRADICTION_ONESIDED", "contradictions: recorded on one page only"),
    ("CONTRADICTION_UNLISTED", "contradictions: not listed on the topic map"),
    ("WARNING_LABEL", "callouts: label outside Contradiction or Evidence"),
    ("OPEN_QUESTIONS_MISSING", "gaps: page has [?] without ## Open questions"),
    ("TOP_SOURCE_BLOCK", "provenance: top-of-page Source: block on non-source page"),
]


def clean(value: str) -> str:
    value = value.strip()
    if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
        value = value[1:-1]
    return value.strip()


def parse_frontmatter(text: str):
    m = FM_RE.match(text)
    if not m:
        return {}, text
    fm = {}
    for line in m.group(1).splitlines():
        if not line.strip() or line.lstrip().startswith("#") or line.startswith((" ", "\t", "-")):
            continue
        if ":" not in line:
            continue
        key, _, val = line.partition(":")
        fm[key.strip()] = clean(val)
    return fm, text[m.end():]


def wikilinks(text: str):
    out = []
    for raw in LINK_RE.findall(text):
        target = raw.strip()
        if not target or target.lower().endswith(ASSET_EXT):
            continue
        if target.startswith(("http://", "https://")):
            continue
        out.append(target)
    return out


def load(root: str):
    """Return {rel_path: page}. Keyed by path so same-named pages both survive."""
    pages = {}
    for path in sorted(glob.glob(os.path.join(root, "**", "*.md"), recursive=True)):
        rel = os.path.relpath(path, root)
        parts = rel.split(os.sep)
        if parts[0].startswith(".") or "assets" in parts:
            continue
        name = os.path.splitext(os.path.basename(path))[0]
        if name == os.path.basename(os.path.dirname(path)):
            continue  # Obsidian folder card (`concepts/concepts.md`), not a page
        text = open(path, encoding="utf-8", errors="replace").read()
        fm, body = parse_frontmatter(text)
        pages[rel] = {
            "rel": rel,
            "base": os.path.basename(rel),
            "name": name,
            "layer": parts[0] if len(parts) > 1 else "",
            "path": path,
            "text": text,
            "body": body,
            "fm": fm,
        }
    return pages


def name_index(pages):
    idx = {}
    for rel, page in pages.items():
        idx.setdefault(page["name"], []).append(rel)
    return idx


def content_rels(pages):
    return [rel for rel, p in pages.items() if p["layer"] in CONTENT_DIRS]


def iso(value):
    try:
        return date.fromisoformat(value or "")
    except ValueError:
        return None


def check_links(pages, names, raw_names, findings):
    """A wikilink resolves to a page in the vault or to a note in the archive.

    The archive lives inside the vault on disk, so Obsidian resolves
    [[2026-08-21-the-gods-...]] to raw/2026-08-21-the-gods-....md and treats it as
    a real link. Checking only vault pages would report every source citation as
    broken and push the next pass back to unclickable paths.
    """
    for rel, page in pages.items():
        if page["base"] in ILLUSTRATIVE or page["base"] == "index.md":
            continue  # schema.md examples are deliberate; index links are checked separately
        for target in wikilinks(page["text"]):
            if target not in names and target not in raw_names:
                findings.append(("LINK", f"{rel} -> [[{target}]]"))
        for m in LINK_ALIAS_RE.finditer(page["text"]):
            target, alias = m.group(1).strip(), m.group(2)
            if not alias.strip() or any(ord(ch) < 32 or ch in ("\ufffc", "\ufffd") for ch in alias):
                findings.append(("LINK_ALIAS", f"{rel} -> [[{target}|{alias!r}]] has corrupted or empty alias"))
        if MARKER_LINK_RE.search(page["text"]):
            findings.append(("MARKER", f"{rel} -> [[?]] is a link, write plain [?]"))


INDEX_ROW_RE = re.compile(
    r"^-\s+\[\[([^\]|#]+)\]\]\s*·\s*([^·]+?)\s*·\s*([^·]+?)\s*·\s*(.+?)\s*$"
)
INDEX_ORDER = (
    ("ideas", "Ideas"),
    ("entities", "Entities"),
    ("concepts", "Concepts"),
    ("syntheses", "Syntheses"),
    ("sources", "Sources"),
    ("maps", "Maps"),
)
DEFAULT_INDEX_HEADER = (
    "# Index\n\n"
    "Catalog of every page in this wiki: one line per page, by type. "
    "Read it first when answering a question or ingesting a source, and open "
    "the page or its topic map for the reason it is there.\n"
)


def check_index(pages, names, findings):
    index = next((p for p in pages.values() if p["base"] == "index.md"), None)
    if not index:
        findings.append(("SCHEMA", "index.md not found"))
        return
    listed = set(wikilinks(index["text"]))
    for rel in content_rels(pages):
        if pages[rel]["name"] not in listed:
            findings.append(("INDEX_MISSING", rel))
    for target in sorted(listed):
        if target not in names:
            findings.append(("INDEX_DANGLING", f"index.md -> [[{target}]]"))
    for line in index["text"].splitlines():
        m = INDEX_ROW_RE.match(line.strip())
        if not m:
            continue
        name = m.group(1).strip()
        itype = m.group(2).strip()
        istatus = m.group(3).strip()
        itopics = [t.strip() for t in m.group(4).split("·") if t.strip()]
        hits = names.get(name)
        if not hits:
            continue
        page = pages[hits[0]]
        fm = page["fm"]
        diffs = []
        if fm.get("type") and fm["type"] != itype:
            diffs.append(f"type: index={itype}, page={fm['type']}")
        if fm.get("status") and fm["status"] != istatus:
            diffs.append(f"status: index={istatus}, page={fm['status']}")
        ptopics = list_entries(page, "topics")
        if ptopics and set(ptopics) != set(itopics):
            diffs.append(f"topics: index={itopics}, page={ptopics}")
        if diffs:
            findings.append(("INDEX_DRIFT", f"index.md -> [[{name}]] ({'; '.join(diffs)})"))


def sync_index(pages, root):
    """Deterministically regenerate index.md from page frontmatter.

    Preserves any intro text above the first `## ` heading. Returns True if
    index.md was written, False if already current.
    """
    index_path = os.path.join(root, "index.md")
    header = DEFAULT_INDEX_HEADER
    if os.path.isfile(index_path):
        existing = open(index_path, encoding="utf-8", errors="replace").read()
        m = re.search(r"^##\s+", existing, re.M)
        if m and existing[:m.start()].strip():
            header = existing[:m.start()].rstrip() + "\n"
    else:
        existing = ""

    sections = [header.rstrip("\n")]
    for layer, heading in INDEX_ORDER:
        layer_pages = sorted(
            (p for p in pages.values() if p["layer"] == layer),
            key=lambda p: p["name"].lower(),
        )
        if not layer_pages:
            continue
        lines = [f"\n## {heading}\n"]
        for p in layer_pages:
            ptype = p["fm"].get("type") or CONTENT_DIRS[layer]
            pstatus = p["fm"].get("status") or "seed"
            ptopics = list_entries(p, "topics") or [p["name"]]
            topics_str = " · ".join(ptopics)
            lines.append(f"- [[{p['name']}]] · {ptype} · {pstatus} · {topics_str}")
        sections.append("\n".join(lines))

    rebuilt = "\n".join(sections) + "\n"
    if rebuilt == existing:
        return False
    with open(index_path, "w", encoding="utf-8") as fh:
        fh.write(rebuilt)
    return True


def check_stray_files(pages, findings):
    """Report markdown files under wiki/ that sit outside the six layers, control files, and log/."""
    for rel, page in sorted(pages.items()):
        if page["layer"] in CONTENT_DIRS or page["layer"] == "log":
            continue
        if page["layer"] == "" and page["base"] in CONTROL_FILES:
            continue
        findings.append(("STRAY_FILE", rel))


def check_orphans(pages, findings):
    """A page nobody links to from another page is unreachable in the graph.

    index.md, log.md and schema.md are control files and every map is a hub by
    construction, so links from those are not evidence that a page is woven into
    the wiki. A page whose only inbound link is its own map is still an orphan.
    """
    inbound = {rel: 0 for rel in pages}
    for rel, page in pages.items():
        if page["base"] in CONTROL_FILES or page["layer"] in ("maps", "log"):
            continue
        for target in set(wikilinks(page["text"])):
            for hit in [r for r, p in pages.items() if p["name"] == target]:
                if hit != rel:
                    inbound[hit] += 1
    for rel in content_rels(pages):
        if pages[rel]["layer"] == "maps":
            continue  # a map is reached from index.md by design
        if inbound.get(rel, 0) == 0:
            findings.append(("ORPHAN", rel))


def check_schema(pages, findings):
    groups = {}
    for rel in content_rels(pages):
        page = pages[rel]
        fm = page["fm"]
        if not fm:
            findings.append(("SCHEMA", f"{rel} has no frontmatter"))
            continue
        for key in REQUIRED_KEYS:
            if key not in fm:
                findings.append(("SCHEMA", f"{rel} missing '{key}'"))
        want_type = CONTENT_DIRS[page["layer"]]
        if fm.get("type") and fm["type"] != want_type:
            findings.append(("SCHEMA", f"{rel} type '{fm['type']}' should be '{want_type}'"))
        if fm.get("title") and fm["title"] != page["name"]:
            findings.append(("SCHEMA", f"{rel} title '{fm['title']}' != filename"))
        if fm.get("status") and fm["status"] not in STATUS:
            findings.append(("SCHEMA", f"{rel} status '{fm['status']}' not in {list(STATUS)}"))
        for key in ("created", "updated"):
            val = fm.get(key)
            if val and iso(val) is None:
                findings.append(("SCHEMA", f"{rel} {key} '{val}' is not YYYY-MM-DD"))
        h1 = H1_RE.search(page["body"])
        if not h1:
            findings.append(("SCHEMA", f"{rel} has no '# H1' heading"))
        elif fm.get("title") and h1.group(1).strip() != fm["title"]:
            findings.append(("SCHEMA", f"{rel} H1 '{h1.group(1).strip()}' != title"))
        groups.setdefault(DATE_PREFIX_RE.sub("", page["name"]).strip().lower(), []).append(rel)
    for key, rels in sorted(groups.items()):
        if len(rels) > 1:
            findings.append(("DUPLICATE", f"{key}: {', '.join(sorted(rels))}"))


def raw_note_date(name: str):
    """The date a raw note's filename carries, or None."""
    if not DATE_PREFIX_RE.match(name):
        return None
    try:
        return date.fromisoformat(name[:10])
    except ValueError:
        return None


def evidence_chain(pages, raw_names):
    """{rel: (newest evidence date, raw documents the page rests on)}.

    A concept page cites source pages, never raw files, and a one-hop check
    compares it to the ingest date of its own source page. Those two dates are
    the same day by construction, so the check could not fire. What matters is
    the newest document at the end of the chain, plus the last correction to
    any page in it: a source page rewritten after the concept page was written
    is exactly the case the page has to be re-read for.

    The raw set travels with the date so a page can be told which documents are
    under it, which is what makes per-page archive drift possible.

    Resolved with a memo and a per-path seen set, so a citation cycle stops
    instead of recursing.
    """
    by_name = {}
    for rel, page in pages.items():
        by_name.setdefault(page["name"], []).append(rel)
    memo = {}

    def walk(rel, seen):
        if rel in memo:
            return memo[rel]
        page = pages.get(rel)
        if page is None or rel in seen:
            return (None, frozenset())
        seen = seen | {rel}
        best = None
        raws = set()
        for target in wikilinks(page["fm"].get("sources", "")):
            if target in raw_names:
                found = raw_note_date(target)
                raws.add(target)
            else:
                found = None
                for hit in by_name.get(target, []):
                    sub_date, sub_raws = walk(hit, seen)
                    raws |= sub_raws
                    for cand in (iso(pages[hit]["fm"].get("updated", "")), sub_date):
                        if cand and (not found or cand > found):
                            found = cand
            if found and (not best or found > best):
                best = found
        memo[rel] = (best, frozenset(raws))
        return memo[rel]

    return {rel: walk(rel, set()) for rel in pages}


def evidence_dates(pages, raw_names):
    """{rel: date} the newest thing a page rests on, followed to the raw documents."""
    return {rel: val[0] for rel, val in evidence_chain(pages, raw_names).items()}


def check_evidence(pages, raw_names, findings):
    """A page written before the evidence under it changed is a stale reading."""
    evidence = evidence_dates(pages, raw_names)
    for rel in content_rels(pages):
        updated = iso(pages[rel]["fm"].get("updated", ""))
        newest = evidence.get(rel)
        if not updated or not newest or newest <= updated:
            continue
        findings.append(
            ("STALE", f"{rel} updated {updated} but its evidence is dated {newest}")
        )


def split_inline_list(inner: str):
    """Split a YAML inline list body on commas outside single/double quotes."""
    parts = []
    buf = []
    quote = None
    for ch in inner:
        if quote:
            buf.append(ch)
            if ch == quote:
                quote = None
        elif ch in ("\"", "'"):
            quote = ch
            buf.append(ch)
        elif ch == ",":
            parts.append("".join(buf))
            buf = []
        else:
            buf.append(ch)
    if buf:
        parts.append("".join(buf))
    return parts


def list_entries(page, key):
    """The values of a frontmatter key, inline list or block list."""
    m = FM_RE.match(page["text"])
    if not m:
        return []
    out = []
    lines = m.group(1).splitlines()
    for i, line in enumerate(lines):
        if not line.startswith(key + ":"):
            continue
        inline = clean(line.partition(":")[2])
        if inline.startswith("["):
            inner = inline[1:-1] if inline.endswith("]") else inline[1:]
            for part in split_inline_list(inner):
                item = clean(part)
                if item:
                    out.append(item)
            continue
        for follow in lines[i + 1:]:
            item = follow.strip()
            if not item:
                continue
            if not item.startswith("-"):
                break
            item = clean(item[1:])
            if item:
                out.append(item)
    return out


def sources_entries(page):
    return list_entries(page, "sources")


MAP_ENTRY_RE = re.compile(r"^\s*[-*]\s+(.*)$")


def map_entries(page):
    """The wikilinks on a map's bullet lines, which are its index entries.

    Prose in a map may point at a page without claiming it as a member of the
    topic, so only the bullet lines count as entries. A table row is not an
    entry either: the schema's map shape is a list with a line of reason.
    """
    out = []
    for line in page["body"].splitlines():
        m = MAP_ENTRY_RE.match(line)
        if not m:
            continue
        for target in wikilinks(m.group(1)):
            out.append(target)
    return out


def check_topics(pages, names, findings):
    """Every content page names a topic, every topic has a map, every map lists its pages.

    Folders encode page type only, so the topic axis has to be enforceable in
    metadata or it decays into a tag nobody reads. A topic with no map is a
    dead end for a human browsing, and a page absent from its own map is
    invisible from the one place that is supposed to hold the whole topic.

    The relation runs both ways in the schema, so it is checked both ways. A map
    entry for a page that never names the topic is a second entry point to that
    page, which is how a folded topic comes back without anyone deciding to keep
    it: the file survives, nobody browses it, and every other check passes.
    """
    maps = {p["name"]: p for p in pages.values() if p["layer"] == "maps"}
    for rel in content_rels(pages):
        topics = list_entries(pages[rel], "topics")
        if not topics:
            findings.append(("TOPIC_MISSING", rel))
            continue
        for topic in topics:
            if topic not in maps:
                findings.append(("TOPIC_NO_MAP", f"{rel} -> {topic}"))
    for topic, page in sorted(maps.items()):
        listed = set(wikilinks(page["text"]))
        for rel in content_rels(pages):
            if pages[rel]["layer"] == "maps":
                continue
            if topic in list_entries(pages[rel], "topics") and pages[rel]["name"] not in listed:
                findings.append(("MAP_MISSING", f"{topic} -> {rel}"))
    for topic, page in sorted(maps.items()):
        for name in map_entries(page):
            hits = names.get(name)
            if not hits:
                continue  # a red link is LINK's finding, and a raw note is not a page
            entry = pages[hits[0]]
            if entry["layer"] not in CONTENT_DIRS or entry["layer"] == "maps":
                continue
            if topic in list_entries(entry, "topics"):
                continue
            their = ", ".join(list_entries(entry, "topics")) or "none"
            findings.append((
                "MAP_ENTRY_OFFTOPIC",
                f"{topic} -> [[{name}]] names no {topic} in its topics (page says: {their})",
            ))


def check_claim_sources(pages, findings):
    """A concept, entity, idea or synthesis with no source asserts without backing.

    The archive holds the sources; a page that cites none is either a stub that
    should say so or a page carrying claims nobody can check. Maps are exempt:
    they compose other pages, they do not rest on documents.
    """
    for rel in content_rels(pages):
        page = pages[rel]
        if page["layer"] in ("sources", "maps"):
            continue
        if not sources_entries(page):
            findings.append(("SOURCES_EMPTY", rel))



STATUS_LAYERS = ("concepts", "entities", "syntheses")   # where "how many documents" is the meaning of status
CONTRADICTION_RE = re.compile(r"\[!warning\]\s*Contradiction", re.I)
CALLOUT_RE = re.compile(r"^>\s*\[!warning\]\s*(.+?)\s*$", re.M)
CALLOUT_LABELS = ("contradiction", "evidence")
CONTRA_SECTION_RE = re.compile(r"^##\s+open contradictions\b", re.I | re.M)


def check_status_promotion(pages, gaps, findings):
    """`status` is evidence, not mood, so the arithmetic has to hold.

    Only the layers where a status means "how many documents stand behind this"
    are checked: a source page summarizes one document by definition and an idea
    matures by developing rather than by citing, so neither can be graded on
    source count. Demotion is as much a finding as promotion: a page whose
    evidence shrank is a page whose status is now a claim nobody checked.
    """
    for rel in content_rels(pages):
        if pages[rel]["layer"] not in STATUS_LAYERS:
            continue
        status = pages[rel]["fm"].get("status", "")
        if status not in STATUS:
            continue
        n = len(sources_entries(pages[rel]))
        if not n:
            continue  # SOURCES_EMPTY already reports it
        if n == 1:
            want = "seed"
        elif n == 2 or gaps.get(rel):
            want = "growing"
        else:
            want = "stable"
        if status == want:
            continue
        if status == "stable" and n >= 3 and gaps.get(rel):
            findings.append(("STATUS_PROMOTION",
                             f"{rel} is stable with {gaps[rel]} [?] left, should be growing"))
            continue
        findings.append(("STATUS_PROMOTION",
                         f"{rel} claims {status} on {n} source(s), should be {want}"))


def check_supersession(pages, names, findings):
    """A supersession is two edges or it is a dangling claim.

    The replaced page stays in the vault, so the only thing that makes the pair
    readable later is that each one points at the other. One-sided lineage reads
    as though nothing was replaced.
    """
    keyed = {"supersedes": "superseded_by", "superseded_by": "supersedes"}
    for rel, page in sorted(pages.items()):
        for key, back in keyed.items():
            for entry in list_entries(page, key):
                m = LINK_RE.fullmatch(entry.strip())
                if not m:
                    findings.append(("SUPERSEDES_INVALID", f"{rel} {key}: '{entry}' is not a [[wikilink]]"))
                    continue
                target = m.group(1).strip()
                if target == page["name"]:
                    findings.append(("SUPERSEDES_INVALID", f"{rel} {key} points at itself"))
                    continue
                if target not in names:
                    findings.append(("SUPERSEDES_INVALID", f"{rel} {key} -> [[{target}]] resolves to nothing"))
                    continue
                other = pages[names[target][0]]
                back_links = set()
                for e in list_entries(other, back):
                    em = LINK_RE.fullmatch(e.strip())
                    if em:
                        back_links.add(em.group(1).strip())
                if page["name"] not in back_links:
                    findings.append(("SUPERSEDES_ONESIDED",
                                     f"{rel} says {key} [[{target}]] but that page has no {back}: [[{page['name']}]]"))


def check_callouts(pages, findings):
    """Two warning labels only: `Contradiction` and `Evidence`.

    A free-form label ("Unresolved", "Tension with X") reads as one thing and is
    reported as another, so nothing can find it later. Restricting the vocabulary
    is what makes a disagreement greppable.
    """
    for rel in content_rels(pages):
        if pages[rel]["layer"] == "maps":
            continue
        for m in CALLOUT_RE.finditer(pages[rel]["body"]):
            if m.group(1).strip().lower() not in CALLOUT_LABELS:
                findings.append(("WARNING_LABEL",
                                 f"{rel} -> '[!warning] {m.group(1).strip()}' is not Contradiction or Evidence"))


def is_contested(page):
    return bool(list_entries(page, "contradicts")) or bool(CONTRADICTION_RE.search(page["body"]))


def check_disagreements(pages, names, findings):
    """A contradiction only one page knows about is a contradiction nobody found.

    Checks both halves: (1) `contradicts:` is symmetric across the pair of
    pages, and (2) the topic map carries contested pages under
    `## Open contradictions`, so a human browsing the topic meets the
    disagreement without opening both pages.
    """
    maps = {p["name"]: p for p in pages.values() if p["layer"] == "maps"}
    for rel in content_rels(pages):
        page = pages[rel]
        if page["layer"] == "maps":
            continue
        for entry in list_entries(page, "contradicts"):
            m = LINK_RE.fullmatch(entry.strip())
            if not m:
                continue
            target = m.group(1).strip()
            if target == page["name"] or target not in names:
                continue
            other = pages[names[target][0]]
            other_links = set()
            for e in list_entries(other, "contradicts"):
                em = LINK_RE.fullmatch(e.strip())
                if em:
                    other_links.add(em.group(1).strip())
            if page["name"] not in other_links:
                findings.append(("CONTRADICTION_ONESIDED",
                                 f"{rel} says contradicts [[{target}]] but that page has no contradicts: [[{page['name']}]]"))
        if not is_contested(page):
            continue
        for topic in list_entries(page, "topics"):
            map_page = maps.get(topic)
            if not map_page:
                continue  # TOPIC_NO_MAP already reports it
            section = CONTRA_SECTION_RE.search(map_page["body"])
            if not section:
                findings.append(("CONTRADICTION_UNLISTED",
                                 f"{rel} is contested but maps/{topic}.md has no '## Open contradictions' section"))
                continue
            rest = map_page["body"][section.end():]
            nxt = re.search(r"^## ", rest, re.M)
            block = rest[: nxt.start()] if nxt else rest
            if page["name"] not in wikilinks(block):
                findings.append(("CONTRADICTION_UNLISTED",
                                 f"{rel} is contested but '## Open contradictions' in maps/{topic}.md omits it"))


def check_content_hygiene(pages, gaps, findings):
    """Catch content-level schema drift on non-source, non-map pages.

    - A page with inline [?] markers must carry an `## Open questions` section.
    - Non-source pages must not open with a `Source:` provenance block above
      their first `## ` heading; attribution belongs in frontmatter, inline,
      or at the bottom under `## Sources`.
    """
    for rel in sorted(content_rels(pages)):
        page = pages[rel]
        if page["layer"] not in HYGIENE_LAYERS:
            continue
        body = page["body"]
        if gaps.get(rel, 0) > 0 and not OPEN_QUESTIONS_RE.search(body):
            findings.append((
                "OPEN_QUESTIONS_MISSING",
                f"{rel} has {gaps[rel]} [?] marker(s) but no '## Open questions' section",
            ))
        lead = re.split(r"^##\s+", body, maxsplit=1, flags=re.M)[0]
        if TOP_SOURCE_RE.search(lead):
            findings.append((
                "TOP_SOURCE_BLOCK",
                f"{rel} opens with a 'Source:' block; move attribution to frontmatter, inline, or '## Sources'",
            ))


def source_fanout(pages):
    """{source page name: number of concept pages resting on it}.

    One document producing three concept pages is the drift that makes a wiki
    read as many things when it holds one. It is a survey, not a finding: a
    genuinely broad source splits into three and a digest does not.
    """
    counts = {}
    for rel in content_rels(pages):
        page = pages[rel]
        if page["layer"] != "concepts":
            continue
        for entry in sources_entries(page):
            m = LINK_RE.fullmatch(entry.strip())
            if m:
                name = m.group(1).strip()
                counts[name] = counts.get(name, 0) + 1
    return {k: v for k, v in counts.items() if v >= 3}

def check_source_links(pages, names, raw_names, findings):
    """Every source page has to link the document it summarizes.

    A backticked path reads fine and clicks nowhere, and an empty list means the
    page has no provenance at all in Obsidian's backlink panel. Both drifted in
    real use, so both are findings.
    """
    for rel, page in sorted(pages.items()):
        if page["layer"] != "sources":
            continue
        entries = sources_entries(page)
        if not entries:
            findings.append(("SOURCE_UNLINKED", rel))
            continue
        for entry in entries:
            m = LINK_RE.fullmatch(entry.strip())
            if not m:
                findings.append(("SOURCE_NOT_LINK", f"{rel} -> {entry}"))
                continue
            target = m.group(1).strip()
            if target not in names and target not in raw_names:
                findings.append(("SOURCE_DANGLING", f"{rel} -> [[{target}]]"))


def check_raw(pages, root, raw_dir, findings):
    """Cite-to-file and file-to-cite, in both directions.

    A cited path that is not on disk is a broken provenance claim and fails the
    run. An archived file nothing cites is drift, reported but not fatal: the
    archive is allowed to hold sources a page has not been written for yet.
    """
    if not raw_dir:
        return
    if not os.path.isdir(raw_dir):
        findings.append(("RAW_MISSING", f"archive not found: {raw_dir}"))
        return
    cited = set()
    cited_dirs = set()
    for rel, page in pages.items():
        if page["base"] in ILLUSTRATIVE:
            continue  # schema.md shows the shape of a path, not a real one
        for target in RAW_REF_RE.findall(page["text"]):
            target = target.strip()
            if not target or "<" in target or ">" in target:
                continue  # `<file>` is the shape of a path, not a citation
            if target.endswith("/"):
                cited_dirs.add(target.rstrip("/"))
                if not os.path.isdir(os.path.join(raw_dir, target)):
                    findings.append(("RAW_MISSING", f"{rel} -> raw/{target}"))
                continue
            cited.add(target)
            if not os.path.exists(os.path.join(raw_dir, target)):
                findings.append(("RAW_MISSING", f"{rel} -> raw/{target}"))
    archived = set()
    for dirpath, dirnames, filenames in os.walk(raw_dir):
        dirnames[:] = [d for d in dirnames if not d.startswith(".")]
        for name in filenames:
            if name.startswith(".") or name == "manifest.tsv":
                continue
            if os.path.splitext(name)[0] == os.path.basename(dirpath):
                continue  # Obsidian folder card (`raw/raw.md`), not a source
            archived.add(os.path.relpath(os.path.join(dirpath, name), raw_dir))
    # A source page links its document as a wikilink, which is a citation too.
    # The link names a document, not a path, and a document can be a pdf or an
    # epub sitting in originals/. So the link resolves against the archived file's
    # stem as well as its name, and one citation covers both the transcribed .md
    # and the untouched original filed under the same stem.
    by_stem = {}
    for rel in archived:
        by_stem.setdefault(os.path.splitext(os.path.basename(rel))[0], []).append(rel)
    for page in pages.values():
        for entry in sources_entries(page):
            m = LINK_RE.fullmatch(entry.strip())
            if not m:
                continue
            target = m.group(1).strip()
            if f"{target}.md" in archived:
                cited.add(f"{target}.md")
            for rel in by_stem.get(os.path.splitext(os.path.basename(target))[0], ()):
                cited.add(rel)
    for rel in sorted(archived - cited):
        if any(rel.startswith(d + os.sep) for d in cited_dirs):
            continue
        findings.append(("RAW_UNCITED", f"raw/{rel}"))


HEADER_PREFIXES = ("Source:", "Dropped into")


def strip_provenance(blob: bytes) -> bytes:
    """The archived body with the provenance paragraph taken off the top.

    The filing rules ask for one provenance line above the verbatim body, so an
    archive is the dropped document plus a header the manifest never hashed.
    Only a first paragraph that opens with one of the recorded provenance forms
    is stripped: anything else stays in the comparison, because an unrecognised
    header is drift the check should report rather than forgive.
    """
    try:
        text = blob.decode("utf-8")
    except UnicodeDecodeError:
        return blob
    head, sep, rest = text.partition("\n\n")
    if sep and head.lstrip().startswith(HEADER_PREFIXES):
        return rest.encode("utf-8")
    return blob


def manifest_rows(raw_dir):
    """[(sha256, original name, date, archived path)] from raw/manifest.tsv.

    A line with fewer than four columns is dropped rather than guessed at: it
    does not say what it archived, and inventing a path from it would turn one
    malformed row into one wrong finding about a file that was never involved.
    """
    rows = []
    manifest = os.path.join(raw_dir, "manifest.tsv")
    if not os.path.isfile(manifest):
        return rows
    with open(manifest, encoding="utf-8", errors="replace") as fh:
        for line in fh:
            cols = line.rstrip("\n").split("\t")
            if len(cols) < 4:
                continue
            want, archived = cols[0].strip(), cols[3].strip()
            if not want or not archived:
                continue
            rows.append((want, cols[1].strip(), cols[2].strip(), archived))
    return rows


def manifest_drift(raw_dir):
    """[(archived name, detail)] archived sources whose bytes no longer match the manifest.

    The manifest was a receipt that nothing has ever read back. A file edited by
    accident, truncated by a sync fault, or replaced by a re-export still has
    its name, so every page citing it reads as intact while resting on text
    that changed under it. Reported, not fatal: the archive is not an agent's
    to repair, and a mismatch is a fact to raise, not a page to rewrite.

    Columns are sha256, original name, date, archived path. The hash is of the
    dropped document, so an archive that carries a provenance paragraph is
    reconciled by stripping that paragraph first: one archive in this vault did
    exactly that, and the header was provably its only difference.
    """
    out = []
    for want, _, _, archived in manifest_rows(raw_dir):
        path = os.path.join(raw_dir, archived)
        if not os.path.isfile(path):
            out.append((archived, f"raw/{archived} is in the manifest but not on disk"))
            continue
        with open(path, "rb") as f:
            blob = f.read()
        got = hashlib.sha256(blob).hexdigest()
        if got == want:
            continue
        body = strip_provenance(blob)
        if body is not blob and hashlib.sha256(body).hexdigest() == want:
            continue  # a provenance paragraph, not a changed document
        out.append(
            (archived, f"raw/{archived} hashes {got[:12]}, manifest says {want[:12]}")
        )
    return out


def check_raw_drift(raw_dir, findings):
    """Report manifest drift; the pair list itself feeds the per-page drift key."""
    for _, detail in manifest_drift(raw_dir):
        findings.append(("RAW_DRIFT", detail))


COVERAGE_SKIP_DIRS = ("assets", "duplicates")


def manifest_coverage(raw_dir):
    """[(rel, detail)] archived files that no manifest row records.

    manifest_drift walks manifest -> disk and only ever asks whether a recorded
    file still hashes. A document archived with no row is invisible to it, so
    nothing reads those bytes back while every page citing them looks verified.
    That is how a hand-filed kit sat unrowed through a string of clean runs.

    Files that are not sources are exempt. `assets/` holds images embedded in a
    text whose own row covers the document, `duplicates/` holds repeat drops
    whose hash the row for the first drop already records, and a name starting
    with `_` or `.` is a note to the next reader. A folder card is skipped for
    the same reason check_raw skips it, so a plugin that regenerates one does
    not manufacture a finding.
    """
    out = []
    if not os.path.isfile(os.path.join(raw_dir, "manifest.tsv")):
        return out  # no manifest, nothing to cover against
    covered = {os.path.normpath(r[3]) for r in manifest_rows(raw_dir)}
    for dirpath, dirnames, filenames in os.walk(raw_dir):
        if os.path.abspath(dirpath) == os.path.abspath(raw_dir):
            dirnames[:] = [d for d in dirnames if d not in COVERAGE_SKIP_DIRS]
        dirnames[:] = [d for d in dirnames if not d.startswith(".")]
        for name in filenames:
            if name.startswith((".", "_")) or name == "manifest.tsv":
                continue
            if os.path.splitext(name)[0] == os.path.basename(dirpath):
                continue  # Obsidian folder card, not a source
            rel = os.path.normpath(os.path.relpath(os.path.join(dirpath, name), raw_dir))
            if rel not in covered:
                out.append((rel, f"raw/{rel} has no manifest row"))
    return sorted(out)


def check_manifest_coverage(raw_dir, findings):
    """Fatal: the row is the only thing that ever reads an archive back."""
    for _, detail in manifest_coverage(raw_dir):
        findings.append(("RAW_NO_ROW", detail))


def gap_counts(pages):
    """{rel: n} of `[?]` markers, the premises a page flags as unsourced.

    The markers exist so a page can state what it cannot back. Nothing counted
    them, so the cheapest coverage number in the vault was invisible.
    """
    out = {}
    for rel in content_rels(pages):
        n = len(GAP_RE.findall(pages[rel]["body"]))
        if n:
            out[rel] = n
    return out


STAMP_KEYS = ("evidence", "stale", "drift", "gaps", "cited")


def stamp_text(text, values):
    """The page with its derived keys set to `values`, or None when nothing changes.

    Frontmatter only: every other byte of the page is left exactly as it was,
    so a stamp can never be mistaken for an edit to the prose.
    """
    m = FM_RE.match(text)
    if not m:
        return None
    lines = []
    seen = set()
    for line in m.group(1).splitlines():
        key = ""
        if ":" in line and not line.startswith((" ", "\t", "-")):
            key = line.partition(":")[0].strip()
        if key in values:
            lines.append(f"{key}: {values[key]}")
            seen.add(key)
        else:
            lines.append(line)
    missing = [k for k in STAMP_KEYS if k not in seen]
    if missing:
        while lines and not lines[-1].strip():
            lines.pop()
        for key in missing:
            lines.append(f"{key}: {values[key]}")
    new = text[:m.start(1)] + "\n".join(lines) + text[m.end(1):]
    return None if new == text else new


def apply_stamp(pages, raw_names, drifted, gaps):
    """Write the derived health keys into every page whose values changed.

    Frontmatter only, and never `updated`. The date records the last read by a
    person or an agent, and a stamp that moved it would make every page look
    freshly reviewed, which is exactly the thing the staleness check measures.

    Maps are skipped: their evidence is the pages of their topic, not their own
    citations, so a map's numbers would only restate its members'.
    """
    chain = evidence_chain(pages, raw_names)
    gaps = gaps or {}
    changed = []
    for rel in content_rels(pages):
        page = pages[rel]
        if page["layer"] == "maps":
            continue
        newest, raws = chain.get(rel, (None, frozenset()))
        updated = iso(page["fm"].get("updated", ""))
        values = {
            "evidence": newest.isoformat() if newest else "",
            "stale": "true" if (newest and updated and newest > updated) else "false",
            "drift": "true" if (raws & drifted) else "false",
            "gaps": str(gaps.get(rel, 0)),
            "cited": str(len(sources_entries(page))),
        }
        new = stamp_text(page["text"], values)
        if new is None:
            continue
        with open(page["path"], "w", encoding="utf-8") as fh:
            fh.write(new)
        changed.append(rel)
    return changed


def style_counts(text):
    return {
        "em-dash": text.count("\u2014"),
        "semicolon": text.count(";"),
        "hashtag": len(HASHTAG_RE.findall(text)),
    }


def check_style(pages, root, new_pages, findings):
    survey = {}
    for rel in content_rels(pages):
        bad = {k: v for k, v in style_counts(pages[rel]["body"]).items() if v}
        if bad:
            survey[rel] = bad
    for rel in new_pages:
        path = rel if os.path.isabs(rel) else os.path.join(root, rel)
        if not os.path.isfile(path):
            findings.append(("STYLE", f"{rel} not found"))
            continue
        _, body = parse_frontmatter(open(path, encoding="utf-8", errors="replace").read())
        bad = {k: v for k, v in style_counts(body).items() if v}
        if bad:
            findings.append(("STYLE", f"{rel} -> {bad}"))
    return survey


def main() -> int:
    ap = argparse.ArgumentParser()
    home = os.path.expanduser("~")
    default_vault = os.environ.get("WIKI_PAGES") or os.path.join(
        home, "Library/Mobile Documents/com~apple~CloudDocs/Obsidian/Wiki/wiki")
    default_raw = os.environ.get("WIKI_RAW") or os.path.join(
        home, "Library/Mobile Documents/com~apple~CloudDocs/Obsidian/Wiki/raw")
    ap.add_argument("--vault", default=default_vault)
    ap.add_argument("--raw", default=default_raw,
                    help="raw archive directory, sibling of the pages root")
    ap.add_argument("--new-page", action="append", default=[], metavar="REL_PATH")
    ap.add_argument("--stamp", action="store_true",
                    help="write the derived health keys (evidence, stale, drift, gaps, cited) "
                         "into page frontmatter, without touching updated")
    ap.add_argument("--sync-index", action="store_true",
                    help="deterministically regenerate index.md from page frontmatter")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()

    root = os.path.abspath(os.path.expanduser(args.vault))
    if not os.path.isdir(root):
        print(f"vault not found: {root}")
        return 2

    raw_dir = os.path.abspath(os.path.expanduser(args.raw)) if args.raw else ""
    raw_names = set()
    if raw_dir and os.path.isdir(raw_dir):
        for dirpath, dirnames, filenames in os.walk(raw_dir):
            dirnames[:] = [d for d in dirnames if not d.startswith(".")]
            for name in filenames:
                if name.startswith("."):
                    continue
                stem = os.path.splitext(name)[0]
                if name.endswith(".md"):
                    raw_names.add(stem)
                else:
                    # A binary is a source in its own right: a page cites the pdf,
                    # the epub, the textClipping by name, so the name and the whole
                    # filename both count as resolving.
                    raw_names.add(stem)
                    raw_names.add(name)

    pages = load(root)
    index_synced = False
    if args.sync_index:
        index_synced = sync_index(pages, root)
        if index_synced:
            pages = load(root)
    names = name_index(pages)
    findings = []
    check_links(pages, names, raw_names, findings)
    check_index(pages, names, findings)
    check_topics(pages, names, findings)
    check_orphans(pages, findings)
    check_schema(pages, findings)
    check_stray_files(pages, findings)
    check_evidence(pages, raw_names, findings)
    check_claim_sources(pages, findings)
    gaps = gap_counts(pages)
    check_status_promotion(pages, gaps, findings)
    if raw_dir:
        check_source_links(pages, names, raw_names, findings)
    check_supersession(pages, names, findings)
    check_disagreements(pages, names, findings)
    check_callouts(pages, findings)
    check_content_hygiene(pages, gaps, findings)
    fanout = source_fanout(pages)
    check_raw(pages, root, raw_dir, findings)
    drift = manifest_drift(raw_dir) if raw_dir and os.path.isdir(raw_dir) else []
    for _, detail in drift:
        findings.append(("RAW_DRIFT", detail))
    if raw_dir and os.path.isdir(raw_dir):
        check_manifest_coverage(raw_dir, findings)
    survey = check_style(pages, root, args.new_page, findings)

    stamped = []
    if args.stamp:
        drifted_set = set()
        for n, _ in drift:
            base = os.path.basename(n)
            drifted_set.add(base)
            drifted_set.add(os.path.splitext(base)[0])
        stamped = apply_stamp(pages, raw_names, drifted_set, gaps)
    stampable = [r for r in content_rels(pages) if pages[r]["layer"] != "maps"]

    counts = {d: sum(1 for p in pages.values() if p["layer"] == d) for d in CONTENT_DIRS}
    optional = ("STYLE", "RAW_UNCITED", "RAW_DRIFT")

    if args.json:
        print(json.dumps({
            "vault": root,
            "raw": raw_dir,
            "pages": len(pages),
            "layers": counts,
            "findings": [{"code": c, "detail": d} for c, d in findings],
            "style_survey": survey,
            "gap_survey": gaps,
            "fanout_survey": fanout,
            "stamped": stamped,
            "index_synced": index_synced,
        }, indent=2))
        return 1 if any(c not in optional for c, _ in findings) else 0

    print(f"vault: {root}")
    print(f"pages: {len(pages)}  ({'  '.join(f'{k} {v}' for k, v in counts.items())})")
    print(f"archive: {raw_dir or 'not checked, pass --raw'}")
    if args.stamp:
        print(f"stamp: {len(stamped)} of {len(stampable)} page(s) rewritten"
              + (f", {len(stampable) - len(stamped)} already current" if stamped else
                 ", all already current"))
    if args.sync_index:
        print("index: regenerated" if index_synced else "index: already current")
    print()
    for code, label in SECTIONS:
        hits = [d for c, d in findings if c == code]
        print(f"-- {label} --")
        print("none" if not hits else "\n".join(hits))
    print("-- style (pages written this run) --")
    style_hits = [d for c, d in findings if c == "STYLE"]
    if not args.new_page:
        print("skipped, pass --new-page for each page written this session")
    else:
        print("ok" if not style_hits else "\n".join(style_hits))
    if survey:
        print("\n-- style survey (pre-existing, not retrofitted) --")
        for rel, bad in sorted(survey.items())[:12]:
            print(f"{rel} -> {bad}")
        if len(survey) > 12:
            print(f"... and {len(survey) - 12} more")
    if fanout:
        print(f"\n-- fanout survey (one source, 3+ concept pages) --")
        for name, n in sorted(fanout.items(), key=lambda kv: (-kv[1], kv[0])):
            print(f"{n:3d}  {name}")
    if gaps:
        ranked = sorted(gaps.items(), key=lambda kv: (-kv[1], kv[0]))
        print(f"\n-- gap survey ([?] markers, {sum(gaps.values())} across {len(gaps)} page(s)) --")
        for rel, n in ranked[:12]:
            print(f"{n:3d}  {rel}")
        if len(ranked) > 12:
            print(f"... and {len(ranked) - 12} more")

    errors = sum(1 for c, _ in findings if c not in optional)
    print(f"\n{errors} finding(s)")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
