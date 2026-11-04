from pathlib import Path

from tests.helpers import NOW, LabbookCase, exp

NEW = ("--title", "T", "--hypothesis", "H", "--confirm", "C", "--refute", "R",
       "--author", "a")
A, B = "2026-11-04-a", "2026-11-04-b"


class CheckTest(LabbookCase):
    def setUp(self):
        super().setUp()
        self.cli("init")
        self.cli("new", "a", *NEW)
        self.fill(A)

    def fill(self, exp_id, *placeholders):
        """Replace the body template placeholders (default: all) with text."""
        path = self.root / f"{exp_id}.md"
        text = path.read_text()
        for line in placeholders or exp.PLACEHOLDERS.values():
            text = text.replace(line, "Filled in.")
        path.write_text(text)

    def edit(self, exp_id=A, rename=None, **fields):
        e = exp.load_experiment(self.root, exp_id)
        for key, value in fields.items():
            if value is ...:  # ... removes the key from the front matter
                e.fm.pop(key, None)
            else:
                e.fm[key] = value
        if rename:
            e.path.unlink()
            e.path = self.root / f"{rename}.md"
        e.save()

    def check(self):
        code, out, err = self.cli("check")
        return code, out.splitlines()

    def assert_error(self, contains, file=f"{A}.md"):
        code, lines = self.check()
        self.assertEqual(code, 1, lines)
        self.assertTrue(any(line.startswith(f"error: {file}: ") and contains in line
                            for line in lines), lines)
        self.assertRegex(lines[-1], r"^\d+ errors, \d+ warnings$")

    def assert_warning(self, contains, file=f"{A}.md"):
        code, lines = self.check()
        self.assertEqual(code, 0, lines)
        self.assertTrue(any(line.startswith(f"warning: {file}: ") and contains in line
                            for line in lines), lines)
        self.assertFalse(any(line.startswith("error:") for line in lines), lines)

    def test_clean(self):
        self.cli("new", "b", *NEW, "--informed-by", A)
        self.fill(B)
        self.cli("run", "add", B, "r1", "--host", "h", "--slurm", "1")
        self.cli("set", A, "status=done", "verdict=confirmed", "closed=2026-11-04",
                 "headline=good")
        self.assertEqual(self.check(), (0, ["ok: 2 experiments"]))

    def test_id_mismatch(self):
        self.edit(id="2026-11-04-other")
        self.assert_error("does not match")

    def test_malformed_id(self):
        self.edit(id="Bad Id", rename="Bad Id")
        self.assert_error("malformed id", file="Bad Id.md")

    def test_missing_required(self):
        for key in ("title", "status", "author", "created", "hypothesis"):
            with self.subTest(key=key):
                self.cli("new", "x", *NEW)
                self.edit("2026-11-04-x", **{key: ...})
                self.assert_error(key, file="2026-11-04-x.md")
                (self.root / "2026-11-04-x.md").unlink()
        self.edit(criteria={"confirm": "C"})
        self.assert_error("criteria.refute")

    def test_done_requires_close_fields(self):
        self.edit(status="done", verdict="confirmed")
        self.assert_error("closed, headline")

    def test_invalid_enums(self):
        self.edit(status="finished")
        self.assert_error("invalid status")
        self.edit(status="planned", verdict="maybe")
        self.assert_error("invalid verdict")
        self.edit(verdict=...)
        self.cli("run", "add", A, "r1")
        e = exp.load_experiment(self.root, A)
        e.runs["r1"]["status"] = "lost"
        e.save()
        self.assert_error("runs.r1: invalid run status")

    def test_invalid_dates(self):
        self.edit(created="2026-11-4")
        self.assert_error("created")
        self.edit(created="2026-11-04", closed="yesterday")
        self.assert_error("closed")
        self.edit(closed=...)
        self.cli("run", "add", A, "r1")
        e = exp.load_experiment(self.root, A)
        e.runs["r1"]["checked"] = "2026-11-04 09:00"
        e.save()
        self.assert_error("runs.r1.checked")

    def test_informed_by_not_a_list(self):
        path = self.root / f"{A}.md"
        path.write_text(path.read_text().replace("informed_by: []", "informed_by: x"))
        self.assert_error("informed_by")

    def test_unresolved_local_refs(self):
        self.edit(informed_by=["2026-01-01-nope"])
        self.assert_error("2026-01-01-nope")
        self.edit(informed_by=[], supersedes="2026-01-02-gone")
        self.assert_error("2026-01-02-gone")
        self.edit(supersedes="not a ref")
        self.assert_error("malformed")

    def test_self_reference(self):
        self.edit(informed_by=[A])
        self.assert_error("itself")
        self.edit(informed_by=[f"proj:{A}"])
        self.assert_error("itself")
        self.edit(informed_by=[], supersedes=f"proj:{A}")
        self.assert_error("itself")
        e = exp.Experiment.load(self.root / f"{A}.md", repo="r")
        e.fm["supersedes"] = f"r:{A}"
        self.assertIn("supersedes: experiment refers to itself", exp.validate(e, NOW)[0])

    def test_duplicate_id(self):
        self.cli("new", "b", *NEW)
        self.edit(B, id=A)
        code, lines = self.check()
        self.assertEqual(code, 1)
        self.assertTrue(any("duplicate id" in line for line in lines), lines)

    def test_format_error(self):
        (self.root / "2026-11-04-bad.md").write_text("---\nid: x\n  - y\n---\n")
        self.assert_error("line 2", file="2026-11-04-bad.md")

    def test_unresolved_cross_repo_ref(self):
        self.edit(informed_by=["other:2026-01-01-x"])
        self.assert_warning("other:2026-01-01-x")

    def test_stale_run(self):
        self.cli("run", "add", A, "r1")
        e = exp.load_experiment(self.root, A)
        e.runs["r1"]["checked"] = "2026-11-01T09:00"
        e.save()
        self.assert_warning("r1")
        e.runs["r1"]["checked"] = "2026-11-01T10:00"
        e.save()
        self.assertEqual(self.check()[1], ["ok: 1 experiments"])

    def test_stale_planned(self):
        self.edit(created="2026-10-20")
        self.assert_warning("planned")
        self.edit(created="2026-10-21")
        self.assertEqual(self.check()[1], ["ok: 1 experiments"])

    def test_unknown_key(self):
        self.edit(extra="x")
        code, lines = self.check()
        self.assertEqual(code, 0)
        self.assertIn(f"warning: {A}.md: unknown key: extra", lines)
        self.assertEqual(lines[-1], "ok: 1 experiments, 1 warnings")

    def test_slurm_run_without_host(self):
        self.cli("run", "add", A, "r1", "--host", "h", "--slurm", "1")
        e = exp.load_experiment(self.root, A)
        e.runs["r1"]["host"] = None
        e.save()
        self.assert_error("runs.r1: slurm job without host")

    def placeholder_warnings(self):
        code, lines = self.check()
        self.assertEqual(code, 0, lines)
        prefix = f"warning: {B}.md: "
        return sorted(line[len(prefix):] for line in lines if line.startswith(prefix))

    def test_placeholders(self):
        def msg(section):
            return f"{section} still has its template placeholder"
        self.cli("new", "b", *NEW)
        self.assertEqual(self.placeholder_warnings(), [msg("Why")])
        self.fill(B, exp.PLACEHOLDERS["Why"])
        self.assertEqual(self.placeholder_warnings(), [])
        self.edit(B, status="abandoned", closed="2026-11-04")
        self.assertEqual(self.placeholder_warnings(), [msg("Conclusion")])
        self.edit(B, status="done", verdict="confirmed", headline="h")
        self.assertEqual(self.placeholder_warnings(),
                         [msg("Conclusion"), msg("Results"), msg("Setup")])
        self.fill(B)
        self.assertEqual(self.placeholder_warnings(), [])

    def test_child_of_running_parent(self):
        self.cli("run", "add", A, "r1")
        self.cli("new", "b", *NEW, "--informed-by", A)
        self.fill(B)
        self.assertEqual(self.check(), (0, ["ok: 2 experiments"]))

    def test_cross_repo_resolution(self):
        for base, name in ((self.project, "inside"), (self.project.parent, "sibling")):
            with self.subTest(base=base):
                repo = base / name
                (repo / "docs" / "experiments").mkdir(parents=True)
                (repo / "docs" / "experiments" / "2026-01-01-x.md").write_text("---\n---\n")
                self.edit(informed_by=[f"{repo.name}:2026-01-01-x"])
                self.assertEqual(self.check(), (0, ["ok: 1 experiments"]))
                self.assertEqual(exp.resolve_ref(f"{repo.name}:2026-01-01-x", self.root),
                                 repo / "docs" / "experiments" / "2026-01-01-x.md")
        self.assertIsNone(exp.resolve_ref("nope:2026-01-01-x", self.root))
        self.assertEqual(exp.resolve_ref(A, self.root), self.root / f"{A}.md")

    def test_nested_submodule_resolution(self):
        sub = self.project / "libs" / "sub" / "docs" / "experiments"
        sub.mkdir(parents=True)
        (sub / "2026-01-01-x.md").write_text("---\n---\n")
        (self.project / ".gitmodules").write_text('[submodule "sub"]\n\tpath = libs/sub\n')
        self.assertEqual(exp.submodules(self.project), {"sub": Path("libs/sub")})
        self.edit(informed_by=["sub:2026-01-01-x"])
        self.assertEqual(self.check(), (0, ["ok: 1 experiments"]))
