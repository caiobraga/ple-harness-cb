#!/usr/bin/env python3
"""The work guides, their tools, and the tools for drawing sets, rules, take-off
and dates.  python3 devtools/test_guides.py"""
import asyncio
import datetime
import json
import os
import pathlib
import re
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "ptools")]
import catalog  # noqa: E402
import drawing_set as ds  # noqa: E402
import extras  # noqa: E402
import formulas as f  # noqa: E402
import guides  # noqa: E402
import rules  # noqa: E402

CASES = {
    "route": "Route the new water main from the pump house to the tank. Give the alignment as "
             "coordinates on the site plan, with each crossing and clearance.",
    "drawings": "The reviewers marked up the drawing set. Work each markup into the sheets, update "
                "the revision block and the sheet index, and re-issue the package.",
    "cost": "Prepare the take-off and a priced bill of materials, with labor, overhead and profit.",
    "design": "Size each beam and select the lightest section. Check the load combinations, the "
              "capacity and the deflection.",
    "review": "Verify the item against the record and issue the memo with your findings and the "
              "disposition.",
    "schedule": "Plan the pour sequence in three phases with crews, curing days and the critical path.",
    "model": "Deliver a coordinated model in IFC4, clash-free, with ducts and trays in the plenum.",
}


class Choice(unittest.TestCase):

  def names(self, task):
    return [g["name"] for g, _ in guides.select(task)]

  def test_each_kind_of_work(self):
    for name, task in CASES.items():
      self.assertEqual(self.names(task)[0], name, guides.scores(task)[:3])

  def test_two_kinds_and_none(self):
    self.assertEqual(set(self.names(CASES["route"] + " " + CASES["cost"])), {"route", "cost"})
    self.assertEqual(self.names("Tell me the color of the door."), [])
    self.assertEqual(guides.briefing("Tell me the color of the door."), "")

  def test_a_folder_name_does_not_choose(self):
    self.assertEqual(self.names("Work in `/data/route_estimate_ifc_model__blind/`. Tell me the color."), [])

  def test_never_more_than_three(self):
    self.assertLessEqual(len(self.names(" ".join(CASES.values()))), guides.MOST)

  def test_off(self):
    with tempfile.NamedTemporaryFile() as t, patch.object(guides, "OFF", t.name):
      self.assertEqual(guides.select(CASES["cost"]), [])


class Content(unittest.TestCase):

  def test_tools_exist(self):
    for g in guides.GUIDES:
      for t in g["tools"]:
        self.assertIn(t, catalog.BY_NAME, g["name"])

  def test_short_and_general(self):
    for g in guides.GUIDES:
      t = guides.text(g)
      self.assertLess(len(t), 1700, g["name"])
      # a guide teaches a method: no value, no clause number, no project name
      self.assertFalse(re.search(r"\d+(?:\.\d+)? ?(?:ft|in|mm|m|kV|USD|days)\b|\d+-\d+|UFC|UFGS", t),
                       g["name"])

  def test_the_guide_changes_the_tools(self):
    with patch.object(catalog, "missing", lambda t: []):
      tools = {k: [t["name"] for t, _ in catalog.select(v)] for k, v in CASES.items()}
      self.assertIn("site_check.py", tools["route"])
      self.assertIn("drawing_set.py", tools["drawings"])
      self.assertIn("formulas.cost_roll_up", tools["cost"])
      self.assertIn("clash.py", tools["model"])
      self.assertNotIn("drawing_set.py", tools["cost"])
      self.assertNotIn("clash.py", tools["review"])
      text = catalog.briefing(CASES["cost"])
      self.assertTrue(text.startswith("WORK GUIDES CHOSEN"))
      self.assertIn("TOOLS CHOSEN", text)
      self.assertNotIn("drawing_set.py", text)
      # a wrong choice does not close the door
      self.assertIn("catalog.py find", text)
      self.assertTrue(catalog.briefing("Tell me the color.").startswith("TOOLS CHOSEN"))

  def test_the_harness_reads_both_forms(self):
    class S:
      out = ""

      async def exec(self, command, timeout_sec=60):
        return {"output": self.out}
    s = S()
    for s.out in ("WORK GUIDES CHOSEN x", "TOOLS CHOSEN x"):
      self.assertIn(s.out, asyncio.run(extras.tools_note(s)))
    s.out = "Traceback"
    self.assertEqual(asyncio.run(extras.tools_note(s)), "")
    self.assertEqual(asyncio.run(extras.guides_reminder(s)), "")
    s.out = "- totals add up"
    note = asyncio.run(extras.guides_reminder(s))
    self.assertIn("totals add up", extras.review_prompt("", "", guides=note))


class Drawings(unittest.TestCase):

  MARK = ("[markup] Square | id: {} | author: {} | created: (none) | modified: x | subject: Add | "
          "color: 1 | at: 1,2,3,4 | text: MOVE")

  def docs(self):
    return [("cur/P_A-101.pdf", "PLAN\nA-101\nsee A-501\n" + self.MARK.format("MK-1", "J. Roe")),
            ("cur/P_A-501.pdf", "A-501\nS-301\n" + self.MARK.format("MK-9", "(none)")),
            ("cur/P_S-301.pdf", "S-301"), ("cur/P_M-101.pdf", "M-101"),
            ("log.xml", "MK-1 and MK-2")]

  def test_markups(self):
    rows = ds.markups(self.docs())
    self.assertEqual([(r["sheet"], r["id"], r["author"]) for r in rows],
                     [("A-101", "MK-1", "J. Roe"), ("A-501", "MK-9", "(none)")])
    self.assertEqual(rows[0]["text"], "MOVE")
    self.assertEqual(ds.compare_ids(rows, self.docs()), (["MK-9"], ["MK-2"]))

  def test_affected_goes_through_other_sheets(self):
    refs = ds.references(self.docs())
    self.assertEqual(refs["A-101"], ["A-501"])
    self.assertEqual(ds.affected(refs, ["S-301"]),
                     {"A-501": ["A-501", "S-301"], "A-101": ["A-101", "A-501", "S-301"]})
    self.assertEqual(ds.affected(refs, ["M-101"]), {})

  def test_a_loop_and_an_index_sheet(self):
    refs = {"A": ["B"], "B": ["A"], "C": [], "D": [], "E": [], "F": [], "G": ["A", "B", "C", "D", "E", "F"]}
    self.assertEqual(list(ds.affected(refs, ["B"])), ["A"])

  def test_sheet_of(self):
    for path, want in (("74213_BP-2_S-101.pdf", "S-101"), ("L-4 rev.pdf", "L-4"), ("notes.pdf", "")):
      self.assertEqual(ds.sheet_of(path), want)


class Rules(unittest.TestCase):

  def test_sentences(self):
    with tempfile.TemporaryDirectory() as d:
      os.mkdir(f"{d}/text")
      pathlib.Path(f"{d}/text/a.txt").write_text(
          "The pump is blue and new. Where the letter and the sheet differ, the letter governs. "
          "Volume controls are on the wall of the room.\n\nThe value of 9 is withdrawn from use.")
      ix = {"files": [{"path": "a.pdf", "key": "a", "ext": ".pdf", "pages": 1, "flags": []}]}
      out = rules.report(ix, d)
      self.assertEqual(len(out), 2, out)
      self.assertIn("letter governs", out[0])


class Numbers(unittest.TestCase):

  def test_duct_bank_and_trench(self):
    b = f.duct_bank(1, 2, 0.5, 0.25, 0.25, 10)
    self.assertAlmostEqual(b["width"], 1.75)
    self.assertAlmostEqual(b["height"], 1.0)
    self.assertAlmostEqual(b["volume"], 17.5 - 10 * 2 * 3.14159265 / 16, places=5)
    self.assertAlmostEqual(f.trench(10, 2, 4)["volume"], 80)
    self.assertAlmostEqual(f.trench(10, 2, 4, 1.5)["volume"], (2 + 14) / 2 * 40)

  def test_rebar(self):
    r = f.rebar({4: 4}, 90, ties=3, spacing=3, tie_length=8)
    self.assertAlmostEqual(r["longitudinal_lb"], 4 * 90 * .668)
    self.assertEqual(r["ties"], 31)
    self.assertAlmostEqual(r["ties_lb"], 31 * 8 * .376)
    self.assertAlmostEqual(f.rebar({5: 1}, 90, lap=2, stock=30)["total_lb"], 94 * 1.043)

  def test_cost(self):
    r = f.cost_roll_up(1000, [("oh", .1, "direct"), ("profit", .1, "running"), ("bond", .01, ["direct", "oh"])])
    self.assertAlmostEqual(r["profit"], 110)
    self.assertAlmostEqual(r["bond"], 11)
    self.assertAlmostEqual(r["total"], 1221)

  def test_days(self):
    d = datetime.date
    self.assertEqual(f.add_days("2026-07-01", 30), d(2026, 7, 31))
    self.assertEqual(f.add_days("2026-07-02", 1, True, ["2026-07-03"]), d(2026, 7, 6))
    self.assertEqual(f.add_days("2026-07-06", -1, True), d(2026, 7, 3))
    self.assertEqual(f.add_days("2026-07-01", 1, count_start=True), d(2026, 7, 1))
    self.assertEqual(f.days_between("2026-07-01", "2026-07-10"), 9)
    self.assertEqual(f.days_between("2026-07-03", "2026-07-06", True), 1)
    self.assertEqual(f.days_between("2026-07-10", "2026-07-01"), -9)


if __name__ == "__main__":
  unittest.main()
