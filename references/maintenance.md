# Maintaining this skill

When the thing you are changing is the machinery the cron jobs run, not the vault.

## Before the edit

- Start in the skill directory itself. `${HERMES_HOME}/skills/note-taking/wiki` is the clone, not a deployed copy of one, so confirm it with `git -C <skill dir> remote -v` rather than searching the filesystem for a dev checkout elsewhere. There is no separate working tree to find, and a search under `~/Source` spends three failed commands before landing on the directory the skill already names. Every edit made there is uncommitted working-tree change until it is committed, which is how the skill and the repo drift apart without either looking wrong.
- Read the whole script, not the region you plan to touch. Both cron scripts are a bash wrapper around an embedded heredoc prompt, so a fuzzy patch can land inside the prompt text and quietly rewrite the instructions the agent receives. Confirm the edit is in the bash or in the prompt, then check the other one still reads sensibly.
- Keep the prompt body's `\$PAGES` style escapes intact. If a patch tool refuses with an escape-drift warning, re-read the file and resend the string as it literally sits on disk rather than halving backslashes.
- When a patch reports a non-exact or approximate match, read the edited region back before moving on. A context-aware match lands on the nearest span, which in a numbered list means a duplicated ordinal or a renumbered sequence, and neither shows up in the diff summary as an error. This file and the scripts under it are edited from more than one place, so the version you read a minute ago is not guaranteed to be the one on disk.

## Taking an update from the remote

A pull is a change to the machinery too, and the clone you are pulling into is rarely clean.

1. `git status --porcelain` and `git fetch origin` first, then `git log --oneline HEAD..origin/main`. Read what is coming and whether the working tree carries anything of its own.
2. Expect local edits that were never pushed: paragraphs added to `SKILL.md` on one machine and left uncommitted, plus untracked `references/` files. A fast-forward pull loses the working-tree content silently, and a dirty `SKILL.md` blocks or conflicts the pull outright.
3. Preserve before pulling. Copy `SKILL.md` and every untracked reference into the scratch dir, then `git stash push -m "<what it is>" -- SKILL.md`. Naming the path matters: a stash without it takes the untracked references too. Untracked files at paths the upstream commits do not touch survive the pull untracked.
4. `git pull --ff-only origin main`, then grep the new `SKILL.md` for one distinctive phrase per paragraph you carried (`references/maintenance.md`, `references/typefold.md`, `leaf exemptions`, and so on). Do not assume the stash content is back: re-apply what upstream lacks with targeted patches so the upstream text around it stays intact, and stop when every grep returns a hit.
5. Run the test suite before trusting the pull (see below). Upstream HEAD can be red.
6. Commit the re-applied paragraphs locally with a message saying they are local-only, and do not push. Whether they belong upstream is the owner's call, so say in the reply that they are not on the remote and offer the two ways to carry them. A push only happens when he says so, and then it follows the carry procedure under The second machine, not a `git push` from here.
7. Check the other host read-only before proposing anything: `ssh nova@macmini 'cd ~/.hermes/skills/note-taking/wiki && git log -1 --format=%h && git status --porcelain'` and the deployed script hash. The upstream commits are usually pushed from macmini, so its cron jobs already run the new code and only the local commit needs carrying.

## Verification order, every time

1. Syntax gate: `bash -n scripts/wiki-ingest.sh`, `bash -n scripts/wiki-lint-weekly.sh`, and `python3 -c "import ast; ast.parse(open('scripts/wiki-lint.py').read())"`. A broken linter exits non-zero on every tick, so the weekly job reports a failure it cannot fix.
2. `python3 tests/selftest.py` and expect every case to pass. It is the only check that exercises the finding classes against fixtures, so it catches a rule that landed without its fixture being updated, which a live-vault lint cannot show on a clean vault. Run it on both hosts: a fixture that inherits the environment reads whatever vault the machine has, so it passes where the vault is readable and fails on a headless host where iCloud storage is TCC-gated, which is also the host running an older interpreter. When a rule and a fixture disagree, the rule is the contract and the fixture is stale: fix the fixture, never weaken the rule to make a test green.
3. Dry-run both cron entry points (`--dry-run`). Neither starts a session. Each resolves the same environment and paths cron will use, which is where a bad default shows up.
4. Run the linter against the live vault and expect 0 findings. Findings that predate your edit stay predate-your-edit: name them in the reply, do not fold a repair into a feature change. Read the `pages:` line too, since an all-zero layer count is a false clean.
5. A new lint code gets negative-tested in a scratch copy of the vault (`cp -R` the `wiki/` tree into the scratch dir, break exactly one thing, confirm the code fires and the exit is 1). Never demonstrate a check by breaking the real vault, and never leave a scratch tree where a cron run could find it.
6. Deploy: `scripts/install.sh` copies to `${HERMES_HOME}/scripts` and compares sha256. Cron refuses paths outside that directory, so an edited repo copy is inert until install runs.
7. Compare hashes between the repo copy and the deployed copy on every machine that runs cron. Identical output from `shasum -a 256` on both sides is the proof, not the install line. Only `wiki-ingest.sh` and `wiki-lint-weekly.sh` are deployed: the deployed shells resolve `wiki-lint.py` and `wiki-log-rotate.py` from the skill repo path, so a missing copy of a `.py` under `${HERMES_HOME}/scripts` is by design and hashing it reports drift that is not there.
8. `chmod +x` any script you changed and commit the mode change. `install.sh` sets the bit on the deployed copy, but a dry-run invokes the repo copy, so a fresh clone of a mode-644 script fails with permission denied before it can tell you anything.

## The second machine

This vault is written by two hosts, and the skill is not synced by iCloud with it.

- The macbook keeps the vault under `iCloud~md~obsidian/Documents/Wiki`. macmini keeps the same tree under `com~apple~CloudDocs/Obsidian/Wiki`. Different roots, one vault: verify with a hash of a page plus `index.md` on both rather than assuming the daemon did its job.
- The cron jobs, ingest and weekly lint, run from macmini's Hermes. A skill edit on the macbook leaves the jobs that actually fire on the old prompt and the old linter. The failure is quiet: pages arrive without `topics:` and nothing complains until someone runs the new linter against the whole vault.
- Read the whole local-only range before composing a carry: `git log --oneline origin/main..HEAD`. Local commits accumulate between sessions, so a request to publish "the new changes" may be one uncommitted file sitting on top of commits that never left the machine. Set the bundle base to the current `origin/main`, carry `<base>..HEAD`, and name every commit in the range in the reply rather than only the one you made.
- The GitHub remote belongs to nova's account and the macbook's `gh` authenticates as the other user, so a push from here is refused. Confirm that before composing one: `gh api repos/novasterling1337/wiki-skill --jq .permissions` prints `{"admin":false,"maintain":false,"pull":true,"push":false,"triage":false}`. Read-only access to a public repo makes clone, fetch and pull all work, so the refusal only shows up at write time. Push from macmini, whose remote is SSH and whose key owns the repo, by carrying the commit across:

```bash
S=$(date +%H%M%S); N=<next free integer>
git bundle create /tmp/wiki-$S.bundle <base>..HEAD
scp /tmp/wiki-$S.bundle nova@macmini:/tmp/
ssh nova@macmini "cd ~/.hermes/skills/note-taking/wiki && \
  git fetch /tmp/wiki-$S.bundle HEAD:refs/heads/carry-$N && \
  git merge --ff-only carry-$N && python3 tests/selftest.py && \
  scripts/install.sh && git push origin main"
```

- Name the temporary ref fresh per carry (`carry-1`, `carry-2`). Reusing one name fails on the second bundle of the session because the ref already exists on the receiving clone, and the failure lands on the fetch, which reads like a bad bundle. List what is already there first (`git for-each-ref --format='%(refname:short)' refs/heads` on the receiving clone), because refs left by earlier sessions do not follow the numbering (`carry`, `carry2`, `carry3`), so `carry-1` is not guaranteed free either. Merge `--ff-only` so a divergent receiving clone stops the carry instead of producing a merge commit nobody reviewed.
- A push line is not proof. `git push` printing `<old>..<new>  main -> main` says the ref moved, not that the bytes are what you meant. Read the tip back with `gh api repos/<owner>/<repo>/commits/main --jq '.sha[0:7]'`, and read one carried paragraph back out of the remote file (`gh api repos/<owner>/<repo>/contents/SKILL.md --jq '.content' | base64 -d | grep -c <distinctive phrase>`). Only after that is the update on the remote. Then re-fetch in the sending clone (`git fetch origin`, `git status -sb`): after a carry its `origin/main` still points at the pre-push commit, so the clone reports itself ahead of a remote it is now level with.
- Then run macmini's linter against macmini's own root path. Same vault, different path, and the failure mode of a wrong root is a silent empty vault rather than an error. That run cannot be done over SSH: iCloud storage is TCC-gated for sshd-invoked processes, so a CLI lint on the far side dies with `PermissionError [Errno 1] Operation not permitted` on `raw/manifest.tsv` while `ls` on the same file still works. The cron context does have access, so `~/.hermes/state/wiki-ingest.log` and `wiki-lint.log` getting fresh lines is the evidence the jobs can read the vault. Verify the vault itself from the macbook, which holds the same tree under its own root, and verify macmini's machinery from its script hashes and its logs.
- Doing this on the other host is a change to another agent's house. It is fine when the user asks for it and out of bounds otherwise, since the same files belong to a different Hermes profile there.
