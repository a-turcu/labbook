import unittest

from tests.helpers import exp

SPEC_DOC = """\
---
id: 2026-11-04-max-num-seqs-512
title: Raise vLLM max-num-seqs to 512
status: running            # planned | running | done | abandoned
verdict:                   # confirmed | refuted | inconclusive (set on close)
created: 2026-11-04
closed:                    # date, set on close
author: alexandru.turcu    # human who asked for it
decision: Team agreed to push server-side concurrency after async results
hypothesis: Throughput keeps scaling with server batch size beyond 256
criteria:
  confirm: threads512 rows/s >= 1.15x threads256 control
  refute: threads512 rows/s <= 1.05x control, or OOM
informed_by: [2026-11-03-async-vs-threads]
supersedes:
code: orchestraitor@80649d5
headline: 20.87 rows/s at 512, +42% over control      # one line, set on close
runs:
  threads256-control:
    host: snellius
    slurm: 27707662
    where: /scratch-shared/turcua/bench/27707662
    status: completed      # queued | running | completed | failed | cancelled | timeout
    submitted: 2026-11-03T22:10
    checked: 2026-11-04T09:12
    note: ""
  threads512:
    host: snellius
    slurm: 27707663
    where: /scratch-shared/turcua/bench/27707663
    status: running
    submitted: 2026-11-03T22:10
    checked: 2026-11-04T09:12
    note: ""
---

## Why

Body text.
"""

CANONICAL = """\
id: 2026-11-04-max-num-seqs-512
title: Raise vLLM max-num-seqs to 512
status: running
verdict:
created: 2026-11-04
closed:
author: alexandru.turcu
decision: Team agreed to push server-side concurrency after async results
hypothesis: Throughput keeps scaling with server batch size beyond 256
criteria:
  confirm: threads512 rows/s >= 1.15x threads256 control
  refute: threads512 rows/s <= 1.05x control, or OOM
informed_by: [2026-11-03-async-vs-threads]
supersedes:
code: orchestraitor@80649d5
headline: 20.87 rows/s at 512, +42% over control
runs:
  threads256-control:
    host: snellius
    slurm: 27707662
    where: /scratch-shared/turcua/bench/27707662
    status: completed
    submitted: 2026-11-03T22:10
    checked: 2026-11-04T09:12
    note: ""
  threads512:
    host: snellius
    slurm: 27707663
    where: /scratch-shared/turcua/bench/27707663
    status: running
    submitted: 2026-11-03T22:10
    checked: 2026-11-04T09:12
    note: \"\""""


def parse(text):
    return exp.parse_front_matter(text)


class SplitDocTest(unittest.TestCase):
    def test_split_preserves_body(self):
        fm, body = exp.split_doc(SPEC_DOC)
        self.assertTrue(fm.startswith("id: "))
        self.assertEqual(body, "\n## Why\n\nBody text.\n")

    def test_empty_front_matter_and_no_body(self):
        self.assertEqual(exp.split_doc("---\n---\n"), ("", ""))
        self.assertEqual(exp.split_doc("---\na: b\n---"), ("a: b\n", ""))

    def test_missing_delimiters(self):
        for text in ("id: x\n---\n", "", "---\nid: x\n", "--- \nid: x\n---\n",
                     "---\nid: x\n---x\n"):
            with self.subTest(text=text), self.assertRaises(exp.FormatError):
                exp.split_doc(text)

    def test_crlf_document(self):
        fm, body = exp.split_doc("---\r\na: b\r\n---\r\nbody\r\n")
        self.assertEqual(body, "body\r\n")
        self.assertEqual(parse(fm), {"a": "b"})
        self.assertEqual(exp.split_doc("---\r\n---\r\n"), ("", ""))

    def test_leading_bom(self):
        self.assertEqual(exp.split_doc("\ufeff---\na: b\n---\nx"), ("a: b\n", "x"))

    def test_closing_delimiter_trailing_whitespace(self):
        self.assertEqual(exp.split_doc("---\na: b\n--- \t\nx"), ("a: b\n", "x"))
        self.assertEqual(exp.split_doc("---\na: b\n---  "), ("a: b\n", ""))


class ParseTest(unittest.TestCase):
    def test_spec_example(self):
        fm = parse(exp.split_doc(SPEC_DOC)[0])
        self.assertEqual(fm["runs"]["threads512"]["status"], "running")
        self.assertEqual(fm["criteria"]["refute"], "threads512 rows/s <= 1.05x control, or OOM")
        self.assertEqual(fm["informed_by"], ["2026-11-03-async-vs-threads"])
        self.assertIsNone(fm["verdict"])
        self.assertEqual(fm["runs"]["threads256-control"]["note"], "")
        self.assertEqual(fm["runs"]["threads256-control"]["slurm"], "27707662")

    def test_empty_values_not_normalised(self):
        fm = parse("verdict:\nruns:\ninformed_by: []\ncriteria:\nnote: # only a comment\n"
                   "extra:\n  r1:\n")
        self.assertEqual(fm, {"verdict": None, "runs": None, "informed_by": [],
                              "criteria": None, "note": None, "extra": {"r1": None}})

    def test_quoting_styles_and_comments(self):
        fm = parse('a: "json \\"q\\""\nb: \'it\'\'s\'\nc: value # comment\n'
                   'd: "x"  # c\ne: a#b\nf: [x, "y z", \'w\']  # c\n')
        self.assertEqual(fm, {"a": 'json "q"', "b": "it's", "c": "value",
                              "d": "x", "e": "a#b", "f": ["x", "y z", "w"]})

    def test_plain_scalars_accepted(self):
        for v in ("-5%", "x-y", "a:b", "C++", "a%", "x@y", "a?", "x,y"):
            with self.subTest(v=v):
                self.assertEqual(parse(f"title: {v}\n"), {"title": v})

    def test_crlf_lines(self):
        self.assertEqual(parse("a: b\r\nc: d\r\n"), {"a": "b", "c": "d"})


class DumpTest(unittest.TestCase):
    def test_spec_example_canonical(self):
        fm = parse(exp.split_doc(SPEC_DOC)[0])
        self.assertEqual(exp.dump_front_matter(fm), CANONICAL)

    def test_canonical_order_and_unknown_keys_last(self):
        text = ("runs:\n  r1:\n    zz: 1\n    status: running\n    host: h\n"
                "extra: e\ncriteria:\n  other: o\n  refute: r\n  confirm: c\n"
                "title: T\nid: x\n")
        self.assertEqual(exp.dump_front_matter(parse(text)), (
            "id: x\ntitle: T\ncriteria:\n  confirm: c\n  refute: r\n  other: o\n"
            "runs:\n  r1:\n    host: h\n    status: running\n    zz: 1\nextra: e"))

    def test_writes_only_present_keys(self):
        fm = {"verdict": None, "runs": {}, "informed_by": [], "criteria": {}, "note": None}
        self.assertEqual(exp.dump_front_matter(fm),
                         "verdict:\ncriteria:\ninformed_by: []\nruns:\nnote:")
        self.assertEqual(exp.dump_front_matter({"runs": {"r1": {}}}), "runs:\n  r1:")

    def test_plain_values_stay_plain(self):
        for v in ("a:b", "x-y", "20.87 rows/s, +42%", "orchestraitor@80649d5", "2026-11-03T22:10"):
            with self.subTest(v=v):
                self.assertEqual(exp.dump_front_matter({"title": v}), f"title: {v}")

    def test_unicode_printable_stays_raw(self):
        self.assertEqual(exp.dump_front_matter({"title": "café: ü"}), 'title: "café: ü"')


class RoundTripTest(unittest.TestCase):
    def test_spec_example(self):
        fm = parse(exp.split_doc(SPEC_DOC)[0])
        self.assertEqual(parse(exp.dump_front_matter(fm)), fm)

    def test_partial_run(self):
        fm = {"id": "x", "runs": {"r1": {"status": "queued", "zz": "1", "host": "h"}},
              "criteria": {"refute": "r"}}
        self.assertEqual(parse(exp.dump_front_matter(fm)), fm)

    def test_empty_map_reads_back_as_none(self):
        self.assertEqual(parse(exp.dump_front_matter({"runs": {"r1": {}}})),
                         {"runs": {"r1": None}})

    def test_values_needing_quotes_round_trip(self):
        values = ["a: b", "[x", "#x", "-x", "'x", '"x', "x  ", " x", "true", "null",
                  "No", "~", "", "x:", "a #b", "line\nbreak", "{x", "&a", "*a", "!t", "|", ">"]
        for v in values:
            with self.subTest(v=v):
                text = exp.dump_front_matter({"title": v})
                self.assertTrue(text.startswith('title: "'), text)
                self.assertEqual(parse(text), {"title": v})

    def test_list_items_quoted_when_needed(self):
        fm = {"informed_by": ["a", "true", "x y"]}
        self.assertEqual(parse(exp.dump_front_matter(fm)), fm)

    def test_non_printable_values_round_trip(self):
        for v in ("a\u2028b", "a\u2029b", "x\x85y", "x\x7fy", "a\x0cb", "a\x1cb",
                  "a\x00b", "nb\xa0sp", "cr\r", "\ufeffbom"):
            with self.subTest(v=v):
                text = exp.dump_front_matter({"title": v})
                self.assertTrue(text.isascii(), text)
                self.assertEqual(parse(text), {"title": v})

    def test_tricky_strings_round_trip(self):
        chars = "]{}&*!|>%@,?`[#:-'\" \n\r\t\\\x7f\x85\u2028"
        values = ["-5%", "x-y", "a:b", "C++", "a: b", "- x", "-", "x #y", "a#b",
                  "?", "? x", ":", "x:", "a:", "%x", "@x", "`x", "]x", ",x", "}x",
                  "x]", "x,y", "[]", "#", "' x", '"', "\\", "TRUE", "Off", "~x",
                  "a\tb", "   ", "\n", "x\r\ny", "a - b", "a ? b", "key: [v]"]
        values += [c for c in chars] + [c + "x" for c in chars] + [f"x{c}y" for c in chars]
        values += [f"x{c}" for c in chars] + [f"{c} x" for c in chars]
        for v in values:
            with self.subTest(v=v):
                self.assertEqual(parse(exp.dump_front_matter({"title": v})), {"title": v})
        self.assertEqual(exp.dump_front_matter({"title": "C++"}), "title: C++")


class NormaliseTest(unittest.TestCase):
    def test_empty_run_normalised(self):
        fm = exp.normalise(parse("runs:\n  r1:\n  r2:\n    zz: 1\n    status: running\n"))
        self.assertEqual(fm, {
            "runs": {
                "r1": {"host": None, "slurm": None, "where": None, "status": None,
                       "submitted": None, "checked": None, "note": None},
                "r2": {"host": None, "slurm": None, "where": None, "status": "running",
                       "submitted": None, "checked": None, "note": None, "zz": "1"},
            },
            "criteria": {}, "informed_by": []})

    def test_empty_containers(self):
        fm = exp.normalise(parse("title: T\ncriteria:\nruns:\ninformed_by:\n"))
        self.assertEqual(fm, {"title": "T", "criteria": {}, "runs": {}, "informed_by": []})

    def test_keeps_values(self):
        fm = {"criteria": {"confirm": "c"}, "informed_by": ["a"], "runs": {}}
        self.assertEqual(exp.normalise(fm), fm)


class RejectTest(unittest.TestCase):
    CASES = {
        "tab": "a:\tb\n",
        "tab indent": "a:\n\tb: c\n",
        "block list": "a:\n- x\n",
        "nested block list": "a:\n  - x\n",
        "anchor": "a: &x b\n",
        "alias": "a: *x\n",
        "tag": "a: !t b\n",
        "literal block": "a: |\n  text\n",
        "folded block": "a: >\n  text\n",
        "flow map": "a: {b: c}\n",
        "three levels": "runs:\n  r1:\n    x:\n      y: z\n",
        "odd indentation": "criteria:\n   confirm: c\n",
        "unexpected indentation": "a: b\n  c: d\n",
        "duplicate key": "a: b\na: c\n",
        "duplicate nested key": "runs:\n  r:\n    host: a\n    host: b\n",
        "list item with comma": 'informed_by: [a, "b,c"]\n',
        "empty list item": "informed_by: [a, , b]\n",
        "unterminated list": "informed_by: [a, b\n",
        "unterminated quote": 'a: "b\n',
        "junk after quote": 'a: "b" c\n',
        "not a key": "just text\n",
        "no space after colon": "a:b\n",
        "colon space in plain": "title: a: b\n",
        "dash space": "title: - x\n",
        "bare dash": "title: -\n",
        "at": "title: @x\n",
        "backtick": "title: `x\n",
        "percent": "title: %x\n",
        "close bracket": "title: ]x\n",
        "comma": "title: ,x\n",
        "close brace": "title: }x\n",
        "question": "title: ? x\n",
        "nested flow list": "informed_by: [a, [b]\n",
        "comment in flow list": "informed_by: [x #y, z]\n",
        "plain item with colon space": "informed_by: [a: b]\n",
        "plain ending in colon": "a: x:\n",
        "plain ending in colon before comment": "a: x: # c\n",
        "list item ending in colon": "informed_by: [a, b:]\n",
        "comment glued to flow list": "a: [x]#c\n",
        "comment glued to double quote": 'a: "x"#c\n',
        "comment glued to single quote": "a: 'x'#c\n",
    }

    def test_rejects(self):
        for name, text in self.CASES.items():
            with self.subTest(name), self.assertRaises(exp.FormatError):
                parse(text)

    def test_error_reports_line_number(self):
        for text, line in (("a: b\n\n# c\nd: &x\n", 4), ("a: b\nc:\td\n", 2),
                           ("a: b\na: c\n", 2), ("x\n", 1), ("a:\n    b: c\n", 2)):
            with self.subTest(text=text), self.assertRaisesRegex(
                    exp.FormatError, rf"^line {line}: "):
                parse(text)

    def test_writer_rejects_unrepresentable(self):
        for fm in ({"informed_by": ["a,b"]}, {"informed_by": ["a]"]},
                   {"informed_by": ["a#b"]}, {"informed_by": ["[a"]},
                   {"runs": {"r": {"x": {"y": "z"}}}}, {"title": 5}, {"bad key": "x"}):
            with self.subTest(fm=fm), self.assertRaises(exp.FormatError):
                exp.dump_front_matter(fm)


if __name__ == "__main__":
    unittest.main()
