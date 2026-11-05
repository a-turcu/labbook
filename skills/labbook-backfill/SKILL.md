---
name: labbook-backfill
description: Backfill the lab notebook (docs/experiments/) from repo history. Use when labbook is new to a repo that already has experimental work, or the user wants past experiments recorded.
---

`EXP` means `python3 <this skill's directory>/scripts/exp.py`, run from inside the project's git repo.

A **backfilled** experiment is reconstructed from evidence, not pre-registered. It carries `backfilled` and `sources` in its front matter, so every claim traces to a source ref. It works as an `informed_by` parent once its **essentials** are set: title, status, verdict, headline, hypothesis, code (`<repo>@<commit>`) and sources.

1. **Notebook.** If `docs/experiments/` is missing, ask the user whether to create it, then run `EXP init` and commit (`labbook: init`). Done when `docs/experiments/` exists in git.
2. **Scan.** Run `EXP scan` (add `--max-commits` or `--max-file` when the digest is cut short). Read the whole digest. When `issues` or `wiki` were skipped, tell the user why and offer to retry after they fix `glab` (install, `glab auth login`). Done when every section is read and each skipped source is reported.
3. **Candidates.** A candidate is one question that was tested and has an outcome; features, fixes and refactors are not candidates unless a source reports a measured result. Cluster the digest into numbered candidates; give each a title, a guessed status and verdict, a headline carrying the key number, and its source refs. Drop candidates whose sources overlap the `sources` of an existing entry (`EXP list --recurse --json`). Present the list and ask the user to keep, merge or drop each. Done when the user has answered for every number.
4. **Draft.** For each kept candidate, fill the essentials from its sources:
   - `hypothesis`: what the sources state or plainly imply;
   - `code`: the repo directory name and the short commit whose tree produced the result;
   - `date`: when it ran, from the earliest source.

   Ask the user, one question per candidate, for every essential the sources do not give. Done when each essential holds a value from a source or from the user, or the user said to leave it empty.
5. **Create.** `EXP new <slug> --backfilled --date YYYY-MM-DD --title "..." --status ... --verdict ... --headline "..." --hypothesis "..." --code <repo>@<commit> --source <ref> [--source <ref> ...] --summary "..."` (add `--confirm`/`--refute` when a source states criteria; `--informed-by <id>` for earlier entries). `--summary` says what the sources show and cites them. Done when it printed a path for every kept candidate.
6. **Commit.** Run `EXP check` and report its warnings (incomplete entries), then commit: `labbook: backfill <n> experiments`. Done when check reports no errors and the files are committed.
