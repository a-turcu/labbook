import json
import re

from tests.helpers import LabbookCase, exp

OLD, MID, NEW_ = "2026-10-01-old", "2026-11-02-mid", "2026-11-04-new"


class ViewCase(LabbookCase):
    def setUp(self):
        super().setUp()
        self.cli("init")
        self.make(OLD, status="done", verdict="refuted", closed="2026-11-03",
                  headline="no | gain", title="Old | try")
        self.make(MID, status="running", informed_by=[OLD], runs={
            "r1": {"host": "snellius", "slurm": "123", "where": "/scratch/out",
                   "status": "running", "submitted": "2026-11-02T10:00",
                   "checked": "2026-11-02T12:00"}})
        self.make(NEW_, informed_by=[MID, "other:2026-01-01-ext"], supersedes=OLD,
                  title='Say "hi"')

    def make(self, exp_id, root=None, **fields):
        root = root or self.root
        fm = {"id": exp_id, "title": f"Title {exp_id}", "status": "planned",
              "created": exp_id[:10], "author": "a", "hypothesis": "H",
              "criteria": {"confirm": "C", "refute": "R"}, "informed_by": [], **fields}
        exp.Experiment(root / f"{exp_id}.md", exp.normalise(fm), "\n## Why\n").save()

    def submodule(self):
        sub = self.project / "libs" / "sub" / "docs" / "experiments"
        sub.mkdir(parents=True)
        (self.project / ".gitmodules").write_text(
            '[submodule "sub"]\n\tpath = libs/sub\n\turl = x\n'
            '[submodule "gone"]\n\tpath = gone\n')
        return sub

    def ok(self, *args):
        code, out, err = self.cli(*args)
        self.assertEqual(code, 0, err)
        return out


class ListTest(ViewCase):
    def test_text(self):
        out = self.ok("list")
        heads = [line.split()[0] for line in out.splitlines() if not line.startswith(" ")]
        self.assertEqual(heads, [NEW_, MID, OLD])
        self.assertIn(f"{OLD}  [done/refuted]  Old | try\n  headline: no | gain\n"
                      f"  led_to: {MID}\n", out)
        self.assertIn(f"{MID}  [running]  Title {MID}\n  informed_by: {OLD}\n"
                      f"  led_to: {NEW_}\n  run r1: running @ snellius slurm 123 "
                      f"(checked 2026-11-02T12:00) /scratch/out\n", out)
        self.assertIn(f"  informed_by: {MID}, other:2026-01-01-ext\n", out)

    def test_active_and_since(self):
        out = self.ok("list", "--active")
        self.assertIn(MID, out)
        self.assertIn(NEW_, out)
        self.assertNotIn(f"{OLD}  ", out)
        self.make("2026-10-02-closed", status="done", verdict="confirmed",
                  closed="2026-11-03", headline="x")
        self.make("2026-10-03-run", runs={"r": {"status": "queued",
                                                "submitted": "2026-10-03T10:00",
                                                "checked": "2026-11-03T08:00"}})
        heads = [line.split()[0] for line in self.ok("list", "--since", "2026-11-03").splitlines()
                 if not line.startswith(" ")]
        self.assertEqual(heads, [NEW_, "2026-10-03-run", "2026-10-02-closed", OLD])
        code, _, err = self.cli("list", "--since", "yesterday")
        self.assertEqual(code, 1)
        self.assertIn("since", err)

    def test_json(self):
        data = json.loads(self.ok("list", "--json"))
        self.assertEqual([d["id"] for d in data], [NEW_, MID, OLD])
        self.assertEqual(data[2]["led_to"], [MID])
        self.assertEqual(data[1]["runs"]["r1"]["slurm"], "123")
        self.assertIsNone(data[0]["repo"])
        self.assertEqual(data[0]["path"], str(self.root / f"{NEW_}.md"))

    def test_same_date_order(self):
        for slug in ("zeta", "alpha"):
            self.make(f"2026-11-04-{slug}")
        expected = ["2026-11-04-zeta", NEW_, "2026-11-04-alpha", MID, OLD]
        self.assertEqual([d["id"] for d in json.loads(self.ok("list", "--json"))], expected)
        self.ok("index")
        table = (self.root / "INDEX.md").read_text().split("## All experiments")[1]
        rows = [line.split(" | ")[1] for line in table.splitlines() if line.startswith("| 2026")]
        self.assertEqual(rows, expected)

    def test_recurse(self):
        sub = self.submodule()
        self.make("2026-09-01-base", root=sub)
        self.make("2026-09-02-next", root=sub, informed_by=["2026-09-01-base"],
                  supersedes="2026-09-01-base")
        self.make("2026-11-04-uses", informed_by=["sub:2026-09-02-next"])
        self.assertNotIn("sub:2026-09-01-base", self.ok("list"))
        data = {d["id"] if not d["repo"] else f"{d['repo']}:{d['id']}": d
                for d in json.loads(self.ok("list", "--json", "--recurse"))}
        self.assertEqual(data["sub:2026-09-02-next"]["led_to"], ["2026-11-04-uses"])
        self.assertEqual(data["sub:2026-09-01-base"]["led_to"], ["sub:2026-09-02-next"])
        self.assertEqual(data["sub:2026-09-01-base"]["repo"], "sub")
        self.assertEqual(data["sub:2026-09-02-next"]["informed_by"], ["sub:2026-09-01-base"])
        self.assertEqual(data["sub:2026-09-02-next"]["supersedes"], "sub:2026-09-01-base")
        self.assertEqual(data["2026-11-04-uses"]["informed_by"], ["sub:2026-09-02-next"])
        self.assertEqual(data[NEW_]["supersedes"], OLD)
        self.assertIn("sub:2026-09-02-next  [planned]", self.ok("list", "--recurse"))

    def test_skips_unparsable(self):
        (self.root / "2026-11-04-bad.md").write_text("no front matter\n")
        code, out, err = self.cli("list")
        self.assertEqual(code, 0)
        self.assertIn("warning: ", err)
        self.assertIn("2026-11-04-bad.md", err)
        self.assertIn(MID, out)


class GraphTest(ViewCase):
    def test_graph(self):
        lines = self.ok("graph").splitlines()
        self.assertEqual(lines[0], "flowchart LR")
        nodes = {}
        for line in lines:
            m = re.match(r'  (n\d+)\["([^"<]+)', line)
            if m:
                nodes[m[2]] = m[1]
        self.assertIn(f'  {nodes[NEW_]}["{NEW_}<br/>Say #quot;hi#quot;"]:::planned', lines)
        self.assertIn(f'  {nodes[MID]}["{MID}<br/>Title {MID}"]:::running', lines)
        self.assertIn(f"  {nodes[OLD]} --> {nodes[MID]}", lines)
        self.assertIn(f"  {nodes[MID]} --> {nodes[NEW_]}", lines)
        self.assertIn(f"  {nodes[NEW_]} -. supersedes .-> {nodes[OLD]}", lines)
        ext = nodes["other:2026-01-01-ext"]
        self.assertIn(f'  {ext}["other:2026-01-01-ext"]:::external', lines)
        self.assertIn(f"  {ext} --> {nodes[NEW_]}", lines)
        self.assertTrue(any(line.strip().startswith("classDef external")
                            and "stroke-dasharray" in line for line in lines))
        for status in exp.STATUSES:
            self.assertTrue(any(line.strip().startswith(f"classDef {status} ") for line in lines))

    def test_duplicate_and_missing_ids_stay_separate(self):
        (self.root / f"{MID}.md").rename(self.root / "2026-11-02-copy.md")
        self.make(MID)
        self.make("2026-11-03-noid")
        e = exp.Experiment.load(self.root / "2026-11-03-noid.md")
        del e.fm["id"]
        e.save()
        lines = self.ok("graph").splitlines()
        self.assertEqual(sum(f'["{MID}<br/>' in line for line in lines), 2)
        self.assertTrue(any('["2026-11-03-noid<br/>' in line for line in lines), lines)


class IndexTest(ViewCase):
    def test_index(self):
        out = self.ok("index")
        path = self.root / "INDEX.md"
        self.assertEqual(out.strip(), str(path))
        text = path.read_text()
        self.assertTrue(text.startswith("# Experiments\n"))
        self.assertIn("exp.py index", text)
        active = text.split("## Active")[1].split("## All experiments")[0]
        self.assertIn(MID, active)
        self.assertIn(NEW_, active)
        self.assertNotIn(OLD, active)
        self.assertIn("r1: running @ snellius slurm 123 (checked 2026-11-02T12:00)", active)
        table = text.split("## All experiments")[1].split("## Graph")[0]
        rows = [line for line in table.splitlines() if line.startswith("| 2026")]
        self.assertEqual([r.split(" | ")[1] for r in rows], [NEW_, MID, OLD])
        self.assertIn("| created | id | status | verdict | title | headline | informed_by "
                      "| led_to |", table)
        self.assertIn(f"| 2026-10-01 | {OLD} | done | refuted | ~~Old \\| try~~ | "
                      f"no \\| gain |  | {MID} |", table)
        graph = self.ok("graph")
        self.assertIn(f"## Graph\n\n```mermaid\n{graph}```\n", text)

    def test_recurse(self):
        sub = self.submodule()
        self.make("2026-09-01-subopen", root=sub, title="Sub open")
        self.make("2026-09-02-subdone", root=sub, status="done", verdict="confirmed",
                  closed="2026-09-03", headline="h", supersedes=f"proj:{MID}")
        self.make("2026-11-04-uses", informed_by=["sub:2026-09-02-subdone"])
        self.ok("index", "--recurse")
        text = (self.root / "INDEX.md").read_text()
        active = text.split("## Active")[1].split("## All experiments")[0]
        self.assertIn("- **sub:2026-09-01-subopen** (planned): Sub open", active)
        self.assertNotIn("subdone", active)
        table = text.split("## All experiments")[1].split("## Graph")[0]
        self.assertIn(f"| {MID} | running |  | ~~Title {MID}~~ |", table)
        self.assertIn("| 2026-11-04-uses | planned |  | Title 2026-11-04-uses |  "
                      "| sub:2026-09-02-subdone |  |", table)
        self.assertIn("| sub:2026-09-02-subdone | done | confirmed | Title 2026-09-02-subdone "
                      "| h |  | 2026-11-04-uses |", table)
        self.ok("index")
        self.assertNotIn("subopen", (self.root / "INDEX.md").read_text())

    def test_no_active(self):
        for e in (MID, NEW_):
            (self.root / f"{e}.md").unlink()
        self.ok("index")
        text = (self.root / "INDEX.md").read_text()
        self.assertIn("## Active\n\n_None._\n", text)


class StoryTest(ViewCase):
    def setUp(self):
        super().setUp()
        path = self.root / f"{OLD}.md"
        path.write_text(path.read_text().replace(
            "## Why\n", "## Why\n\nOld why.\n\n## Conclusion\n\nNo gain at all.\n"))

    def test_digest(self):
        out = self.ok("story")
        heads = [line for line in out.splitlines() if line.startswith("### ")]
        self.assertEqual(heads, [f"### {OLD}: Old | try", f"### {MID}: Title {MID}",
                                 f'### {NEW_}: Say "hi"'])
        self.assertIn("status: done/refuted\ncreated: 2026-10-01, closed: 2026-11-03\n"
                      "headline: no | gain\nhypothesis: H\n"
                      f"led_to: {MID}\nconclusion:\nNo gain at all.\n", out)
        self.assertIn(f"supersedes: {OLD}\n", out)
        self.assertNotIn("Since last story", out)

    def test_why_when_no_conclusion(self):
        path = self.root / f"{MID}.md"
        path.write_text(path.read_text() + "\nMid why.\n\n## Conclusion\n\n"
                        + exp.PLACEHOLDERS["Conclusion"] + "\n")
        out = self.ok("story")
        self.assertIn("why:\nMid why.\n", out)

    def test_long_text_clipped(self):
        path = self.root / f"{OLD}.md"
        path.write_text(path.read_text().replace("No gain at all.", "x" * 2000))
        self.assertIn("x" * exp.STORY_MAX_TEXT + "\n[truncated, 2000 chars]\n", self.ok("story"))

    def test_since_last_story(self):
        (self.root / "STORY.md").write_text(
            f"---\nupdated: 2026-11-03\ncovers: [{OLD}, {MID}, 2026-09-01-gone]\n"
            f"open: [{OLD}, {MID}]\n---\n# S\n")
        out = self.ok("story")
        self.assertIn("## Since last story (updated 2026-11-03)\n"
                      f"new: {NEW_}\nclosed: {OLD} (done/refuted)\n"
                      "removed: 2026-09-01-gone\n", out)

    def test_closed_before_story_not_reported(self):
        (self.root / "STORY.md").write_text(
            f"---\nupdated: 2026-11-03\ncovers: [{OLD}, {MID}, {NEW_}]\nopen: [{MID}]\n---\n")
        self.assertIn("new: -\nclosed: -\nremoved: -\n", self.ok("story"))

    def test_front_matter_lines(self):
        out = self.ok("story")
        self.assertIn(f"covers: [{OLD}, {MID}, {NEW_}]\nopen: [{MID}, {NEW_}]\n", out)

    def test_story_file_is_not_an_experiment(self):
        (self.root / "STORY.md").write_text("---\nupdated: 2026-11-03\ncovers: []\n---\n# S\n")
        code, _, err = self.cli("check")
        self.assertEqual(code, 0, err)
        self.assertNotIn("STORY", self.ok("list") + err)

    def test_bad_story_file(self):
        (self.root / "STORY.md").write_text("no front matter\n")
        code, _, err = self.cli("story")
        self.assertEqual(code, 1)
        self.assertIn("STORY.md", err)
