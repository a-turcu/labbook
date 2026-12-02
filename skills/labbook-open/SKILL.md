---
name: labbook-open
description: Open a new experiment in the lab notebook (docs/experiments/). Use when the user wants to try a new experiment, or relays what the team decided to try next.
---

`EXP` means `python3 <this skill's directory>/scripts/exp.py`, run from inside the project's git repo.

The new entry is a **pre-registration**: hypothesis and confirm/refute criteria are fixed now, before any result exists, so `labbook-close` can later judge the outcome against them.

1. **Notebook.** If `docs/experiments/` is missing, ask the user whether to create it, then run `EXP init` and commit `docs/experiments/`, `AGENTS.md` and any `CLAUDE.md` or `GEMINI.md` that `init` changed (`labbook: init`; `init` adds its block to `AGENTS.md` and an `@AGENTS.md` import to existing `CLAUDE.md`/`GEMINI.md`). Done when all are committed. When the notebook was just created and the repo has history, offer `labbook-backfill`.
2. **Overlap check.** Run `EXP list --recurse` and grep `docs/experiments/` for the component, config and hypothesis at hand. Report each related experiment with its id, status and headline, and ask whether to proceed, extend one of them, or stop. Done when the user has chosen, or you have reported that nothing related exists.
3. **Fill the gaps.** Take what the conversation already gives and ask only for the rest:
   - title, and a slug (lowercase, digits, dashes);
   - motivation, and the team decision if there was one;
   - hypothesis;
   - confirm and refute criteria, each naming a metric and a threshold;
   - `informed_by`: earlier experiment ids (`<repo>:<id>` for another repo).

   For each `informed_by` parent still `planned` or `running`, ask which partial evidence motivated this experiment. Done when every item has a value (`decision` and `informed_by` may be empty) and each criterion can be decided from a measured number.
4. **Create.** `EXP new <slug> --title "..." --hypothesis "..." --confirm "..." --refute "..." [--decision "..."] [--informed-by <id> ...]`. Done when it prints the new file's path.
5. **Why.** Replace the Why placeholder with the motivation, the earlier results that led here, the team decision, and any partial evidence from unclosed parents (e.g. "based on threads512 partial results at 60%, not final"). Setup, Results and Conclusion keep their placeholders for `labbook-close`. Done when Why holds the motivation, the team decision if any, and each unclosed parent's partial evidence, with no placeholder left, and `EXP check` reports no errors.
6. **Commit.** Commit the new file on its own: `labbook: open <id>`. Recommend merging it early, since teammates' overlap checks only see merged experiments. Done when `git status` shows the file committed.
7. **Hand back.** Give the user the id and path; designing, implementing and running the experiment belong to other skills. Done when the user has the id.
