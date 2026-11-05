import re
import shutil
import subprocess
from unittest import mock

from tests.helpers import NOW, LabbookCase, exp


class SchemaTest(LabbookCase):
    def test_round_trip_and_order(self):
        fm = {"id": "2026-01-02-x", "headline": "h", "sources": ["commit:abc1234", "file:docs/a.md"],
              "backfilled": "2026-11-05"}
        text = exp.dump_front_matter(fm)
        self.assertEqual(text.splitlines(), [
            "id: 2026-01-02-x", "headline: h", "backfilled: 2026-11-05",
            "sources: [commit:abc1234, file:docs/a.md]"])
        self.assertEqual(exp.parse_front_matter(text), fm)

    def test_sources_must_be_a_list(self):
        self.root.mkdir(parents=True)
        path = self.root / "2026-01-02-x.md"
        path.write_text("---\nid: 2026-01-02-x\nsources: commit:abc1234\n---\n")
        with self.assertRaisesRegex(exp.FormatError, "sources must be a list"):
            exp.Experiment.load(path)
        path.write_text("---\nid: 2026-01-02-x\nbackfilled: 2026-11-05\nsources: [file:a.md]\n---\n")
        e = exp.Experiment.load(path)
        self.assertTrue(e.backfilled)
        self.assertEqual(e.sources, ["file:a.md"])
        path.write_text("---\nid: 2026-01-02-x\n---\n")
        e = exp.Experiment.load(path)
        self.assertFalse(e.backfilled)
        self.assertEqual(e.sources, [])
