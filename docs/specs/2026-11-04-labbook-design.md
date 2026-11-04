# labbook: design

Date: 2026-11-04
Status: draft for review

## Purpose

A lightweight experiment log that lives inside a project's git repo and is
operated by AI coding agents through skills. It answers three questions quickly:

1. **What is the story?** Why each experiment was run, what it found, and which
   earlier results motivated it.
2. **Has this been done already?** Agents check for overlap before opening a new
   experiment.
3. **What did we run last, and what state is it in?** Including long HPC jobs
   left running overnight.

Agents are the primary users. Humans read the log occasionally, so files must be
plain markdown that renders well in GitLab.

## Non-goals

- Not an MCP server (company policy forbids them).
- Not a metrics tracker (no MLflow/W&B replacement); results are summarised by
  hand from whatever the experiment produced.
- Does not design, implement or run experiments. Other skills (superpowers, GSD,
  etc.) do that; labbook only records.
- No GitLab issues integration and no CI publishing in this version.
- No typed graph edges (`refutes`, `extends`, ...). Plain `informed_by` only.

## Workflow it supports

1. The team discusses results and decides what to try next.
2. Each person tells their agent which experiment to run.
3. **`labbook-open`** records motivation, hypothesis, decision criteria and
   links to earlier experiments, after checking for duplicates.
4. Other skills brainstorm, implement and launch the experiment.
5. **`labbook-recall`** records runs as they are submitted (host, SLURM id,
   location) and answers questions such as "what did I run yesterday?" or
   "what's the status of my jobs?".
6. **`labbook-close`** fills in setup, results, conclusion and verdict when the
   runs finish or when a human says so.

## Distribution

- A new private repo: `gitlab.example.com/your-user/labbook`.
- Installed with `npx skills` only:

  ```bash
  npx skills add git@gitlab.example.com:your-user/labbook.git
  ```

  `npx skills` requires Node.js >= 22.20.
- Skills appear as `/labbook-open`, `/labbook-close`, `/labbook-recall`.

### Repository layout

```
labbook/
  README.md                       # human docs: install, concepts, file format
  skills/
    labbook-open/
      SKILL.md
      scripts/exp.py              # identical copy in each skill
    labbook-close/
      SKILL.md
      scripts/exp.py
    labbook-recall/
      SKILL.md
      scripts/exp.py
  src/exp.py                      # single source of truth for the script
  scripts/sync.py                 # copies src/exp.py into every skill
  tests/                          # stdlib unittest
  docs/specs/
```

`npx skills` installs each skill directory on its own, and a user may install
only one skill, so each skill carries its own copy of `exp.py`. `scripts/sync.py`
writes the copies; a test fails if any copy differs from `src/exp.py`.

`exp.py` depends only on the Python 3.10+ standard library. The experiment
template, the host `docs/experiments/README.md` and the AGENTS.md block are
embedded in `exp.py` as strings, so any single skill is self-sufficient.

## Host repo layout

After `exp.py init` in a project:

```
docs/experiments/
  README.md                     # short conventions pointer for humans
  .gitignore                    # ignores INDEX.md
  INDEX.md                      # generated, never committed
  2026-11-03-async-vs-threads.md
  2026-11-04-max-num-seqs-512.md
AGENTS.md                       # labbook block appended (between markers)
```

`init` is idempotent. It creates the directory if missing and appends the
AGENTS.md block only if its marker is absent; if the block is present it is
replaced with the current version.

## Experiment file

### Identity

- Filename and `id`: `YYYY-MM-DD-<slug>`, e.g. `2026-11-04-max-num-seqs-512`.
  Date-plus-slug avoids the collisions that sequential numbers cause when
  several people branch at once. `check` enforces uniqueness; `new` appends
  `-2`, `-3`, ... if a file already exists.
- References to experiments in another repo use `<repo>:<id>`, e.g.
  `synthesaizer:2026-10-30-prompt-v2`. `<repo>` is the directory name of a
  submodule or sibling checkout.

### Front matter

```yaml
---
id: 2026-11-04-max-num-seqs-512
title: Raise vLLM max-num-seqs to 512
status: running            # planned | running | done | abandoned
verdict:                   # confirmed | refuted | inconclusive (set on close)
created: 2026-11-04
closed:                    # date, set on close
author: alexandru.turcu    # human who asked for it
decision: Team agreed to push server-side concurrency after async results
hypothesis: Throughput keeps scaling with server batch size beyond 256
criteria:
  confirm: threads512 rows/s >= 1.15x threads256 control
  refute: threads512 rows/s <= 1.05x control, or OOM
informed_by: [2026-11-03-async-vs-threads]
supersedes:
code: orchestraitor@80649d5
headline: 20.87 rows/s at 512, +42% over control      # one line, set on close
runs:
  threads256-control:
    host: snellius
    slurm: 27707662
    where: /scratch-shared/turcua/bench/27707662
    status: completed      # queued | running | completed | failed | cancelled | timeout
    submitted: 2026-11-03T22:10
    checked: 2026-11-04T09:12
    note: ""
  threads512:
    host: snellius
    slurm: 27707663
    where: /scratch-shared/turcua/bench/27707663
    status: running
    submitted: 2026-11-03T22:10
    checked: 2026-11-04T09:12
    note: ""
---
```

Rules:

- Required at open: `id`, `title`, `status`, `created`, `author`, `hypothesis`,
  `criteria.confirm`, `criteria.refute`, `informed_by` (may be `[]`).
- Required when `status: done`: `verdict`, `closed`, `headline`.
- `runs` is a map keyed by a short run name chosen by the agent. Local runs omit
  `host` and `slurm`; `where` then points at a local output directory.
- `status` lifecycle: `planned` → `running` (first run recorded) → `done` or
  `abandoned` (only via `labbook-close`). Run statuses never change the
  experiment status to `done` on their own.
- Only forward links are stored. `led_to` is never written; the index computes
  it by inverting `informed_by`. Old files never need editing when new
  experiments reference them.
- `supersedes` names an experiment whose conclusion this one replaces (e.g. a
  rerun after fixing a bug). The index marks superseded experiments.

### Front matter format

The front matter is a restricted subset of YAML, so `exp.py` can parse and
write it with the standard library:

- scalars: unquoted strings, quoted strings, integers, empty values;
- flow lists of scalars: `[a, b]`;
- maps nested up to two levels (`criteria`, `runs.<name>`);
- no anchors, multi-line scalars or block lists.

`exp.py` always writes canonical form (fixed key order as above). `check`
rejects anything outside the subset. The files remain valid YAML for other
tools.

### Body

Four sections, no others required:

- **Why**: context, what earlier results motivated this, the team decision.
- **Setup**: what was actually run (configs, commands, code versions, data).
  Filled from what the implementing skills really did, at close time.
- **Results**: tables and numbers, with paths to raw outputs and logs.
- **Conclusion**: what the result means and the verdict against the criteria.

There is no "Next" section. Follow-ups are expressed by later experiments
listing this one in `informed_by`.

## `exp.py` commands

All commands take `--root <dir>` (default: `docs/experiments` under the git
top level) and exit non-zero on errors.

| Command | Behaviour |
|---|---|
| `init` | Create `docs/experiments/` (README, `.gitignore`), install or refresh the AGENTS.md block. |
| `new <slug> --title ... --hypothesis ... [--informed-by id ...]` | Create a file from the template with `status: planned`. Prints the path. |
| `run add <id> <name> [--host] [--slurm] [--where] [--status queued] [--note]` | Add a run; sets `submitted` and `checked` to now; sets experiment `status: running` if `planned`. |
| `run set <id> <name> --status <s> [--note]` | Update a run's status; sets `checked` to now. |
| `set <id> key=value ...` | Set top-level scalar fields (used by close: `status`, `verdict`, `closed`, `headline`, `code`). |
| `jobs` | Print `<host> <id>,<id>` for every active SLURM run of an open experiment. |
| `sacct --host <host>` | Read `sacct -P` output (`JobID\|State`) on stdin and update the matching active runs on that host. |
| `index [--recurse]` | Write `INDEX.md`. `--recurse` also reads `docs/experiments/` in git submodules of the current repo. |
| `list [--active] [--since DATE] [--json]` | Print experiments (with their runs and computed `led_to`) to stdout. `--active`: `planned`/`running` only. Agents use this instead of reading INDEX.md. |
| `check` | Validate all files (see below). |
| `graph [--recurse]` | Print a Mermaid flowchart of `informed_by` edges. |

### INDEX.md

Generated, gitignored, newest first:

1. **Active**: experiments with status `planned` or `running`, each with its runs
   (`name: status @ host slurm`) and `checked` timestamp.
2. **All experiments**: table of `created | id | status | verdict | title |
   headline | informed_by | led_to`. Superseded experiments are struck through.
3. A Mermaid graph block (same as `graph`).

### check

Errors:

- duplicate `id`, or `id` not matching filename;
- missing required fields for the current status;
- invalid enum values;
- front matter outside the supported subset;
- local `informed_by` / `supersedes` references that don't resolve.

Warnings:

- cross-repo references that can't be resolved locally;
- runs in `queued`/`running` whose `checked` is older than 3 days (stale);
- experiments `planned` for more than 14 days with no runs.

## Skills

Each `SKILL.md` has a `description` written for auto-invocation, listing the
concrete trigger situations. The AGENTS.md block repeats the triggers, because
it is always loaded while skill descriptions are matched on a best-effort basis.

All skills run `exp.py init` first if `docs/experiments/` does not exist, after
confirming with the user.

### labbook-open

Triggers: the user wants to start, try, test or run a new experiment, or says
what the team decided to try next.

Steps:

1. `exp.py list` and grep existing files for related work (same component,
   config, hypothesis). Report overlaps and ask whether to proceed, extend an
   existing experiment, or stop.
2. Ask the user only for what is missing: motivation, hypothesis, what result
   would confirm or refute it, the team decision if any, related experiments.
   If any experiment in `informed_by` is still `planned` or `running`, say so
   and ask which partial evidence motivated the new one; record it in **Why**
   (e.g. "based on threads512 partial results at 60%, not final"). Branching
   from unclosed experiments is allowed and is not a `check` warning.
3. `exp.py new ...`, then write the **Why** section.
4. Commit the file on its own (`labbook: open <id>`) and recommend merging it
   early so teammates can see it.
5. Hand back to the user or the implementing skills. Do not design or run the
   experiment.

### labbook-recall

Triggers:

- questions about past or current experiments: "what did we try for X", "what
  did I run yesterday", "what's the latest experiment", "have we tested Y";
- questions about job status: "are my jobs done", "what's running";
- **the agent itself has just submitted a long-running job** (e.g. `sbatch`
  printed `Submitted batch job N`, or a process was started under nohup/tmux on
  a remote host) for an open experiment;
- the agent has just checked a job (`squeue`, `sacct`, tailing a log) and seen a
  status change.

Steps:

- **Answer questions**: use `exp.py list` (with `--active` / `--since`) and read
  the relevant files. Answer from the files; cite experiment ids.
- **Record a submission**: identify the open experiment (ask if ambiguous),
  `exp.py run add` with host, SLURM id and output location.
- **Record an observed status change**: `exp.py run set`.
- **Refresh from the cluster**: only when the user asks. `exp.py jobs` prints
  `<host> <id>,<id>` for active SLURM runs; for each line run
  `ssh <host> sacct -X -n -P -o JobID,State -j <ids> | exp.py sacct --host <host>`,
  which maps SLURM states to run statuses and updates the runs. Report what
  changed.
- If every run of a `running` experiment has finished, tell the user and
  suggest `labbook-close`. Do not close automatically.
- Commit file changes (`labbook: update <id>`).

### labbook-close

Triggers: the user says an experiment is finished, abandoned or should be
written up; or the implementing skill has finished and results are available.

Steps:

1. Identify the experiment; refresh run statuses if any are still active and
   the user agrees.
2. Fill **Setup** from what was actually run (commands, configs, commit), and
   **Results** from the outputs, with paths to raw data.
3. Write **Conclusion** and compare against `criteria`; propose a `verdict` and
   `headline`, and confirm both with the user.
4. `exp.py set <id> status=done verdict=... closed=... headline=... code=...`
   (or `status=abandoned` with a reason in Conclusion).
5. List the experiment's children (`led_to`) that were created before this
   close. If the final verdict contradicts what a child's **Why** assumed,
   flag that child to the user. Do not edit children.
6. `exp.py check`, then commit (`labbook: close <id>`).

### Editing experiment files (no skill)

Other changes (fixing a hypothesis typo, adding an `informed_by` link, setting
`supersedes`, noting a restarted run, reopening a closed experiment) are plain
markdown edits made by the agent directly. The rules live in the AGENTS.md
block, which is always loaded.

## AGENTS.md block

Inserted between `<!-- labbook:start -->` and `<!-- labbook:end -->`:

- Experiments are logged in `docs/experiments/`; never edit `INDEX.md`.
- Before starting new experimental work, use `labbook-open`.
- After submitting a long-running job for an experiment, or seeing a job's
  status change, use `labbook-recall` to record it.
- When asked about previous or running experiments, use `labbook-recall`.
- When an experiment's runs are finished and results are known, use
  `labbook-close`.
- Other edits to experiment files may be made directly. Keep front matter in
  the supported format and run `exp.py check` afterwards.
- Never change `id` or `created`.
- Do not change `criteria` once any run exists. If it must change, add a dated
  note to **Why** explaining what changed and why.
- Record runs through `labbook-recall` (`exp.py run ...`), not by hand, so
  timestamps stay reliable.

## Concurrency

- One file per experiment, edited mostly by its author: merge conflicts are rare.
- No committed shared file: `INDEX.md` is generated locally.
- Date-plus-slug ids avoid numbering collisions; `check` catches the rest.
- Duplicate work is caught by `labbook-open`'s overlap check, which only sees
  what is merged. Hence the advice to merge the opened file early.

## Testing

Stdlib `unittest` in `tests/`, run with `python3 -m unittest`:

- front matter parse/write round-trip, including canonical ordering;
- rejection of unsupported YAML constructs;
- `new`, `run add`, `run set`, `set` produce expected files;
- `check` errors and warnings on fixture directories;
- `index` output on a fixture set (active section, `led_to` inversion,
  superseded marking, `--recurse` over a fake submodule);
- `init` idempotence for the AGENTS.md block;
- every `skills/*/scripts/exp.py` is byte-identical to `src/exp.py`.

Manual check: install with `npx skills add` into a scratch repo and confirm the
three skills appear as `/labbook-open`, `/labbook-close` and `/labbook-recall`.
