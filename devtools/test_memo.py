#!/usr/bin/env python3
"""Tests of the memo mode.  python3 devtools/test_memo.py"""
import json
import os
import pathlib
import subprocess
import sys
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "ptools")]
import ask_check  # noqa: E402
import extras  # noqa: E402
import guides  # noqa: E402
import memo  # noqa: E402

SOURCES = [{"doc": "a.pdf", "place": "p.1", "says": "4 ft"}, {"doc": "b.pdf", "says": "5 ft"}]
POINTS = [{"id": "A1", "kind": "content", "ask": "the span"},
          {"id": "A2", "kind": "action", "ask": "close the case"},
          {"id": "L1", "kind": "lead", "ask": "two spans"}]
TEXT = "The governing span\nis 5 ft \u2013 drawing B, revision 2, replaces drawing A."


def kinds(task):
  return [g["name"] for g, _ in guides.select(task)]


class Mode(unittest.TestCase):

  def test_only_a_decision_on_a_record(self):
    self.assertTrue(memo.fits(kinds(
        "Verify the item against the record and issue the memo with your findings.")))
    self.assertFalse(memo.fits(kinds(
        "Size each beam and select the lightest section. Check the capacity and deflection.")))
    self.assertFalse(memo.fits(["review", "design"]))
    self.assertFalse(memo.fits([]))


class Brief(unittest.TestCase):

  def test_load_keeps_what_has_a_source(self):
    asks, leads = memo.load(json.dumps({
        "asks": [{"id": "9", "ask": "Give  the span", "kind": "content"},
                 {"ask": "give the span"}, {"kind": "file"}, "x", {"ask": "send", "kind": "odd"}],
        "leads": [{"kind": "disagree", "topic": "span", "sources": SOURCES},
                  {"kind": "disagree", "topic": "one source", "sources": SOURCES[:1]},
                  {"kind": "missing", "topic": "no test report"},
                  {"kind": "duty", "topic": "notice", "sources": [{"doc": "c.pdf"}]},
                  {"kind": "opinion", "topic": "x", "sources": SOURCES}]}))
    self.assertEqual([(a["id"], a["ask"], a["kind"]) for a in asks],
                     [("A1", "Give the span", "content"), ("A2", "send", "content")])
    self.assertEqual([(r["id"], r["topic"]) for r in leads],
                     [("L1", "span"), ("L2", "no test report")])

  def test_order_of_the_steps(self):
    rows = [{"id": "S1", "step": "close the breaker", "needs": ["the signed form"], "source": "P, 4.1"},
            {"id": "S2", "step": "test the relay", "needs": ["S1"], "source": "P, 4.2"},
            {"id": "S3", "step": "sign the form", "needs": ["S2"], "gives": ["The signed form"]},
            {"id": "S4", "step": "deliver", "needs": ["a truck"]}]
    leads = memo.order_leads(json.dumps({"steps": rows}), 5)
    self.assertEqual([(r["id"], r["kind"]) for r in leads], [("L5", "order"), ("L6", "order")])
    self.assertIn("LOOP", leads[0]["topic"])
    self.assertEqual(len(leads[0]["sources"]), 3)
    self.assertIn("a truck", leads[1]["topic"])
    self.assertIn("P, 4.1", memo.note([], leads))
    for text in ("", "[]", "{}", '{"steps": 3}', '{"steps": [3, {"id": "a"}]}',
                 json.dumps({"steps": rows[2:3] + [{"id": "S2", "step": "test"}]})):
      self.assertEqual(memo.order_leads(text), [], text)
    self.assertIn('"steps"', memo.brief_prompt())
    self.assertNotIn("steps:", memo.brief_prompt(False))

  def test_bad_files_give_nothing(self):
    for text in ("", "no", "[]", "{}", '{"asks": 3, "leads": {"a": 1}}',
                 '{"leads": [{"kind": "disagree", "topic": "t", "sources": 5}]}'):
      self.assertEqual(memo.load(text), ([], []), text)

  def test_messages(self):
    asks, leads = memo.load(json.dumps({
        "asks": [{"ask": "Give the span"}],
        "leads": [{"kind": "disagree", "topic": "span", "sources": SOURCES}]}))
    note = memo.note(asks, leads)
    self.assertIn("a.pdf, p.1: 4 ft", note)
    self.assertIn("can be wrong", note)
    self.assertIn("A1 (content) Give the span", memo.check_prompt(asks, leads))
    self.assertEqual(memo.check_prompt([], []), "")
    self.assertEqual(memo.open_note([]), "")
    self.assertIn("DECISION ON A RECORD", memo.note([], []))
    proof = extras.review_prompt("", "", proof="PROVE IT")
    self.assertIn("PROVE IT", proof)
    self.assertNotIn("PROVE IT", extras.review_prompt("", "", proof="PROVE IT", no_output=True))


class Proof(unittest.TestCase):

  def rows(self, **answers):
    good = {"A1": {"state": "done", "quote": "the governing span is 5 ft - drawing B"},
            "A2": {"state": "done", "where": "case 12"},
            "L1": {"state": "no_effect", "why": "drawing A is superseded, sheet 2"}}
    return [r[:4] for r in ask_check.judge(POINTS, {**good, **answers}, TEXT)]

  def test_proof(self):
    self.assertEqual(self.rows(), [])
    self.assertEqual(self.rows(A1={"state": "done", "quote": "the governing span is 6 ft here"}),
                     ["- A1"])
    self.assertEqual(self.rows(A1={"state": "done", "quote": "5 ft"}), ["- A1"])
    self.assertEqual(self.rows(A1={"state": "no_effect", "why": "a long reason with a source"}),
                     ["- A1"])
    self.assertEqual(self.rows(A2={"state": "done"}), ["- A2"])
    self.assertEqual(self.rows(L1={"state": "no_effect"}), ["- L1"])
    self.assertEqual(self.rows(A2={"state": "open", "why": "no access"}), ["- A2"])
    self.assertEqual(self.rows(L1=None, A2="x"), ["- A2", "- L1"])
    self.assertEqual(self.rows(A1={
        "state": "done", "quote": "The governing span ... replaces drawing A"}), [])
    self.assertEqual(len(ask_check.judge(POINTS, [], TEXT)), 3)

  def test_script_reads_a_word_file(self):
    try:
      import docx
    except ImportError:
      self.skipTest("no python-docx")
    with tempfile.TemporaryDirectory() as d:
      doc = docx.Document()
      doc.add_paragraph("The governing span is 5 ft.")
      doc.add_table(1, 2).rows[0].cells[1].text = "Close the case after the notice"
      doc.save(f"{d}/m.docx")
      points, answers = pathlib.Path(d, "p.json"), pathlib.Path(d, "a.json")
      points.write_text(json.dumps([POINTS[0], {**POINTS[2]}]))
      answers.write_text(json.dumps({
          "A1": {"state": "done", "quote": "governing span is 5 ft"},
          "L1": {"state": "done", "quote": "close the case after the notice"}}))
      code = ("import sys, ask_check; ask_check.ASKS = sys.argv[1]; "
              "sys.exit(ask_check.main(sys.argv[2:]))")
      r = subprocess.run([sys.executable, "-c", code, points, answers, f"{d}/m.docx"],
                         env={**os.environ, "PYTHONPATH": str(ROOT / "ptools")},
                         capture_output=True, text=True)
      self.assertEqual((r.returncode, r.stdout.split("\n")[0]),
                       (0, "ASK CHECK: 2 of 2 points have proof"), r.stderr)

  def test_finds_the_local_copy_of_an_uploaded_document(self):
    import asyncio
    import extras

    class Fake:
      async def exec(self, command, timeout_sec=0):
        return {"exit_code": 0, "output": "/tmp/verify.docx\n/tmp/w/Case_Memo.docx\n/tmp/in.pdf\n"}

    found = lambda text: asyncio.run(extras.uploaded_documents(Fake(), text))
    self.assertEqual(found("File it as case_memo.docx in the program folder."),
                     ["/tmp/w/Case_Memo.docx"])
    self.assertEqual(found("Issue the memo."), [])


if __name__ == "__main__":
  unittest.main()
