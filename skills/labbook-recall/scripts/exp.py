#!/usr/bin/env python3
"""labbook: a lab notebook of experiments kept in docs/experiments/.

One markdown file per experiment with front matter in a restricted YAML
subset. Standard library only (Python 3.10+). The copies in
skills/*/scripts/exp.py are generated from src/exp.py by scripts/sync.py.
"""
import argparse
import json
import os
import re
import subprocess
import sys
from datetime import datetime
from pathlib import Path
from urllib.parse import quote, unquote, urlparse

STATUSES = ("planned", "running", "done", "abandoned")
OPEN = ("planned", "running")
VERDICTS = ("confirmed", "refuted", "inconclusive")
RUN_STATUSES = ("queued", "running", "completed", "failed", "cancelled", "timeout")
ACTIVE_RUN = ("queued", "running")
TOP_KEYS = ("id", "title", "status", "verdict", "created", "closed", "author",
            "decision", "hypothesis", "criteria", "informed_by", "supersedes",
            "code", "headline", "backfilled", "sources", "runs")
BACKFILL_KEYS = ("backfilled", "sources")
BACKFILL_ESSENTIALS = ("title", "status", "verdict", "headline", "hypothesis", "code")
# '#' is not allowed in front-matter list items, so other-project refs use '!':
# issue:<group/project>!<iid>, wiki:<group/project>!<slug>
SOURCE_RE = re.compile(r"(?:commit|file|issue|wiki):[^\s,\[\];#]+")
CODE_RE = re.compile(r"[A-Za-z0-9_.-]+@[0-9a-f]{7,40}")
CRITERIA_KEYS = ("confirm", "refute")
RUN_KEYS = ("host", "slurm", "where", "status", "submitted", "checked", "note")
SETTABLE = ("title", "status", "verdict", "closed", "author", "decision",
            "hypothesis", "supersedes", "code", "headline")
TIME_FMT = "%Y-%m-%dT%H:%M"
STALE_RUN_DAYS = 3
STALE_PLANNED_DAYS = 14
ID_RE = re.compile(r"\d{4}-\d{2}-\d{2}-[a-z0-9]+(-[a-z0-9]+)*")
SLUG_RE = re.compile(r"[a-z0-9]+(-[a-z0-9]+)*")
RUN_NAME_RE = re.compile(r"[A-Za-z0-9_.-]+")
REF_RE = re.compile(r"(?:(?P<repo>[A-Za-z0-9_.-]+):)?(?P<id>" + ID_RE.pattern + ")")
SLURM_STATES = {
    **dict.fromkeys(("PENDING", "REQUEUED"), "queued"),
    **dict.fromkeys(("RUNNING", "CONFIGURING", "COMPLETING", "SUSPENDED"), "running"),
    "COMPLETED": "completed",
    **dict.fromkeys(("FAILED", "NODE_FAIL", "OUT_OF_MEMORY", "BOOT_FAIL"), "failed"),
    **dict.fromkeys(("CANCELLED", "PREEMPTED"), "cancelled"),
    **dict.fromkeys(("TIMEOUT", "DEADLINE"), "timeout"),
}


class FormatError(ValueError):
    """Front matter outside the supported YAML subset."""


class LabbookError(Exception):
    """User-facing command error."""


# ---------------------------------------------------------------- front matter

DOC_RE = re.compile(r"\ufeff?---\r?\n(.*?\n)?---[ \t]*(?:\r?\n|$)", re.S)
LINE_RE = re.compile(r"(?P<indent> *)(?P<key>[A-Za-z0-9_.-]+):(?P<rest>.*)")
KEY_RE = re.compile(r"[A-Za-z0-9_.-]+")
PLAIN_BAD_START = "]{}&*!|>%@,?`"
YAML_WORDS = ("true", "false", "yes", "no", "on", "off", "null", "~")
MAX_DEPTH = 2


def split_doc(text):
    """Split a document into (front matter text, body).

    Accepts LF or CRLF line endings and a leading BOM; the closing '---' may
    carry trailing whitespace. The body is returned byte-for-byte.
    """
    m = DOC_RE.match(text)
    if not m:
        raise FormatError("front matter must start and end with a '---' line")
    return m.group(1) or "", text[m.end():]


def _after_quote(rest, value):
    tail = rest.strip()
    if tail and not (tail.startswith("#") and rest[0].isspace()):
        raise FormatError(f"unexpected text after quoted value: {tail!r}")
    return value


def _parse_scalar(s):
    s = s.strip()
    if s.startswith('"'):
        try:
            value, end = json.JSONDecoder().raw_decode(s)
        except ValueError:
            raise FormatError(f"bad double-quoted value: {s}") from None
        return _after_quote(s[end:], value)
    if s.startswith("'"):
        i = 1
        while True:
            i = s.find("'", i)
            if i < 0:
                raise FormatError(f"unterminated single-quoted value: {s}")
            if s[i + 1:i + 2] != "'":
                return _after_quote(s[i + 1:], s[1:i].replace("''", "'"))
            i += 2
    if s.startswith("#"):
        return None
    s = s.split(" #", 1)[0].rstrip()
    if s and (s[0] in PLAIN_BAD_START or s == "-" or s.startswith("- ") or ": " in s
              or s.endswith(":")):
        raise FormatError(f"unsupported plain value (quote it, or avoid anchors, "
                          f"aliases, tags, block scalars and flow maps): {s}")
    return s or None


def _parse_value(s):
    s = s.strip()
    if not s.startswith("["):
        return _parse_scalar(s)
    end = s.find("]")
    if end < 0:
        raise FormatError(f"unterminated flow list: {s}")
    _after_quote(s[end + 1:], None)
    inner = s[1:end].strip()
    if "#" in inner or "[" in inner:
        raise FormatError(f"flow list items cannot contain '#' or '[': {s}")
    if not inner:
        return []
    items = [_parse_scalar(x) for x in inner.split(",")]
    if any(x is None or isinstance(x, list) for x in items):
        raise FormatError(f"flow list items must be non-empty scalars: {s}")
    return items


def parse_front_matter(text):
    """Parse the supported YAML subset into str/None/list/dict values."""
    root = {}
    stack = [root]   # stack[d] is the map that receives keys at depth d
    pending = None   # (map, key) of an empty value that may open a nested map
    for n, line in enumerate(text.split("\n"), 1):
        try:
            pending = _parse_line(line.removesuffix("\r"), stack, pending)
        except FormatError as e:
            raise FormatError(f"line {n}: {e}") from None
    return root


def _parse_line(line, stack, pending):
    """Parse one front matter line into stack; return the new pending entry."""
    if "\t" in line:
        raise FormatError("tabs are not allowed in front matter")
    stripped = line.strip()
    if not stripped or stripped.startswith("#"):
        return pending
    if stripped == "-" or stripped.startswith("- "):
        raise FormatError(f"block lists are not supported: {line}")
    m = LINE_RE.fullmatch(line)
    if not m or (m["rest"] and not m["rest"].startswith(" ")):
        raise FormatError(f"expected 'key: value': {line}")
    indent = len(m["indent"])
    if indent % 2:
        raise FormatError(f"indentation must be 2 spaces per level: {line}")
    depth = indent // 2
    if depth > MAX_DEPTH:
        raise FormatError(f"maps nest at most {MAX_DEPTH} levels: {line}")
    if pending and depth == len(stack):
        parent, key = pending
        parent[key] = {}
        stack.append(parent[key])
    elif depth >= len(stack):
        raise FormatError(f"unexpected indentation: {line}")
    del stack[depth + 1:]
    target, key = stack[depth], m["key"]
    if key in target:
        raise FormatError(f"duplicate key: {key}")
    target[key] = _parse_value(m["rest"])
    return (target, key) if target[key] is None and depth < MAX_DEPTH else None


def _needs_quotes(s):
    return (s == "" or s != s.strip() or s[0] in "[]{}&*!|>'\"%@#,?:-`"
            or ": " in s or " #" in s or s.endswith(":") or s.lower() in YAML_WORDS
            or not s.isprintable())


def _dump_scalar(v):
    if v is None:
        return ""
    if not isinstance(v, str):
        raise FormatError(f"front matter values must be strings, got {v!r}")
    if not _needs_quotes(v):
        return v
    return json.dumps(v, ensure_ascii=not v.isprintable())


def _key_order(path, d):
    known = {(): TOP_KEYS, ("criteria",): CRITERIA_KEYS}.get(path, ())
    if len(path) == 2 and path[0] == "runs":
        known = RUN_KEYS
    keys = [k for k in known if k in d]
    return keys + [k for k in d if k not in keys]


def _emit(lines, path, value):
    key = path[-1]
    if not KEY_RE.fullmatch(key):
        raise FormatError(f"invalid key: {key!r}")
    pad = "  " * (len(path) - 1)
    if isinstance(value, dict):
        if len(path) > MAX_DEPTH:
            raise FormatError(f"maps nest at most {MAX_DEPTH} levels: {'.'.join(path)}")
        lines.append(f"{pad}{key}:")
        for k in _key_order(path, value):
            _emit(lines, path + (k,), value[k])
    elif isinstance(value, list):
        items = [_dump_scalar(x) for x in value]
        if any(not x or any(c in x for c in ",[]#") for x in items):
            raise FormatError(f"list items cannot be empty or contain ',', '[', ']' "
                              f"or '#': {value}")
        lines.append(f"{pad}{key}: [{', '.join(items)}]")
    else:
        s = _dump_scalar(value)
        lines.append(f"{pad}{key}: {s}" if s else f"{pad}{key}:")


def dump_front_matter(fm):
    """Write front matter in canonical form (no trailing newline).

    Only keys present in fm are written, in canonical order: TOP_KEYS, then
    CRITERIA_KEYS under criteria, RUN_KEYS under each run, each followed by
    unknown keys in their existing order. An empty map is written as a bare
    `key:` and therefore reads back as None; normalise() restores it.
    """
    lines = []
    for k in _key_order((), fm):
        _emit(lines, (k,), fm[k])
    return "\n".join(lines)


def normalise(fm):
    """Return a copy of parsed front matter with the experiment shape filled in.

    criteria/runs default to {}, informed_by to [] (when missing or None);
    each run becomes a map holding every RUN_KEYS key (missing -> None) in
    RUN_KEYS order, followed by its unknown keys.
    """
    fm = dict(fm)
    for key, empty in (("criteria", {}), ("runs", {}), ("informed_by", [])):
        if fm.get(key) is None:
            fm[key] = empty
    if isinstance(fm["runs"], dict):
        runs = {}
        for name, run in fm["runs"].items():
            run = run or {}
            if isinstance(run, dict):
                run = {**{k: run.get(k) for k in RUN_KEYS}, **run}
            runs[name] = run
        fm["runs"] = runs
    return fm


# ------------------------------------------------------------------- templates

AGENTS_START = "<!-- labbook:start -->"
AGENTS_END = "<!-- labbook:end -->"
AGENTS_BLOCK = f"""{AGENTS_START}
## Lab notebook (labbook)

- Experiments are logged in `docs/experiments/`. `INDEX.md` there is generated; leave it untracked and unedited.
- `STORY.md` there is the project's narrative across all experiments, written and refreshed by `labbook-story`; use it when asked for an overview of the project or to present it.
- Before starting new experimental work, use `labbook-open`.
- After submitting a long-running job for an experiment, or seeing a job's status change, use `labbook-recall` to record it.
- When asked about previous or running experiments, use `labbook-recall`.
- When an experiment's runs are finished and results are known, use `labbook-close`.
- When labbook is new to a repo with experimental history, use `labbook-backfill` to record past experiments.
- Other edits to experiment files may be made directly. Keep front matter in the supported format and run `exp.py check` afterwards (`exp.py` lives in the `scripts/` directory of any installed labbook skill).
- Keep `id` and `created` unchanged.
- Keep `criteria` fixed once any run exists. If it must change, add a dated note to **Why** explaining what changed and why.
- Record runs through `labbook-recall` (`exp.py run ...`) so timestamps stay reliable.
{AGENTS_END}
"""

HOST_README = """\
# Experiments

This folder is a lab notebook kept with
[labbook](https://gitlab.example.com/gitlab/your-user/labbook): one markdown
file per experiment, named `YYYY-MM-DD-<slug>.md` (the date it was opened).

Each file starts with front matter: `id`, `title`, `status` (planned, running,
done, abandoned), `verdict` (confirmed, refuted, inconclusive), `created`,
`closed`, `author`, `decision`, `hypothesis`, `criteria` (`confirm`, `refute`),
`informed_by` (earlier experiments this builds on), `supersedes`, `code`,
`headline` and `runs` (one entry per job: host, SLURM id, output location,
status).

The body has four sections: **Why**, **Setup**, **Results** and **Conclusion**.
Experiments reconstructed from repo history by `labbook-backfill` have
`backfilled` (the date of the backfill) and `sources` (commit, file, issue and
wiki refs) in their front matter; their four sections may say "Not found in
the sources" where the history did not record the answer.

`INDEX.md` is generated by `exp.py index` and is not committed. `STORY.md`
tells the story of the project so far (the starting goal, how it changed and
the key discoveries); it is written by `labbook-story` and committed.
"""

PLACEHOLDERS = {
    "Why": "_Context, the earlier results that motivated this, and the team decision._",
    "Setup": "_What was actually run: configs, commands, code versions, data. Filled in at close._",
    "Results": "_Tables and numbers, with paths to raw outputs and logs. Filled in at close._",
    "Conclusion": "_What the result means and the verdict against the criteria. "
                  "Filled in at close._",
}
# sections whose placeholder check warns about, by status (Why: always)
PLACEHOLDER_SECTIONS = {"done": ("Why", "Setup", "Results", "Conclusion"),
                        "abandoned": ("Why", "Conclusion")}

BODY_TEMPLATE = "".join(f"\n## {section}\n\n{line}\n"
                        for section, line in PLACEHOLDERS.items())

BACKFILL_PLACEHOLDERS = {
    "Why": "_Not found in the sources: why this was tried._",
    "Setup": "_Not found in the sources: what was run (configs, commands, data)._",
    "Results": "_Not found in the sources: the numbers that came out._",
    "Conclusion": "_Not found in the sources: what the result means._",
}
SECTIONS = tuple(s.lower() for s in PLACEHOLDERS)

def backfill_body(texts):
    return "".join(f"\n## {section}\n\n{texts.get(section) or line}\n"
                   for section, line in BACKFILL_PLACEHOLDERS.items())

# ----------------------------------------------------------------------- model


SCALAR_TOP_KEYS = tuple(k for k in TOP_KEYS
                        if k not in ("criteria", "informed_by", "sources", "runs"))

class Experiment:
    home = None  # for submodule experiments loaded by collect: the umbrella repo name

    def __init__(self, path, fm, body, repo=None):
        self.path, self.fm, self.body, self.repo = Path(path), fm, body, repo

    @classmethod
    def load(cls, path, repo=None):
        path = Path(path)
        with path.open(encoding="utf-8", newline="") as f:
            text = f.read()
        try:
            fm_text, body = split_doc(text)
            fm = normalise(parse_front_matter(fm_text))
            if not isinstance(fm["criteria"], dict) or not isinstance(fm["informed_by"], list):
                raise FormatError("criteria must be a map and informed_by a list")
            if fm.get("sources") is not None and not isinstance(fm["sources"], list):
                raise FormatError("sources must be a list")
            if not isinstance(fm["runs"], dict) or not all(
                    isinstance(r, dict) for r in fm["runs"].values()):
                raise FormatError("runs must be a map of maps")
            for key in SCALAR_TOP_KEYS:
                if isinstance(fm.get(key), (list, dict)):
                    raise FormatError(f"{key} must be a single value")
            for name, run in fm["runs"].items():
                for key in RUN_KEYS:
                    if isinstance(run[key], (list, dict)):
                        raise FormatError(f"runs.{name}.{key} must be a single value")
        except FormatError as e:
            raise FormatError(f"{path.name}: {e}") from None
        return cls(path, fm, body, repo)

    def save(self):
        text = "---\n" + dump_front_matter(self.fm) + "\n---\n" + self.body
        with self.path.open("w", encoding="utf-8", newline="") as f:
            f.write(text)

    @property
    def id(self):
        return self.fm.get("id")

    @property
    def status(self):
        return self.fm.get("status")

    @property
    def is_open(self):
        return self.status in OPEN

    @property
    def ref(self):
        return f"{self.repo}:{self.id}" if self.repo else self.id

    @property
    def runs(self):
        return self.fm["runs"]

    @property
    def backfilled(self):
        return self.fm.get("backfilled") is not None

    @property
    def sources(self):
        return self.fm.get("sources") or []

def iter_files(root):
    return sorted(p for p in Path(root).glob("*.md") if p.name not in ("README.md", "INDEX.md", "STORY.md"))

def load_experiment(root, exp_id):
    path = Path(root) / f"{exp_id}.md"
    if not ID_RE.fullmatch(exp_id) or not path.is_file():
        raise LabbookError(f"unknown experiment: {exp_id}")
    return Experiment.load(path)

def load_all(root, repo=None):
    """Return (experiments, errors); errors are '<file>: <message>' strings."""
    exps, errors = [], []
    for path in iter_files(root):
        try:
            exps.append(Experiment.load(path, repo))
        except FormatError as e:
            errors.append(str(e))
    return exps, errors

def load_all_warn(root, recurse=False):
    exps, errors = collect(root, recurse)
    for err in errors:
        print(f"warning: skipping {err}", file=sys.stderr)
    return exps

def submodules(project):
    """Map each git submodule's name (last path component) to its path in project."""
    gitmodules = Path(project) / ".gitmodules"
    if not gitmodules.is_file():
        return {}
    text = gitmodules.read_text(encoding="utf-8")
    return {Path(p).name: Path(p) for p in re.findall(r"^\s*path\s*=\s*(.+?)\s*$", text, re.M)}

def collect(root, recurse=False):
    """Load root's experiments and, with recurse, those of git submodules."""
    exps, errors = load_all(root)
    if recurse:
        project = project_dir(root)
        for name, sub in submodules(project).items():
            d = project / sub / "docs" / "experiments"
            if d.is_dir():
                more, errs = load_all(d, name)
                for e in more:
                    e.home = project.name
                exps += more
                errors += [f"{sub}: {err}" for err in errs]
    return exps, errors

def find_root(arg):
    if arg:
        return Path(arg).resolve()
    try:
        top = subprocess.run(["git", "rev-parse", "--show-toplevel"], capture_output=True,
                             text=True, check=True).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        raise LabbookError("not inside a git repository; pass --root") from None
    return Path(top) / "docs" / "experiments"

def project_dir(root):
    return root.parent.parent

def opt(value):
    """Normalise a CLI-supplied value: empty string means unset."""
    return value or None

def git_user():
    try:
        name = subprocess.run(["git", "config", "user.name"], capture_output=True,
                              text=True).stdout.strip()
    except OSError:
        name = ""
    return name or os.environ.get("USER") or "unknown"


# ----------------------------------------------------------- references & time


def qualify(e, ref):
    """Make a reference written inside e comparable to Experiment.ref."""
    repo, sep, exp_id = ref.rpartition(":")
    if not sep:
        return f"{e.repo}:{ref}" if e.repo else ref
    return exp_id if repo == e.home else ref

def parents(e):
    return [qualify(e, r) for r in e.fm["informed_by"]]

def resolve_ref(ref, root):
    """Return the file a reference points to, or None.

    `<repo>:<id>` is looked up in the submodule named <repo> (at its .gitmodules
    path), then <project>/<repo>, then a sibling checkout <project>/../<repo>.
    """
    m = REF_RE.fullmatch(ref or "")
    if not m:
        return None
    root = Path(root)
    if m["repo"]:
        proj = project_dir(root)
        subs = submodules(proj)
        dirs = [proj / subs[m["repo"]]] if m["repo"] in subs else []
        dirs += [proj / m["repo"], proj.parent / m["repo"]]
        paths = [d / "docs" / "experiments" / f"{m['id']}.md" for d in dirs]
    else:
        paths = [root / f"{ref}.md"]
    return next((p for p in paths if p.is_file()), None)

def ref_error(ref, root):
    """Return (message, fatal) for a malformed or unresolved reference, else None.

    An unresolved cross-repo reference is not fatal: that repo may not be checked out.
    """
    m = REF_RE.fullmatch(ref or "")
    if not m:
        return f"malformed reference {ref!r}: expected <id> or <repo>:<id>", True
    if not resolve_ref(ref, root):
        return f"cannot resolve {ref}", not m["repo"]
    return None

def check_ref(root, ref):
    err = ref_error(ref, root)
    if err and err[1]:
        raise LabbookError(err[0])

def parse_time(value, fmt):
    """Parse a date/time written exactly in fmt (zero-padded), else None."""
    try:
        t = datetime.strptime(value, fmt)
    except (TypeError, ValueError):
        return None
    return t if t.strftime(fmt) == value else None


# -------------------------------------------------------------------- commands


def _agents_text(text):
    """Return (new AGENTS.md text, action) with the labbook block inserted or replaced."""
    start, end = text.find(AGENTS_START), text.find(AGENTS_END)
    if start >= 0 or end >= 0:
        if start < 0 or end < start:
            raise LabbookError(f"unbalanced labbook markers in AGENTS.md: expected "
                               f"{AGENTS_START} followed by {AGENTS_END}; fix them by hand")
        text = text[:start] + AGENTS_BLOCK.rstrip("\n") + text[end + len(AGENTS_END):]
        return text, "updated labbook block in"
    if text:
        return text.rstrip("\n") + "\n\n" + AGENTS_BLOCK, "appended labbook block to"
    return AGENTS_BLOCK, "created"

# Agents that read their own file instead of AGENTS.md but support @imports.
AGENTS_IMPORTERS = ("CLAUDE.md", "GEMINI.md")

def cmd_init(args, root, now):
    agents = project_dir(root) / "AGENTS.md"
    agents_text, action = _agents_text(agents.read_text(encoding="utf-8") if agents.exists() else "")
    root.mkdir(parents=True, exist_ok=True)
    readme, ignore = root / "README.md", root / ".gitignore"
    if not readme.exists():
        readme.write_text(HOST_README, encoding="utf-8")
        print(f"created {readme}")
    if not ignore.exists():
        ignore.write_text("INDEX.md\n", encoding="utf-8")
        print(f"created {ignore}")
    else:
        text = ignore.read_text(encoding="utf-8")
        if "INDEX.md" not in [line.strip() for line in text.splitlines()]:
            sep = "" if not text or text.endswith("\n") else "\n"
            ignore.write_text(text + sep + "INDEX.md\n", encoding="utf-8")
            print(f"added INDEX.md to {ignore}")
    agents.write_text(agents_text, encoding="utf-8")
    print(f"{action} {agents}")
    for name in AGENTS_IMPORTERS:
        path = project_dir(root) / name
        if not path.exists():
            continue
        text = path.read_text(encoding="utf-8")
        if "@AGENTS.md" in [line.strip() for line in text.splitlines()]:
            continue
        path.write_text(text.rstrip("\n") + "\n\n@AGENTS.md\n", encoding="utf-8")
        print(f"added @AGENTS.md import to {path}")

BACKFILL_ONLY = ("status", "verdict", "headline", "code", "date", "source",
                 "why", "setup", "results", "conclusion")
SOURCE_FORMS = ("commit:<sha>, file:<path>, issue:<number>, issue:<project>!<number>, "
                "wiki:<slug> or wiki:<project>!<slug>")

def _check_backfill_args(args):
    if not opt(args.title):
        raise LabbookError("--title cannot be empty")
    if not args.source:
        raise LabbookError("--source is required with --backfilled")
    for ref in args.source:
        if not SOURCE_RE.fullmatch(ref):
            raise LabbookError(f"bad source {ref!r}: expected {SOURCE_FORMS}")
    if args.date and not parse_time(args.date, "%Y-%m-%d"):
        raise LabbookError(f"--date must be a date YYYY-MM-DD, got {args.date!r}")
    for key in ("status", "verdict"):
        err = field_error(key, opt(getattr(args, key)))
        if err:
            raise LabbookError(err)

def cmd_new(args, root, now):
    if not SLUG_RE.fullmatch(args.slug):
        raise LabbookError(f"bad slug {args.slug!r}: use lowercase letters, digits and dashes")
    if args.backfilled:
        _check_backfill_args(args)
    else:
        for key in ("title", "hypothesis", "confirm", "refute"):
            if not opt(getattr(args, key)):
                raise LabbookError(f"--{key} cannot be empty")
        used = [f"--{k}" for k in BACKFILL_ONLY if getattr(args, k)]
        if used:
            raise LabbookError(f"{', '.join(used)} only apply with --backfilled")
    for ref in args.informed_by:
        check_ref(root, ref)
    date = (args.backfilled and args.date) or f"{now:%Y-%m-%d}"
    base = exp_id = f"{date}-{args.slug}"
    n = 2
    while (root / f"{exp_id}.md").exists():
        exp_id, n = f"{base}-{n}", n + 1
    fm = dict.fromkeys(k for k in TOP_KEYS if k not in BACKFILL_KEYS)
    fm.update(id=exp_id, title=args.title, status="planned", created=date,
              author=opt(args.author) or git_user(), decision=opt(args.decision),
              hypothesis=opt(args.hypothesis), informed_by=list(args.informed_by), runs={})
    criteria = {"confirm": opt(args.confirm), "refute": opt(args.refute)}
    fm["criteria"] = {k: v for k, v in criteria.items() if v}
    body = BODY_TEMPLATE
    if args.backfilled:
        fm.update(status=opt(args.status), verdict=opt(args.verdict),
                  headline=opt(args.headline), code=opt(args.code),
                  backfilled=f"{now:%Y-%m-%d}", sources=list(args.source))
        body = backfill_body({k.capitalize(): opt(getattr(args, k)) for k in SECTIONS})
    e = Experiment(root / f"{exp_id}.md", fm, body)
    e.save()
    print(f"created {e.path} (backfilled, {len(args.source)} sources)" if args.backfilled
          else e.path)

def cmd_source_add(args, root, now):
    e = load_experiment(root, args.id)
    if not e.backfilled:
        raise LabbookError(f"{e.id} is not a backfilled experiment; only those record sources")
    for ref in args.refs:
        if not SOURCE_RE.fullmatch(ref):
            raise LabbookError(f"bad source {ref!r}: expected {SOURCE_FORMS}")
    sources = list(e.sources)
    new = [r for i, r in enumerate(args.refs) if r not in sources and r not in args.refs[:i]]
    e.fm["sources"] = sources + new
    e.save()
    print(f"added {len(new)} of {len(args.refs)} sources to {e.id}")

def cmd_section_set(args, root, now):
    e = load_experiment(root, args.id)
    heading = f"## {args.section.capitalize()}"
    lines = e.body.split("\n")
    if heading not in lines:
        raise LabbookError(f"{e.id} has no '{heading}' heading; add it to the file by hand")
    start = lines.index(heading)
    end = next((i for i in range(start + 1, len(lines)) if lines[i].startswith("## ")), len(lines))
    text = args.text.strip()
    if not text:
        raise LabbookError("--text cannot be empty")
    e.body = "\n".join(lines[:start + 1] + ["", *text.splitlines(), ""] + lines[end:])
    e.save()
    print(f"updated {args.section} of {e.id}")

def _check_run_status(status):
    err = field_error("run status", status)
    if err:
        raise LabbookError(err)

def _check_run_host(run):
    if run["slurm"] and not run["host"]:
        raise LabbookError("--host is required with --slurm (the ssh host for sacct)")

def cmd_run_add(args, root, now):
    e = load_experiment(root, args.id)
    if not RUN_NAME_RE.fullmatch(args.name):
        raise LabbookError(f"bad run name {args.name!r}: use letters, digits, '_', '.', '-'")
    _check_run_status(args.status)
    if not e.is_open:
        raise LabbookError(f"{e.id} is {e.status or 'missing a status'}; "
                           f"set status to {' or '.join(OPEN)} before adding runs")
    if args.name in e.runs:
        raise LabbookError(f"{e.id} already has a run named {args.name}")
    stamp = now.strftime(TIME_FMT)
    e.runs[args.name] = {"host": opt(args.host), "slurm": opt(args.slurm),
                         "where": opt(args.where), "status": args.status,
                         "submitted": stamp, "checked": stamp, "note": opt(args.note)}
    _check_run_host(e.runs[args.name])
    if e.status == "planned":
        e.fm["status"] = "running"
    e.save()

def cmd_run_set(args, root, now):
    e = load_experiment(root, args.id)
    if args.name not in e.runs:
        raise LabbookError(f"{e.id} has no run named {args.name}")
    _check_run_status(args.status)
    run = e.runs[args.name]
    run["status"] = args.status
    run["checked"] = now.strftime(TIME_FMT)
    for key in ("host", "slurm", "where", "note"):
        if getattr(args, key) is not None:
            run[key] = opt(getattr(args, key))
    _check_run_host(run)
    e.save()

def _check_value(root, key, value):
    if value is None and key == "status":
        raise LabbookError("status cannot be empty")
    err = field_error(key, value)
    if err:
        raise LabbookError(err)
    if key == "supersedes" and value is not None:
        check_ref(root, value)

def cmd_set(args, root, now):
    e = load_experiment(root, args.id)
    fm = dict(e.fm)
    for pair in args.pairs:
        key, sep, value = pair.partition("=")
        if not sep:
            raise LabbookError(f"expected key=value, got {pair!r}")
        if key not in SETTABLE:
            raise LabbookError(f"cannot set {key!r}; settable keys: {', '.join(SETTABLE)}")
        value = opt(value)
        _check_value(root, key, value)
        fm[key] = value
    if fm.get("status") is None:
        raise LabbookError(f"{e.id} has no status; include status=<{'|'.join(STATUSES)}>")
    if fm["status"] == "done" and not e.backfilled:
        missing = [k for k in ("verdict", "closed", "headline") if fm.get(k) is None]
        if missing:
            raise LabbookError(f"status=done requires {', '.join(missing)}")
    e.fm = fm
    e.save()

def cmd_jobs(args, root, now):
    hosts = {}
    for e in load_all_warn(root):
        if not e.is_open:
            continue
        for run in e.runs.values():
            if run["status"] in ACTIVE_RUN and run["host"] and run["slurm"]:
                hosts.setdefault(run["host"], {})[run["slurm"]] = None
    for host in sorted(hosts):
        print(host, ",".join(hosts[host]))

def parse_sacct(lines):
    """Map `JobID|State` lines to {job id: run status}, aggregating array tasks."""
    states = {}
    for line in lines:
        line = line.strip()
        if not line:
            continue
        if "|" not in line:
            print(f"warning: malformed sacct line: {line!r}", file=sys.stderr)
            continue
        job, _, state = (x.strip() for x in line.partition("|"))
        if "." in job:  # job steps (123.batch) repeat their job's state
            continue
        # keep the first field only, drop "by <uid>" and the "+" truncation marker
        state = state.split("|")[0].split(" ")[0].rstrip("+")
        if state not in SLURM_STATES:
            print(f"warning: unknown SLURM state {state!r} for job {job}", file=sys.stderr)
            continue
        states.setdefault(job.split("_")[0], []).append(SLURM_STATES[state])
    result = {}
    for job, sts in states.items():
        if "running" in sts:
            result[job] = "running"
        elif "queued" in sts:
            result[job] = "queued"
        else:
            result[job] = next((x for x in sts if x != "completed"), "completed")
    return result

def cmd_sacct(args, root, now):
    states = parse_sacct(sys.stdin)
    checked = changed = 0
    for e in load_all_warn(root):
        if not e.is_open:
            continue
        touched = False
        for name, run in e.runs.items():
            if (run["status"] not in ACTIVE_RUN or run["slurm"] not in states
                    or run["host"] != args.host):
                continue
            touched, checked = True, checked + 1
            run["checked"] = now.strftime(TIME_FMT)
            new = states[run["slurm"]]
            if new != run["status"]:
                print(f"{e.id} {name}: {run['status']} -> {new}")
                run["status"], changed = new, changed + 1
        if touched:
            e.save()
    print(f"{checked} runs checked, {changed} changed")


# ----------------------------------------------------------------------- check


FIELD_CHOICES = {"status": STATUSES, "verdict": VERDICTS, "run status": RUN_STATUSES}

def field_error(key, value):
    """Return why value is invalid for key, or None.

    Keys: status, verdict, created, closed and "run status". An empty value
    is accepted except for "run status"; required fields are checked separately.
    """
    if key in FIELD_CHOICES:
        if value is None and key != "run status":
            return None
        if value not in FIELD_CHOICES[key]:
            return f"invalid {key} {value!r}: use one of {', '.join(FIELD_CHOICES[key])}"
    elif key in ("created", "closed"):
        if value is not None and not parse_time(value, "%Y-%m-%d"):
            return f"{key} must be a date YYYY-MM-DD, got {value!r}"
    return None

def validate(e, now):
    """Return (errors, warnings) for one experiment."""
    fm, errors, warnings = e.fm, [], []
    backfilled = e.backfilled
    required = ["id", "title", "created", "author"]
    if not backfilled:
        required += ["status", "hypothesis"]
        if fm.get("status") == "done":
            required += ["verdict", "closed", "headline"]
    missing = [k for k in required if fm.get(k) is None]
    if not backfilled:
        missing += [f"criteria.{k}" for k in CRITERIA_KEYS if fm["criteria"].get(k) is None]
    if missing:
        errors.append(f"missing required fields: {', '.join(missing)}")
    if backfilled and not e.sources:
        errors.append("backfilled experiment has no sources")
    errors += [f"malformed source {s!r}: expected {SOURCE_FORMS}"
               for s in e.sources if not SOURCE_RE.fullmatch(s)]
    if backfilled:
        gaps = [k for k in BACKFILL_ESSENTIALS if not fm.get(k)
                and not (k == "verdict" and fm.get("status") == "abandoned")]
        if gaps:
            warnings.append(f"backfilled, incomplete: missing {', '.join(gaps)}")
        if fm.get("code") and not CODE_RE.fullmatch(fm["code"]):
            warnings.append(f"code should be <repo>@<commit>, got {fm['code']!r}")
    if e.id is not None:
        if not ID_RE.fullmatch(e.id):
            errors.append(f"malformed id {e.id!r}: expected YYYY-MM-DD-<slug>")
        elif e.id != e.path.stem:
            errors.append(f"id {e.id} does not match the file name")
    errors += [err for err in (field_error(k, fm.get(k))
                               for k in ("status", "verdict", "created", "closed")) if err]
    for name, run in e.runs.items():
        err = field_error("run status", run["status"])
        if err:
            errors.append(f"runs.{name}: {err}")
        if run["slurm"] and not run["host"]:
            errors.append(f"runs.{name}: slurm job without host (needed to query sacct)")
        for key in ("submitted", "checked"):
            if run[key] is not None and not parse_time(run[key], TIME_FMT):
                errors.append(f"runs.{name}.{key} must be YYYY-MM-DDTHH:MM, got {run[key]!r}")
        checked = parse_time(run["checked"], TIME_FMT)
        if run["status"] in ACTIVE_RUN and checked and (
                now - checked).total_seconds() > STALE_RUN_DAYS * 86400:
            warnings.append(f"run {name} is {run['status']} but was last checked "
                            f"{run['checked']}; refresh its status")
    created = parse_time(fm.get("created"), "%Y-%m-%d")
    if (fm.get("status") == "planned" and not e.runs and created
            and (now.date() - created.date()).days > STALE_PLANNED_DAYS):
        warnings.append(f"planned since {fm['created']} with no runs")
    refs = [("informed_by", r) for r in fm["informed_by"]]
    if fm.get("supersedes") is not None:
        refs.append(("supersedes", fm["supersedes"]))
    own = {e.id, e.ref, f"{project_dir(e.path.parent).name}:{e.id}"}
    for key, ref in refs:
        err = ref_error(ref, e.path.parent)
        if ref in own:
            errors.append(f"{key}: experiment refers to itself")
        elif err:
            (errors if err[1] else warnings).append(f"{key}: {err[0]}")
    body_lines = e.body.splitlines()
    if backfilled:
        warnings += [f"{section} still has its template placeholder"
                     for section, line in BACKFILL_PLACEHOLDERS.items() if line in body_lines]
    else:
        for section in PLACEHOLDER_SECTIONS.get(fm.get("status"), ("Why",)):
            if PLACEHOLDERS[section] in body_lines:
                warnings.append(f"{section} still has its template placeholder")
    warnings += [f"unknown key: {k}" for k in fm if k not in TOP_KEYS]
    return errors, warnings

def cmd_check(args, root, now):
    exps, errors = load_all(root)
    warnings, seen = [], {}
    for e in exps:
        errs, warns = validate(e, now)
        if e.id in seen:
            errs.append(f"duplicate id {e.id} (also in {seen[e.id]})")
        elif e.id is not None:
            seen[e.id] = e.path.name
        errors += [f"{e.path.name}: {m}" for m in errs]
        warnings += [f"{e.path.name}: {m}" for m in warns]
    for m in errors:
        print(f"error: {m}")
    for m in warnings:
        print(f"warning: {m}")
    if errors:
        print(f"{len(errors)} errors, {len(warnings)} warnings")
        return 1
    print(f"ok: {len(exps)} experiments" + (f", {len(warnings)} warnings" if warnings else ""))


# ----------------------------------------------------------------------- views


def newest_first(exps):
    return sorted(exps, key=lambda e: (e.fm.get("created") or "", e.id or "", e.ref or ""),
                  reverse=True)

def led_to(exps):
    children = {}
    for e in newest_first(exps):
        for ref in parents(e):
            children.setdefault(ref, []).append(e.ref)
    return children

def run_line(name, run):
    parts = [f"{name}:", run["status"]]
    parts += [run["host"] and f"@ {run['host']}", run["slurm"] and f"slurm {run['slurm']}",
              run["checked"] and f"(checked {run['checked']})", run["where"]]
    return " ".join(p for p in parts if p)

def _touches(e, since):
    dates = [e.fm.get("created"), e.fm.get("closed")]
    dates += [run[k] for run in e.runs.values() for k in ("submitted", "checked")]
    return any(d[:10] >= since for d in dates if d)

def cmd_list(args, root, now):
    if args.since and not parse_time(args.since, "%Y-%m-%d"):
        raise LabbookError(f"--since must be a date YYYY-MM-DD, got {args.since!r}")
    exps = load_all_warn(root, args.recurse)
    children = led_to(exps)
    exps = [e for e in newest_first(exps) if (not args.active or e.is_open)
            and (not args.since or _touches(e, args.since))]
    if args.json:
        print(json.dumps([{**e.fm, "informed_by": parents(e),
                           "supersedes": e.fm.get("supersedes") and qualify(e, e.fm["supersedes"]),
                           "led_to": children.get(e.ref, []), "repo": e.repo,
                           "path": str(e.path)} for e in exps], indent=2))
        return
    for e in exps:
        state = "/".join(x for x in (e.status, e.fm.get("verdict")) if x)
        if e.backfilled:
            state = f"{state}, backfilled" if state else "backfilled"
        print(f"{e.ref}  [{state}]  {e.fm.get('title') or ''}")
        for key, value in (("headline", e.fm.get("headline")),
                           ("informed_by", ", ".join(parents(e))),
                           ("led_to", ", ".join(children.get(e.ref, [])))):
            if value:
                print(f"  {key}: {value}")
        for name, run in e.runs.items():
            print(f"  run {run_line(name, run)}")

GRAPH_CLASSES = """\
  classDef planned fill:#eef3ff,stroke:#5b7bd5
  classDef running fill:#fff4d6,stroke:#d59b00
  classDef done fill:#e3f6e3,stroke:#3c9a3c
  classDef abandoned fill:#eeeeee,stroke:#999999,color:#666666
  classDef external fill:#ffffff,stroke:#999999,stroke-dasharray: 5 5"""

def graph(exps):
    exps = newest_first(exps)
    ids, by_ref, nodes, edges = {}, {}, [], []

    def node(key, label, cls):
        # experiments are keyed by path, references by their string
        if key not in ids:
            ids[key] = f"n{len(ids)}"
            label = label.replace('"', "#quot;")
            nodes.append(f'  {ids[key]}["{label}"]' + (f":::{cls}" if cls else ""))
        return ids[key]

    def target(ref):
        return by_ref.get(ref) or node(ref, ref, "external")

    for e in exps:
        status = e.status if e.status in STATUSES else None
        n = node(e.path, f"{e.ref or e.path.stem}<br/>{e.fm.get('title') or ''}", status)
        if e.ref:
            by_ref.setdefault(e.ref, n)
    for e in exps:
        for ref in parents(e):
            edges.append(f"  {target(ref)} --> {ids[e.path]}")
        if e.fm.get("supersedes"):
            old = qualify(e, e.fm["supersedes"])
            edges.append(f"  {ids[e.path]} -. supersedes .-> {target(old)}")
    return "\n".join(["flowchart LR", *nodes, *edges, GRAPH_CLASSES])

def cmd_graph(args, root, now):
    print(graph(load_all_warn(root, args.recurse)))

def _cell(value):
    return (value or "").replace("|", "\\|").replace("\n", " ")

def cmd_index(args, root, now):
    exps = newest_first(load_all_warn(root, args.recurse))
    children = led_to(exps)
    superseded = {qualify(e, e.fm["supersedes"]) for e in exps if e.fm.get("supersedes")}
    lines = ["# Experiments", "",
             "_Generated by `exp.py index`. Do not edit; regenerate it instead._", "",
             "## Active", ""]
    active = [e for e in exps if e.is_open]
    for e in active:
        lines.append(f"- **{e.ref}** ({e.status}): {e.fm.get('title') or ''}")
        lines += [f"  - {run_line(name, run)}" for name, run in e.runs.items()]
    if not active:
        lines.append("_None._")
    lines += ["", "## All experiments", "",
              "| created | id | status | verdict | title | headline | informed_by | led_to |",
              "|---|---|---|---|---|---|---|---|"]
    for e in exps:
        title = _cell(e.fm.get("title"))
        if e.ref in superseded and title:
            title = f"~~{title}~~"
        cells = [_cell(e.fm.get("created")), _cell(e.ref),
                 _cell(" ".join(x for x in (e.status, "(backfilled)" if e.backfilled else "") if x)),
                 _cell(e.fm.get("verdict")), title, _cell(e.fm.get("headline")),
                 _cell(", ".join(parents(e))), _cell(", ".join(children.get(e.ref, [])))]
        lines.append("| " + " | ".join(cells) + " |")
    lines += ["", "## Graph", "", "```mermaid", graph(exps), "```", ""]
    path = root / "INDEX.md"
    with path.open("w", encoding="utf-8", newline="") as f:
        f.write("\n".join(lines))
    print(path)


STORY_FILE = "STORY.md"
STORY_MAX_TEXT = 1500


def section_text(body, section):
    """Text under '## <section>', or '' when missing or still a placeholder."""
    lines = body.split("\n")
    heading = f"## {section}"
    if heading not in lines:
        return ""
    start = lines.index(heading) + 1
    end = next((i for i in range(start, len(lines)) if lines[i].startswith("## ")), len(lines))
    text = "\n".join(lines[start:end]).strip()
    placeholders = (PLACEHOLDERS.get(section), BACKFILL_PLACEHOLDERS.get(section))
    return "" if text in placeholders else text

def load_story(root):
    """Return the front matter of STORY.md (updated, covers, open), or None when there is none."""
    path = root / STORY_FILE
    if not path.is_file():
        return None
    try:
        fm = parse_front_matter(split_doc(path.read_text(encoding="utf-8"))[0])
        for key in ("covers", "open"):
            fm[key] = fm.get(key) or []
            if not isinstance(fm[key], list):
                raise FormatError(f"{key} must be a list")
        if isinstance(fm.get("updated"), (list, dict)):
            raise FormatError("updated must be a date")
    except FormatError as e:
        raise FormatError(f"{STORY_FILE}: {e}") from None
    return fm

def _state(e):
    return "/".join(x for x in (e.status, e.fm.get("verdict")) if x)

def cmd_story(args, root, now):
    story = load_story(root)
    exps = list(reversed(newest_first(load_all_warn(root, args.recurse))))
    children = led_to(exps)
    if story:
        covers, was_open = story["covers"], story["open"]
        refs = {e.ref for e in exps}
        new = [e.ref for e in exps if e.ref not in covers]
        closed = [f"{e.ref} ({_state(e)})" for e in exps
                  if e.ref in was_open and e.ref in covers and not e.is_open]
        removed = [r for r in covers if r not in refs]
        print(f"## Since last story (updated {story.get('updated') or '-'})")
        for label, items in (("new", new), ("closed", closed), ("removed", removed)):
            print(f"{label}: {', '.join(items) or '-'}")
        print()
    print(f"## Experiments, oldest first ({len(exps)})")
    print(f"covers: [{', '.join(e.ref for e in exps)}]")
    print(f"open: [{', '.join(e.ref for e in exps if e.is_open)}]")
    for e in exps:
        print(f"\n### {e.ref}: {e.fm.get('title') or ''}")
        print(f"status: {_state(e) or '-'}" + (", backfilled" if e.backfilled else ""))
        dates = f"created: {e.fm.get('created') or '-'}"
        print(dates + (f", closed: {e.fm['closed']}" if e.fm.get("closed") else ""))
        sup = e.fm.get("supersedes") and qualify(e, e.fm["supersedes"])
        for key, value in (("headline", e.fm.get("headline")), ("decision", e.fm.get("decision")),
                           ("hypothesis", e.fm.get("hypothesis")),
                           ("informed_by", ", ".join(parents(e))),
                           ("led_to", ", ".join(children.get(e.ref, []))), ("supersedes", sup)):
            if value:
                print(f"{key}: {value}")
        conclusion = section_text(e.body, "Conclusion")
        label, text = ("conclusion", conclusion) if conclusion else ("why", section_text(e.body, "Why"))
        if text:
            print(f"{label}:\n{_clip(text, STORY_MAX_TEXT)}")


# ------------------------------------------------------------------------ scan

SCAN_MAX_COMMITS = 300
SCAN_MAX_TEXT = 4000
SCAN_BODY = 600


def _clip(text, limit):
    text = text.strip()
    return text if len(text) <= limit else f"{text[:limit]}\n[truncated, {len(text)} chars]"

def _git(project, *args):
    try:
        return subprocess.run(["git", "-C", str(project), *args], capture_output=True,
                              text=True, check=True).stdout
    except OSError as e:
        raise LabbookError(f"git failed: {e}") from None
    except subprocess.CalledProcessError as e:
        raise LabbookError(f"git {args[0]} failed: {e.stderr.strip()}") from None

def scan_commits(project, limit):
    out = _git(project, "log", f"-n{limit}", "--date=short",
               "--format=%x1e%h%x1f%ad%x1f%an%x1f%s%x1f%b",
               "--", ".", ":(exclude)docs/experiments")
    items = []
    for rec in out.split("\x1e")[1:]:
        sha, date, author, subject, body = rec.split("\x1f", 4)
        items.append((f"commit:{sha}", f"{date} {author}: {subject}", _clip(body, SCAN_BODY)))
    return items

def _scan_path_ok(path):
    *dirs, _ = path.split("/")
    return not (path.startswith("docs/experiments/")
                or any(d.startswith(".") or d == "node_modules" for d in dirs))

def _outline(text):
    out, fenced = [], False
    for n, line in enumerate(text.splitlines(), 1):
        if line.startswith(("```", "~~~")):
            fenced = not fenced
        elif not fenced and re.match(r"#{1,6}\s", line):
            out.append(f"{n}: {line.strip()}")
    return "\n".join(out)

def scan_files(project, limit):
    names = sorted(n for n in _git(project, "ls-files", "-z", "*.md").split("\0")
                   if n and _scan_path_ok(n))
    items = []
    for name in names:
        try:
            text = (Path(project) / name).read_text(encoding="utf-8", errors="replace").strip()
        except OSError:
            continue
        shown = text
        if len(text) > limit:
            shown = (f"{text[:limit]}\n[clipped {limit} of {len(text)} chars; outline below]\n"
                     f"{_outline(text)}")
        items.append((f"file:{name}", f"{len(text)} chars", shown))
    return items

GLAB_PAGE = 100
GLAB_PAGES = 5
SCAN_NOTE_ISSUES = 30
GLAB_INSTALL = "https://gitlab.com/gitlab-org/cli"


class GlabError(LabbookError):
    """kind: missing (glab not installed), auth, notfound or other."""

    def __init__(self, kind, message):
        super().__init__(message)
        self.kind = kind


def glab_api(project, path, host=None):
    """Return the parsed JSON of `glab api [--hostname host] <path>` run inside project."""
    cmd = ["glab", "api"] + (["--hostname", host] if host else []) + [path]
    try:
        r = subprocess.run(cmd, cwd=project, capture_output=True, text=True, timeout=60)
    except FileNotFoundError:
        raise GlabError("missing", "glab is not installed") from None
    except (OSError, subprocess.TimeoutExpired) as e:
        raise GlabError("other", f"glab failed: {e}") from None
    http = re.search(r"HTTP (\d{3})", r.stderr)
    if r.returncode or (http and int(http.group(1)) >= 400):
        text = f"{r.stderr}\n{r.stdout}"
        lines = (r.stderr or r.stdout).strip().splitlines()
        raise GlabError(_glab_kind(text), "glab api failed: " + (
            lines[0] if lines else f"exit {r.returncode}"))
    try:
        data = json.loads(r.stdout)
    except ValueError:
        raise GlabError("other", "glab api returned invalid JSON") from None
    if isinstance(data, dict) and len(data) == 1 and next(iter(data)) in ("message", "error"):
        text = str(next(iter(data.values())))
        raise GlabError(_glab_kind(text), f"glab api failed: {text}")
    return data

def _glab_kind(text):
    if re.search(r"\b404\b", text):
        return "notfound"
    if re.search(r"\b40[13]\b|no token|not logged|log in|authenticat|invalid_token", text, re.I):
        return "auth"
    return "other"

def parse_remote(url):
    """Return (host, project path) from an ssh or https git remote URL."""
    url = url.strip()
    if "://" in url:
        u = urlparse(url)
        host = u.hostname and (f"{u.hostname}:{u.port}" if u.port and u.scheme.startswith("http")
                               else u.hostname)
        path = u.path
    else:
        m = re.fullmatch(r"(?:[^@/]+@)?([^:/]+):(.+)", url)
        host, path = (m.group(1), m.group(2)) if m else (None, "")
    path = re.sub(r"\.git$", "", path.strip("/"))
    if not host or "/" not in path:
        raise LabbookError(f"cannot read a GitLab host and project from remote {url!r}")
    return host, path

def parse_gitlab_url(url):
    """Return (host, project path, kind, detail) for an issue, work item, wiki or project URL."""
    u = urlparse(url.strip())
    if u.scheme not in ("http", "https") or not u.netloc:
        raise LabbookError(f"--from needs an http(s) URL, got {url!r}")
    project, _, rest = u.path.strip("/").partition("/-/")
    parts = rest.split("/", 1)
    if parts[0] in ("issues", "work_items") and len(parts) > 1 and parts[1].isdigit():
        return u.netloc, project, "issue", parts[1]
    if parts[0] == "wikis" and len(parts) > 1 and parts[1]:
        return u.netloc, project, "wiki", unquote(parts[1])
    return u.netloc, project, "project", ""

def _enc(path):
    return quote(path, safe="")

def glab_project(project, host, path):
    """Return the project path the API accepts; a leading path prefix such as
    /gitlab (from a URL or an https remote) is dropped when the API says 404."""
    candidates = [path] + ([path.split("/", 1)[1]] if path.count("/") >= 2 else [])
    for cand in candidates:
        try:
            glab_api(project, f"projects/{_enc(cand)}", host)
            return cand
        except GlabError as e:
            if e.kind != "notfound":
                raise
    raise GlabError("notfound", f"project {path} not found on {host}")

def _issue_item(project, host, proj, issue, limit, prefix, notes):
    labels = ", ".join(issue.get("labels") or []) or "-"
    meta = (f"{issue['state']} | created {issue['created_at'][:10]} | "
            f"closed {(issue.get('closed_at') or '-')[:10]} | labels: {labels} | {issue['title']}")
    text = _clip(issue.get("description") or "", limit)
    comments = 0
    if notes:
        data = glab_api(project, f"projects/{_enc(proj)}/issues/{issue['iid']}/notes"
                                 f"?sort=asc&per_page={GLAB_PAGE}", host)
        if not isinstance(data, list):
            raise GlabError("other", "glab api returned unexpected data")
        user = [n for n in data if not n.get("system")]
        comments = len(user)
        lines = [f"comment {n} ({c.get('created_at', '')[:10]}, "
                 f"{(c.get('author') or {}).get('username', '?')}): "
                 f"{_clip(c.get('body') or '', SCAN_BODY)}" for n, c in enumerate(user, 1)]
        if lines:
            text += "\n" + _clip("\n".join(lines), limit)
    return (f"issue:{prefix}{issue['iid']}", meta, text.strip()), comments

def scan_issues(project, host, proj, limit, prefix=""):
    """Return (items, number of issues whose comments were fetched)."""
    issues = []
    for page in range(1, GLAB_PAGES + 1):
        data = glab_api(project, f"projects/{_enc(proj)}/issues?state=all&order_by=created_at"
                                 f"&sort=asc&per_page={GLAB_PAGE}&page={page}", host)
        if not isinstance(data, list):
            raise GlabError("other", "glab api returned unexpected data")
        issues += data
        if len(data) < GLAB_PAGE:
            break
    items, fetched = [], 0
    for i in issues:
        wants = i.get("user_notes_count", 1) > 0 and fetched < SCAN_NOTE_ISSUES
        item, n = _issue_item(project, host, proj, i, limit, prefix, wants)
        fetched += wants
        items.append(item)
    return items, fetched

def scan_wiki(project, host, proj, limit, prefix=""):
    pages = glab_api(project, f"projects/{_enc(proj)}/wikis?with_content=1", host)
    if not isinstance(pages, list):
        raise GlabError("other", "glab api returned unexpected data")
    return [(f"wiki:{prefix}{p['slug']}", p["title"], _clip(p.get("content") or "", limit))
            for p in pages]

UNEXPECTED = (KeyError, TypeError, AttributeError, ValueError)

def _unavailable(e, host, what):
    if isinstance(e, UNEXPECTED):
        return "glab api returned unexpected data"
    if not isinstance(e, GlabError):
        return str(e)
    login = f"glab auth login --hostname {host}"
    return {"missing": f"glab is not installed. Install it from {GLAB_INSTALL}, then run: {login}",
            "auth": f"not logged in to {host}. Run: {login}",
            "notfound": f"{what} not found on {host}, or your account cannot see it. "
                        "Check the URL, or pass --gitlab-host HOST"}.get(
        e.kind, f"{e}. Check: glab auth status --hostname {host}")

def _keep(items):
    kept = [i for i in items if SOURCE_RE.fullmatch(i[0])]
    return kept, len(items) - len(kept)

def _skipped(n):
    return f", {n} skipped (name has characters labbook cannot record; rename it)" if n else ""

def _scan_gitlab(project, args, status, blocks):
    try:
        remote = _git(project, "remote", "get-url", "origin")
    except LabbookError:
        msg = ("this repo has no 'origin' remote. Run: git remote add origin <url>, "
               "or pass --from <issue or wiki URL>")
        status += [f"GitLab issues: unavailable - {msg}", f"GitLab wiki: unavailable - {msg}"]
        return None
    try:
        host, path = parse_remote(remote)
    except LabbookError as e:
        status += [f"GitLab issues: unavailable - {e}", f"GitLab wiki: unavailable - {e}"]
        return None
    host = args.gitlab_host or host
    try:
        proj = glab_project(project, host, path)
    except LabbookError as e:
        msg = _unavailable(e, host, f"project {path}")
        status += [f"GitLab issues: unavailable - {msg}", f"GitLab wiki: unavailable - {msg}"]
        return None
    where = f"on {host} (project {proj}"
    try:
        items, fetched = scan_issues(project, host, proj, args.max_file)
        kept, skipped = _keep(items)
        status.append(f"GitLab issues: {len(kept)} found {where}"
                      + (f", {fetched} with comments read" if fetched else "") + ")"
                      + _skipped(skipped))
        blocks.append(("issues", kept))
    except (LabbookError, *UNEXPECTED) as e:
        status.append(f"GitLab issues: unavailable - {_unavailable(e, host, 'issues')}")
    try:
        kept, skipped = _keep(scan_wiki(project, host, proj, args.max_file))
        status.append(f"GitLab wiki: {len(kept)} pages found {where})" + _skipped(skipped))
        blocks.append(("wiki", kept))
    except (LabbookError, *UNEXPECTED) as e:
        if isinstance(e, GlabError) and e.kind == "notfound":
            status.append(f"GitLab wiki: 0 pages found {where}; wiki not enabled)")
        else:
            status.append(f"GitLab wiki: unavailable - {_unavailable(e, host, 'wiki')}")
    return host, proj

def _scan_external(project, args, home, status, blocks):
    items = []
    for url in args.from_url:
        host, path, kind, detail = parse_gitlab_url(url)
        label = f"External {url}"
        try:
            proj = glab_project(project, host, path)
            prefix = "" if home == (host, proj) else f"{proj}!"
            if kind == "issue":
                issue = glab_api(project, f"projects/{_enc(proj)}/issues/{detail}", host)
                item, n = _issue_item(project, host, proj, issue, args.max_file, prefix, True)
                items.append(item)
                status.append(f"{label}: read issue {proj}#{detail} ({n} comments)")
            elif kind == "wiki":
                page = glab_api(project, f"projects/{_enc(proj)}/wikis/{_enc(detail)}", host)
                items.append((f"wiki:{prefix}{page['slug']}", page["title"],
                              _clip(page.get("content") or "", args.max_file)))
                status.append(f"{label}: read wiki page {page['slug']} of {proj}")
            else:
                found, _ = scan_issues(project, host, proj, args.max_file, prefix)
                pages = scan_wiki(project, host, proj, args.max_file, prefix)
                items += found + pages
                status.append(f"{label}: read {len(found)} issues and {len(pages)} wiki pages "
                              f"of {proj}")
        except (LabbookError, *UNEXPECTED) as e:
            status.append(f"{label}: unavailable - {_unavailable(e, host, 'it')}")
    if items:
        blocks.append(("external", _keep(items)[0]))

def _render(blocks):
    out = []
    for name, items in blocks:
        out.append(f"## {name} ({len(items)})")
        for ref, meta, text in items:
            out.append(f"=== {ref} ===\n{meta}" + (f"\n{text}" if text else ""))
        out.append("")
    return "\n".join(out)

def cmd_scan(args, root, now):
    project = project_dir(root)
    status, blocks = [], []
    try:
        items = scan_commits(project, args.max_commits)
        status.append(f"Git commits: {len(items)} found")
        blocks.append(("commits", items))
    except LabbookError:
        status.append("Git commits: unavailable - this repo has no commits yet. "
                      "Commit your work, then run scan again")
    try:
        items = scan_files(project, args.max_file)
        kept, skipped = _keep(items)
        clipped = sum("outline below" in i[2] for i in kept)
        status.append(f"Markdown files: {len(kept)} found"
                      + (f", {clipped} clipped to --max-file with a heading outline" if clipped else "")
                      + _skipped(skipped))
        blocks.append(("files", kept))
    except LabbookError as e:
        status.append(f"Markdown files: unavailable - {e}")
    home = _scan_gitlab(project, args, status, blocks)
    _scan_external(project, args, home, status, blocks)
    print("Sources status\n" + "\n".join(f"- {s}" for s in status) + "\n")
    digest = _render(blocks)
    if args.out:
        Path(args.out).write_text(digest, encoding="utf-8")
        print(f"digest written to {args.out}")
    else:
        print(digest)



# ------------------------------------------------------------------------- cli


def build_parser():
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--root", type=Path, help="experiments directory "
                        "(default: <git toplevel>/docs/experiments)")
    recurse = argparse.ArgumentParser(add_help=False)
    recurse.add_argument("--recurse", action="store_true", help="include git submodules")
    parser = argparse.ArgumentParser(prog="exp.py", description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("init", parents=[common], help="create docs/experiments and the AGENTS.md block")
    p.set_defaults(func=cmd_init)

    p = sub.add_parser("new", parents=[common], help="open a new experiment")
    p.add_argument("slug")
    p.add_argument("--title", required=True)
    p.add_argument("--hypothesis")
    p.add_argument("--confirm", help="criterion that confirms the hypothesis")
    p.add_argument("--refute", help="criterion that refutes the hypothesis")
    p.add_argument("--decision")
    p.add_argument("--author")
    p.add_argument("--informed-by", nargs="+", action="extend", default=[], metavar="ID")
    p.add_argument("--backfilled", action="store_true",
                   help="record an experiment reconstructed from repo history")
    p.add_argument("--status", help="with --backfilled")
    p.add_argument("--verdict", help="with --backfilled")
    p.add_argument("--headline", help="with --backfilled")
    p.add_argument("--code", metavar="REPO@COMMIT", help="with --backfilled")
    p.add_argument("--date", metavar="YYYY-MM-DD",
                   help="with --backfilled: when the experiment ran (id prefix and created)")
    p.add_argument("--source", action="append", metavar="REF",
                   help=f"with --backfilled: {SOURCE_FORMS}; repeatable")
    for section in SECTIONS:
        p.add_argument(f"--{section}", help=f"with --backfilled: text of the {section.capitalize()} section")
    p.set_defaults(func=cmd_new)

    run = sub.add_parser("run", help="record or update a run").add_subparsers(
        dest="run_cmd", required=True)
    for name, func in (("add", cmd_run_add), ("set", cmd_run_set)):
        p = run.add_parser(name, parents=[common])
        p.add_argument("id")
        p.add_argument("name")
        p.add_argument("--host")
        p.add_argument("--slurm", help="SLURM job id (for array jobs, the parent id)")
        p.add_argument("--where", help="output directory")
        p.add_argument("--note")
        if name == "add":
            p.add_argument("--status", default="queued")
        else:
            p.add_argument("--status", required=True)
        p.set_defaults(func=func)

    p = sub.add_parser("source", help="edit sources of a backfilled experiment").add_subparsers(
        dest="source_cmd", required=True).add_parser("add", parents=[common], help="add source refs")
    p.add_argument("id")
    p.add_argument("refs", nargs="+", metavar="REF")
    p.set_defaults(func=cmd_source_add)

    p = sub.add_parser("section", help="edit the body").add_subparsers(
        dest="section_cmd", required=True).add_parser("set", parents=[common],
                                                      help="replace the text of one section")
    p.add_argument("id")
    p.add_argument("section", choices=SECTIONS)
    p.add_argument("--text", required=True)
    p.set_defaults(func=cmd_section_set)

    p = sub.add_parser("set", parents=[common], help="set top-level fields")
    p.add_argument("id")
    p.add_argument("pairs", nargs="+", metavar="key=value")
    p.set_defaults(func=cmd_set)

    p = sub.add_parser("jobs", parents=[common], help="print active SLURM job ids per host")
    p.set_defaults(func=cmd_jobs)

    p = sub.add_parser("sacct", parents=[common],
                       help="update runs from `sacct -n -P -o JobID,State` on stdin")
    p.add_argument("--host", required=True,
                   help="cluster the sacct output came from (SLURM ids are per cluster)")
    p.set_defaults(func=cmd_sacct)

    p = sub.add_parser("check", parents=[common], help="validate all experiment files")
    p.set_defaults(func=cmd_check)

    p = sub.add_parser("list", parents=[common, recurse], help="print experiments, newest first")
    p.add_argument("--active", action="store_true", help="planned and running only")
    p.add_argument("--since", metavar="YYYY-MM-DD",
                   help="created, closed or with run activity on or after this date")
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_list)

    p = sub.add_parser("scan", parents=[common], help="print a digest of commits, markdown "
                       "files, GitLab issues and wiki pages to backfill experiments from")
    p.add_argument("--max-commits", type=int, default=SCAN_MAX_COMMITS)
    p.add_argument("--max-file", type=int, default=SCAN_MAX_TEXT,
                   help="characters kept per file, issue or wiki page")
    p.add_argument("--gitlab-host", metavar="HOST",
                   help="GitLab host (default: taken from the origin remote)")
    p.add_argument("--from", dest="from_url", action="append", default=[], metavar="URL",
                   help="extra issue, work item, wiki page or project URL, on any project; repeatable")
    p.add_argument("--out", metavar="FILE", help="write the digest to FILE; print only the status")
    p.set_defaults(func=cmd_scan)

    p = sub.add_parser("story", parents=[common, recurse], help="print a digest of all "
                       "experiments, oldest first, and what changed since STORY.md was written")
    p.set_defaults(func=cmd_story)

    for name, func, help_ in (("index", cmd_index, "write INDEX.md"),
                              ("graph", cmd_graph, "print a Mermaid graph of informed_by")):
        p = sub.add_parser(name, parents=[common, recurse], help=help_)
        p.set_defaults(func=func)
    return parser


def main(argv=None, now=None):
    now = now or datetime.now().replace(second=0, microsecond=0)
    args = build_parser().parse_args(argv)
    try:
        root = find_root(args.root)
        if args.func is not cmd_init and not root.is_dir():
            raise LabbookError(f"This repo has no lab notebook yet ({root} is missing). "
                               "Run: exp.py init")
        return args.func(args, root, now) or 0
    except (FormatError, LabbookError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
