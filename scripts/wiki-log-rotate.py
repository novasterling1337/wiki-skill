#!/usr/bin/env python3
"""Rotate the wiki log. Deterministic, stdlib only, no network.

usage:
  wiki-log-rotate.py [--pages PATH] [--max-chars N] [--target-chars N]
                     [--keep N] [--dry-run]

`log.md` is append-only and every ingest reads it, so an unbounded log turns
into a fixed cost paid on every operation. This moves the oldest entries into
`log/YYYY-MM.md` once the file passes --max-chars, and keeps draining until the
live log is back under --target-chars, with --keep entries as the floor.

Draining to the threshold and stopping there leaves the file one entry short of
rotating again on the next append, which turns a weekly job into a weekly
shuffle of one entry. The target is what stops that.

Order is preserved: entries leave `log.md` oldest-first and are appended to
their month file, which only ever grows at the end. A second run on an
already-small log writes nothing.

Exit 0 when nothing moved, 1 when entries moved (so a caller can decide whether
to report), 2 on a missing or unreadable log.
"""

import argparse
import os
import re
import sys

ENTRY_RE = re.compile(r"^## \[(\d{4}-\d{2})-\d{2}\]", re.M)


def split_log(text: str):
    """(preamble, [(month, entry_text)]), keeping each entry's trailing blank line."""
    marks = [m.start() for m in ENTRY_RE.finditer(text)]
    if not marks:
        return text, []
    preamble = text[: marks[0]]
    entries = []
    for i, start in enumerate(marks):
        end = marks[i + 1] if i + 1 < len(marks) else len(text)
        chunk = text[start:end]
        match = ENTRY_RE.match(chunk)
        month = match.group(1) if match else "0000-00"
        entries.append((month, chunk.rstrip("\n") + "\n\n"))
    return preamble, entries


def main() -> int:
    home = os.path.expanduser("~")
    default_pages = os.environ.get("WIKI_PAGES") or os.path.join(
        home, "Library/Mobile Documents/com~apple~CloudDocs/Obsidian/Wiki/wiki")
    ap = argparse.ArgumentParser()
    ap.add_argument("--pages", default=default_pages)
    ap.add_argument("--max-chars", type=int, default=20000)
    ap.add_argument("--target-chars", type=int, default=0,
                    help="drain the live log back to this size (default 60%% of --max-chars)")
    ap.add_argument("--keep", type=int, default=10,
                    help="never leave fewer entries than this in log.md")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    log_path = os.path.join(os.path.abspath(os.path.expanduser(args.pages)), "log.md")
    if not os.path.isfile(log_path):
        print(f"log not found: {log_path}")
        return 2
    text = open(log_path, encoding="utf-8", errors="replace").read()
    if len(text) <= args.max_chars:
        return 0

    preamble, entries = split_log(text)
    if len(entries) <= args.keep:
        return 0  # too few entries to move without emptying the live log

    target = args.target_chars or max(4000, int(args.max_chars * 0.6))
    moved = []
    kept_size = len(preamble) + sum(len(e) for _, e in entries)
    while entries and len(entries) > args.keep and kept_size > target:
        month, chunk = entries.pop(0)
        moved.append((month, chunk))
        kept_size -= len(chunk)

    if not moved:
        return 0

    if args.dry_run:
        print(f"would move {len(moved)} entr(ies): "
              f"{moved[0][0]}..{moved[-1][0]}, {len(text)} -> {kept_size} chars")
        return 1

    pages = os.path.abspath(os.path.expanduser(args.pages))
    archive = os.path.join(pages, "log")
    os.makedirs(archive, exist_ok=True)
    for month, chunk in moved:
        path = os.path.join(archive, f"{month}.md")
        if not os.path.exists(path):
            with open(path, "w", encoding="utf-8") as fh:
                fh.write(f"# Log {month}\n\nRotated out of `log.md`, kept in the order it was written. "
                         "The same entry format as the live log.\n\n")
        with open(path, "a", encoding="utf-8") as fh:
            fh.write(chunk)

    rebuilt = preamble + "".join(chunk for _, chunk in entries)
    with open(log_path, "w", encoding="utf-8") as fh:
        fh.write(rebuilt)
    print(f"rotated {len(moved)} entr(ies) into log/: {len(text)} -> {len(rebuilt)} chars, "
          f"{len(entries)} entr(ies) left in log.md")
    return 1


if __name__ == "__main__":
    sys.exit(main())
