<p align="center"><img src="assets/logo.png" alt="labbook logo" width="120"></p>

# labbook

A lab notebook for AI coding agents. Each experiment is one markdown file in
`docs/experiments/` of your project's git repo, recording why it was run, the
hypothesis and decision criteria fixed up front, the jobs that ran, and what
they showed. Five skills let your agent keep it up to date:

| Skill | Use it to |
|---|---|
| `labbook-open` | check for overlapping work, then open an experiment with its hypothesis and confirm/refute criteria |
| `labbook-recall` | record submitted jobs and their status, refresh SLURM jobs, answer "what did we run?" |
| `labbook-close` | write Setup, Results and Conclusion, and set the verdict |
| `labbook-backfill` | reconstruct past experiments from commits, markdown files and GitLab issues and wiki |
| `labbook-story` | write or refresh `STORY.md`: the project's goal, how it changed, and the key discoveries, for you and for newcomers |

labbook only records. Designing, implementing and running experiments is left
to your other skills.

labbook works with any coding agent that supports
[Agent Skills](https://agentskills.io): Claude Code, Codex, GitHub Copilot,
Cursor, Gemini CLI, OpenCode, Windsurf, Cline, Roo Code, Goose, Kiro and
[many more](https://github.com/vercel-labs/skills/blob/main/docs/agents.md).

## Requirements

- Python 3.10+ (standard library only)
- git
- Node.js >= 22.20, for `npx skills` (optional; see [INSTALL.md](INSTALL.md)
  for installing without it)

## Install with an AI agent

Paste this into your coding agent:

```text
Install the labbook skills from https://github.com/a-turcu/labbook by following its INSTALL.md.
```

It asks whether to install globally or for the current project and for which
agents, installs, checks the install and sets up the project.

## Install by hand

```bash
npx skills add a-turcu/labbook
```

Run it from your project root. It asks which agents to install for; skills land
in `.agents/skills/` or the agent's own directory (commit them, together with
`skills-lock.json`, so teammates get them too). Add `-g` to install for all
your projects instead. Non-interactive, e.g. for GitHub Copilot:

```bash
npx skills add a-turcu/labbook --skill '*' -a github-copilot -y
```

Without Node, copy the `skills/labbook-*` folders into your agent's skills
directory; [INSTALL.md](INSTALL.md) lists the directories per agent.

Update later with `npx skills update` (add `-g` for a global install). It only
refreshes skills you already have; when labbook gains a new skill, install it
with `npx skills add a-turcu/labbook --skill <name>` (or `--skill '*'`), then run
`exp.py init` in each project to refresh the `AGENTS.md` block and commit it.

The five skills are meant to be installed together; each carries its own copy
of `exp.py`.

## First use

In your project, ask your agent to open an experiment ("let's try raising
max-num-seqs to 512"), or type `/labbook-open`. On first use it asks to run
`exp.py init`, which creates `docs/experiments/` and adds a labbook block to
`AGENTS.md` telling agents when to use each skill. Claude Code and Gemini CLI
read `CLAUDE.md` and `GEMINI.md` instead, so `init` also adds an `@AGENTS.md`
import to those files when they exist (create one containing just
`@AGENTS.md` if you use either agent and have none). How you invoke a skill
by name (`/labbook-open`, `$labbook-open`, ...) depends on the agent; asking
in plain words works everywhere.

## Workflow

1. The team discusses results and decides what to try next.
2. You tell your agent; `labbook-open` checks for overlap and records the
   motivation, hypothesis and criteria.
3. Other skills design, implement and launch the experiment.
4. `labbook-recall` records each job as it is submitted (host, SLURM id, output
   location) and its status as it changes.
5. `labbook-close` writes up the results and the verdict against the criteria.

## Experiment file

`docs/experiments/2026-11-04-max-num-seqs-512.md`:

```markdown
---
id: 2026-11-04-max-num-seqs-512
title: Raise vLLM max-num-seqs to 512
status: running            # planned | running | done | abandoned
verdict:                   # confirmed | refuted | inconclusive
created: 2026-11-04
closed:
author: alexandru.turcu
decision: Team agreed to push server-side concurrency after async results
hypothesis: Throughput keeps scaling with server batch size beyond 256
criteria:
  confirm: threads512 rows/s >= 1.15x threads256 control
  refute: threads512 rows/s <= 1.05x control, or OOM
informed_by: [2026-11-03-async-vs-threads]
supersedes:
code:
headline:
runs:
  threads512:
    host: snellius
    slurm: 27707663
    where: /scratch-shared/turcua/bench/27707663
    status: running        # queued | running | completed | failed | cancelled | timeout
    submitted: 2026-11-03T22:10
    checked: 2026-11-04T09:12
    note:
---

## Why
## Setup
## Results
## Conclusion
```

- **Why**: context, earlier results that motivated it, the team decision.
- **Setup**: what was actually run (commands, configs, commit, data).
- **Results**: numbers and tables, with paths to raw outputs and logs.
- **Conclusion**: what it means, and the verdict against the criteria.

Backfilled experiments (see [Backfilling](#backfilling)) add `backfilled`
(the date of the backfill) and `sources` (a list of `commit:`, `file:`,
`issue:` and `wiki:` refs) to the front matter. Their four sections hold what
the sources show, or an italic "Not found in the sources" placeholder (which
`check` warns about, section by section). Their hypothesis and criteria were
not fixed up front. Refs to another GitLab project use `!` because `#` is not
allowed in front-matter lists: `issue:<group/project>!<iid>`,
`wiki:<group/project>!<slug>`.

Links are forward only: `informed_by` names parents, and `led_to` is computed.
References to another repo (a submodule or sibling checkout) use `<repo>:<id>`.
The front matter is a strict YAML subset (scalars, flow lists, maps two levels
deep); `exp.py check` rejects anything else.

## Commands

The skills call `exp.py`; you can run it too
(`python3 <skill dir>/scripts/exp.py <command>`, from inside the repo).
Every command accepts `--root <dir>` after the command name, e.g.
`exp.py list --root <dir>` (default `docs/experiments` under the git top level).

| Command | What it does |
|---|---|
| `init` | create `docs/experiments/`, install or refresh the `AGENTS.md` block, and add an `@AGENTS.md` import to an existing `CLAUDE.md` or `GEMINI.md` |
| `new <slug> --title --hypothesis --confirm --refute [--decision] [--author] [--informed-by ID ...]` | open an experiment (`status: planned`) and print its path |
| `new <slug> --backfilled --title --source REF ... [--date] [--status] [--verdict] [--headline] [--hypothesis] [--code REPO@COMMIT] [--why T] [--setup T] [--results T] [--conclusion T]` | record an experiment reconstructed from history (flagged `backfilled`; prints `created <path> (backfilled, N sources)`; `check` warns until the essentials and sections are set) |
| `source add <id> <ref> ...` | add refs to a backfilled experiment's `sources` (validated, no duplicates) |
| `section set <id> <why\|setup\|results\|conclusion> --text T` | replace the text of one body section |
| `run add <id> <run> [--host] [--slurm] [--where] [--status] [--note]` | record a run (default `queued`; `--host` is required with `--slurm`); moves `planned` to `running` |
| `run set <id> <run> --status <s> [--host] [--slurm] [--where] [--note]` | update a run and its `checked` time |
| `set <id> key=value ...` | set top-level fields (`status`, `verdict`, `closed`, `headline`, `code`, ...) |
| `jobs` | print `<host> <id>,<id>` for active SLURM runs |
| `sacct --host <host>` | update runs from `sacct -X -n -P -o JobID,State` output on stdin |
| `list [--active] [--since DATE] [--json] [--recurse]` | print experiments newest first, with runs and `led_to` |
| `check` | validate all files; warns about stale runs and leftover body placeholders |
| `index [--recurse]` | write `INDEX.md` (active experiments, table, graph) |
| `graph [--recurse]` | print a Mermaid graph of `informed_by` links |
| `story [--recurse]` | print every experiment oldest first (verdict, headline, decision, hypothesis, links, Conclusion or else Why), with the `covers` and `open` lines for `STORY.md`; when `STORY.md` exists, first print what is new, closed or removed since it was written |
| `scan [--max-commits N] [--max-file N] [--gitlab-host H] [--from URL ...] [--out FILE]` | print a "Sources status" block, then a digest of commits, tracked `.md` files (long ones get a heading outline) and, through `glab`, GitLab issues (with comments) and wiki pages. The host comes from the `origin` remote (or `--gitlab-host`); `--from` adds an issue, work item, wiki or project URL on any project; `--out` writes the digest to a file and prints only the status |

`--recurse` also reads `docs/experiments/` in the repo's git submodules.

Refresh SLURM jobs:

```bash
python3 exp.py jobs   # snellius 27707662,27707663
ssh snellius sacct -X -n -P -o JobID,State -j 27707662,27707663 | python3 exp.py sacct --host snellius
```

## Backfilling

In a repo that already has experimental history, ask your agent to backfill
(or type `/labbook-backfill`). It runs `exp.py scan`, proposes a numbered list
of candidate experiments, and asks you to keep, merge or drop each. For the
kept ones it fills the Why, Setup, Results and Conclusion sections from the
sources and asks you for the rest. Entries are flagged `backfilled` and list
their `sources` (`commit:<sha>`, `file:<path>`, `issue:<n>`, `wiki:<slug>`, or
`issue:<group/project>!<n>` for other projects); `exp.py check` warns until
title, status, verdict, headline, hypothesis and `code` (`<repo>@<commit>`)
are set, and for each section still holding its placeholder.

GitLab issues and wiki need `glab` logged in to the host of your `origin`
remote (`glab auth login --hostname <host>`); `scan` never falls back to
gitlab.com and says in its "Sources status" block what could not be read. The
agent asks for other issue or wiki URLs (any project) and passes them with
`--from`. Enrich an existing entry with `exp.py source add` and
`exp.py section set`.

## The story

Ask your agent for the story of the project (or type `/labbook-story`) to get
`docs/experiments/STORY.md`: what the project set out to do, the chapters it
went through and the experiments that turned it, the key discoveries, the dead
ends and where things stand. It is written for you and for people new to the
repo, and committed. Its front matter records `updated` (a date), `covers` (the experiment ids it
accounts for) and `open` (those still planned or running then); a rerun keeps the existing text, including
your edits, revises it for what is new or closed since, and tells you what
changed.

## Editing files directly

Fixing a typo, adding an `informed_by` link, setting `supersedes` or reopening
an experiment are plain edits. The rules are in the `AGENTS.md` block written
by `init`: keep `id` and `created` unchanged, keep `criteria` fixed once a run
exists (or add a dated note to Why), record runs with `exp.py run`, and run
`exp.py check` afterwards.

## Working in a team

- Ids are `YYYY-MM-DD-<slug>`, so people opening experiments in parallel do
  not collide; `new` adds `-2`, `-3` on a clash and `check` catches duplicates.
- `INDEX.md` is generated locally and gitignored. `STORY.md` is committed;
  regenerate it on one branch at a time to avoid merge conflicts.
- The overlap check only sees merged experiments, so merge a newly opened file
  early.

## Development

```bash
python3 -m unittest          # run the tests
python3 scripts/sync.py      # after editing src/exp.py: copy it into every skill
```

`src/exp.py` is the single source; `tests/test_package.py` fails if a skill's
copy is out of date.
