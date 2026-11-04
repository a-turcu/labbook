from tests.helpers import LabbookCase, exp


class InitTest(LabbookCase):
    def agents(self):
        return (self.project / "AGENTS.md").read_text()

    def test_creates_layout(self):
        code, out, _ = self.cli("init")
        self.assertEqual(code, 0)
        self.assertTrue((self.root / "README.md").exists())
        self.assertIn("INDEX.md", (self.root / ".gitignore").read_text().splitlines())
        self.assertIn("<!-- labbook:start -->", self.agents())
        self.assertIn("## Lab notebook (labbook)", self.agents())
        self.assertTrue(out)

    def test_idempotent(self):
        self.cli("init")
        self.cli("init")
        self.assertEqual(self.agents().count("<!-- labbook:start -->"), 1)
        self.assertEqual(self.agents().count("<!-- labbook:end -->"), 1)

    def test_preserves_and_replaces(self):
        (self.project / "AGENTS.md").write_text(
            "# Rules\n\nbefore\n<!-- labbook:start -->\nold stuff\n<!-- labbook:end -->\nafter\n")
        self.cli("init")
        text = self.agents()
        self.assertTrue(text.startswith("# Rules\n\nbefore\n<!-- labbook:start -->"))
        self.assertTrue(text.endswith("<!-- labbook:end -->\nafter\n"))
        self.assertNotIn("old stuff", text)
        self.assertIn("labbook-open", text)

    def test_appends_to_existing(self):
        (self.project / "AGENTS.md").write_text("# Rules\nkeep me\n")
        self.cli("init")
        self.assertTrue(self.agents().startswith("# Rules\nkeep me\n\n<!-- labbook:start -->"))

    def test_keeps_existing_files(self):
        self.root.mkdir(parents=True)
        (self.root / "README.md").write_text("mine\n")
        (self.root / ".gitignore").write_text("*.tmp\n")
        self.cli("init")
        self.assertEqual((self.root / "README.md").read_text(), "mine\n")
        self.assertEqual((self.root / ".gitignore").read_text(), "*.tmp\nINDEX.md\n")


NEW = ("--title", "T", "--hypothesis", "H", "--confirm", "C", "--refute", "R",
       "--author", "a")


class NewTest(LabbookCase):
    def setUp(self):
        super().setUp()
        self.cli("init")

    def test_creates_file(self):
        code, out, err = self.cli("new", "max-seqs", *NEW)
        self.assertEqual(code, 0, err)
        path = self.root / "2026-11-04-max-seqs.md"
        self.assertEqual(out.strip(), str(path))
        e = exp.Experiment.load(path)
        self.assertEqual(e.id, "2026-11-04-max-seqs")
        self.assertEqual(e.status, "planned")
        self.assertEqual(e.fm["created"], "2026-11-04")
        self.assertEqual(e.fm["author"], "a")
        self.assertEqual(e.fm["criteria"], {"confirm": "C", "refute": "R"})
        self.assertEqual(e.fm["informed_by"], [])
        self.assertEqual(e.runs, {})
        self.assertEqual(list(e.fm), list(exp.TOP_KEYS))
        sections = [line for line in e.body.splitlines() if line.startswith("## ")]
        self.assertEqual(sections, ["## Why", "## Setup", "## Results", "## Conclusion"])

    def test_suffix_on_collision(self):
        self.cli("new", "max-seqs", *NEW)
        code, out, _ = self.cli("new", "max-seqs", *NEW)
        self.assertEqual(code, 0)
        self.assertTrue(out.strip().endswith("2026-11-04-max-seqs-2.md"))
        self.assertEqual(exp.load_experiment(self.root, "2026-11-04-max-seqs-2").id,
                         "2026-11-04-max-seqs-2")

    def test_bad_slug(self):
        code, _, err = self.cli("new", "Bad_Slug", *NEW)
        self.assertEqual(code, 1)
        self.assertIn("slug", err)

    def test_missing_root(self):
        self.root = self.project / "nowhere"
        code, _, err = self.cli("new", "x", *NEW)
        self.assertEqual(code, 1)
        self.assertIn("init", err)

    def test_informed_by(self):
        self.cli("new", "first", *NEW)
        code, _, err = self.cli("new", "unknown", *NEW, "--informed-by", "2026-01-01-nope")
        self.assertEqual(code, 1)
        self.assertIn("2026-01-01-nope", err)
        code, _, err = self.cli("new", "bad", *NEW, "--informed-by", "not an id")
        self.assertEqual(code, 1)
        code, _, err = self.cli("new", "second", *NEW, "--informed-by",
                                "2026-11-04-first", "other:2026-01-01-x",
                                "--informed-by", "repo2:2026-02-02-y")
        self.assertEqual(code, 0, err)
        e = exp.load_experiment(self.root, "2026-11-04-second")
        self.assertEqual(e.fm["informed_by"],
                         ["2026-11-04-first", "other:2026-01-01-x", "repo2:2026-02-02-y"])

    def test_decision(self):
        self.cli("new", "d", *NEW, "--decision", "team agreed: go")
        e = exp.load_experiment(self.root, "2026-11-04-d")
        self.assertEqual(e.fm["decision"], "team agreed: go")
