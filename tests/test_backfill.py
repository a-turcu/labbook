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


class BackfillCase(LabbookCase):
    def setUp(self):
        super().setUp()
        self.root.mkdir(parents=True)
        self.path = self.root / "2026-03-02-bench-512.md"

    def new(self, slug="bench-512", **over):
        opts = {"title": "Bench 512", "status": "done", "verdict": "confirmed",
                "headline": "1.2x at 512", "hypothesis": "Throughput scales beyond 256",
                "code": "proj@abc1234", "date": "2026-03-02",
                "source": ["commit:abc1234", "file:docs/bench.md"],
                "summary": "Ran 256 vs 512; 512 was 1.2x faster."}
        opts.update(over)
        args = ["new", slug, "--backfilled"]
        for key, value in opts.items():
            for item in value if isinstance(value, list) else [value]:
                if item is not None:
                    args += [f"--{key}", item]
        return self.cli(*args)

    def load(self):
        return exp.Experiment.load(self.path)


class NewBackfilledTest(BackfillCase):
    def test_writes_flagged_entry(self):
        code, out, _ = self.new()
        self.assertEqual(code, 0)
        self.assertIn(str(self.path), out)
        e = self.load()
        self.assertEqual(e.fm["backfilled"], "2026-11-04")
        self.assertEqual(e.fm["created"], "2026-03-02")
        self.assertEqual(e.sources, ["commit:abc1234", "file:docs/bench.md"])
        self.assertEqual((e.status, e.fm["verdict"], e.fm["code"]), ("done", "confirmed", "proj@abc1234"))
        self.assertIn("## Reconstructed from sources", e.body)
        self.assertIn("512 was 1.2x faster", e.body)
        self.assertNotIn("## Why", e.body)

    def test_needs_a_source(self):
        code, _, err = self.new(source=None)
        self.assertEqual(code, 1)
        self.assertIn("--source", err)

    def test_rejects_malformed_source_and_status(self):
        self.assertIn("bad source", self.new(source=["sha:abc"])[2])
        self.assertIn("invalid status", self.new(status="finished")[2])

    def test_prereg_rules_unchanged_without_flag(self):
        code, _, err = self.cli("new", "x", "--title", "t")
        self.assertEqual(code, 1)
        self.assertIn("--hypothesis", err)
        code, _, err = self.cli("new", "x", "--title", "t", "--hypothesis", "h",
                                "--confirm", "c", "--refute", "r", "--headline", "h")
        self.assertEqual(code, 1)
        self.assertIn("--backfilled", err)

    def test_plain_new_writes_no_backfill_keys(self):
        self.cli("new", "x", "--title", "t", "--hypothesis", "h", "--confirm", "c", "--refute", "r")
        text = (self.root / "2026-11-04-x.md").read_text()
        self.assertNotIn("backfilled", text)
        self.assertNotIn("sources", text)


class CheckBackfilledTest(BackfillCase):
    def test_complete_entry_is_clean(self):
        self.new()
        code, out, _ = self.cli("check")
        self.assertEqual(code, 0)
        self.assertNotIn("warning", out)

    def test_incomplete_entry_warns_but_passes(self):
        self.new(headline=None, hypothesis=None)
        code, out, _ = self.cli("check")
        self.assertEqual(code, 0)
        self.assertIn("backfilled, incomplete: missing headline, hypothesis", out)

    def test_status_is_not_required(self):
        self.new(status=None, verdict=None, headline=None, hypothesis=None,
                 code=None, summary=None, source=["commit:abc1234"])
        code, out, _ = self.cli("check")
        self.assertEqual(code, 0)
        self.assertIn("backfilled, incomplete: missing", out)
        self.assertIn("status", out)
        self.cli("index")
        self.assertIn("| (backfilled) |", (self.root / "INDEX.md").read_text())

    def test_abandoned_needs_no_verdict(self):
        self.new(status="abandoned", verdict=None)
        self.assertNotIn("incomplete", self.cli("check")[1])

    def test_bad_code_warns(self):
        self.new(code="bench")
        self.assertIn("code should be <repo>@<commit>", self.cli("check")[1])

    def test_placeholder_warns(self):
        self.new(summary=None)
        self.assertIn("Reconstructed from sources still has its template placeholder",
                      self.cli("check")[1])

    def test_malformed_source_is_an_error(self):
        self.new()
        self.path.write_text(self.path.read_text().replace("commit:abc1234", "sha:abc1234"))
        code, out, _ = self.cli("check")
        self.assertEqual(code, 1)
        self.assertIn("malformed source 'sha:abc1234'", out)

    def test_backfilled_without_sources_is_an_error(self):
        self.new()
        text = self.path.read_text().replace("sources: [commit:abc1234, file:docs/bench.md]", "sources:")
        self.path.write_text(text)
        self.assertIn("backfilled experiment has no sources", self.cli("check")[1])

    def test_set_done_without_closed(self):
        self.new(status="planned", verdict=None, headline=None)
        code, _, err = self.cli("set", "2026-03-02-bench-512", "status=done")
        self.assertEqual((code, err), (0, ""))


class ViewsTest(BackfillCase):
    def test_list_and_index_mark_backfilled(self):
        self.new()
        _, out, _ = self.cli("list")
        self.assertIn("[done/confirmed, backfilled]", out)
        self.cli("index")
        self.assertIn("| done (backfilled) |", (self.root / "INDEX.md").read_text())

    def test_json_carries_flag_and_sources(self):
        import json
        self.new()
        data = json.loads(self.cli("list", "--json")[1])
        self.assertEqual(data[0]["backfilled"], "2026-11-04")
        self.assertEqual(data[0]["sources"], ["commit:abc1234", "file:docs/bench.md"])


class ScanTest(LabbookCase):
    def setUp(self):
        super().setUp()
        self.root.mkdir(parents=True)
        self.git("init", "-q")
        (self.project / ".agents" / "skills" / "s").mkdir(parents=True)
        (self.project / ".agents" / "skills" / "s" / "SKILL.md").write_text("skill")
        (self.project / "README.md").write_text("# Proj\nBaseline benchmark.\n")
        self.commit("Add baseline benchmark")
        (self.project / "docs" / "design.md").write_text("Batch size study.\n" + "x" * 5000)
        (self.project / "docs" / "my notes.md").write_text("spaces\n")
        self.commit("Try batch size 512", "1.2x faster than 256")
        (self.root / "x.md").write_text("exp")
        self.commit("labbook: open")

    def git(self, *args):
        subprocess.run(["git", "-C", str(self.project), "-c", "user.name=T",
                        "-c", "user.email=t@example.com", *args],
                       check=True, capture_output=True)

    def commit(self, subject, body=""):
        self.git("add", "-A")
        self.git("commit", "-q", "-m", subject, *(["-m", body] if body else []))

    def scan(self, *args, glab=None):
        glab = glab or mock.Mock(side_effect=exp.LabbookError("glab is not installed"))
        with mock.patch.object(exp, "glab_api", glab):
            return self.cli("scan", *args)

    def test_commits_newest_first_without_notebook_commits(self):
        code, out, _ = self.scan()
        self.assertEqual(code, 0)
        self.assertIn("## commits (2)", out)
        self.assertLess(out.index("Try batch size 512"), out.index("Add baseline benchmark"))
        self.assertIn("1.2x faster than 256", out)
        self.assertNotIn("labbook: open", out)
        self.assertRegex(out, r"=== commit:[0-9a-f]+ ===")

    def test_max_commits(self):
        self.assertIn("## commits (1)", self.scan("--max-commits", "1")[1])

    def test_files_skip_notebook_dotdirs_and_unrecordable_paths(self):
        out = self.scan()[1]
        self.assertIn("## files (2) - 1 skipped", out)
        self.assertIn("=== file:README.md ===", out)
        self.assertIn("=== file:docs/design.md ===", out)
        for hidden in ("docs/experiments", ".agents", "my notes"):
            self.assertNotIn(hidden, out)

    def test_long_text_is_clipped(self):
        self.assertIn("[truncated, ", self.scan("--max-file", "100")[1])

    def test_empty_repo_skips_commits(self):
        shutil.rmtree(self.project / ".git")
        self.git("init", "-q")
        out = self.scan()[1]
        self.assertIn("## commits: skipped (", out)

    def test_gitlab_unavailable_is_reported_not_fatal(self):
        code, out, _ = self.scan()
        self.assertEqual(code, 0)
        self.assertIn("## issues: skipped (glab is not installed)", out)
        self.assertIn("## wiki: skipped (glab is not installed)", out)

    def test_gitlab_items(self):
        def fake(project, path):
            if "issues" in path:
                return [{"iid": 7, "title": "Try 512", "state": "closed", "labels": ["perf"],
                         "created_at": "2026-03-01T10:00:00Z", "closed_at": "2026-03-05T10:00:00Z",
                         "description": "Does 512 help?"}]
            return [{"slug": "bench/results", "title": "Results", "content": "512 wins"}]
        out = self.scan(glab=fake)[1]
        self.assertIn("## issues (1)", out)
        self.assertIn("=== issue:7 ===\nclosed | created 2026-03-01 | closed 2026-03-05 "
                      "| labels: perf | Try 512\nDoes 512 help?", out)
        self.assertIn("=== wiki:bench/results ===\nResults\n512 wins", out)


    def test_non_list_glab_output_is_skipped(self):
        out = self.scan(glab=lambda project, path: {"message": "x"})[1]
        self.assertIn("## issues: skipped (glab api returned unexpected data)", out)
        self.assertIn("## wiki: skipped (glab api returned unexpected data)", out)


class GlabApiTest(LabbookCase):
    def run_glab(self, **kw):
        with mock.patch.object(exp.subprocess, "run", **kw):
            return exp.glab_api(self.project, "projects/:fullpath/issues")

    def test_missing_binary(self):
        with self.assertRaisesRegex(exp.LabbookError, "glab is not installed"):
            self.run_glab(side_effect=FileNotFoundError)

    def test_failure_reports_first_line(self):
        done = subprocess.CompletedProcess([], 1, stdout="", stderr="401 Unauthorized\nmore")
        with self.assertRaisesRegex(exp.LabbookError, "glab api failed: 401 Unauthorized"):
            self.run_glab(return_value=done)

    def test_returns_parsed_json(self):
        done = subprocess.CompletedProcess([], 0, stdout='[{"iid": 1}]', stderr="")
        self.assertEqual(self.run_glab(return_value=done), [{"iid": 1}])
