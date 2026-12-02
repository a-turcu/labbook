---
name: labbook-close
description: Write up and close an experiment in the lab notebook (docs/experiments/). Use when the user says an experiment is finished or abandoned, or when an implementing skill has finished and results are in.
---

`EXP` means `python3 <this skill's directory>/scripts/exp.py`, run from inside the project's git repo.

The experiment's **pre-registration** is its `hypothesis` and `criteria` front matter, fixed when it was opened.

1. **Notebook.** If `docs/experiments/` is missing, ask the user whether to create it, then run `EXP init` and commit `docs/experiments/`, `AGENTS.md` and any `CLAUDE.md` or `GEMINI.md` that `init` changed (`labbook: init`; `init` adds its block to `AGENTS.md` and an `@AGENTS.md` import to existing `CLAUDE.md`/`GEMINI.md`). Done when all are committed.
2. **Identify.** Find the experiment (`EXP list --active`), ask the user when more than one fits, and read its file. If any run is `queued` or `running`, offer a refresh: `EXP jobs`, then for each printed line `ssh <host> sacct -X -n -P -o JobID,State -j <ids> | EXP sacct --host <host>`. Done when the id is fixed and run statuses are refreshed or the user declined.
3. **Setup.** Write Setup from what was actually run: commands, configs, code commit, data, hosts. Gather it from the session, git log and the run directories. Done when each run could be reproduced from Setup alone.
4. **Results.** Write Results with numbers and tables from the outputs, plus paths to raw outputs and logs. Done when every run in the front matter appears, failed and cancelled ones included.
5. **Conclusion.** Judge the results against the pre-registration's confirm and refute criteria exactly as written; when neither is met, the verdict is `inconclusive`. Write Conclusion, then propose a verdict (`confirmed`, `refuted` or `inconclusive`) and a one-line headline carrying the key number, and confirm both with the user. For an abandoned experiment, Conclusion gives the reason instead. Done when the user has accepted the verdict and headline, or the abandonment reason.
6. **Set.** `EXP set <id> status=done verdict=<verdict> closed=YYYY-MM-DD headline="<headline>" code=<repo>@<commit>` (e.g. `code=orchestraitor@80649d5`: the repo directory name and the short commit the runs used), or `EXP set <id> status=abandoned closed=YYYY-MM-DD`. Done when the command exits 0.
7. **Children.** `EXP list --recurse` shows this experiment's `led_to`. Read each child's Why and flag to the user every child whose reasoning the verdict contradicts; children stay as their authors wrote them. Done when every child has been read and each contradiction reported.
8. **Commit.** Run `EXP check`, then commit: `labbook: close <id>`. Done when check reports no errors and the file is committed.
