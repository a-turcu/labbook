#!/usr/bin/env python3
"""Copy src/exp.py into skills/<name>/scripts/exp.py for every skill."""
import shutil
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
SRC = REPO / "src" / "exp.py"


def main():
    if not SRC.read_bytes().startswith(b"#!/usr/bin/env python3\n"):
        sys.exit(f"{SRC} must start with '#!/usr/bin/env python3'")
    SRC.chmod(0o755)
    skills = sorted(p for p in (REPO / "skills").iterdir() if (p / "SKILL.md").is_file())
    for skill in skills:
        dest = skill / "scripts" / "exp.py"
        dest.parent.mkdir(exist_ok=True)
        shutil.copyfile(SRC, dest)
        dest.chmod(0o755)
        print(f"synced {dest.relative_to(REPO)}")


if __name__ == "__main__":
    main()
