#!/usr/bin/env python3
"""Self-test for wiki-lint.py. Builds throwaway vaults, asserts every check fires.

usage:
  python3 tests/selftest.py

Exits 0 when a clean vault passes and a planted-fault vault reports every
finding class it plants, non-zero otherwise. No network, no touch to a real vault.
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
        status: seed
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

        # Drift walks manifest -> disk, so an archive with no row was invisible to
        # it. Coverage is the other direction, and it is fatal: a row is the only
        # thing that ever reads the bytes back. Assets, duplicates, parked names
        # and a folder card are not sources and must not be reported.
        cover = os.path.join(tmp, "cover")
        build(cover, {"index.md": "# Index\n", "schema.md": "# Schema\n"})
        cover_archive = os.path.join(tmp, "cover-archive")
        for sub in ("originals", "duplicates", "assets"):
            os.makedirs(os.path.join(cover_archive, sub))
        filed = "# Document\n\nA filed source.\n"
        unrowed = {
            "2026-11-20-unrowed.md": filed,
            os.path.join("originals", "2026-11-20-unrowed.pdf"): "%PDF-1.4 test\n",
        }
        exempt = {
            "2026-11-20-rowed.md": filed,
            os.path.join("duplicates", "2026-11-20-rowed.md"): filed,
            os.path.join("assets", "2026-11-20-figure.jpg"): "jpeg bytes\n",
            "_parked.md": filed,
        }
        for name, text in {**exempt, **unrowed}.items():
            with open(os.path.join(cover_archive, name), "w", encoding="utf-8") as doc:
                doc.write(text)
        with open(os.path.join(cover_archive, "manifest.tsv"), "w", encoding="utf-8") as fh:
            fh.write("\t".join([hashlib.sha256(filed.encode()).hexdigest(),
                                "rowed.md", "2026-11-20", "2026-11-20-rowed.md"]) + "\n")
        code, out = run(cover, ["--raw", cover_archive])
        no_row = [f["detail"] for f in out["findings"] if f["code"] == "RAW_NO_ROW"]
        if len(no_row) != 2 or not any("unrowed.md" in d for d in no_row) \
                or not any("unrowed.pdf" in d for d in no_row):
            failures.append(f"coverage vault reported {out['findings']}, expected RAW_NO_ROW on the unrowed document and original only")
        if any(w in " ".join(no_row) for w in ("duplicates", "assets", "_parked")) \
                or any(d.endswith("2026-11-20-rowed.md") for d in no_row):
            failures.append(f"coverage vault flagged an exempt file: {no_row}")
        if code != 1:
            failures.append(f"coverage vault exited {code}, expected 1: an unrowed archive is the archive no check reaches")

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
        # The archive belongs to the fixture. Without --raw the linter falls back to
        # WIKI_RAW, so this case used to read whatever vault the machine happened to
        # have: green on a readable host, a TCC permission error on a headless one.
        chain_archive = os.path.join(tmp, "chain-archive")
        os.makedirs(chain_archive)
        with open(os.path.join(chain_archive, "2026-11-25-raw-doc.md"), "w", encoding="utf-8") as fh:
            fh.write("# Raw document\n\nThe body the source page summarizes.\n")
        code, out = run(chain, ["--raw", chain_archive])
        stale = [f["detail"] for f in out["findings"] if f["code"] == "STALE"]
        if len(stale) != 1 or "Old Reach" not in stale[0]:
            failures.append(f"chain vault stale findings {stale}, expected one on concepts/Old Reach.md")

        # Stamping writes five derived keys and nothing else: not the prose, not
        # `updated`, and not a byte of a page whose values are already current.
        st = os.path.join(tmp, "stamp")
        body = "# Document\n\nThe body as filed.\n"
        build(st, {
            "index.md": "# Index\n\n- [[2026-11-20 Doc]] - the filing.\n- [[2026-11-20 Gone Doc]] - the drifted filing.\n- [[Fresh]] - current.\n- [[Old]] - behind.\n",
            "maps/Core.md": "---\ntitle: Core\ntype: map\nstatus: growing\ncreated: 2026-11-20\nupdated: 2026-11-20\nsources: []\ntags: [map]\ntopics: [Core]\n---\n\n# Core\n\n- [[2026-11-20 Doc]]\n- [[2026-11-20 Gone Doc]]\n- [[Fresh]]\n- [[Old]]\n",
            "sources/2026-11-20 Doc.md": "---\ntitle: 2026-11-20 Doc\ntype: source\nstatus: stable\ncreated: 2026-11-20\nupdated: 2026-11-20\nsources: [\"[[2026-11-20-plain]]\"]\ntags: [source]\ntopics: [Core]\n---\n\n# 2026-11-20 Doc\n\nFiled verbatim in `raw/2026-11-20-plain.md`.\n",
            "sources/2026-11-20 Gone Doc.md": "---\ntitle: 2026-11-20 Gone Doc\ntype: source\nstatus: stable\ncreated: 2026-11-20\nupdated: 2026-11-20\nsources: [\"[[2026-11-20-gone]]\"]\ntags: [source]\ntopics: [Core]\n---\n\n# 2026-11-20 Gone Doc\n\nFiled verbatim in `raw/2026-11-20-gone.md`.\n",
            "concepts/Fresh.md": "---\ntitle: Fresh\ntype: concept\nstatus: growing\ncreated: 2026-11-20\nupdated: 2026-11-20\nsources: [\"[[2026-11-20 Doc]]\"]\ntags: [concept]\ntopics: [Core]\n---\n\n# Fresh\n\nRead the same day.\n",
            "concepts/Old.md": "---\ntitle: Old\ntype: concept\nstatus: growing\ncreated: 2026-11-10\nupdated: 2026-11-10\nsources: [\"[[2026-11-20 Doc]]\"]\ntags: [concept]\ntopics: [Core]\n---\n\n# Old\n\nRead before the document. A first premise [?] and a second one [?].\n",
        })
        st_archive = os.path.join(tmp, "stamp-archive")
        os.makedirs(st_archive)
        with open(os.path.join(st_archive, "2026-11-20-plain.md"), "w", encoding="utf-8") as fh:
            fh.write(body)
        with open(os.path.join(st_archive, "2026-11-20-gone.md"), "w", encoding="utf-8") as fh:
            fh.write("# Gone\n\nEdited after it was filed.\n")
        with open(os.path.join(st_archive, "manifest.tsv"), "w", encoding="utf-8") as fh:
            fh.write("\t".join([hashlib.sha256(body.encode()).hexdigest(),
                                "plain.md", "2026-11-20", "2026-11-20-plain.md"]) + "\n")
            fh.write("\t".join([hashlib.sha256(b"# Gone\n\nAs it was filed.\n").hexdigest(),
                                "gone.md", "2026-11-20", "2026-11-20-gone.md"]) + "\n")

        def stamped(rel):
            with open(os.path.join(st, rel), encoding="utf-8") as fh:
                fm = fh.read().split("\n---", 1)[0]
            out = {}
            for line in fm.splitlines():
                if ":" in line:
                    k, _, v = line.partition(":")
                    out[k.strip()] = v.strip()
            return out

        code, out = run(st, ["--stamp", "--raw", st_archive])
        if out.get("stamped") is None:
            failures.append("stamp: no stamped list in the JSON report")
        fresh = stamped("concepts/Fresh.md")
        old = stamped("concepts/Old.md")
        want = {"evidence": "2026-11-20", "stale": "false", "drift": "false",
                "gaps": "0", "cited": "1"}
        for key, val in want.items():
            if fresh.get(key) != val:
                failures.append(f"stamp: concepts/Fresh.md {key}={fresh.get(key)!r}, expected {val!r}")
        if old.get("stale") != "true":
            failures.append(f"stamp: concepts/Old.md stale={old.get('stale')!r}, expected 'true'")
        if old.get("gaps") != "2":
            failures.append(f"stamp: concepts/Old.md gaps={old.get('gaps')!r}, expected '2'")
        if old.get("updated") != "2026-11-10":
            failures.append(f"stamp: concepts/Old.md updated={old.get('updated')!r}, the stamp moved it")
        if old.get("evidence") != "2026-11-20":
            failures.append(f"stamp: concepts/Old.md evidence={old.get('evidence')!r}, expected the document date")
        if stamped("sources/2026-11-20 Gone Doc.md").get("drift") != "true":
            failures.append("stamp: the page over a drifted archive did not get drift: true")
        if stamped("maps/Core.md").get("gaps"):
            failures.append("stamp: a map page was stamped, maps are skipped")
        code, out = run(st, ["--stamp", "--raw", st_archive])
        if out.get("stamped"):
            failures.append(f"stamp is not idempotent: second run rewrote {out['stamped']}")

        # New checks: stable-with-gaps gate, INDEX_DRIFT + --sync-index, STRAY_FILE,
        # CONTRADICTION_ONESIDED, and binary drift stamping.
        extra_v = os.path.join(tmp, "extra")
        build(extra_v, {
            "index.md": textwrap.dedent("""\
                # Index

                ## Concepts

                - [[Gapped]] · concept · growing · Core
                - [[Side A]] · concept · seed · Core
                - [[Side B]] · concept · seed · Core

                ## Sources

                - [[2026-11-20 S1]] · source · stable · Core
                - [[2026-11-20 S2, with comma]] · source · stable · Core
                - [[2026-11-20 S3]] · source · stable · Core

                ## Maps

                - [[Core]] · map · growing · Core
                - [[Folded]] · map · growing · Folded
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

                - [[2026-11-20 S1]]
                - [[2026-11-20 S2, with comma]]
                - [[2026-11-20 S3]]
                - [[Gapped]]
                - [[Side A]]
                - [[Side B]]

                ## Open contradictions

                - [[Side A]] · [[Side B]]
                """),
            # A map that survived a fold: its entries are pages that never name
            # the topic, so nobody browsing it reaches a member of it.
            "maps/Folded.md": textwrap.dedent("""\
                ---
                title: Folded
                type: map
                status: growing
                created: 2026-11-20
                updated: 2026-11-20
                sources: []
                tags: [map]
                topics: [Folded]
                ---

                # Folded

                - [[Gapped]]: filed here before the topic was folded away.
                """),
            "sources/2026-11-20 S1.md": "---\ntitle: 2026-11-20 S1\ntype: source\nstatus: stable\ncreated: 2026-11-20\nupdated: 2026-11-20\nsources: []\ntags: [source]\ntopics: [Core]\n---\n\n# 2026-11-20 S1\n\n[[Gapped]] [[Side A]] [[Side B]]\n",
            "sources/2026-11-20 S2, with comma.md": "---\ntitle: 2026-11-20 S2, with comma\ntype: source\nstatus: stable\ncreated: 2026-11-20\nupdated: 2026-11-20\nsources: []\ntags: [source]\ntopics: [Core]\n---\n\n# 2026-11-20 S2, with comma\n\n[[Gapped]]\n",
            "sources/2026-11-20 S3.md": "---\ntitle: 2026-11-20 S3\ntype: source\nstatus: stable\ncreated: 2026-11-20\nupdated: 2026-11-20\nsources: []\ntags: [source]\ntopics: [Core]\n---\n\n# 2026-11-20 S3\n\n[[Gapped]]\n",
            "concepts/Gapped.md": "---\ntitle: Gapped\ntype: concept\nstatus: stable\ncreated: 2026-11-20\nupdated: 2026-11-20\nsources: [\"[[2026-11-20 S1]]\", \"[[2026-11-20 S2, with comma]]\", \"[[2026-11-20 S3]]\"]\ntags: [concept]\ntopics: [Core]\n---\n\n# Gapped\n\nThree sources but still has an open premise [?].\n",
            "concepts/Side A.md": "---\ntitle: Side A\ntype: concept\nstatus: seed\ncreated: 2026-11-20\nupdated: 2026-11-20\nsources: [\"[[2026-11-20 S1]]\"]\ntags: [concept]\ntopics: [Core]\ncontradicts: [\"[[Side B]]\"]\n---\n\n# Side A\n\nSource: [[2026-11-20 S1]].\n\nDisagrees with [[Side B]].\n",
            "concepts/Side B.md": "---\ntitle: Side B\ntype: concept\nstatus: seed\ncreated: 2026-11-20\nupdated: 2026-11-20\nsources: [\"[[2026-11-20 S1]]\"]\ntags: [concept]\ntopics: [Core]\n---\n\n# Side B\n\nNo reciprocal contradicts edge, and broken alias [[Side A|\ufffc]].\n",
            "_probe.md": "# Stray probe\n",
        })
        code, out = run(extra_v, ["--raw", ""])
        extra_codes = {f["code"] for f in out["findings"]}
        for want_code in (
            "STATUS_PROMOTION",
            "INDEX_DRIFT",
            "STRAY_FILE",
            "CONTRADICTION_ONESIDED",
            "LINK_ALIAS",
            "OPEN_QUESTIONS_MISSING",
            "TOP_SOURCE_BLOCK",
            "MAP_ENTRY_OFFTOPIC",
        ):
            if want_code not in extra_codes:
                failures.append(f"extra vault missed {want_code}; got {sorted(extra_codes)}")
        offtopic = [f["detail"] for f in out["findings"] if f["code"] == "MAP_ENTRY_OFFTOPIC"]
        if len(offtopic) != 1 or "Gapped" not in offtopic[0]:
            failures.append(f"extra vault MAP_ENTRY_OFFTOPIC {offtopic}, expected one naming Gapped")
        # Sync index and confirm INDEX_DRIFT clears and is idempotent.
        code, out = run(extra_v, ["--raw", "", "--sync-index"])
        if not out.get("index_synced"):
            failures.append("sync-index did not report index_synced=True on drifted index")
        if any(f["code"] == "INDEX_DRIFT" for f in out["findings"]):
            failures.append(f"sync-index left INDEX_DRIFT findings: {out['findings']}")
        code, out = run(extra_v, ["--raw", "", "--sync-index"])
        if out.get("index_synced"):
            failures.append("sync-index is not idempotent on second run")

    if failures:
        for line in failures:
            print(f"FAIL {line}")
        return 1
    print("PASS clean vault: 0 findings")
    print("PASS linked vault: 0 findings with a real archive and both citation forms")
    print("PASS dirty vault: all 13 finding classes reported, exit 1")
    print("PASS gap survey: a plain [?] counted, a [[?]] link not")
    print("PASS drift vault: a provenance paragraph forgiven, an edited document reported, exit 0")
    print("PASS coverage vault: an unrowed archive fatal, assets/ duplicates/ _names/ rowed files silent")
    print("PASS chain vault: staleness followed through the source page to the document behind it")
    print("PASS stamp: five keys written, updated untouched, maps skipped, idempotent on the second run")
    print("PASS extra: stable-with-gaps, INDEX_DRIFT + --sync-index, STRAY_FILE, CONTRADICTION_ONESIDED, LINK_ALIAS, OPEN_QUESTIONS_MISSING, TOP_SOURCE_BLOCK, MAP_ENTRY_OFFTOPIC")
    return 0


if __name__ == "__main__":
    sys.exit(main())
