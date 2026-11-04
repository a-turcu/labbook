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


ID = "2026-11-04-x"


class ExperimentCase(LabbookCase):
    def setUp(self):
        super().setUp()
        self.cli("init")
        self.cli("new", "x", *NEW)

    def load(self, exp_id=ID):
        return exp.load_experiment(self.root, exp_id)

    def text(self, exp_id=ID):
        return (self.root / f"{exp_id}.md").read_text()

    def ok(self, *args, stdin=""):
        code, out, err = self.cli(*args, stdin=stdin)
        self.assertEqual(code, 0, err)
        return out, err

    def fails(self, *args, contains=""):
        before = self.text()
        code, _, err = self.cli(*args)
        self.assertEqual(code, 1, err)
        self.assertIn(contains, err)
        self.assertEqual(self.text(), before)


class RunTest(ExperimentCase):
    def test_add(self):
        self.ok("run", "add", ID, "r1", "--host", "snellius", "--slurm", "123",
                "--where", "/scratch/x")
        e = self.load()
        self.assertEqual(e.status, "running")
        self.assertEqual(e.runs["r1"], {
            "host": "snellius", "slurm": "123", "where": "/scratch/x", "status": "queued",
            "submitted": "2026-11-04T09:30", "checked": "2026-11-04T09:30", "note": None})

    def test_add_local_with_status_and_note(self):
        self.ok("run", "add", ID, "local.1", "--where", "out/", "--status", "running",
                "--note", "smoke test")
        r = self.load().runs["local.1"]
        self.assertEqual((r["host"], r["slurm"], r["status"], r["note"]),
                         (None, None, "running", "smoke test"))

    def test_add_errors(self):
        self.ok("run", "add", ID, "r1")
        self.fails("run", "add", ID, "r1", contains="r1")
        self.fails("run", "add", ID, "r2", "--status", "bogus", contains="bogus")
        self.fails("run", "add", ID, "bad name", contains="run name")
        code, _, err = self.cli("run", "add", "2026-01-01-nope", "r1")
        self.assertEqual(code, 1)
        self.assertIn("unknown experiment", err)
        for status in ("done", "abandoned"):
            e = self.load()
            e.fm["status"] = status
            e.save()
            self.fails("run", "add", ID, "r9", contains=status)

    def test_set(self):
        self.ok("run", "add", ID, "r1", "--host", "snellius", "--slurm", "123")
        self.ok("run", "set", ID, "r1", "--status", "completed", "--note", "ok",
                "--slurm", "124", "--where", "/w")
        r = self.load().runs["r1"]
        self.assertEqual((r["status"], r["note"], r["slurm"], r["where"], r["host"]),
                         ("completed", "ok", "124", "/w", "snellius"))
        self.assertEqual(r["checked"], "2026-11-04T09:30")

    def test_set_errors(self):
        self.ok("run", "add", ID, "r1")
        self.fails("run", "set", ID, "r2", "--status", "completed", contains="r2")
        self.fails("run", "set", ID, "r1", "--status", "bogus", contains="bogus")
        code, _, _ = self.cli("run", "set", ID, "r1")
        self.assertNotEqual(code, 0)


class SetTest(ExperimentCase):
    def test_values(self):
        self.ok("set", ID, "verdict=confirmed", "headline=x: y", "code=repo@abc")
        e = self.load()
        self.assertEqual((e.fm["verdict"], e.fm["headline"], e.fm["code"]),
                         ("confirmed", "x: y", "repo@abc"))
        self.ok("set", ID, "decision=team call")
        self.ok("set", ID, "decision=")
        self.assertIsNone(self.load().fm["decision"])

    def test_errors(self):
        for key in ("id", "created", "runs", "criteria"):
            self.fails("set", ID, f"{key}=x", contains=key)
        self.fails("set", ID, "status=bogus", contains="bogus")
        self.fails("set", ID, "verdict=maybe", contains="maybe")
        self.fails("set", ID, "closed=04-11-2026", contains="closed")
        self.fails("set", ID, "closed=2026-13-01", contains="closed")
        self.fails("set", ID, "verdict", contains="=")
        self.fails("set", ID, "supersedes=2026-01-01-nope", contains="2026-01-01-nope")
        self.fails("set", ID, "supersedes=not a ref", contains="not a ref")

    def test_supersedes(self):
        self.cli("new", "old", *NEW)
        self.ok("set", ID, "supersedes=2026-11-04-old")
        self.ok("set", ID, "supersedes=other:2026-01-01-y")
        self.assertEqual(self.load().fm["supersedes"], "other:2026-01-01-y")

    def test_done_requires_close_fields(self):
        self.fails("set", ID, "status=done", contains="headline")
        self.fails("set", ID, "status=done", "verdict=refuted", "closed=2026-11-04",
                   contains="headline")
        self.ok("set", ID, "status=done", "verdict=refuted", "closed=2026-11-04",
                "headline=slower")
        e = self.load()
        self.assertEqual((e.status, e.fm["verdict"], e.fm["closed"], e.fm["headline"]),
                         ("done", "refuted", "2026-11-04", "slower"))


class JobsTest(ExperimentCase):
    def setUp(self):
        super().setUp()
        self.cli("new", "y", *NEW)
        self.cli("new", "z", *NEW)
        Y, Z = "2026-11-04-y", "2026-11-04-z"
        self.ok("run", "add", ID, "r1", "--host", "snellius", "--slurm", "123")
        self.ok("run", "add", ID, "r2", "--host", "snellius", "--slurm", "124",
                "--status", "running")
        self.ok("run", "add", ID, "local", "--where", "out/")
        self.ok("run", "add", ID, "old", "--host", "snellius", "--slurm", "99",
                "--status", "completed")
        self.ok("run", "add", Y, "r1", "--host", "lumi", "--slurm", "555")
        self.ok("run", "add", Y, "r2", "--host", "snellius", "--slurm", "125",
                "--status", "running")
        self.ok("run", "add", Z, "r1", "--host", "snellius", "--slurm", "126",
                "--status", "running")
        self.ok("set", Z, "status=abandoned")

    def test_jobs(self):
        out, _ = self.ok("jobs")
        self.assertEqual(out, "lumi 555\nsnellius 123,124,125\n")

    def test_jobs_skips_unparsable(self):
        (self.root / "2026-11-04-broken.md").write_text("no front matter\n")
        code, out, err = self.cli("jobs")
        self.assertEqual(code, 0)
        self.assertEqual(out, "lumi 555\nsnellius 123,124,125\n")
        self.assertIn("2026-11-04-broken.md", err)

    def test_sacct(self):
        out, err = self.ok("sacct", "--host", "snellius",
                           stdin="123|COMPLETED\n124|CANCELLED by 991\n\n125|RUNNING\n"
                                 "99|FAILED\n126|COMPLETED\n555|COMPLETED\n777|BOGUS\n")
        self.assertEqual(out, f"{ID} r1: queued -> completed\n"
                              f"{ID} r2: running -> cancelled\n"
                              "3 runs checked, 2 changed\n")
        self.assertIn("unknown SLURM state", err)
        self.assertIn("BOGUS", err)
        runs = self.load().runs
        self.assertEqual(runs["old"]["status"], "completed")
        self.assertEqual(self.load("2026-11-04-y").runs["r1"]["status"], "queued")
        self.assertEqual(self.load("2026-11-04-z").runs["r1"]["status"], "running")
        self.assertEqual(self.load("2026-11-04-y").runs["r2"]["status"], "running")

    def test_sacct_bumps_checked(self):
        e = self.load()
        e.runs["r2"]["checked"] = "2026-11-01T00:00"
        e.save()
        self.ok("sacct", stdin="124|RUNNING\n")
        self.assertEqual(self.load().runs["r2"]["checked"], "2026-11-04T09:30")

    def test_sacct_without_host_matches_all(self):
        out, _ = self.ok("sacct", stdin="555|PENDING\n125|TIMEOUT\n")
        self.assertIn("2026-11-04-y r2: running -> timeout\n", out)
        self.assertTrue(out.endswith("2 runs checked, 1 changed\n"))

    def test_state_mapping(self):
        cases = {"PENDING": "queued", "REQUEUED": "queued", "RUNNING": "running",
                 "CONFIGURING": "running", "COMPLETING": "running", "SUSPENDED": "running",
                 "COMPLETED": "completed", "FAILED": "failed", "NODE_FAIL": "failed",
                 "OUT_OF_MEMORY": "failed", "BOOT_FAIL": "failed",
                 "CANCELLED": "cancelled", "CANCELLED+": "cancelled",
                 "CANCELLED by 12": "cancelled", "PREEMPTED": "cancelled",
                 "TIMEOUT": "timeout", "DEADLINE": "timeout"}
        for state, expected in cases.items():
            with self.subTest(state=state):
                self.assertEqual(exp.parse_sacct([f"7|{state}"]), {"7": expected})

    def test_array_aggregation(self):
        agg = exp.parse_sacct
        self.assertEqual(agg(["8_1|COMPLETED", "8_2|RUNNING", "8_[3-4]|PENDING"]),
                         {"8": "running"})
        self.assertEqual(agg(["8_1|COMPLETED", "8_[3-4]|PENDING"]), {"8": "queued"})
        self.assertEqual(agg(["8_1|COMPLETED", "8_2|COMPLETED"]), {"8": "completed"})
        self.assertEqual(agg(["8_1|COMPLETED", "8_2|TIMEOUT", "8_3|FAILED"]),
                         {"8": "timeout"})
        self.assertEqual(agg(["123_4|FAILED"]), {"123": "failed"})
