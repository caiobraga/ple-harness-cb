#!/usr/bin/env python3
"""Tests of the second reader and the early checks.  python3 devtools/test_second.py"""
import asyncio
import json
import pathlib
import sys
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import extras  # noqa: E402
import guards  # noqa: E402
import second  # noqa: E402


def fact(**more):
  return {"id": "F1", "ask": "span", "kind": "value", "expect": 10, "unit": "ft",
          "source": "Spec p.2", **more}


def result(found, **more):
  facts = second.load(json.dumps([fact(**more)]))
  agree, differ, absent = second.compare(
      facts, json.dumps({"F1": {"found": found, "place": "a.csv row 2"}}))
  return "agree" if agree else "differ" if differ else "absent" if absent else "none"


class Facts(unittest.TestCase):

  def test_load_drops_what_cannot_be_checked(self):
    bad = [fact(source=""), fact(kind="guess"), fact(expect="about ten"), fact(expect=None),
           fact(kind="pattern", expect="("), fact(kind="set", expect=[]), "x", fact(ask=""),
           fact(expect=True), fact(expect=float("nan"))]
    self.assertEqual(second.load(json.dumps(bad)), [])
    for text in ("", "no", "{}", "null", "3"):
      self.assertEqual(second.load(text), [])
    self.assertEqual(len(second.load(json.dumps([fact(), fact()]))), 1)  # one id, one fact
    self.assertEqual(len(second.load(json.dumps([fact(id=str(i)) for i in range(60)]))),
                     second.MOST)
    self.assertEqual(second.load(json.dumps({"facts": [fact(expect="1,250")]}))[0]["expect"], 1250)

  def test_tolerance_has_bounds(self):
    self.assertEqual(second.load(json.dumps([fact(tol=5)]))[0]["tol"], 0.05)
    self.assertEqual(second.load(json.dumps([fact(tol=0)]))[0]["tol"], 0.001)

  def test_numbers(self):
    self.assertEqual(result(10.05), "agree")
    self.assertEqual(result("10.0"), "agree")
    self.assertEqual(result(10.5), "differ")
    self.assertEqual(result([10, 11]), "differ")
    self.assertEqual(result(None), "absent")
    self.assertEqual(result("see plan"), "none")  # not comparable: no false alarm
    self.assertEqual(result(0, expect=0), "agree")
    self.assertEqual(result(1, expect=0, kind="max"), "differ")

  def test_bounds_look_at_every_row(self):
    self.assertEqual(result([12, 10], kind="min"), "agree")
    self.assertEqual(result([12, 9], kind="min"), "differ")
    self.assertEqual(result([2, 10], kind="max"), "agree")
    self.assertEqual(result([2, 11], kind="max"), "differ")

  def test_names(self):
    rule = dict(kind="pattern", expect=r"[A-Z]-\d{3}[A-Z]")
    self.assertEqual(result(["Q-410A", "Q-411B"], **rule), "agree")
    self.assertEqual(result(["Q-410A", "Q-412"], **rule), "differ")
    self.assertEqual(result(" Type  B ", kind="text", expect="type b"), "agree")
    self.assertEqual(result(["b", "a"], kind="set", expect=["A", "B"]), "agree")
    self.assertEqual(result(["a"], kind="set", expect=["A", "B"]), "differ")

  def test_bad_output_is_no_difference(self):
    facts = second.load(json.dumps([fact()]))
    for text in ("", "Traceback", "[]", "{broken}", '{"F1": 3}', '{"F9": {"found": 1}}'):
      self.assertEqual(second.compare(facts, text), (0, [], []))

  def test_note(self):
    self.assertEqual(second.note([], []), "")
    text = second.note(["- a"] * 40, ["- b"] * 40)
    self.assertEqual(text.count("- a"), second.ROWS)
    self.assertIn("it can be either", text)

  def test_the_reader_does_not_see_its_values_as_the_goal(self):
    text = second.read_prompt(second.load(json.dumps([fact(expect=98.76)])), "a.csv: OK")
    self.assertNotIn("98.76", text)

  def test_a_script_that_opens_nothing_is_refused(self):
    class S:
      text = "print({'F1': {'found': 10}})"
      async def exec(self, command, timeout_sec=60):
        return {"output": self.text}
    s = S()
    self.assertEqual(asyncio.run(second.script_of(s)), "")
    s.text = "import json; d = json.load(open('a.json'))"
    self.assertEqual(asyncio.run(second.script_of(s)), s.text)


class Guards(unittest.TestCase):

  def guard(self):
    return guards.Guard("Do the task.", "/app", ["/app/project"])

  def test_the_authors_counts_come_back(self):
    g = self.guard()
    g.note_after("ls", None, "x" * 9000)
    kept = g.set_apart()
    for _ in range(9):
      g.note_after("ls", None, "x" * 9000)
    g.end_apart(kept)
    self.assertEqual((g.commands, g.repeats, g.reader), (1, 1, False))
    self.assertEqual(list(g.outputs.values()), [1])

  def test_early_report_is_added_once_and_only_for_the_author(self):
    g = self.guard()
    kept = g.set_apart()
    g.pending = "REPORT"
    self.assertNotIn("REPORT", g.note_after("a", None))
    g.end_apart(kept)
    self.assertIn("REPORT", g.note_after("b", None))
    self.assertNotIn("REPORT", g.note_after("c", None))

  def test_a_checker_does_no_app_action(self):
    call = lambda name: json.dumps({"id": 1, "method": "tools/call", "params": {
        "name": name, "arguments": {}}}).encode()
    g = self.guard()
    g.set_apart()
    self.assertIsNotNone(g.check_mcp(call("send_email")))
    self.assertIsNone(g.check_mcp(call("list_emails")))

  def test_a_checker_writes_only_in_its_folder(self):
    class S:
      workdir, saved = "/app", []
      async def log(self, text): pass
      async def write_file(self, path, data, append=False): self.saved.append(path)
    s, g = S(), self.guard()
    g.set_apart()
    guarded = guards.GuardedSession(s, g)
    for path in ("out.txt", "/app/out.txt", "/tmp/../app/out.txt", "/tmp/calc.py"):
      with self.assertRaises(Exception):
        asyncio.run(guarded.write_file(path, "x"))
    asyncio.run(guarded.write_file("/tmp/.ple_second/a.json", "[]"))
    self.assertEqual(s.saved, ["/tmp/.ple_second/a.json"])


class Early(unittest.TestCase):

  def test_note(self):
    self.assertEqual(extras.first_note(""), "")
    text = extras.first_note("line\n" * 9000)
    self.assertLess(len(text), extras.FIRST_MOST + 500)
    self.assertIn("(cut;", text)

  def test_review_carries_the_differences(self):
    self.assertIn("DIFF-1", extras.review_prompt("", "", second="DIFF-1"))


if __name__ == "__main__":
  unittest.main()
