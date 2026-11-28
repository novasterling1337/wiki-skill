#!/usr/bin/env bash
# wiki-ingest.sh — drain the wiki drop zone into the vault.
#
# Cron entry point for the wiki. A quiet tick costs nothing: the script scans the
# drop zone, hashes what it finds, moves repeats aside, and exits silently when
# there is nothing to file. Only when a document is actually waiting does it start
# one Hermes session and let it run the ingest procedure from the wiki skill. One
# session per tick, never one per file.
#
# Contract, from the vault's own schema.md. One Obsidian vault, three folders:
#   Wiki/ingest/            drop zone. Files land here, cron empties it.
#   Wiki/raw/               immutable archive: *.md, assets/, originals/, duplicates/, manifest.tsv
#   Wiki/wiki/              pages: sources/, entities/, concepts/, ideas/, syntheses/, maps/, log/, index, log, schema
#
# The division of labour is deliberate. The script owns everything a machine can
# do without judgement: settle time, hashing, the manifest, the secret and
# identity scan, moving the bytes into the archive, verifying the copy, and the
# audit afterwards. The agent owns judgement only: what the document is, which
# pages it touches, and what it does not cover. The agent therefore runs without
# a terminal and without code execution, so the words "nothing lands outside
# wiki/" are enforced by the toolset rather than asked for in a prompt.
#
# Behaviour
#   - names starting with _ or . are ignored (park something without ingesting it)
#   - files touched in the last MIN_AGE seconds are skipped (still being written)
#   - *.icloud placeholders are asked to download and skipped for this run
#   - a content hash already in the manifest is moved to raw/duplicates/
#   - a file matching a secret or identity pattern is parked in ingest/_flagged/
#     and never archived: it is reported instead of filed
#   - at most MAX_FILES per run, oldest first, the rest wait for the next tick
#   - archiving, the manifest row, the byte check and the drop-zone delete all
#     happen here, before the agent starts
#   - a document archived without a source page is recorded in pending.tsv and
#     reported on every run until the page exists
#
# bash 3.2 only (no mapfile, no negative array indices): cron inherits the stock shell.
#
# This file is canonical here, in the skill repo, next to wiki-lint.py. Cron resolves
# script names under $HERMES_HOME/scripts and refuses paths outside it, so run
# scripts/install.sh after editing this file: it copies and checks the hash.
#
# usage: wiki-ingest.sh [--dry-run]
# exits: 0 nothing to do, or everything filed
#        1 a document is archived without a page, or parked for review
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
PENDING="$STATE/wiki-ingest-pending.tsv"
LOCK="$STATE/wiki-ingest.lock.d"

MIN_AGE="${WIKI_INGEST_MIN_AGE:-60}"
MAX_FILES="${WIKI_INGEST_MAX:-4}"
MAX_BYTES="${WIKI_INGEST_MAX_BYTES:-26214400}"   # 25 MB per document
AGENT_TIMEOUT="${WIKI_INGEST_BUDGET:-1500}"      # agent run budget, seconds
MAX_TURNS="${WIKI_INGEST_MAX_TURNS:-80}"
TOOLSETS="${WIKI_INGEST_TOOLSETS:-file,skills,todo}"
DRY_RUN=0
[ "${1:-}" = "--dry-run" ] && DRY_RUN=1

HERMES_BIN="${HERMES_BIN:-$(command -v hermes 2>/dev/null || echo "$HOME/.local/bin/hermes")}"
LINT="$HOME/.hermes/skills/note-taking/wiki/scripts/wiki-lint.py"

mkdir -p "$STATE" || exit 2
ts() { date '+%Y-%m-%dT%H:%M:%S%z'; }
log() { printf '%s %s\n' "$(ts)" "$*" >>"$LOG"; }
lower() { printf '%s' "$1" | tr '[:upper:]' '[:lower:]'; }

for d in "$PAGES" "$RAW" "$INGEST"; do
    [ -d "$d" ] || { echo "wiki-ingest: missing directory $d"; exit 2; }
done
[ -f "$MANIFEST" ] || : >"$MANIFEST"
[ -f "$PENDING" ] || : >"$PENDING"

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
BATCH_DIR=""
trap 'rm -rf "$LOCK"; [ -n "$PROMPT_FILE" ] && rm -f "$PROMPT_FILE"; [ -n "$BATCH_DIR" ] && rm -rf "$BATCH_DIR"' EXIT

# ---------------------------------------------------------------- secrets and personal documents
# Two different reactions on purpose. A secret pattern is a hard stop: the file
# is parked and never archived, because an API key in raw/ is a key in iCloud
# forever. A filename that suggests a personal document is a warning only, since
# "bank" appears in an article about banks and the content scan already catches
# the numbers that matter.
SECRET_PATTERNS='-----BEGIN [A-Z ]*PRIVATE KEY-----|ghp_[A-Za-z0-9]{36}|gh[pous]_[A-Za-z0-9]{36}|github_pat_[A-Za-z0-9_]{20,}|sk-(ant-)?[A-Za-z0-9_-]{20,}|xox[baprs]-[A-Za-z0-9-]{10,}|AKIA[0-9A-Z]{16}|AIza[0-9A-Za-z_-]{35}|[0-9]{8,10}:AA[A-Za-z0-9_-]{30,}|A3-[A-Z0-9]{6,}-[A-Z0-9]{6,}|xprv[0-9A-Za-z]{100,}|(5[HJK][1-9A-Za-z]{49}|[KL][1-9A-Za-z]{51})|^P<[A-Z]{3}|[[:space:]](4[0-9]{12}([0-9]{3})?|5[1-5][0-9]{14}|3[47][0-9]{13})[[:space:]]|[[:space:]][A-Z][12][0-9]{8}[[:space:]]'
PERSONAL_HINTS='passport|pport|aprc|resident|arc[ _-]|visa|bank|statement|invoice|tax|medical|insurance|bill|licen[cs]e|identity'

flag_hits() {  # flag_hits PATH -> prints one label per matching pattern class
    local f="$1" out=""
    LC_ALL=C grep -qE -a -- "$SECRET_PATTERNS" "$f" 2>/dev/null && out="${out}secret"
    printf '%s' "$out"
    return 0
}
flagged=(); flagged_names=()

# ---------------------------------------------------------------- scan
now=$(date +%s)
today=$(date '+%Y-%m-%d')
ready=""; names=""; hashes=""; sizes=""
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
done < <(find "$INGEST" -maxdepth 1 -type f 2>/dev/null)

while IFS= read -r ph; do
    [ -n "$ph" ] || continue
    base="${ph##*/}"
    placeholders+=("${base%.icloud}")
    brctl download "$ph" >/dev/null 2>&1 || true
done < <(find "$INGEST" -maxdepth 1 -type f -name '*.icloud' 2>/dev/null)

report_prelude() {
    [ "${#dupes[@]}" -gt 0 ] && printf 'duplicate, moved out of the queue: %s\n' "${dupes[*]}"
    [ "${#placeholders[@]}" -gt 0 ] && printf 'waiting for iCloud: %s\n' "${placeholders[*]}"
    [ "${#waiting[@]}" -gt 0 ] && printf 'still being written, next run: %s\n' "${waiting[*]}"
    [ "${#skipped[@]}" -gt 0 ] && printf 'skipped: %s\n' "${skipped[*]}"
    [ "${#deferred[@]}" -gt 0 ] && printf 'over the per-run cap, next run: %s\n' "${deferred[*]}"
    return 0
}

# oldest first, so a backlog drains in the order it arrived
order_file="$(mktemp "${TMPDIR:-/tmp}/wiki-ingest-order.XXXXXX")"
printf '%s' "$ready" | while IFS= read -r p; do
    [ -n "$p" ] || continue
    printf '%s\t%s\n' "$(stat -f %m "$p")" "$p"
done >"$order_file"

ready=""; names=""; hashes=""; sizes=""
kept=0
deferred=()
queue=(); queue_names=(); queue_hashes=()
while IFS=$'\t' read -r _ p; do
    [ -n "$p" ] || continue
    base="${p##*/}"
    # The scan runs before the cap, so a document that will be parked never
    # takes one of the run's four slots.
    hits=$(flag_hits "$p")
    if [ -n "$hits" ]; then
        flagged+=("$base ($hits)"); flagged_names+=("$base")
        log "flagged $base: $hits"
        continue
    fi
    if [ "$kept" -ge "$MAX_FILES" ]; then deferred+=("$base"); continue; fi
    kept=$((kept + 1))
    sha=$(shasum -a 256 "$p" | awk '{print $1}')
    queue+=("$p"); queue_names+=("$base"); queue_hashes+=("$sha")
done <"$order_file"
rm -f "$order_file"

if [ "${#flagged[@]}" -gt 0 ] && [ "$DRY_RUN" = 0 ]; then
    mkdir -p "$INGEST/_flagged"
    for f in "${flagged_names[@]}"; do
        [ -e "$INGEST/$f" ] && mv -n "$INGEST/$f" "$INGEST/_flagged/" 2>/dev/null || true
    done
fi

if [ "$kept" -eq 0 ]; then
    if [ "${#flagged[@]}" -gt 0 ]; then
        printf 'parked in ingest/_flagged, not archived: %s\n' "${flagged[*]}"
        printf 'Open the file, keep what is safe to keep, and drop it again.\n'
        log "nothing safe to ingest: ${#flagged[@]} flagged"
        [ "$DRY_RUN" = 1 ] && exit 0
        exit 1
    fi
    report_prelude
    log "quiet: nothing to ingest"
    exit 0
fi

if [ "$DRY_RUN" = 1 ]; then
    printf 'would ingest:\n'
    ai=0
    while [ "$ai" -lt "${#queue[@]}" ]; do
        printf '  %s\n' "${queue_names[$ai]}"
        ai=$((ai + 1))
    done
    [ "${#flagged[@]}" -gt 0 ] && printf 'would park in ingest/_flagged, never archived: %s\n' "${flagged[*]}"
    report_prelude
    exit 0
fi

# ---------------------------------------------------------------- archive
# Done here, not by the agent: it is mechanical, it must be byte-exact, and it is
# the step that decides whether anything can be written outside the vault.
slugify() {
    printf '%s' "$1" | tr '[:upper:]' '[:lower:]' \
        | sed -e 's/\.[A-Za-z0-9]\{1,6\}$//' -e 's/[^a-z0-9][^a-z0-9]*/-/g' -e 's/^-//' -e 's/-$//' \
        | cut -c1-80
}

archived_paths=""; archived_notes=""; archived_originals=""
warn_personal=()
ai=0
while [ "$ai" -lt "${#queue[@]}" ]; do
    p="${queue[$ai]}"; base="${queue_names[$ai]}"; sha="${queue_hashes[$ai]}"
    ext="$(lower "${base##*.}")"
    slug="$(slugify "$base")"
    [ -n "$slug" ] || slug="document"
    case "$ext" in
        md|markdown|txt|text|html|htm|rst) kind=text ;;
        *) kind=binary ;;
    esac
    if printf '%s' "$(lower "$base")" | grep -qE "$PERSONAL_HINTS"; then
        warn_personal+=("$base")
    fi
    if [ "$kind" = text ]; then
        dest="$RAW/$today-$slug.md"; n=2
        while [ -e "$dest" ]; do dest="$RAW/$today-$slug-$n.md"; n=$((n + 1)); done
        {
            printf 'Source: dropped into `ingest/` as "%s" and archived on %s. Immutable from here.\n\n' "$base" "$today"
            cat "$p"
        } >"$dest"
        expect_sha="$sha"
        archived_note="$today-$(basename "$dest" .md | sed "s/^$today-//")"
    else
        mkdir -p "$RAW/originals"
        dest="$RAW/originals/$today-$slug.$ext"; n=2
        while [ -e "$dest" ]; do dest="$RAW/originals/$today-$slug-$n.$ext"; n=$((n + 1)); done
        cp "$p" "$dest" || { log "archive failed for $base"; ai=$((ai + 1)); continue; }
        expect_sha="$sha"
        archived_note="$(basename "$dest")"
    fi
    got=$(shasum -a 256 "$dest" | awk '{print $1}')
    if [ "$kind" = text ]; then
        # the archive carries one provenance paragraph above the verbatim body
        got=$(tail -n +3 "$dest" | shasum -a 256 | awk '{print $1}')
    fi
    if [ "$got" != "$expect_sha" ]; then
        log "verify failed for $base: $got != $expect_sha"
        rm -f "$dest"
        ai=$((ai + 1)); continue
    fi
    printf '%s\t%s\t%s\t%s\n' "$sha" "$base" "$today" "${dest#$RAW/}" >>"$MANIFEST"
    printf '%s\t%s\t%s\n' "$archived_note" "$base" "$today" >>"$PENDING"
    rm -f "$p"
    archived_paths+="$dest"$'\n'; archived_notes+="$archived_note"$'\n'; archived_originals+="$base"$'\n'
    ai=$((ai + 1))
done

if [ -z "$archived_paths" ]; then
    printf 'archive failed for every document in this run; nothing was filed\n'
    [ "${#flagged[@]}" -gt 0 ] && printf 'parked for review: %s\n' "${flagged[*]}"
    log "archive failed for all"
    exit 1
fi

# ---------------------------------------------------------------- prompt
list=""
i=0
while IFS= read -r note; do
    [ -n "$note" ] || continue
    i=$((i + 1))
    orig=$(printf '%s' "$archived_originals" | sed -n "${i}p")
    list+="$i. $orig"$'\n'"   archived as [[$note]]   file: $RAW/$(printf '%s' "$archived_paths" | sed -n "${i}p" | sed "s|^$RAW/||")"$'\n'
done <<<"$(printf '%s' "$archived_notes")"

PROMPT_FILE="$(mktemp "${TMPDIR:-/tmp}/wiki-ingest-prompt.XXXXXX")"
cat >"$PROMPT_FILE" <<EOF
File the documents that were just archived into the wiki. The archiving is already done: the bytes are in the vault, the manifest row is written, and the drop-zone copy is gone. Your job starts at the source page.

Paths. One Obsidian vault.
  vault        $ROOT
  pages        $PAGES          (sources/, entities/, concepts/, ideas/, syntheses/, maps/, log/, index.md, log.md, schema.md)
  raw archive  $RAW            (read only: *.md, originals/, assets/, duplicates/, manifest.tsv)
  lint         python3 $LINT

Archived for this run
$list

Before anything else read $PAGES/schema.md and $PAGES/index.md, then the last five entries of $PAGES/log.md. The schema is the contract and it is current: status arithmetic, supersession, the two callout labels, the index line format, the concept fanout limit and the log rotation are all in it.

For each document:

1. Read the archived file. Write $PAGES/sources/$today <Title>.md: what it is, where it came from, what it establishes, what it does not cover, how strong the provenance is. Its frontmatter sources: holds the archived note as a wikilink, exactly the bracketed name given above, because the archive sits inside the same vault and Obsidian resolves it. A backticked path in place of that link is a lint finding.
2. Before writing a concept page, check whether the mechanism already has one under another name. Read index.md, then the topic map. One source producing a third concept page is the vault's own signal that it is one mechanism split three ways: update the existing page, or say in the source page why it is genuinely separate. Never create a near-duplicate concept because the source used a different word.
3. Update every page the claims touch in entities/, concepts/, ideas/, spltting by mechanism rather than by the document's own headings. Wikilink the first mention of any page that exists or should exist.
4. Set status by the arithmetic in the schema: 1 source is seed, 2 is growing, 3 or more with no [?] left is stable. Do not set stable on a page that still carries a [?].
5. Give every page you wrote or touched a topics: list naming maps that already exist. Add each page to each named map, one line with the reason it is there. A new topic needs its map in the same pass: $PAGES/maps/<Topic>.md with an orientation line, the pages by layer, any open contradictions, and what the topic is still missing.
6. Add one line per new page to $PAGES/index.md in the schema's format: link, type, status, topics, and no prose. The description belongs on the page and in its map.
7. Append an entry to $PAGES/log.md.

Rules
  - Never edit, move or delete anything in raw/. It is read only and immutable.
  - A fact a newer source replaces is superseded: record supersedes:/superseded_by: on both pages and leave the old one standing. An opinion never supersedes an opinion: two readings that disagree both stay, with a Disagreements section or a Contradiction callout. Never overwrite one side.
  - A disagreement gets a callout labelled Contradiction, on both pages, naming the other page in contradicts:, and both pages get a line under '## Open contradictions' in their topic map. The only other warning label is Evidence.
  - Never invent a fact, number or date. An unsourced premise gets [?] and a line under Open questions.
  - House style: no em dashes, no semicolons, no hashtags, no closing line explaining why a fact mattered.
  - If a document cannot be read or understood, still write its source page saying what it is and what could not be read. The bytes are already archived and the page is the only record that they exist. Do not file a guess.
  - If it is already covered by an existing source page, say so and write the page anyway.

You have no shell and no terminal in this session, so you cannot run the linter. It runs after you finish, and if it reports anything you get one repair pass with its findings. Write as if it will: every page in index.md, every page in its maps, every wikilink resolving, status by the arithmetic.

Never hand-write the five derived keys (evidence, stale, drift, gaps, cited). The linter stamps them; they are its output, not yours.

Then print one line per document: the original name, the archived note, and which pages were written. Nothing longer than that.
EOF

# ---------------------------------------------------------------- run
# The write audit needs a timestamp before the session starts, in the format
# find(1) understands on macOS.
audit_marker="$STATE/wiki-ingest-audit.stamp"
touch "$audit_marker"

run_agent() {  # run_agent PROMPT_FILE -> sets rc, out
    local pf="$1"
    out=$(
        timeout $((AGENT_TIMEOUT + 180)) "$HERMES_BIN" chat \
            --query-file "$pf" --oneshot -Q \
            -s wiki -t "$TOOLSETS" --yolo --max-turns "$MAX_TURNS" --run-budget "$AGENT_TIMEOUT" \
            --in "$ROOT" 2>&1
    )
    rc=$?
    # Cron delivers stdout verbatim, so strip the tool-call noise and keep the
    # tail, where the agent's summary sits.
    out=$(printf '%s\n' "$out" | sed 's/\r$//' | grep -vE '^session_id: ' | grep -v '^│' \
            | sed '/^[[:space:]]*$/d' | tail -n 30)
}

log "run: ${#queue[@]} file(s) archived: $(printf '%s' "$archived_originals" | tr '\n' ' ')"
run_agent "$PROMPT_FILE"
first_rc=$rc

# ---------------------------------------------------------------- lint, then one repair pass
# The agent has no shell, so it cannot run the linter itself. The script runs it
# and, if anything is reported, hands the findings back for exactly one repair
# pass. That keeps the contract enforced by the linter instead of by a promise in
# the prompt, and it costs a second session only on the runs that need it.
lint_stamp=$(python3 "$LINT" --vault "$PAGES" --raw "$RAW" --stamp 2>&1)
lint_out=$(python3 "$LINT" --vault "$PAGES" --raw "$RAW" 2>&1)
lint_rc=$?
lint_count=$(printf '%s\n' "$lint_out" | sed -n 's/^\([0-9]\{1,\}\) finding(s)$/\1/p' | tail -1)
[ -n "$lint_count" ] || lint_count=0
log "lint after first pass: rc=$lint_rc, $lint_count finding(s)"

if [ "$lint_rc" -ne 0 ]; then
    findings=$(printf '%s\n' "$lint_out" | sed -n '/^--/,$p' | grep -v '^none$' | head -80)
    repair="$PROMPT_FILE.repair"
    cat >"$repair" <<REPAIR
The ingest run finished but the wiki linter still reports problems in the pages it touched. Fix exactly these, and change nothing else.

$findings

The full lint command, if you want to see it again in its own words:
  python3 $LINT --vault "$PAGES" --raw "$RAW"

Rules that decide most of these
  - A page must appear in $PAGES/index.md in the catalogue format, and in every map named in its topics: list, with the reason it is there.
  - status follows the arithmetic in $PAGES/schema.md: 1 source is seed, 2 is growing, 3 or more with no [?] is stable.
  - A warning callout label is only ever Contradiction or Evidence. A page in a disagreement carries contradicts: naming the other page, and both pages appear under '## Open contradictions' in their topic map.
  - Every wikilink resolves to a page that exists. Either write the page or drop the brackets.
  - Nothing in raw/ is edited, moved or deleted.

Finish by printing the list of pages you changed, one per line, and nothing else.
REPAIR
    log "repair pass: $lint_count finding(s)"
    run_agent "$repair"
    rm -f "$repair"
    lint_out=$(python3 "$LINT" --vault "$PAGES" --raw "$RAW" 2>&1)
    lint_rc=$?
    lint_count=$(printf '%s\n' "$lint_out" | sed -n 's/^\([0-9]\{1,\}\) finding(s)$/\1/p' | tail -1)
    [ -n "$lint_count" ] || lint_count=0
    log "lint after repair: rc=$lint_rc, $lint_count finding(s)"
fi

# ---------------------------------------------------------------- write audit
# The toolset is what actually confines the session: no terminal, no code
# execution, no network, so the file tools are its only writable surface. The
# safe-root variable does not help here, because a CLI session's tools run inside
# the already-running gateway process and never see an env var set on this one.
# So this is a check rather than a fence: did anything outside the vault change
# while the session ran?
#
# It watches the directories where a stray write would matter and where no other
# process routinely writes. Hermes state is excluded, because the gateway writes
# its own logs and skill caches and those hits are noise. The Work vault is
# excluded from the failure and only logged, because Obsidian rewrites its
# workspace files and task plugins constantly.
audit_outside=""
GUARD_DIRS="$HOME/Documents $HOME/Desktop $HOME/Downloads $HOME/.ssh $HOME/.dotfiles $HOME/Source"
for g in $GUARD_DIRS; do
    [ -d "$g" ] || continue
    hit=$(find "$g" -type f -newer "$audit_marker" 2>/dev/null | head -5)
    [ -n "$hit" ] && audit_outside+="$hit"$'\n'
done
WORK="$OBS/Work"
if [ -d "$WORK" ]; then
    hit=$(find "$WORK" -type f -name '*.md' -not -path '*/.obsidian/*' -newer "$audit_marker" 2>/dev/null | head -5)
    if [ -n "$hit" ]; then
        log "AUDIT note: markdown changed in the Work vault during this run"
        printf '%s\n' "$hit" >>"$LOG"
    fi
fi
if [ -n "$audit_outside" ]; then
    log "AUDIT: writes outside the vault during this run"
    printf '%s\n' "$audit_outside" >>"$LOG"
fi

# ---------------------------------------------------------------- post-check
# Success means the source page exists, not that the agent said something. The
# pending rows are the record of documents whose page is still missing.
still_pending=(); resolved=()
while IFS=$'\t' read -r note orig _; do
    [ -n "${note:-}" ] || continue
    if grep -rqF "[[${note}]]" "$PAGES/sources" 2>/dev/null; then
        resolved+=("$note")
    else
        still_pending+=("$orig -> [[$note]]")
    fi
done <"$PENDING"

if [ "${#resolved[@]}" -gt 0 ]; then
    tmp="$PENDING.tmp"
    : >"$tmp"
    while IFS=$'\t' read -r note orig day; do
        [ -n "${note:-}" ] || continue
        keep=1
        for r in "${resolved[@]}"; do [ "$r" = "$note" ] && keep=0; done
        [ "$keep" = 1 ] && printf '%s\t%s\t%s\n' "$note" "$orig" "$day" >>"$tmp"
    done <"$PENDING"
    mv "$tmp" "$PENDING"
fi

log "agent rc=$rc, archived=${#queue[@]}, missing pages=${#still_pending[@]}"

[ -n "$out" ] && printf '%s\n' "$out"
[ "${#warn_personal[@]}" -gt 0 ] && printf 'filename suggests a personal document, archived because the content scan was clean: %s\n' "${warn_personal[*]}"
[ "${#flagged[@]}" -gt 0 ] && printf 'parked in ingest/_flagged, never archived: %s\n' "${flagged[*]}"
report_prelude

if [ -n "$audit_outside" ]; then
    printf '\nAUDIT FAILURE: files changed outside the vault during this run\n%s\n' "$audit_outside"
    exit 1
fi

if [ "${#still_pending[@]}" -gt 0 ]; then
    printf '\narchived, no source page yet: %s\n' "${still_pending[*]}"
    [ "$first_rc" -ne 0 ] && printf 'agent exit %s\n' "$first_rc"
    exit 1
fi

if [ "$lint_rc" -ne 0 ]; then
    printf '\nlint: %s finding(s) left after the repair pass\n' "$lint_count"
    printf '%s\n' "$lint_out" | sed -n '/^--/,$p' | awk 'BEGIN{p=0} /^--/{p=1} p'
    exit 1
fi
exit 0
