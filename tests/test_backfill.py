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
                "why": "Is 512 faster than 256?", "setup": "bench.py at 256 and 512",
                "results": "512 was 1.2x faster.", "conclusion": "Use 512."}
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
        self.assertEqual(out.strip(), f"created {self.path} (backfilled, 2 sources)")
        e = self.load()
        self.assertEqual(e.fm["backfilled"], "2026-11-04")
        self.assertEqual(e.fm["created"], "2026-03-02")
        self.assertEqual(e.sources, ["commit:abc1234", "file:docs/bench.md"])
        self.assertEqual((e.status, e.fm["verdict"], e.fm["code"]), ("done", "confirmed", "proj@abc1234"))
        self.assertEqual(re.findall(r"^## .*", e.body, re.M),
                         ["## Why", "## Setup", "## Results", "## Conclusion"])
        self.assertIn("## Results\n\n512 was 1.2x faster.\n", e.body)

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


class SourceAndSectionTest(BackfillCase):
    def test_source_add_appends_without_duplicates(self):
        self.new()
        code, out, _ = self.cli("source", "add", "2026-03-02-bench-512",
                                "file:docs/bench.md", "issue:g/p!4", "issue:7", "issue:7")
        self.assertEqual(code, 0)
        self.assertEqual(self.load().sources,
                         ["commit:abc1234", "file:docs/bench.md", "issue:g/p!4", "issue:7"])
        self.assertIn("added 2 of 4", out)
        self.assertEqual(self.cli("check")[0], 0)

    def test_source_add_rejects_bad_ref_and_plain_entries(self):
        self.new()
        self.assertIn("bad source", self.cli("source", "add", "2026-03-02-bench-512", "sha:1")[2])
        self.cli("new", "x", "--title", "t", "--hypothesis", "h", "--confirm", "c", "--refute", "r")
        self.assertIn("not a backfilled", self.cli("source", "add", "2026-11-04-x", "issue:1")[2])

    def test_section_set_replaces_only_that_section(self):
        self.new(results=None)
        code, _, _ = self.cli("section", "set", "2026-03-02-bench-512", "results",
                              "--text", "512: 40 tok/s\nlinear")
        self.assertEqual(code, 0)
        body = self.load().body
        self.assertIn("## Results\n\n512: 40 tok/s\nlinear\n\n## Conclusion\n\nUse 512.\n", body)
        self.assertIn("## Why\n\nIs 512 faster than 256?\n", body)
        self.assertNotIn("Results still", self.cli("check")[1])

    def test_section_set_last_section_and_plain_entry(self):
        self.new()
        self.cli("section", "set", "2026-03-02-bench-512", "conclusion", "--text", "New")
        self.assertTrue(self.load().body.endswith("## Conclusion\n\nNew\n"))
        self.cli("new", "x", "--title", "t", "--hypothesis", "h", "--confirm", "c", "--refute", "r")
        self.assertEqual(self.cli("section", "set", "2026-11-04-x", "why", "--text", "T")[0], 0)
        path = self.root / "2026-11-04-x.md"
        path.write_text(path.read_text().replace("## Why", "## Background"))
        code, _, err = self.cli("section", "set", "2026-11-04-x", "why", "--text", "T")
        self.assertEqual(code, 1)
        self.assertIn("no '## Why' heading", err)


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
                 code=None, why=None, setup=None, results=None,
                 conclusion=None, source=["commit:abc1234"])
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

    def test_each_missing_section_warns_by_name(self):
        self.new(setup=None, conclusion=None)
        code, out, _ = self.cli("check")
        self.assertEqual(code, 0)
        self.assertIn("Setup still has its template placeholder", out)
        self.assertIn("Conclusion still has its template placeholder", out)
        self.assertNotIn("Why still", out)
        self.assertNotIn("Results still", out)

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


class ScanBase(LabbookCase):
    REMOTE = "git@gitlab.example.com:team/proj.git"

    def setUp(self):
        super().setUp()
        self.root.mkdir(parents=True)
        self.git("init", "-q")
        self.git("remote", "add", "origin", self.REMOTE)
        (self.project / ".agents" / "skills" / "s").mkdir(parents=True)
        (self.project / ".agents" / "skills" / "s" / "SKILL.md").write_text("skill")
        (self.project / "README.md").write_text("# Proj\nBaseline benchmark.\n")
        self.commit("Add baseline benchmark")
        (self.project / "docs" / "design.md").write_text(
            "# Design\nBatch size study.\n" + "x" * 5000 + "\n## Results\n```\n# not a heading\n```\n")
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
        glab = glab or mock.Mock(side_effect=exp.GlabError("missing", "glab is not installed"))
        with mock.patch.object(exp, "glab_api", glab):
            return self.cli("scan", *args)


class ScanTest(ScanBase):
    def test_commits_newest_first_without_notebook_commits(self):
        code, out, _ = self.scan()
        self.assertEqual(code, 0)
        self.assertIn("## commits (2)", out)
        self.assertLess(out.index("Try batch size 512"), out.index("Add baseline benchmark"))
        self.assertIn("1.2x faster than 256", out)
        self.assertNotIn("labbook: open", out)
        self.assertRegex(out, r"=== commit:[0-9a-f]+ ===")

    def test_status_block_comes_first(self):
        out = self.scan()[1]
        self.assertTrue(out.startswith("Sources status\n- Git commits: 2 found\n"))
        self.assertLess(out.index("Sources status"), out.index("## commits"))

    def test_max_commits(self):
        self.assertIn("## commits (1)", self.scan("--max-commits", "1")[1])

    def test_files_skip_notebook_dotdirs_and_unrecordable_paths(self):
        out = self.scan()[1]
        self.assertIn("## files (2)", out)
        self.assertIn("Markdown files: 2 found, 1 clipped", out)
        self.assertIn("1 skipped (name has characters labbook cannot record; rename it)", out)
        self.assertIn("=== file:README.md ===", out)
        self.assertIn("=== file:docs/design.md ===", out)
        for hidden in ("docs/experiments", ".agents"):
            self.assertNotIn(hidden, out)
        self.assertNotIn("=== file:docs/my notes.md", out)

    def test_clipped_file_gets_heading_outline(self):
        out = self.scan()[1]
        self.assertIn("[clipped 4000 of 5", out)
        self.assertIn("chars; outline below]\n1: # Design\n", out)
        self.assertIn(": ## Results", out)
        self.assertNotIn(": # not a heading", out)
        self.assertNotIn("outline below", self.scan("--max-file", "10000")[1].split("## files")[1])

    def test_empty_repo_reports_no_commits(self):
        shutil.rmtree(self.project / ".git")
        self.git("init", "-q")
        out = self.scan()[1]
        self.assertIn("Git commits: unavailable - this repo has no commits yet.", out)
        self.assertIn("GitLab issues: unavailable - this repo has no 'origin' remote.", out)

    def test_not_logged_in_names_the_host_and_fix(self):
        glab = mock.Mock(side_effect=exp.GlabError("auth", "401"))
        code, out, _ = self.scan(glab=glab)
        self.assertEqual(code, 0)
        self.assertIn("- GitLab issues: unavailable - not logged in to gitlab.example.com. "
                      "Run: glab auth login --hostname gitlab.example.com", out)
        self.assertIn("- GitLab wiki: unavailable - not logged in to gitlab.example.com.", out)
        for call in glab.call_args_list:
            self.assertEqual(call.args[2], "gitlab.example.com")

    def test_glab_missing_says_how_to_install(self):
        out = self.scan()[1]
        self.assertIn("GitLab issues: unavailable - glab is not installed. Install it from", out)
        self.assertNotIn("## issues", out)

    def test_out_file_keeps_status_on_stdout(self):
        target = self.tmp / "digest.md"
        out = self.scan("--out", str(target))[1]
        self.assertIn("Sources status", out)
        self.assertIn(f"digest written to {target}", out)
        self.assertNotIn("## commits", out)
        self.assertIn("## commits (2)", target.read_text())

    def test_gitlab_override_and_never_gitlab_com(self):
        glab = mock.Mock(side_effect=exp.GlabError("auth", "401"))
        self.scan("--gitlab-host", "git.example.org", glab=glab)
        self.assertEqual({c.args[2] for c in glab.call_args_list}, {"git.example.org"})


def fake_gitlab(issues=(), notes=None, wiki=(), projects=("team/proj",), calls=None):
    notes = notes or {}

    def fake(project, path, host=None):
        if calls is not None:
            calls.append((path, host))
        base = path.split("?")[0]
        for proj in projects:
            enc = proj.replace("/", "%2F")
            if base == f"projects/{enc}":
                return {"path_with_namespace": proj}
            if base == f"projects/{enc}/issues":
                return list(issues)
            if base.startswith(f"projects/{enc}/issues/"):
                iid = base.split("/")[-1] if "notes" not in base else base.split("/")[-2]
                if base.endswith("/notes"):
                    return notes.get(int(iid), [])
                return next(i for i in issues if i["iid"] == int(iid))
            if base == f"projects/{enc}/wikis":
                return list(wiki)
            if base.startswith(f"projects/{enc}/wikis/"):
                return next(w for w in wiki if w["slug"] == base.split("/", 3)[-1].replace("%2F", "/"))
        raise exp.GlabError("notfound", "glab api failed: 404 Not Found")
    return fake


ISSUE = {"iid": 7, "title": "Try 512", "state": "closed", "labels": ["perf"],
         "created_at": "2026-03-01T10:00:00Z", "closed_at": "2026-03-05T10:00:00Z",
         "description": "Does 512 help?", "user_notes_count": 2}
NOTES = [{"system": True, "body": "closed", "created_at": "2026-03-05T10:00:00Z"},
         {"system": False, "body": "512 gave 1.2x", "created_at": "2026-03-04T10:00:00Z",
          "author": {"username": "ana"}}]


class ScanGitlabTest(ScanBase):
    def test_issues_comments_and_wiki(self):
        calls = []
        wiki = [{"slug": "bench/results", "title": "Results", "content": "512 wins"}]
        out = self.scan(glab=fake_gitlab([ISSUE], {7: NOTES}, wiki, calls=calls))[1]
        self.assertIn("- GitLab issues: 1 found on gitlab.example.com (project team/proj, "
                      "1 with comments read)", out)
        self.assertIn("- GitLab wiki: 1 pages found on gitlab.example.com (project team/proj)", out)
        self.assertIn("=== issue:7 ===\nclosed | created 2026-03-01 | closed 2026-03-05 "
                      "| labels: perf | Try 512\nDoes 512 help?\n"
                      "comment 1 (2026-03-04, ana): 512 gave 1.2x", out)
        self.assertNotIn("comment 2", out)
        self.assertIn("=== wiki:bench/results ===\nResults\n512 wins", out)
        self.assertIn(("projects/team%2Fproj/issues/7/notes?sort=asc&per_page=100", "gitlab.example.com"), calls)
        self.assertNotIn(":fullpath", "".join(p for p, _ in calls))

    def test_zero_issues_and_no_wiki(self):
        out = self.scan(glab=fake_gitlab())[1]
        self.assertIn("GitLab issues: 0 found on gitlab.example.com (project team/proj)", out)

    def test_only_cap_many_issues_get_notes(self):
        issues = [dict(ISSUE, iid=n) for n in range(1, 36)]
        calls = []
        self.scan(glab=fake_gitlab(issues, calls=calls))
        self.assertEqual(sum(p.endswith("/notes?sort=asc&per_page=100") for p, _ in calls), 30)

    def test_https_remote_with_path_prefix_is_retried_without_it(self):
        self.git("remote", "set-url", "origin", "https://gitlab.example.com/gitlab/team/proj.git")
        out = self.scan(glab=fake_gitlab([ISSUE], {7: NOTES}))[1]
        self.assertIn("GitLab issues: 1 found on gitlab.example.com (project team/proj", out)

    def test_odd_issue_shapes_become_status_lines_not_tracebacks(self):
        glab = fake_gitlab([{"iid": 7, "title": "no state"}])
        code, out, _ = self.scan(glab=glab)
        self.assertEqual(code, 0)
        self.assertIn("GitLab issues: unavailable - glab api returned unexpected data", out)
        code, out, _ = self.scan("--from", "https://gitlab.example.com/team/proj/-/issues/7", glab=glab)
        self.assertEqual(code, 0)
        self.assertIn("issues/7: unavailable", out)

    def test_non_list_glab_output_is_reported(self):
        def fake(project, path, host=None):
            return {"path": "x"} if "/issues" in path or "/wikis" in path else {"id": 1}
        out = self.scan(glab=fake)[1]
        self.assertIn("GitLab issues: unavailable - glab api returned unexpected data", out)

    def test_from_urls_use_their_own_host_and_project_ref(self):
        calls = []
        other = dict(ISSUE, iid=4, title="Open weights")
        glab = fake_gitlab([other], {4: NOTES}, [{"slug": "home", "title": "H", "content": "hi"}],
                           projects=("group/project/repo",), calls=calls)
        base = "https://gitlab.example.com/gitlab/group/project/repo"
        out = self.scan("--from", f"{base}/-/work_items/4", "--from", f"{base}/-/wikis/home", glab=glab)[1]
        self.assertIn("=== issue:group/project/repo!4 ===", out)
        self.assertIn("comment 1 (2026-03-04, ana): 512 gave 1.2x", out.split("## external")[1])
        self.assertIn("=== wiki:group/project/repo!home ===", out)
        self.assertIn(f"- External {base}/-/work_items/4: read issue", out)
        self.assertIn("gitlab%2Fgroup", "".join(p for p, _ in calls))
        self.assertTrue(all(h == "gitlab.example.com" for _, h in calls))

    def test_from_same_project_keeps_plain_ref_and_bad_urls_are_reported(self):
        glab = fake_gitlab([ISSUE], {7: NOTES})
        out = self.scan("--from", "https://gitlab.example.com/team/proj/-/issues/7",
                        "--from", "https://gitlab.example.com/nope/none/-/issues/1", glab=glab)[1]
        self.assertIn("=== issue:7 ===", out.split("## external")[1])
        self.assertIn("nope/none/-/issues/1: unavailable - it not found on gitlab.example.com", out)
        self.assertEqual(self.scan("--from", "gitlab.example.com/x", glab=glab)[0], 1)


class GlabApiTest(LabbookCase):
    def run_glab(self, **kw):
        with mock.patch.object(exp.subprocess, "run", **kw) as run:
            self.run = run
            return exp.glab_api(self.project, "projects/x", "gitlab.example.com")

    def test_missing_binary(self):
        with self.assertRaisesRegex(exp.LabbookError, "glab is not installed"):
            self.run_glab(side_effect=FileNotFoundError)

    def test_failure_reports_first_line_and_kind(self):
        done = subprocess.CompletedProcess([], 1, stdout="", stderr="401 Unauthorized\nmore")
        with self.assertRaisesRegex(exp.LabbookError, "glab api failed: 401 Unauthorized") as c:
            self.run_glab(return_value=done)
        self.assertEqual(c.exception.kind, "auth")
        done = subprocess.CompletedProcess([], 1, stdout='{"message":"404 Not found"}', stderr="")
        with self.assertRaises(exp.GlabError) as c:
            self.run_glab(return_value=done)
        self.assertEqual(c.exception.kind, "notfound")

    def test_http_error_with_exit_zero_is_an_error(self):
        for code, err, kind in [(404, "glab: 404 Project Not Found (HTTP 404)", "notfound"),
                                (401, "glab: 401 Unauthorized (HTTP 401)", "auth"),
                                (403, "glab: 403 Forbidden (HTTP 403)", "auth")]:
            done = subprocess.CompletedProcess([], 0, stdout='{"message":"x"}', stderr=err)
            with self.assertRaises(exp.GlabError) as c:
                self.run_glab(return_value=done)
            self.assertEqual(c.exception.kind, kind)

    def test_message_only_json_is_an_error(self):
        done = subprocess.CompletedProcess([], 0, stdout='{"message":"404 Project Not Found"}', stderr="")
        with self.assertRaises(exp.GlabError) as c:
            self.run_glab(return_value=done)
        self.assertEqual(c.exception.kind, "notfound")
        done = subprocess.CompletedProcess([], 0, stdout='{"error":"invalid_token"}', stderr="")
        with self.assertRaises(exp.GlabError) as c:
            self.run_glab(return_value=done)
        self.assertEqual(c.exception.kind, "auth")

    def test_returns_parsed_json_and_passes_hostname(self):
        done = subprocess.CompletedProcess([], 0, stdout='[{"iid": 1}]', stderr="")
        self.assertEqual(self.run_glab(return_value=done), [{"iid": 1}])
        self.assertEqual(self.run.call_args.args[0],
                         ["glab", "api", "--hostname", "gitlab.example.com", "projects/x"])


class RemoteParseTest(LabbookCase):
    def test_remote_forms(self):
        for url, want in [
                ("git@gitlab.example.com:team/proj.git", ("gitlab.example.com", "team/proj")),
                ("ssh://git@gitlab.example.com:2222/a/b/c.git", ("gitlab.example.com", "a/b/c")),
                ("https://gitlab.example.com/gitlab/team/proj.git", ("gitlab.example.com", "gitlab/team/proj")),
                ("https://gitlab.example.com:8443/g/p", ("gitlab.example.com:8443", "g/p"))]:
            self.assertEqual(exp.parse_remote(url), want)
        with self.assertRaises(exp.LabbookError):
            exp.parse_remote("/local/path")

    def test_gitlab_urls(self):
        self.assertEqual(exp.parse_gitlab_url("https://h/gitlab/g/p/-/work_items/4?x=1#n"),
                         ("h", "gitlab/g/p", "issue", "4"))
        self.assertEqual(exp.parse_gitlab_url("https://h/g/p/-/wikis/a%2Fb"), ("h", "g/p", "wiki", "a/b"))
        self.assertEqual(exp.parse_gitlab_url("https://h/g/p"), ("h", "g/p", "project", ""))
