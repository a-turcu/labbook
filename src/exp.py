#!/usr/bin/env python3
"""labbook: a lab notebook of experiments kept in docs/experiments/.

One markdown file per experiment with front matter in a restricted YAML
subset. Standard library only (Python 3.10+). The copies in
skills/*/scripts/exp.py are generated from src/exp.py by scripts/sync.py.
"""
import argparse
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


def build_parser():
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--root", type=Path, help="experiments directory "
                        "(default: <git toplevel>/docs/experiments)")
    parser = argparse.ArgumentParser(prog="exp.py", description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="cmd", required=True)  # noqa: F841 (commands added below)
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
