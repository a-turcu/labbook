import os
import subprocess
from unittest import mock

from tests.helpers import NOW, LabbookCase, exp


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

    def test_imports_agents_into_claude_and_gemini(self):
        (self.project / "CLAUDE.md").write_text("# Claude\n")
        (self.project / "GEMINI.md").write_text("# Gemini")
        _, out, _ = self.cli("init")
        self.assertEqual((self.project / "CLAUDE.md").read_text(), "# Claude\n\n@AGENTS.md\n")
        self.assertEqual((self.project / "GEMINI.md").read_text(), "# Gemini\n\n@AGENTS.md\n")
        self.assertIn("CLAUDE.md", out)
        self.cli("init")
        self.assertEqual((self.project / "CLAUDE.md").read_text().count("@AGENTS.md"), 1)

    def test_does_not_create_claude_or_gemini(self):
        self.cli("init")
        self.assertFalse((self.project / "CLAUDE.md").exists())
        self.assertFalse((self.project / "GEMINI.md").exists())

    def test_appends_to_existing(self):
        (self.project / "AGENTS.md").write_text("# Rules\nkeep me\n")
        self.cli("init")
        self.assertTrue(self.agents().startswith("# Rules\nkeep me\n\n<!-- labbook:start -->"))

    def test_unbalanced_markers(self):
        for text in ("# Rules\nmine\n<!-- labbook:start -->\nuser text\n",
                     "mine\n<!-- labbook:end -->\nuser text\n<!-- labbook:start -->\nmore\n"):
            with self.subTest(text=text):
                (self.project / "AGENTS.md").write_text(text)
                code, _, err = self.cli("init")
                self.assertEqual(code, 1)
                self.assertIn("markers", err)
                self.assertEqual(self.agents(), text)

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
        self.assertEqual(list(e.fm), [k for k in exp.TOP_KEYS if k not in exp.BACKFILL_KEYS])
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

    def test_empty_values(self):
        for i, flag in enumerate(("--title", "--hypothesis", "--confirm", "--refute")):
            with self.subTest(flag=flag):
                args = list(NEW)
                args[args.index(flag) + 1] = ""
                code, _, err = self.cli("new", f"e{i}", *args)
                self.assertEqual(code, 1)
                self.assertIn(flag.lstrip("-"), err)
                self.assertFalse((self.root / f"2026-11-04-e{i}.md").exists())
        code, _, err = self.cli("new", "d", *NEW, "--decision", "")
        self.assertEqual(code, 0, err)
        self.assertIsNone(exp.load_experiment(self.root, "2026-11-04-d").fm["decision"])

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

    def test_add_requires_open(self):
        e = self.load()
        del e.fm["status"]
        e.save()
        self.fails("run", "add", ID, "r1", contains=ID)

    def test_empty_values(self):
        self.ok("run", "add", ID, "r1", "--host", "", "--note", "")
        r = self.load().runs["r1"]
        self.assertEqual((r["host"], r["note"]), (None, None))
        self.ok("run", "set", ID, "r1", "--status", "running", "--note", "x")
        self.ok("run", "set", ID, "r1", "--status", "running", "--note", "")
        self.assertIsNone(self.load().runs["r1"]["note"])

    def test_set(self):
        self.ok("run", "add", ID, "r1", "--host", "snellius", "--slurm", "123")
        self.ok("run", "set", ID, "r1", "--status", "completed", "--note", "ok",
                "--slurm", "124", "--where", "/w")
        r = self.load().runs["r1"]
        self.assertEqual((r["status"], r["note"], r["slurm"], r["where"], r["host"]),
                         ("completed", "ok", "124", "/w", "snellius"))
        self.assertEqual(r["checked"], "2026-11-04T09:30")

    def test_slurm_requires_host(self):
        msg = "--host is required with --slurm"
        self.fails("run", "add", ID, "r1", "--slurm", "123", contains=msg)
        self.fails("run", "add", ID, "r1", "--slurm", "123", "--host", "", contains=msg)
        self.ok("run", "add", ID, "r1", "--host", "snellius", "--slurm", "123")
        self.fails("run", "set", ID, "r1", "--status", "running", "--host", "", contains=msg)
        self.ok("run", "add", ID, "local")
        self.fails("run", "set", ID, "local", "--status", "running", "--slurm", "9",
                   contains=msg)
        self.ok("run", "set", ID, "local", "--status", "running", "--slurm", "9",
                "--host", "lumi")
        self.ok("run", "set", ID, "r1", "--status", "running", "--slurm", "", "--host", "")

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

    def test_missing_status(self):
        e = self.load()
        del e.fm["status"]
        e.save()
        self.fails("set", ID, "title=new", contains="status")
        self.ok("set", ID, "status=planned")
        self.assertEqual(self.load().status, "planned")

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

    def test_sacct_malformed_line(self):
        out, err = self.ok("sacct", "--host", "snellius", stdin="garbage\n  \n124|RUNNING\n")
        self.assertIn("warning: malformed sacct line: 'garbage'", err)
        self.assertEqual(out, "1 runs checked, 0 changed\n")

    def test_sacct_bumps_checked(self):
        e = self.load()
        e.runs["r2"]["checked"] = "2026-11-01T00:00"
        e.save()
        self.ok("sacct", "--host", "snellius", stdin="124|RUNNING\n")
        self.assertEqual(self.load().runs["r2"]["checked"], "2026-11-04T09:30")

    def test_sacct_requires_host(self):
        code, _, _ = self.cli("sacct", stdin="125|TIMEOUT\n")
        self.assertEqual(code, 2)
        self.assertEqual(self.load("2026-11-04-y").runs["r2"]["status"], "running")

    def test_non_scalar_values_skipped(self):
        path = self.root / f"{ID}.md"
        good = path.read_text()
        bad_texts = [good.replace("slurm: 123", "slurm: [1, 2]", 1),
                     good.replace("status: running", "status: [running]", 1)]
        for bad in bad_texts:
            with self.subTest(bad=bad):
                self.assertNotEqual(bad, good)
                path.write_text(bad)
                with self.assertRaises(exp.FormatError):
                    exp.Experiment.load(path)
                code, out, err = self.cli("jobs")
                self.assertEqual(code, 0, err)
                self.assertEqual(out, "lumi 555\nsnellius 125\n")
                self.assertIn(f"{ID}.md", err)
                code, out, err = self.cli("sacct", "--host", "snellius", stdin="123|COMPLETED\n")
                self.assertEqual(code, 0, err)
                self.assertIn(f"{ID}.md", err)
                self.assertEqual(path.read_text(), bad)
                code, _, err = self.cli("set", ID, "title=x")
                self.assertEqual(code, 1)
                self.assertIn("error:", err)

    def test_body_preserved(self):
        path = self.root / f"{ID}.md"
        text = path.read_text()
        body = text[text.index("\n---\n", 4) + 5:]
        custom = "\n## Why\n\nuser  text\t with tabs\r\n---\nkey: value\n\n\n"
        path.write_text(text[:-len(body)] + custom)
        y = self.root / "2026-11-04-y.md"
        y_bytes, y_mtime = y.read_bytes(), y.stat().st_mtime_ns
        self.ok("run", "add", ID, "r9")
        self.ok("set", ID, "headline=h")
        self.ok("sacct", "--host", "snellius", stdin="123|COMPLETED\n")
        self.assertEqual(self.load().runs["r1"]["status"], "completed")
        self.assertTrue(path.read_bytes().endswith(b"\n---\n" + custom.encode()))
        self.assertEqual(y.read_bytes(), y_bytes)
        self.assertEqual(y.stat().st_mtime_ns, y_mtime)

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


class ModelTest(ExperimentCase):
    def test_ref(self):
        self.assertIsNone(self.load().repo)
        self.assertEqual(self.load().ref, ID)
        e = exp.Experiment.load(self.root / f"{ID}.md", repo="other")
        self.assertEqual(e.ref, f"other:{ID}")
        exps, _ = exp.load_all(self.root, repo="r2")
        self.assertEqual([x.ref for x in exps], [f"r2:{ID}"])

    def test_is_open(self):
        e = self.load()
        for status, expected in (("planned", True), ("running", True), ("done", False),
                                 ("abandoned", False), (None, False)):
            e.fm["status"] = status
            self.assertEqual(e.is_open, expected)


class RootTest(LabbookCase):
    def chdir(self, path):
        old = os.getcwd()
        os.chdir(path)
        self.addCleanup(os.chdir, old)

    def test_relative_root(self):
        self.chdir(self.project)
        self.root = exp.Path("docs") / "experiments"
        code, _, err = self.cli("init")
        self.assertEqual(code, 0, err)
        self.assertTrue((self.project / "AGENTS.md").exists())
        (self.project / "AGENTS.md").unlink()
        self.chdir(self.project / "docs" / "experiments")
        self.root = exp.Path(".")
        code, _, err = self.cli("init")
        self.assertEqual(code, 0, err)
        self.assertTrue((self.project / "AGENTS.md").exists())
        self.assertFalse(exp.Path("AGENTS.md").exists())
        code, out, err = self.cli("new", "x", *NEW)
        self.assertEqual(code, 0, err)
        self.assertEqual(out.strip(), str((self.project / "docs" / "experiments" /
                                           "2026-11-04-x.md").resolve()))

    def test_default_root_from_git(self):
        subprocess.run(["git", "init", "-q", str(self.project)], check=True)
        (self.project / "sub").mkdir()
        self.chdir(self.project / "sub")
        with mock.patch("sys.stdout"):
            self.assertEqual(exp.main(["init"], now=NOW), 0)
        self.assertTrue((self.project / "docs" / "experiments" / "README.md").exists())
        self.assertTrue((self.project / "AGENTS.md").exists())
        self.assertEqual(exp.find_root(None),
                         (self.project / "docs" / "experiments").resolve())

    def test_outside_git_needs_root(self):
        self.chdir(self.project)
        with mock.patch.dict(os.environ, {"GIT_CEILING_DIRECTORIES": str(self.tmp)}), \
                mock.patch("sys.stderr") as err:
            self.assertEqual(exp.main(["jobs"], now=NOW), 1)
        written = "".join(c.args[0] for c in err.write.call_args_list)
        self.assertIn("pass --root", written)
