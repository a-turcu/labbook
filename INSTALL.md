# Installing labbook (instructions for AI agents)

You are a coding agent asked to install labbook from
`https://github.com/a-turcu/labbook`. Follow these steps in order. Run
commands yourself; ask the user only where a step says so. labbook is five
[Agent Skills](https://agentskills.io) (`labbook-open`, `labbook-recall`,
`labbook-close`, `labbook-backfill`, `labbook-story`), each a folder with a
`SKILL.md` and a copy of `scripts/exp.py`.

## Rules

- Never use `sudo`. Install for the current user or the current project only.
- Write only to the skills directories chosen below and, in step 5, to
  `docs/experiments/`, `AGENTS.md`, `CLAUDE.md` and `GEMINI.md` of the
  project.
- If a `labbook-*` skill already exists in a target directory, ask the user
  before replacing it.
- Do not commit or push anything without asking.

## 1. Check requirements

```bash
python3 --version   # needs 3.10 or newer
git --version
node --version      # optional; enables step 3a (needs 22.20 or newer)
```

If Python is older than 3.10 or missing, or git is missing, stop and tell the
user what to install. Node is optional.

## 2. Ask the user

Ask these one at a time:

1. **Scope**: install globally (available in every project) or only in the
   current project (committed to its repo so teammates get it)? A project
   install needs the current directory to be inside a git repo.
2. **Agents**: which agents to install for. Default to the agent you are;
   offer the others from the table in step 3b that the user has.

## 3. Install

### 3a. With Node 22.20 or newer

Run from the project root for a project install, from anywhere for global.
Use the `--agent` names from the table in step 3b; pass several after `-a`.

```bash
npx skills add a-turcu/labbook --skill '*' -a <agent> [<agent> ...] -y        # project
npx skills add a-turcu/labbook --skill '*' -a <agent> [<agent> ...] -g -y     # global
```

If it fails, fall back to 3b.

### 3b. Without Node: copy the skill folders

```bash
tmp="$(mktemp -d)"
git clone --depth 1 https://github.com/a-turcu/labbook "$tmp/labbook"
mkdir -p <skills dir>
cp -R "$tmp"/labbook/skills/labbook-* <skills dir>/
rm -rf "$tmp"
```

`<skills dir>` per agent (a project path is relative to the project root):

| Agent | `--agent` | Project | Global |
|---|---|---|---|
| Claude Code | `claude-code` | `.claude/skills/` | `~/.claude/skills/` |
| Codex | `codex` | `.agents/skills/` | `~/.agents/skills/` |
| GitHub Copilot | `github-copilot` | `.agents/skills/` | `~/.copilot/skills/` |
| Cursor | `cursor` | `.agents/skills/` | `~/.cursor/skills/` |
| Gemini CLI | `gemini-cli` | `.agents/skills/` | `~/.gemini/skills/` |
| OpenCode | `opencode` | `.agents/skills/` | `~/.config/opencode/skills/` |
| Cline | `cline` | `.agents/skills/` | `~/.agents/skills/` |
| Amp | `amp` | `.agents/skills/` | `~/.config/agents/skills/` |
| Windsurf | `windsurf` | `.windsurf/skills/` | `~/.codeium/windsurf/skills/` |
| Roo Code | `roo` | `.roo/skills/` | `~/.roo/skills/` |
| Goose | `goose` | `.goose/skills/` | `~/.config/goose/skills/` |
| Kiro CLI | `kiro-cli` | `.kiro/skills/` | `~/.kiro/skills/` |

For other agents, look up the paths in the
[`npx skills` agent list](https://github.com/vercel-labs/skills/blob/main/docs/agents.md),
or the agent's own documentation on skills. If neither gives a path, use
`.agents/skills/` (project) or `~/.agents/skills/` (global) and tell the user.

On Windows without a POSIX shell, do the same with PowerShell:
`git clone`, `New-Item -ItemType Directory -Force`, `Copy-Item -Recurse`,
`Remove-Item -Recurse`.

## 4. Verify

For each skills directory you installed to:

```bash
ls <skills dir>/labbook-*/SKILL.md                         # five files
python3 <skills dir>/labbook-open/scripts/exp.py --help    # exits 0
```

If either fails, report the error to the user and stop.

## 5. Set up the project (project scope only)

Skip this step for a global install; the skills set up each project the first
time they are used there.

From the project root, run once:

```bash
python3 <skills dir>/labbook-open/scripts/exp.py init
```

It creates `docs/experiments/`, writes the labbook rules into `AGENTS.md`,
and adds an `@AGENTS.md` import to `CLAUDE.md` and `GEMINI.md` when they
exist. If you installed for Claude Code or Gemini CLI and its file
(`CLAUDE.md` or `GEMINI.md`) does not exist, create it containing the single
line `@AGENTS.md`, so that agent reads the rules.

Then ask the user whether to commit the skills directory, `skills-lock.json`
(if `npx skills` created it), `docs/experiments/`, `AGENTS.md` and any
`CLAUDE.md`/`GEMINI.md` you touched, with the message `labbook: install`.

## 6. Report

Tell the user, briefly:

- which skills were installed, for which agents, and where;
- that they may need to restart the agent (or start a new session) for the
  skills to appear;
- how to start: ask to open an experiment (for example "let's try raising
  the batch size to 512"), or to backfill experiments from the repo's
  history;
- how to update: rerun `npx skills update` (add `-g` for global), or repeat
  step 3b.
