#!/usr/bin/env python3
"""Self-test for wiki-lint.py. Builds throwaway vaults, asserts every check fires.

usage:
  python3 tests/selftest.py

Exits 0 when a clean vault passes and a planted-fault vault reports all ten
finding classes, non-zero otherwise. No network, no touch to a real vault.
"""

import json
import os
import subprocess
import sys
import tempfile
import textwrap

HERE = os.path.dirname(os.path.abspath(__file__))
LINT = os.path.join(os.path.dirname(HERE), "scripts", "wiki-lint.py")

CLEAN = {
    "schema.md": "# Schema\n\nIllustrative only: [[Page A]].\n",
    "index.md": textwrap.dedent("""\
        # Index

        ## Sources

        - [[2026-11-20 Clean Source]] - the filing.

        ## Concepts

        - [[Alpha]] - first concept.
        - [[Beta]] - second concept.
        """),
    "sources/2026-11-20 Clean Source.md": textwrap.dedent("""\
        ---
        title: 2026-11-20 Clean Source
        type: source
        status: stable
        created: 2026-11-20
        updated: 2026-11-20
        sources: []
        tags: [source]
        ---

        # 2026-11-20 Clean Source

        Body text.
        """),
    "concepts/Alpha.md": textwrap.dedent("""\
        ---
        title: Alpha
        type: concept
        status: seed
        created: 2026-11-21
        updated: 2026-11-21
        sources: ["[[2026-11-20 Clean Source]]"]
        tags: [concept]
        ---

        # Alpha

        Alpha links to [[Beta]] and rests on [[2026-11-20 Clean Source]].
        """),
    "concepts/Beta.md": textwrap.dedent("""\
        ---
        title: Beta
        type: concept
        status: growing
        created: 2026-11-21
        updated: 2026-11-21
        sources: []
        tags: [concept]
        ---

        # Beta

        Beta links back to [[Alpha]].
        """),
}

LINKED = {
    "index.md": textwrap.dedent("""\
        # Index

        ## Sources

        - [[2026-11-20 Clean Source]] - the filing.

        ## Concepts

        - [[Alpha]] - rests on the filing.
        """),
    "concepts/Alpha.md": textwrap.dedent("""\
        ---
        title: Alpha
        type: concept
        status: seed
        created: 2026-11-20
        updated: 2026-11-20
        sources: ["[[2026-11-20 Clean Source]]"]
        tags: [concept]
        ---

        # Alpha

        Alpha rests on [[2026-11-20 Clean Source]].
        """),
    "sources/2026-11-20 Clean Source.md": textwrap.dedent("""\
        ---
        title: 2026-11-20 Clean Source
        type: source
        status: stable
        created: 2026-11-20
        updated: 2026-11-20
        sources:
          - "[[2026-11-20-clean-source]]"
        tags: [source]
        ---

        # 2026-11-20 Clean Source

        Filed verbatim in `raw/2026-11-20-clean-source.md`, linked through the archive note.
        Read for [[Alpha]].
        """),
}

DIRTY = {
    "schema.md": "# Schema\n\nIllustrative only: [[Page A]].\n",
    "index.md": "# Index\n\n- [[Dirty Page]] - one listed page.\n- [[Ghost Page]] - nothing behind it.\n",
    "sources/2026-11-20 Dirty Source.md": textwrap.dedent("""\
        ---
        title: 2026-11-20 Dirty Source
        type: source
        status: stable
        created: 2026-11-20
        updated: 2026-11-20
        sources: []
        tags: [source]
        ---

        # 2026-11-20 Dirty Source

        Body.
        """),
    "concepts/Dirty Page.md": textwrap.dedent("""\
        ---
        title: Dirty Page
        type: concept
        status: seed
        created: 2026-11-26
        updated: 2026-11-19
        sources: ["[[2026-11-20 Dirty Source]]"]
        tags: [concept]
        ---

        # Dirty Page

        Points at [[Nowhere Page]], uses an em dash \u2014 like this; and a #tag.
        Marker abuse: [[?]].
        """),
    "sources/2026-11-20 Raw Citation.md": textwrap.dedent("""\
        ---
        title: 2026-11-20 Raw Citation
        type: source
        status: seed
        created: 2026-11-20
        updated: 2026-11-20
        sources: []
        tags: [source]
        ---

        # 2026-11-20 Raw Citation

        Filed from `raw/2026-11-20-nothing-here.md`, which does not exist.
        """),
    "sources/2026-11-20 Backtick Source.md": textwrap.dedent("""\
        ---
        title: 2026-11-20 Backtick Source
        type: source
        status: seed
        created: 2026-11-20
        updated: 2026-11-20
        sources: ["`raw/2026-11-20-somewhere.md`"]
        tags: [source]
        ---

        # 2026-11-20 Backtick Source

        A path reads fine in prose and clicks nowhere.
        """),
    "sources/2026-11-20 Ghost Link.md": textwrap.dedent("""\
        ---
        title: 2026-11-20 Ghost Link
        type: source
        status: seed
        created: 2026-11-20
        updated: 2026-11-20
        sources: ["[[No Such Document]]"]
        tags: [source]
        ---

        # 2026-11-20 Ghost Link

        Points at a document that was never filed.
        """),
    "entities/Wrong Layer.md": textwrap.dedent("""\
        ---
        title: Wrong Title
        type: concept
        status: mystery
        created: 20-11-2026
        tags: [x]
        ---

        # Heading Drift
        """),
    "ideas/Dirty Page.md": textwrap.dedent("""\
        ---
        title: Dirty Page
        type: idea
        status: seed
        created: 2026-11-26
        updated: 2026-11-26
        sources: []
        tags: [idea]
        ---

        # Dirty Page
        """),
}


def build(root, files):
    for rel, body in files.items():
        path = os.path.join(root, rel)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(body)


def run(vault, extra=()):
    proc = subprocess.run(
        [sys.executable, LINT, "--vault", vault, "--json", *extra],
        capture_output=True,
        text=True,
    )
    return proc.returncode, json.loads(proc.stdout)


def main():
    failures = []
    with tempfile.TemporaryDirectory() as tmp:
        clean = os.path.join(tmp, "clean")
        build(clean, CLEAN)
        code, out = run(clean, ["--raw", ""])
        if out["findings"]:
            failures.append(f"clean vault reported {out['findings']}")
        if code != 0:
            failures.append(f"clean vault exited {code}")

        linked = os.path.join(tmp, "linked")
        build(linked, LINKED)
        linked_archive = os.path.join(tmp, "linked-archive")
        os.makedirs(linked_archive)
        with open(os.path.join(linked_archive, "2026-11-20-clean-source.md"), "w", encoding="utf-8") as fh:
            fh.write("# Clean Source\n\nThe document itself.\n")
        code, out = run(linked, ["--raw", linked_archive])
        if out["findings"]:
            failures.append(f"linked vault reported {out['findings']}")
        if code != 0:
            failures.append(f"linked vault exited {code}")

        dirty = os.path.join(tmp, "dirty")
        build(dirty, DIRTY)
        archive = os.path.join(tmp, "archive")
        os.makedirs(archive)
        code, out = run(dirty, ["--new-page", "concepts/Dirty Page.md", "--raw", archive])
        codes = {f["code"] for f in out["findings"]}
        expected = {"LINK", "MARKER", "INDEX_MISSING", "INDEX_DANGLING",
                    "ORPHAN", "SCHEMA", "DUPLICATE", "STALE", "STYLE", "RAW_MISSING",
                    "SOURCE_UNLINKED", "SOURCE_NOT_LINK", "SOURCE_DANGLING"}
        missing = expected - codes
        if missing:
            failures.append(f"dirty vault missed checks: {sorted(missing)}")
        if code != 1:
            failures.append(f"dirty vault exited {code}, expected 1")

    if failures:
        for line in failures:
            print(f"FAIL {line}")
        return 1
    print("PASS clean vault: 0 findings")
    print("PASS linked vault: 0 findings with a real archive and both citation forms")
    print("PASS dirty vault: all 13 finding classes reported, exit 1")
    return 0


if __name__ == "__main__":
    sys.exit(main())
