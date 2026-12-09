# Maintaining this skill

When the thing you are changing is the machinery the cron jobs run, not the vault.

## Before the edit

- Read the whole script, not the region you plan to touch. Both cron scripts are a bash wrapper around an embedded heredoc prompt, so a fuzzy patch can land inside the prompt text and quietly rewrite the instructions the agent receives. Confirm the edit is in the bash or in the prompt, then check the other one still reads sensibly.
- Keep the prompt body's `\$PAGES` style escapes intact. If a patch tool refuses with an escape-drift warning, re-read the file and resend the string as it literally sits on disk rather than halving backslashes.

## Verification order, every time

1. Syntax gate: `bash -n scripts/wiki-ingest.sh`, `bash -n scripts/wiki-lint-weekly.sh`, and `python3 -c "import ast; ast.parse(open('scripts/wiki-lint.py').read())"`. A broken linter exits non-zero on every tick, so the weekly job reports a failure it cannot fix.
2. Dry-run both cron entry points (`--dry-run`). Neither starts a session. Each resolves the same environment and paths cron will use, which is where a bad default shows up.
3. Run the linter against the live vault and expect 0 findings. Findings that predate your edit stay predate-your-edit: name them in the reply, do not fold a repair into a feature change.
4. A new lint code gets negative-tested in a scratch copy of the vault (`cp -R` the `wiki/` tree into the scratch dir, break exactly one thing, confirm the code fires and the exit is 1). Never demonstrate a check by breaking the real vault, and never leave a scratch tree where a cron run could find it.
5. Deploy: `scripts/install.sh` copies to `${HERMES_HOME}/scripts` and compares sha256. Cron refuses paths outside that directory, so an edited repo copy is inert until install runs.
6. Compare hashes between the repo copy and the deployed copy on every machine that runs cron. Identical output from `shasum -a 256` on both sides is the proof, not the install line.
7. `chmod +x` any script you changed and commit the mode change. `install.sh` sets the bit on the deployed copy, but a dry-run invokes the repo copy, so a fresh clone of a mode-644 script fails with permission denied before it can tell you anything.

## The second machine

This vault is written by two hosts, and the skill is not synced by iCloud with it.

- The macbook keeps the vault under `iCloud~md~obsidian/Documents/Wiki`. macmini keeps the same tree under `com~apple~CloudDocs/Obsidian/Wiki`. Different roots, one vault: verify with a hash of a page plus `index.md` on both rather than assuming the daemon did its job.
- The cron jobs, ingest and weekly lint, run from macmini's Hermes. A skill edit on the macbook leaves the jobs that actually fire on the old prompt and the old linter. The failure is quiet: pages arrive without `topics:` and nothing complains until someone runs the new linter against the whole vault.
- The GitHub remote belongs to nova's account. A macbook clone whose https remote authenticates as the other GitHub user gets 403 on push, and that is an ownership fact, not a fixable credential. Push from macmini, whose remote is SSH and whose key owns the repo, or carry the commit across:

```bash
git bundle create /tmp/wiki.bundle <base>..HEAD
scp /tmp/wiki.bundle nova@macmini:/tmp/wiki.bundle
ssh nova@macmini 'cd ~/.hermes/skills/note-taking/wiki && \
  git fetch /tmp/wiki.bundle HEAD:refs/heads/carry && \
  git merge --ff-only carry && scripts/install.sh'
```

- Then run macmini's linter against macmini's own root path. Same vault, different path, and the failure mode of a wrong root is a silent empty vault rather than an error.
- Doing this on the other host is a change to another agent's house. It is fine when the user asks for it and out of bounds otherwise, since the same files belong to a different Hermes profile there.
