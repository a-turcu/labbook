---
name: labbook-recall
description: Query experiments and record their runs in the lab notebook (docs/experiments/). Use when the user asks about past, latest or running experiments or jobs; when you have just submitted a long-running job (sbatch, nohup/tmux, remote host) for an open experiment; or when you have just seen a job change state. For the story of the whole project (how it evolved, key discoveries, a summary to present), use labbook-story instead.
---

`EXP` means `python3 <this skill's directory>/scripts/exp.py`, run from inside the project's git repo.

If `docs/experiments/` is missing, ask the user whether to create it, then run `EXP init` and commit (`labbook: init`). Done when `docs/experiments/` exists in git.

Take every branch that applies, then finish with **After any update** if a file changed.

## Answer a question

1. Run `EXP list --recurse`, narrowed with `--active` (what is open or running) or `--since YYYY-MM-DD` (what happened recently), and read the files of the experiments involved. Done when every experiment the answer relies on has been read.
2. Answer from the files, citing experiment ids, run statuses and each run's `checked` time. When a cited run is `queued` or `running`, its status may be stale: offer a refresh from the cluster. Done when every claim cites an id.

## Record a submission

1. Identify the open experiment the job belongs to (`EXP list --active`); ask the user when more than one fits. Done when one id is chosen.
2. Add one run per job: `EXP run add <id> <run> --host <host> --slurm <jobid> --where <output dir> [--status running] [--note "..."]`. Omit `--slurm` for jobs outside SLURM. `--host` is the ssh host you would use to query the job (for SLURM jobs it is required); omit it only for non-SLURM jobs on this machine. Done when every job submitted this session has a run.

## Record an observed status change

`EXP run set <id> <run> --status <queued|running|completed|failed|cancelled|timeout> [--note "..."]`. Done when every run whose change you saw is updated.

## Refresh from the cluster

Run this branch only when the user asks for it, since it reaches the cluster over ssh. `EXP jobs` prints `<host> <id>,<id>` for every active SLURM run; for each line run `ssh <host> sacct -X -n -P -o JobID,State -j <ids> | EXP sacct --host <host>`. Done when every line has been piped through and you have reported the changes it printed.

## After any update

1. If every run of a `running` experiment has finished, tell the user and suggest `labbook-close`; the experiment closes only on the user's word. Done when each such experiment is reported.
2. Commit the changed files: `labbook: update <id> [<id> ...]`. Done when `git status` shows `docs/experiments/` clean.
