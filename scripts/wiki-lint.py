#!/usr/bin/env python3
"""Health check for the LLM wiki vault. Deterministic, stdlib only, no network.

usage:
  wiki-lint.py [--vault PATH] [--new-page REL_PATH ...] [--json]

Checks
  links      [[Page]] with no page behind it, and [[?]] markers
  index      content pages absent from index.md; index entries with no page
  orphans    content pages with no inbound wikilink from another page
  schema     frontmatter keys, type vs directory, title vs filename vs H1,
             status vocabulary, date format, duplicate page names
  stale      a page whose `updated` predates the newest source it cites
  raw        `Wiki Raw/<file>` cited by a page but absent from the archive,
             and archived files that no page cites (reported, not fatal)
  style      em dash, semicolon and hashtag counts; the survey always runs,
             the pass/fail gate only covers pages named with --new-page

Pages are indexed by path, not by name, so two pages sharing a name are both
checked and reported as duplicates instead of one silently shadowing the other.
Wikilinks resolve by name, the way Obsidian resolves them.

The raw archive lives outside the vault, so it is passed in with --raw. With
no --raw flag the raw checks are skipped. Image embeds inside archived texts are
not checked: they resolve in Obsidian only when the archive is open as a vault.

Expected false positive: index.md predates the em-dash rule.

Exit 1 when anything other than the style survey is reported.
"""

import argparse
import glob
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
}
CONTROL_FILES = {"index.md", "log.md", "schema.md"}
ILLUSTRATIVE = {"schema.md"}
REQUIRED_KEYS = ("title", "type", "status", "created", "updated", "sources", "tags")
STATUS = ("seed", "growing", "stable")
ASSET_EXT = (
    ".jpg", ".jpeg", ".png", ".gif", ".svg", ".webp", ".pdf",
    ".mp3", ".mp4", ".m4a", ".wav", ".canvas", ".zip",
)

LINK_RE = re.compile(r"\[\[([^\]|#]+)(?:#[^\]|]*)?(?:\|[^\]]*)?\]\]")
MARKER_LINK_RE = re.compile(r"\[\[\s*\?\s*\]\]")
HASHTAG_RE = re.compile(r"(?<!\w)#\w")
FM_RE = re.compile(r"^---\r?\n(.*?)\r?\n---\r?\n", re.S)
H1_RE = re.compile(r"^#\s+(.+?)\s*$", re.M)
DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
DATE_PREFIX_RE = re.compile(r"^\d{4}-\d{2}-\d{2}[- ]+")
RAW_REF_RE = re.compile(r"`Wiki Raw/([^`\n]+)`")

SECTIONS = [
    ("LINK", "links"),
    ("MARKER", "markers"),
    ("INDEX_MISSING", "index: page not listed"),
    ("INDEX_DANGLING", "index: entry with no page"),
    ("ORPHAN", "orphans"),
    ("SCHEMA", "schema"),
    ("DUPLICATE", "duplicate page names"),
    ("STALE", "stale"),
    ("RAW_MISSING", "raw: cited but missing"),
    ("RAW_UNCITED", "raw: archived but never cited"),
    ("RAW_IN_VAULT", "raw: archive inside the vault"),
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


def check_links(pages, names, findings):
    for rel, page in pages.items():
        if page["base"] in ILLUSTRATIVE or page["base"] == "index.md":
            continue  # schema.md examples are deliberate; index links are checked separately
        for target in wikilinks(page["text"]):
            if target not in names:
                findings.append(("LINK", f"{rel} -> [[{target}]]"))
        if MARKER_LINK_RE.search(page["text"]):
            findings.append(("MARKER", f"{rel} -> [[?]] is a link, write plain [?]"))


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


def check_orphans(pages, findings):
    inbound = {rel: 0 for rel in pages}
    for rel, page in pages.items():
        if page["base"] in CONTROL_FILES:
            continue
        for target in set(wikilinks(page["text"])):
            for hit in [r for r, p in pages.items() if p["name"] == target]:
                if hit != rel:
                    inbound[hit] += 1
    for rel in content_rels(pages):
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


def check_stale(pages, findings):
    for rel in content_rels(pages):
        page = pages[rel]
        updated = iso(page["fm"].get("updated", ""))
        if not updated:
            continue
        for target in wikilinks(page["fm"].get("sources", "")):
            cited = [p for p in pages.values() if p["name"] == target and p["layer"] == "sources"]
            for src in cited:
                created = iso(src["fm"].get("created", ""))
                if created and created > updated:
                    findings.append(
                        ("STALE", f"{rel} updated {updated} but cites [[{target}]] created {created}")
                    )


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
    if os.path.isdir(os.path.join(root, "raw")):
        findings.append(("RAW_IN_VAULT", f"{os.path.join(root, 'raw')} should live outside the vault"))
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
                    findings.append(("RAW_MISSING", f"{rel} -> Wiki Raw/{target}"))
                continue
            cited.add(target)
            if not os.path.exists(os.path.join(raw_dir, target)):
                findings.append(("RAW_MISSING", f"{rel} -> Wiki Raw/{target}"))
    archived = set()
    for dirpath, dirnames, filenames in os.walk(raw_dir):
        dirnames[:] = [d for d in dirnames if not d.startswith(".")]
        for name in filenames:
            if name.startswith(".") or name == "manifest.tsv":
                continue
            archived.add(os.path.relpath(os.path.join(dirpath, name), raw_dir))
    for rel in sorted(archived - cited):
        if any(rel.startswith(d + os.sep) for d in cited_dirs):
            continue
        findings.append(("RAW_UNCITED", f"Wiki Raw/{rel}"))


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
    default_vault = os.environ.get("WIKI_VAULT") or os.path.join(
        os.path.expanduser("~"),
        "Library/Mobile Documents/com~apple~CloudDocs/Obsidian/Wiki",
    )
    ap.add_argument("--vault", default=default_vault)
    ap.add_argument("--raw", default=os.environ.get("WIKI_RAW", ""),
                    help="raw archive directory outside the vault")
    ap.add_argument("--new-page", action="append", default=[], metavar="REL_PATH")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()

    root = os.path.abspath(os.path.expanduser(args.vault))
    if not os.path.isdir(root):
        print(f"vault not found: {root}")
        return 2

    pages = load(root)
    names = name_index(pages)
    findings = []
    check_links(pages, names, findings)
    check_index(pages, names, findings)
    check_orphans(pages, findings)
    check_schema(pages, findings)
    check_stale(pages, findings)
    raw_dir = os.path.abspath(os.path.expanduser(args.raw)) if args.raw else ""
    check_raw(pages, root, raw_dir, findings)
    survey = check_style(pages, root, args.new_page, findings)

    counts = {d: sum(1 for p in pages.values() if p["layer"] == d) for d in CONTENT_DIRS}

    if args.json:
        print(json.dumps({
            "vault": root,
            "raw": raw_dir,
            "pages": len(pages),
            "layers": counts,
            "findings": [{"code": c, "detail": d} for c, d in findings],
            "style_survey": survey,
        }, indent=2))
        return 1 if any(c not in ("STYLE", "RAW_UNCITED") for c, _ in findings) else 0

    print(f"vault: {root}")
    print(f"pages: {len(pages)}  ({'  '.join(f'{k} {v}' for k, v in counts.items())})")
    print(f"archive: {raw_dir or 'not checked, pass --raw'}\n")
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

    errors = sum(1 for c, _ in findings if c not in ("STYLE", "RAW_UNCITED"))
    print(f"\n{errors} finding(s)")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
