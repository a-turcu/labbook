---
name: labbook-backfill
description: Backfill the lab notebook (docs/experiments/) from repo history. Use when labbook is new to a repo that already has experimental work, or the user wants past experiments recorded.
---

`EXP` means `python3 <this skill's directory>/scripts/exp.py`, run from inside the project's git repo.

A **backfilled** experiment is reconstructed from evidence, not pre-registered. It carries `backfilled` and `sources` in its front matter, so every claim traces to a source ref. Its body has four sections (Why, Setup, Results, Conclusion). It works as an `informed_by` parent once its **essentials** are set: title, status, verdict, headline, hypothesis, code (`<repo>@<commit>`) and sources.

Valid values: verdict `confirmed`, `refuted`, `inconclusive` (use `inconclusive` for mixed results); status `planned`, `running`, `done`, `abandoned`.

1. **Notebook.** If `docs/experiments/` is missing, ask the user whether to create it, then run `EXP init` and commit `docs/experiments/`, `AGENTS.md` and any `CLAUDE.md` or `GEMINI.md` that `init` changed, together (`labbook: init`; `init` adds its block to `AGENTS.md` and an `@AGENTS.md` import to existing `CLAUDE.md`/`GEMINI.md`). Done when all are committed.
2. **Scan.** Ask: "Any other issue or wiki URLs (other projects too)?" Run `EXP scan --out digest.md [--from URL ...]` (add `--max-commits`/`--max-file` if needed). Read the "Sources status" block it prints and tell the user in plain language which sources were read and which were not, with the fix command from the block (for example `glab auth login --hostname <host>`); offer to rescan after the fix. Then read all of `digest.md`; for clipped files, use the outline to read the parts that matter. Delete `digest.md` when done. Done when the status is reported and the digest is read.
3. **Candidates.** A candidate is one question that was tested and has an outcome; features, fixes and refactors are not candidates unless a source reports a measured result. Cluster the digest into numbered candidates; give each a title, a guessed status and verdict, a headline carrying the key number, and its source refs. Drop candidates whose sources overlap the `sources` of an existing entry (`EXP list --recurse --json`). Present the list and ask the user to keep, merge or drop each. Done when the user has answered for every number.
4. **Draft.** For each kept candidate, read all of its sources in full (comments included) and write:
   - `why`, `setup`, `results`, `conclusion`: what the sources say, with numbers, citing refs. Leave one out only when no source covers it; never invent;
   - `hypothesis`: what the sources state or plainly imply;
   - `code`: the repo directory name and the short commit whose tree produced the result;
   - `date`: when it ran, from the earliest source.

   Show every drafted hypothesis and code ref in one batch and ask for a single confirmation or corrections. Ask extra questions only for essentials the sources do not give. Done when the user confirmed the batch.
5. **Create.** `EXP new <slug> --backfilled --date YYYY-MM-DD --title "..." --status ... --verdict ... --headline "..." --hypothesis "..." --code <repo>@<commit> --source <ref> [--source <ref> ...] --why "..." --setup "..." --results "..." --conclusion "..."` (add `--confirm`/`--refute` when a source states criteria; `--informed-by <id>` for earlier entries). To enrich an existing entry later, use `EXP source add <id> <ref>...` and `EXP section set <id> <why|setup|results|conclusion> --text "..."`; do not write ad hoc scripts. Done when `new` printed `created <path>` for every kept candidate.
6. **Commit.** Run `EXP check` and note its warnings. Stage the notebook (`docs/experiments/`) and `AGENTS.md`, `CLAUDE.md` and `GEMINI.md` if `init` changed them, tell the user they are included, and commit: `labbook: backfill <n> experiments`. Done when check reports no errors and the files are committed.
7. **Report.** End with exactly this plain report:
   - Sources used: each source type read, with counts.
   - Sources unavailable: each one, with its fix command.
   - Entries created: id and headline of each.
   - Still needs you: warnings from `check`, missing essentials, sections left as placeholders.
