#!/usr/bin/env python3
"""Self-test for wiki-lint.py. Builds throwaway vaults, asserts every check fires.

usage:
  python3 tests/selftest.py

Exits 0 when a clean vault passes and a planted-fault vault reports all ten
finding classes, non-zero otherwise. No network, no touch to a real vault.
"""

import hashlib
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

        ## Maps

        - [[Core]] - the only topic.
        """),
    "maps/Core.md": textwrap.dedent("""\
        ---
        title: Core
        type: map
        status: growing
        created: 2026-11-21
        updated: 2026-11-21
        sources: []
        tags: [map]
        topics: [Core]
        ---

        # Core

        - [[2026-11-20 Clean Source]]: the filing.
        - [[Alpha]]: first concept.
        - [[Beta]]: second concept.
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
        topics: [Core]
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
        topics: [Core]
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
        sources: ["[[2026-11-20 Clean Source]]"]
        tags: [concept]
        topics: [Core]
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

        ## Maps

        - [[Core]] - the only topic.
        """),
    "maps/Core.md": textwrap.dedent("""\
        ---
        title: Core
        type: map
        status: growing
        created: 2026-11-20
        updated: 2026-11-20
        sources: []
        tags: [map]
        topics: [Core]
        ---

        # Core

        - [[2026-11-20 Clean Source]]: the filing.
        - [[Alpha]]: rests on the filing.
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
        topics: [Core]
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
        topics: [Core]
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
        An unsourced premise [?].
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
        if out["gap_survey"].get("concepts/Dirty Page.md") != 1:
            failures.append(f"gap survey counted {out['gap_survey']}, expected 1 for the plain [?] and none for the [[?]] link")

        # An archive carries a provenance paragraph the manifest never hashed, so
        # the check reconciles the body and still catches a document that changed.
        drift = os.path.join(tmp, "drift")
        build(drift, {"index.md": "# Index\n", "schema.md": "# Schema\n"})
        drift_archive = os.path.join(tmp, "drift-archive")
        os.makedirs(drift_archive)
        body = "# Document\n\nThe body as filed.\n"
        rows = [
            ("2026-11-20-plain.md", body, body),
            ("2026-11-20-headered.md", "Source: filed for the test.\n\n" + body, body),
            ("2026-11-20-changed.md", "# Document\n\nEdited after filing.\n", body),
        ]
        with open(os.path.join(drift_archive, "manifest.tsv"), "w", encoding="utf-8") as fh:
            for name, on_disk, hashed in rows:
                with open(os.path.join(drift_archive, name), "w", encoding="utf-8") as doc:
                    doc.write(on_disk)
                fh.write("\t".join([
                    hashlib.sha256(hashed.encode()).hexdigest(),
                    name, "2026-11-20", name,
                ]) + "\n")
        code, out = run(drift, ["--raw", drift_archive])
        drift_codes = [f["code"] for f in out["findings"] if f["code"] != "RAW_UNCITED"]
        if drift_codes != ["RAW_DRIFT"]:
            failures.append(f"drift vault reported {out['findings']}, expected one RAW_DRIFT on the edited document")
        elif "changed.md" not in out["findings"][0]["detail"]:
            failures.append(f"drift vault flagged the wrong file: {out['findings'][0]['detail']}")
        if code != 0:
            failures.append(f"drift vault exited {code}, expected 0: drift is reported, not fatal")

        # Two-hop evidence: a concept rests on a source page, not on the raw file,
        # so the date that matters is the document at the end of the chain.
        chain = os.path.join(tmp, "chain")
        build(chain, {
            "index.md": "# Index\n\n- [[Fresh Reach]] - read after the document.\n- [[Old Reach]] - read before it.\n- [[2026-11-25 Doc]] - the filing.\n",
            "maps/Core.md": "---\ntitle: Core\ntype: map\nstatus: growing\ncreated: 2026-11-25\nupdated: 2026-11-25\nsources: []\ntags: [map]\ntopics: [Core]\n---\n\n# Core\n\n- [[Fresh Reach]]\n- [[Old Reach]]\n- [[2026-11-25 Doc]]\n",
            "sources/2026-11-25 Doc.md": "---\ntitle: 2026-11-25 Doc\ntype: source\nstatus: stable\ncreated: 2026-11-25\nupdated: 2026-11-25\nsources: [\"[[2026-11-25-raw-doc]]\"]\ntags: [source]\ntopics: [Core]\n---\n\n# 2026-11-25 Doc\n\nBody.\n",
            "concepts/Fresh Reach.md": "---\ntitle: Fresh Reach\ntype: concept\nstatus: growing\ncreated: 2026-11-25\nupdated: 2026-11-25\nsources: [\"[[2026-11-25 Doc]]\"]\ntags: [concept]\ntopics: [Core]\n---\n\n# Fresh Reach\n\nRead on the same day.\n",
            "concepts/Old Reach.md": "---\ntitle: Old Reach\ntype: concept\nstatus: growing\ncreated: 2026-11-20\nupdated: 2026-11-20\nsources: [\"[[2026-11-25 Doc]]\"]\ntags: [concept]\ntopics: [Core]\n---\n\n# Old Reach\n\nRead before the document arrived, and never re-read.\n",
        })
        code, out = run(chain, [])
        stale = [f["detail"] for f in out["findings"] if f["code"] == "STALE"]
        if len(stale) != 1 or "Old Reach" not in stale[0]:
            failures.append(f"chain vault stale findings {stale}, expected one on concepts/Old Reach.md")

    if failures:
        for line in failures:
            print(f"FAIL {line}")
        return 1
    print("PASS clean vault: 0 findings")
    print("PASS linked vault: 0 findings with a real archive and both citation forms")
    print("PASS dirty vault: all 13 finding classes reported, exit 1")
    print("PASS gap survey: a plain [?] counted, a [[?]] link not")
    print("PASS drift vault: a provenance paragraph forgiven, an edited document reported, exit 0")
    print("PASS chain vault: staleness followed through the source page to the document behind it")
    return 0


if __name__ == "__main__":
    sys.exit(main())
