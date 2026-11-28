#!/usr/bin/env bash
# wiki-ingest.sh — drain the wiki drop zone into the vault.
#
# Cron entry point for the wiki. A quiet tick costs nothing: the script scans the
# drop zone, hashes what it finds, moves repeats aside, and exits silently when
# there is nothing to file. Only when a document is actually waiting does it start
# one Hermes session, hand it the list, and let it run the ingest procedure from
# the wiki skill. One session per tick, never one per file.
#
# Contract, from the vault's own schema.md. One Obsidian vault, three folders:
#   Wiki/ingest/            drop zone. Files land here, cron empties it.
#   Wiki/raw/               immutable archive: *.md, assets/, originals/, duplicates/, manifest.tsv
#   Wiki/wiki/              pages: sources/, entities/, concepts/, ideas/, syntheses/, maps/, index, log, schema
#
# Behaviour
#   - names starting with _ or . are ignored (park something without ingesting it)
#   - files touched in the last MIN_AGE seconds are skipped (still being written)
#   - *.icloud placeholders are asked to download and skipped for this run
#   - a content hash already in the manifest is moved to raw/duplicates/
#   - at most MAX_FILES per run, oldest first, the rest wait for the next tick
#   - a file that fails STUCK_AFTER runs in a row is parked in ingest/_stuck/
#
# bash 3.2 only (no mapfile, no negative array indices): cron inherits the stock shell.
#
# This file is canonical here, in the skill repo, next to wiki-lint.py. Cron resolves
# script names under $HERMES_HOME/scripts and refuses paths outside it, so run
# scripts/install.sh after editing this file: it copies and checks the hash.
#
# usage: wiki-ingest.sh [--dry-run]
# exits: 0 nothing to do, or everything filed
#        1 something is still in the drop zone (worth seeing in cron history)
#        2 the vault or the archive is missing

set -uo pipefail

OBS="${WIKI_PARENT:-$HOME/Library/Mobile Documents/com~apple~CloudDocs/Obsidian}"
ROOT="${WIKI_ROOT:-$OBS/Wiki}"          # the Obsidian vault
PAGES="${WIKI_PAGES:-$ROOT/wiki}"       # where the agent writes
RAW="${WIKI_RAW:-$ROOT/raw}"            # immutable archive
INGEST="${WIKI_INGEST:-$ROOT/ingest}"   # drop zone
MANIFEST="$RAW/manifest.tsv"

STATE="${HERMES_STATE:-$HOME/.hermes/state}"
LOG="$STATE/wiki-ingest.log"
STUCK_STATE="$STATE/wiki-ingest-stuck.tsv"
LOCK="$STATE/wiki-ingest.lock.d"

MIN_AGE="${WIKI_INGEST_MIN_AGE:-60}"
MAX_FILES="${WIKI_INGEST_MAX:-4}"
MAX_BYTES="${WIKI_INGEST_MAX_BYTES:-26214400}"   # 25 MB per document
AGENT_TIMEOUT="${WIKI_INGEST_BUDGET:-1500}"      # agent run budget, seconds
MAX_TURNS="${WIKI_INGEST_MAX_TURNS:-80}"
STUCK_AFTER="${WIKI_INGEST_STUCK_AFTER:-3}"
DRY_RUN=0
[ "${1:-}" = "--dry-run" ] && DRY_RUN=1

HERMES_BIN="${HERMES_BIN:-$(command -v hermes 2>/dev/null || echo "$HOME/.local/bin/hermes")}"

mkdir -p "$STATE" || exit 2
ts() { date '+%Y-%m-%dT%H:%M:%S%z'; }
log() { printf '%s %s\n' "$(ts)" "$*" >>"$LOG"; }

for d in "$PAGES" "$RAW" "$INGEST"; do
    [ -d "$d" ] || { echo "wiki-ingest: missing directory $d"; exit 2; }
done
[ -f "$MANIFEST" ] || : >"$MANIFEST"

# ---------------------------------------------------------------- lock
if ! mkdir "$LOCK" 2>/dev/null; then
    owner="$(cat "$LOCK/pid" 2>/dev/null || echo '')"
    if [ -n "$owner" ] && kill -0 "$owner" 2>/dev/null; then
        log "skip: run $owner still live"
        exit 0
    fi
    log "stale lock from ${owner:-unknown}, taking it"
    rm -rf "$LOCK"
    mkdir "$LOCK" 2>/dev/null || exit 0
fi
printf '%s' "$$" >"$LOCK/pid"
PROMPT_FILE=""
trap 'rm -rf "$LOCK"; [ -n "$PROMPT_FILE" ] && rm -f "$PROMPT_FILE"' EXIT

# ---------------------------------------------------------------- streak bookkeeping
streak_of() {  # streak_of SHA -> prints the count
    awk -F'\t' -v s="$1" '$1 == s {print $3; found = 1} END {if (!found) print 0}' "$STUCK_STATE" 2>/dev/null | head -1
}
set_streak() {  # set_streak SHA NAME COUNT
    local tmp="$STUCK_STATE.tmp"
    { grep -v "^$1"$'\t' "$STUCK_STATE" 2>/dev/null || true; printf '%s\t%s\t%s\n' "$1" "$2" "$3"; } >"$tmp"
    mv "$tmp" "$STUCK_STATE"
}
clear_streak() {  # clear_streak SHA
    [ -f "$STUCK_STATE" ] || return 0
    grep -v "^$1"$'\t' "$STUCK_STATE" >"$STUCK_STATE.tmp" 2>/dev/null || true
    mv "$STUCK_STATE.tmp" "$STUCK_STATE"
}

# ---------------------------------------------------------------- scan
now=$(date +%s)
today=$(date '+%Y-%m-%d')
ready=""; names=""; hashes=""; sizes=""
n_slots=0
dupes=(); waiting=(); skipped=(); placeholders=()

while IFS= read -r path; do
    [ -n "$path" ] || continue
    base="${path##*/}"
    case "$base" in
        .*|_*|*.part|*.download|*.crdownload|*.tmp|*.partial|'~$'*) continue ;;
    esac
    bytes=$(stat -f %z "$path" 2>/dev/null || echo 0)
    mtime=$(stat -f %m "$path" 2>/dev/null || echo "$now")
    if [ $((now - mtime)) -lt "$MIN_AGE" ]; then waiting+=("$base"); continue; fi
    if [ "$bytes" -gt "$MAX_BYTES" ]; then skipped+=("$base (over the 25 MB limit)"); continue; fi
    sha=$(shasum -a 256 "$path" | awk '{print $1}')
    if grep -q "^$sha"$'\t' "$MANIFEST" 2>/dev/null; then
        mkdir -p "$RAW/duplicates"
        dest="$RAW/duplicates/$today-$base"
        n=1
        while [ -e "$dest" ]; do dest="$RAW/duplicates/$today-$n-$base"; n=$((n + 1)); done
        if [ "$DRY_RUN" = 1 ]; then :; else mv -n "$path" "$dest"; fi
        dupes+=("$base")
        log "duplicate $base -> $dest"
        continue
    fi
    ready+="$path"$'\n'; names+="$base"$'\n'; hashes+="$sha"$'\n'; sizes+="$bytes"$'\n'
    n_slots=$((n_slots + 1))
done < <(find "$INGEST" -maxdepth 1 -type f 2>/dev/null)

while IFS= read -r ph; do
    [ -n "$ph" ] || continue
    base="${ph##*/}"
    placeholders+=("${base%.icloud}")
    brctl download "$ph" >/dev/null 2>&1 || true
done < <(find "$INGEST" -maxdepth 1 -type f -name '*.icloud' 2>/dev/null)

# oldest first, so a backlog drains in the order it arrived
order_file="$(mktemp "${TMPDIR:-/tmp}/wiki-ingest-order.XXXXXX")"
printf '%s' "$ready" | while IFS= read -r p; do
    [ -n "$p" ] || continue
    printf '%s\t%s\n' "$(stat -f %m "$p")" "$p"
done >"$order_file"

ready=""; names=""; hashes=""; sizes=""
kept=0
deferred=()
while IFS=$'\t' read -r _ p; do
    [ -n "$p" ] || continue
    base="${p##*/}"
    if [ "$kept" -ge "$MAX_FILES" ]; then deferred+=("$base"); continue; fi
    kept=$((kept + 1))
    ready+="$p"$'\n'; names+="$base"$'\n'
    hashes+="$(shasum -a 256 "$p" | awk '{print $1}')"$'\n'
    sizes+="$(stat -f %z "$p" 2>/dev/null || echo 0)"$'\n'
done <"$order_file"
rm -f "$order_file"

report_prelude() {
    [ "${#dupes[@]}" -gt 0 ] && printf 'duplicate, moved out of the queue: %s\n' "${dupes[*]}"
    [ "${#placeholders[@]}" -gt 0 ] && printf 'waiting for iCloud: %s\n' "${placeholders[*]}"
    [ "${#waiting[@]}" -gt 0 ] && printf 'still being written, next run: %s\n' "${waiting[*]}"
    [ "${#skipped[@]}" -gt 0 ] && printf 'skipped: %s\n' "${skipped[*]}"
    [ "${#deferred[@]}" -gt 0 ] && printf 'over the per-run cap, next run: %s\n' "${deferred[*]}"
    return 0
}

if [ "$kept" -eq 0 ]; then
    if [ "${#dupes[@]}" -gt 0 ] || [ "${#placeholders[@]}" -gt 0 ] || [ "${#skipped[@]}" -gt 0 ]; then
        report_prelude
    fi
    log "quiet: nothing to ingest"
    exit 0
fi

if [ "$DRY_RUN" = 1 ]; then
    echo "would ingest:"
    paste <(printf '%s' "$names") <(printf '%s' "$hashes") | while IFS=$'\t' read -r n h; do
        printf '  %s  (%s)\n' "$n" "$h"
    done
    report_prelude
    exit 0
fi

# ---------------------------------------------------------------- prompt
list=""
i=0
while IFS= read -r n; do
    [ -n "$n" ] || continue
    i=$((i + 1))
    h=$(printf '%s' "$hashes" | sed -n "${i}p")
    list+="$i. $n — sha256 $h"$'\n'
done <<<"$(printf '%s' "$names")"

PROMPT_FILE="$(mktemp "${TMPDIR:-/tmp}/wiki-ingest-prompt.XXXXXX")"
cat >"$PROMPT_FILE" <<EOF
Ingest the documents waiting in the wiki drop zone. Work only from the files named below.

Paths. One Obsidian vault, three folders.
  vault        $ROOT
  pages        $PAGES          (sources/, entities/, concepts/, ideas/, syntheses/, maps/, index.md, log.md, schema.md)
  raw archive  $RAW            (immutable: *.md, assets/, originals/, duplicates/, manifest.tsv)
  drop zone    $INGEST
  manifest     $MANIFEST

Queue for this run, oldest first
$list

Before anything else read $PAGES/schema.md and $PAGES/index.md, then the last three entries of $PAGES/log.md. The schema is the contract, and the last filing shows the local conventions.

For each document in the queue:

1. Identify it, then archive it. Text (.md, .txt, .html) goes in verbatim as \$RAW/$today-<slug>.md: one provenance line naming where it came from and how it arrived, a blank line, then the body untouched, typos and all. A binary (pdf, docx, xlsx, pptx, epub, or an image that is the document itself) is moved untouched to \$RAW/originals/$today-<slug>.<ext> and never transcribed, so the source page points at the original. An image illustrating a text goes to \$RAW/assets/ under its original name.
2. Verify the archive copy against the drop-zone file: same byte count, same sha256. Only then delete the drop-zone file.
3. Append one tab-separated row to the manifest: sha256, original name, date, archived path. Never rewrite existing rows.
4. Write \$PAGES/sources/$today <Title>.md: what it is, where it came from, what it establishes, what it does not cover, how strong the provenance is. Its frontmatter sources: lists the archived note as a wikilink, - "[[$today-<slug>]]", because the archive sits inside the same vault and Obsidian resolves that. One entry per archived file. A path in place of the link is not a link.
5. Update every page the claims touch in entities/, concepts/, ideas/. Split by mechanism, not by the document's own headings. Wikilink the first mention of any page that exists or should exist.
6. Give every page you wrote or touched a topics: list naming maps that already exist. Add each page to each named map, one line with the reason it is there. A new topic needs its map in the same pass: \$PAGES/maps/<Topic>.md with an orientation line, the pages by layer, and what the topic is still missing. The linter fails on a page with no topics, a topic with no map, and a page its own map does not list.
7. Add its line to \$PAGES/index.md and append an entry to \$PAGES/log.md.

Rules
  - Never edit or delete anything already in the raw archive.
  - A source page links its document in sources: as a wikilink to the archived note. A backticked raw/<file> belongs in prose: it documents the path and clicks nowhere.
  - Never invent a fact, number or date. An unsourced premise gets [?] and a line under Open questions.
  - Two pages disagreeing is information: flag both, do not overwrite.
  - House style: no em dashes, no semicolons, no hashtags, no closing line explaining why a fact mattered.
  - If a document cannot be read or understood, leave it in the drop zone and say why. Do not file a guess.
  - If it is already covered by an existing source page, say so and archive it anyway.

Finish by running the lint on the pages you wrote:
  python3 $HOME/.hermes/skills/note-taking/wiki/scripts/wiki-lint.py --vault "$PAGES" --raw "$RAW" --stamp --new-page "<each page you wrote>"
Fix what it reports. --stamp writes the five derived keys (evidence, stale, drift,
gaps, cited) into frontmatter so a new page carries its health from the start; it
never touches updated. Never hand-write those five keys. Then print one line per document: name, where it was archived, which pages were written. Nothing longer than that.
EOF

# ---------------------------------------------------------------- run
log "run: $kept file(s): $(printf '%s' "$names" | tr '\n' ' ')"
out=$(
    timeout $((AGENT_TIMEOUT + 180)) "$HERMES_BIN" chat \
        --query-file "$PROMPT_FILE" --oneshot -Q \
        -s wiki --yolo --max-turns "$MAX_TURNS" --run-budget "$AGENT_TIMEOUT" \
        --in "$ROOT" 2>&1
)
rc=$?
# Cron delivers stdout verbatim, so strip the tool-call noise and keep the tail,
# where the agent's summary sits.
out=$(printf '%s\n' "$out" | sed 's/\r$//' | grep -vE '^session_id: ' | grep -v '^│' \
        | sed '/^[[:space:]]*$/d' | tail -n 30)

# ---------------------------------------------------------------- post-check
leftovers=()
i=0
while IFS= read -r p; do
    [ -n "$p" ] || continue
    i=$((i + 1))
    n=$(printf '%s' "$names" | sed -n "${i}p")
    h=$(printf '%s' "$hashes" | sed -n "${i}p")
    if [ -e "$p" ]; then
        streak=$(( $(streak_of "$h") + 1 ))
        set_streak "$h" "$n" "$streak"
        if [ "$streak" -ge "$STUCK_AFTER" ]; then
            mkdir -p "$INGEST/_stuck"
            if mv -n "$p" "$INGEST/_stuck/" 2>/dev/null; then
                leftovers+=("$n (parked in _stuck after $streak runs)")
                log "parked $n in _stuck after $streak runs"
                continue
            fi
        fi
        leftovers+=("$n")
    else
        if ! grep -q "^$h"$'\t' "$MANIFEST" 2>/dev/null; then
            printf '%s\t%s\t%s\t%s\n' "$h" "$n" "$today" "unknown" >>"$MANIFEST"
            log "manifest backfilled for $n"
        fi
        clear_streak "$h"
    fi
done <<<"$(printf '%s' "$ready")"
log "agent rc=$rc, leftovers=${#leftovers[@]}"

[ -n "$out" ] && printf '%s\n' "$out"
report_prelude

if [ "${#leftovers[@]}" -gt 0 ]; then
    printf '\nstill in the drop zone: %s\n' "${leftovers[*]}"
    [ "$rc" -ne 0 ] && printf 'agent exit %s\n' "$rc"
    exit 1
fi
exit 0
