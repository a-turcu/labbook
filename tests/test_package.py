import os
import re
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
SKILLS = REPO / "skills"


def skill_dirs():
    return sorted(p for p in SKILLS.iterdir() if p.is_dir())


def front_matter(path):
    m = re.match(r"---\n(.*?)\n---\n", path.read_text(encoding="utf-8"), re.S)
    if not m:
        return {}
    return dict(line.split(": ", 1) for line in m.group(1).splitlines() if ": " in line)


class PackageTest(unittest.TestCase):
    def test_expected_skills(self):
        names = [p.name for p in skill_dirs()]
        self.assertEqual(names, ["labbook-backfill", "labbook-close", "labbook-open",
                                 "labbook-recall", "labbook-story"])

    def test_copies_identical(self):
        src = (REPO / "src" / "exp.py").read_bytes()
        for skill in skill_dirs():
            with self.subTest(skill=skill.name):
                copy = skill / "scripts" / "exp.py"
                self.assertTrue(copy.is_file() and copy.read_bytes() == src,
                                f"{copy} differs from src/exp.py; run python3 scripts/sync.py")
                self.assertTrue(os.access(copy, os.X_OK), f"{copy} is not executable")

    def test_skill_front_matter(self):
        for skill in skill_dirs():
            with self.subTest(skill=skill.name):
                fm = front_matter(skill / "SKILL.md")
                self.assertEqual(fm.get("name"), skill.name)
                self.assertIn("lab notebook", fm.get("description", ""))
                self.assertNotIn("disable-model-invocation", fm)


if __name__ == "__main__":
    unittest.main()
