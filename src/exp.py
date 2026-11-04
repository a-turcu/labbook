#!/usr/bin/env python3
"""labbook: a lab notebook of experiments kept in docs/experiments/.

One markdown file per experiment with front matter in a restricted YAML
subset. Standard library only (Python 3.10+). The copies in
skills/*/scripts/exp.py are generated from src/exp.py by scripts/sync.py.
"""
import argparse
import json
import re
import sys
from datetime import datetime
from pathlib import Path

STATUSES = ("planned", "running", "done", "abandoned")
VERDICTS = ("confirmed", "refuted", "inconclusive")
RUN_STATUSES = ("queued", "running", "completed", "failed", "cancelled", "timeout")
ACTIVE_RUN = ("queued", "running")
TOP_KEYS = ("id", "title", "status", "verdict", "created", "closed", "author",
            "decision", "hypothesis", "criteria", "informed_by", "supersedes",
            "code", "headline", "runs")
CRITERIA_KEYS = ("confirm", "refute")
RUN_KEYS = ("host", "slurm", "where", "status", "submitted", "checked", "note")
SETTABLE = ("title", "status", "verdict", "closed", "author", "decision",
            "hypothesis", "supersedes", "code", "headline")
TIME_FMT = "%Y-%m-%dT%H:%M"
STALE_RUN_DAYS = 3
STALE_PLANNED_DAYS = 14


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


def build_parser():
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--root", type=Path, help="experiments directory "
                        "(default: <git toplevel>/docs/experiments)")
    parser = argparse.ArgumentParser(prog="exp.py", description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="cmd", required=True)  # noqa: F841 (commands come later)
    return parser


def main(argv=None, now=None):
    now = now or datetime.now().replace(second=0, microsecond=0)
    args = build_parser().parse_args(argv)
    try:
        return args.func(args, now) or 0
    except (FormatError, LabbookError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
