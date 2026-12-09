#!/usr/bin/env bash
# wiki-lint-weekly.sh — the vault-wide lint that nothing else runs.
#
# The ingest job only lints the pages it just wrote, inside its own session. No
# job audits the vault as a whole, so drift accumulates: a renamed page leaves
# broken links behind, index.md keeps lines for pages that no longer exist, an
# orphan never gets an inbound link, a source page loses its provenance link.
# This closes that gap on a weekly schedule.
#
# A clean vault costs nothing. The linter exits 0, this script prints nothing and
# exits 0, so cron sends nothing and no model is called. Only when the linter
# fails does it start ONE Hermes session, hand it the findings, and let it repair
# what is mechanical. The lint then runs again and the report is the delta.
#
# The repair pass is deliberately bounded: pages only, never the raw archive,
# never a deletion, never a rename, never an invented fact to make a link
# resolve. What cannot be fixed without judgment stays and is reported.
#
# bash 3.2 only. Cron inherits the stock shell, so no mapfile and no negative
# array indices. This file is canonical in the skill repo, next to wiki-lint.py.
# Cron resolves script names under $HERMES_HOME/scripts and refuses paths outside
# it, so run scripts/install.sh after editing: it copies and checks the hash.
#
# usage: wiki-lint-weekly.sh [--dry-run]
# exits: 0 clean, or every finding the linter reported was fixed
#        1 findings remain (listed in the output)
#        2 the vault, the archive or the linter is missing
#   --dry-run lints and prints the findings, never starts a session

set -uo pipefail

OBS="${WIKI_PARENT:-$HOME/Library/Mobile Documents/com~apple~CloudDocs/Obsidian}"
ROOT="${WIKI_ROOT:-$OBS/Wiki}"                                  # the Obsidian vault
PAGES="${WIKI_PAGES:-$ROOT/wiki}"                               # the agent's pages
RAW="${WIKI_RAW:-$ROOT/raw}"                                    # immutable archive
LINT="${WIKI_LINT:-${HERMES_HOME:-$HOME/.hermes}/skills/note-taking/wiki/scripts/wiki-lint.py}"
ROTATE="${WIKI_ROTATE:-${HERMES_HOME:-$HOME/.hermes}/skills/note-taking/wiki/scripts/wiki-log-rotate.py}"

STATE="${HERMES_STATE:-$HOME/.hermes/state}"
LOG="$STATE/wiki-lint.log"
LIST="$STATE/wiki-lint-findings.txt"
LOCK="$STATE/wiki-ingest.lock.d"      # the ingest job's lock: never two writers

AGENT_TIMEOUT="${WIKI_LINT_BUDGET:-1200}"    # agent run budget, seconds
MAX_TURNS="${WIKI_LINT_MAX_TURNS:-40}"
TOOLSETS="${WIKI_LINT_TOOLSETS:-file,skills,todo}"
LOCK_WAIT="${WIKI_LINT_LOCK_WAIT:-900}"      # give an in-flight ingest this long
REPORT_CAP=15                                # findings echoed when some remain
DRY_RUN=0
[ "${1:-}" = "--dry-run" ] && DRY_RUN=1

HERMES_BIN="${HERMES_BIN:-$(command -v hermes 2>/dev/null || echo "$HOME/.local/bin/hermes")}"
PY="${PYTHON_BIN:-$(command -v python3 2>/dev/null || echo /usr/bin/python3)}"

mkdir -p "$STATE" || exit 2
ts() { date '+%Y-%m-%dT%H:%M:%S%z'; }
log() { printf '%s %s\n' "$(ts)" "$*" >>"$LOG"; }

for d in "$PAGES" "$RAW"; do
    [ -d "$d" ] || { echo "wiki-lint-weekly: missing directory $d"; exit 2; }
done
[ -f "$LINT" ] || { echo "wiki-lint-weekly: linter not found at $LINT"; exit 2; }

# ---------------------------------------------------------------- lock
# Same directory the ingest job uses, so a repair pass can never collide with a
# filing pass writing the same pages. Wait a bounded time instead of skipping a
# whole week on a 15-minute job.
waited=0
while ! mkdir "$LOCK" 2>/dev/null; do
    owner="$(cat "$LOCK/pid" 2>/dev/null || echo '')"
    if [ -z "$owner" ] || ! kill -0 "$owner" 2>/dev/null; then
        log "stale lock from ${owner:-unknown}, taking it"
        rm -rf "$LOCK"
        mkdir "$LOCK" 2>/dev/null && break
        sleep 5
        continue
    fi
    if [ "$waited" -ge "$LOCK_WAIT" ]; then
        log "skip: ingest run $owner still live after ${waited}s"
        exit 0
    fi
    sleep 30
    waited=$((waited + 30))
done
printf '%s' "$$" >"$LOCK/pid"
PROMPT_FILE=""
J_BEFORE="$(mktemp "${TMPDIR:-/tmp}/wiki-lint-before.XXXXXX")"
J_AFTER="$(mktemp "${TMPDIR:-/tmp}/wiki-lint-after.XXXXXX")"
trap 'rm -rf "$LOCK"; [ -n "$PROMPT_FILE" ] && rm -f "$PROMPT_FILE"; rm -f "$J_BEFORE" "$J_AFTER"' EXIT

# ---------------------------------------------------------------- log rotation
# Deterministic, needs no session, and runs before the lint so a repair pass
# reads a bounded log instead of a year of entries. Once log.md passes 20,000
# characters the oldest entries move into wiki/log/YYYY-MM.md and the last ten
# stay. A quiet week rotates nothing and prints nothing.
if [ -f "$ROTATE" ]; then
    if [ "$DRY_RUN" = 1 ]; then
        rot="$("$PY" "$ROTATE" --pages "$PAGES" --keep 10 --dry-run 2>>"$LOG" || true)"
    else
        rot="$("$PY" "$ROTATE" --pages "$PAGES" --keep 10 2>>"$LOG" || true)"
    fi
    [ -n "$rot" ] && log "rotate: $rot"
fi

# ---------------------------------------------------------------- lint
count_findings() {  # count_findings JSON
    "$PY" -c 'import json,sys
try:
    d=json.load(open(sys.argv[1]))
    print(len(d["findings"]))
except Exception:
    print("?")' "$1" 2>/dev/null
}

# Stamp derived keys and sync index.md deterministically before the exit check:
# neither needs an LLM session, and pure index drift resolves at zero cost.
# Frontmatter only. Never touches `updated`.
if [ "$DRY_RUN" != 1 ]; then
    prep="$("$PY" "$LINT" --vault "$PAGES" --raw "$RAW" --stamp --sync-index 2>>"$LOG" \
        | grep -E '^(stamp|index): ' || true)"
    [ -n "$prep" ] && log "$prep"
fi

"$PY" "$LINT" --vault "$PAGES" --raw "$RAW" --json >"$J_BEFORE" 2>>"$LOG"
rc=$?

if [ "$rc" -eq 2 ]; then
    log "linter could not run, rc=2"
    echo "wiki lint could not run: vault $PAGES or archive $RAW is missing."
    exit 2
fi

if [ "$rc" -eq 0 ]; then
    log "clean: $(count_findings "$J_BEFORE") non-fatal finding(s), no errors"
    exit 0
fi

before="$(count_findings "$J_BEFORE")"
log "findings: $before"

"$PY" - "$J_BEFORE" >"$LIST" <<'PY'
import json, sys
d = json.load(open(sys.argv[1]))
f = d["findings"]
layers = "  ".join(f"{k} {v}" for k, v in d["layers"].items())
print(f'{len(f)} finding(s) over {d["pages"]} pages  ({layers})')
cap = 120
for item in f[:cap]:
    print(f'  {item["code"]}\t{item["detail"]}')
if len(f) > cap:
    print(f'  ... {len(f) - cap} more not listed here, the count above is authoritative')
PY

if [ "$DRY_RUN" = 1 ]; then
    echo "lint findings, nothing changed (dry run):"
    cat "$LIST"
    exit 1
fi

# ---------------------------------------------------------------- prompt
PROMPT_FILE="$(mktemp "${TMPDIR:-/tmp}/wiki-lint-prompt.XXXXXX")"
cat >"$PROMPT_FILE" <<EOF
Repair the wiki vault. The linter ran over the whole vault and failed. Fix what
is mechanical, leave what needs a judgment call, then re-run the lint.

Paths. One Obsidian vault, three folders.
  vault        $ROOT
  pages        $PAGES          (sources/, entities/, concepts/, ideas/, syntheses/, maps/, index.md, log.md, schema.md)
  raw archive  $RAW            (immutable: *.md, assets/, originals/, duplicates/, manifest.tsv)
  linter       $LINT

Read first
  $PAGES/schema.md, then $PAGES/index.md, then the last three entries of $PAGES/log.md.
  The schema is the contract. Fix the pages toward it. Never the other way round.

What the linter reported
$(cat "$LIST")

This is a repair pass, not an ingest. Do not ingest, do not create source pages,
do not write new pages about the sources. Fix the existing ones.

Fix directly, without asking
  - frontmatter missing a required key: add it
  - type that does not match the directory, or a status outside seed|growing|stable:
    set the correct value
  - title or the # H1 that disagrees with the filename: make both match the filename
  - created or updated not YYYY-MM-DD: correct the format, never change the date
  - a page absent from index.md: add its line, in the existing style of that file
  - an index.md line pointing at no page: remove that line
  - a sources: entry written as a path or backtick instead of a [[wikilink]]: make it a link
  - a wikilink that is a typo for an existing page: fix the link
  - an orphan: add one wikilink to it from the page that is actually related. Do not
    link from index.md, log.md, schema.md or a map, control files and maps do not count
    as inbound. If no existing page relates to it, leave it and say so.
  - a page with no topics: list naming a map that exists: read the maps that already
    list that page and use those names. If none lists it, pick the closest existing
    topic and add the page to that map in the same edit. Never invent a topic and leave
    it mapless.
  - a topic with no map: create maps/<Topic>.md with frontmatter (title, type: map,
    status: growing, dates, sources: [], topics: [<Topic>], tags: [map]), an orientation
    line, the pages by layer with one line of reason each, and what the topic still
    lacks. Write each one-line reason from the page itself, never invent claims.
  - a page missing from its own map: add its line to that map, in the right layer block.
  - an empty sources: on a concept, entity, idea or synthesis page: cite the source pages
    the claims rest on. If a claim rests on nothing archived, mark it [?] in the body and
    say so on the page. Never invent a source.
  - a status the evidence contradicts: recount its sources: entries and its [?] markers and
    apply the arithmetic in schema.md. One source is seed, two is growing, three or more
    with no [?] is stable. Apply the demotion too.
  - a supersedes: or superseded_by: that resolves to nothing: if the counterpart page exists
    under another name, correct the link. If it does not exist, remove the entry rather than
    invent a page.
  - a supersession recorded on one side only: add the reciprocal entry to the other page.
  - a contradiction recorded on one side only: add the reciprocal contradicts: entry to the
    other page.
  - a contested page missing from '## Open contradictions' in its map: add the line, naming
    the other page and what each side holds. Do not pick a side.
  - a warning callout labelled anything other than Contradiction or Evidence: relabel it.
    Never change what the callout says.

Leave alone and report
  - a stale page whose updated date predates its evidence. Never bump updated without
    re-reading the newer source and updating the prose.
  - duplicate page names or stray files outside the six layers. Do not rename and do not
    delete a file.
  - a red link to a page that should exist but does not. A red link is a to-do, not a
    mistake. Never invent a page or a fact to make a link resolve.
  - two pages disagreeing. That is information. Do not resolve it.
  - anything that would need a new claim, a number, a date or a source you do not have.

Hard limits
  - Write only under $PAGES. Never touch $RAW and never touch the ingest folder.
  - Never delete a page. Never rename a page file. Never edit a raw source.
  - House style for any sentence you write: no em dashes, no semicolons, no hashtags.

You have no shell in this session. The script re-runs the linter, stamps derived keys,
and syncs index.md automatically after you finish.

If you record the pass in log.md, use the file's existing entry heading,
  ## [YYYY-MM-DD] lint | <what was repaired>
and one short paragraph under it, the way the earlier entries read.

Then print two short blocks and nothing else:
  fixed: one line per page you changed, path plus what changed
  left: one line per finding you did not fix, with the reason on the same line
EOF

# ---------------------------------------------------------------- run
log "repair pass: starting session over $before finding(s)"
out=$(
    timeout $((AGENT_TIMEOUT + 180)) "$HERMES_BIN" chat \
        --query-file "$PROMPT_FILE" --oneshot -Q \
        -s wiki -t "$TOOLSETS" --yolo --max-turns "$MAX_TURNS" --run-budget "$AGENT_TIMEOUT" \
        --in "$ROOT" 2>&1
)
rc=$?
out=$(printf '%s\n' "$out" | sed 's/\r$//' | grep -vE '^session_id: ' | grep -v '^│' \
        | sed '/^[[:space:]]*$/d' | tail -n 40)

# ---------------------------------------------------------------- post-check
post_prep="$("$PY" "$LINT" --vault "$PAGES" --raw "$RAW" --stamp --sync-index 2>>"$LOG" \
    | grep -E '^(stamp|index): ' || true)"
[ -n "$post_prep" ] && log "post-repair $post_prep"
"$PY" "$LINT" --vault "$PAGES" --raw "$RAW" --json >"$J_AFTER" 2>>"$LOG"
rc_after=$?
after="$(count_findings "$J_AFTER")"
log "agent rc=$rc, findings $before -> $after"

if [ -n "$out" ]; then
    printf '%s\n' "$out"
    printf '\n'
fi

if [ "$rc_after" -eq 0 ]; then
    echo "wiki lint: $before finding(s) -> 0. Vault is clean."
    exit 0
fi

if [ "$after" = "?" ]; then
    echo "wiki lint: $before finding(s) before the repair pass, and the re-run failed to produce JSON."
    exit 1
fi

echo "wiki lint: $before finding(s) -> $after remaining."
"$PY" - "$J_AFTER" "$REPORT_CAP" <<'PY'
import json, sys
d = json.load(open(sys.argv[1]))
cap = int(sys.argv[2])
for item in d["findings"][:cap]:
    print(f'  {item["code"]}\t{item["detail"]}')
if len(d["findings"]) > cap:
    print(f'  ... and {len(d["findings"]) - cap} more')
PY
exit 1
