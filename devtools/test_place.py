#!/usr/bin/env python3
"""Checks of place, tables, markups and open limits.  python3 devtools/test_place.py
(needs ezdxf, openpyxl and pymupdf; a missing library skips its tests)"""
import csv
import importlib.util
import json
import os
import pathlib
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "ptools")]
import cross_tables  # noqa: E402
import doc_index  # noqa: E402
import extras  # noqa: E402
import limit_cover  # noqa: E402
import site_check as site  # noqa: E402

has = lambda m: importlib.util.find_spec(m) is not None


class Place(unittest.TestCase):

  ROAD = site.Shape("ROAD", [(10, -50), (20, -50), (20, 50), (10, 50)], True)

  def test_crossing(self):
    text = "\n".join(site.route_lines([(0, 0), (30, 0)], [self.ROAD]))
    self.assertIn("inside ROAD: 10.0 long", text)
    self.assertIn("90 degrees", text)
    text = "\n".join(site.route_lines([(0, 0), (30, 30)], [self.ROAD]))
    self.assertIn("inside ROAD: 14.1 long", text)
    self.assertIn("45 degrees", text)

  def test_distance_and_parallel(self):
    text = "\n".join(site.route_lines([(5, -20), (5, 20)], [self.ROAD]))
    self.assertIn("ROAD 5.0 parallel", text)
    self.assertNotIn("inside", text)
    self.assertIn("ROAD 7.0", "\n".join(site.point_lines((3, 0), [self.ROAD])))
    self.assertIn("inside ROAD", "\n".join(site.point_lines((15, 0), [self.ROAD])))

  def test_circle(self):
    zone = site.Shape("TREE", [(0, 0)], radius=5)
    self.assertIn("6.0 long", "\n".join(site.route_lines([(-9, 4), (9, 4)], [zone])))
    self.assertEqual(site.route_lines([(-9, 90), (9, 90)], [zone]), [])
    self.assertAlmostEqual(zone.gap((8, 0)), 3)

  def test_cells(self):
    self.assertEqual(len(site.points("280,640; 500,720")), 2)
    for text in ("2026-01-02", "12", "a,b", "1,200", "C01, C02"):
      self.assertFalse(site.ROUTE.match(text), text)
    rows = list(site.located(["id", "x_ft", "y_ft"], [["MH-1", "760", "620"], ["b", "", ""]]))
    self.assertEqual(rows, [("MH-1 760", [(760.0, 620.0)], False)])

  @unittest.skipUnless(has("ezdxf"), "no ezdxf")
  def test_auto(self):
    import dxf_draw
    with tempfile.TemporaryDirectory() as d:
      p = dxf_draw.Plan("ft")
      p.rect("LIMIT", 0, 0, 1000, 1000)
      p.zone("PAVEMENT", [(400, 0), (430, 0), (430, 1000), (400, 1000)], "ROAD A")
      p.save(f"{d}/plan.dxf")
      with open(f"{d}/index.json", "w") as f:
        json.dump({"root": d, "files": [{"path": "plan.dxf", "ext": ".dxf"}]}, f)
      with open(f"{d}/segments.csv", "w") as f:
        csv.writer(f).writerows([["item", "path"], ["C1", "100,500; 600,500"]])
      with open(f"{d}/points.csv", "w") as f:
        csv.writer(f).writerows([["tag", "x", "y"], ["MH-1", 390, 500]])
      text = site.auto([f"{d}/segments.csv", f"{d}/points.csv"], index=f"{d}/index.json")
      self.assertIn("inside PAVEMENT 'ROAD A': 30.0 long", text)
      self.assertIn("PAVEMENT 'ROAD A' 10.0", text)
      self.assertNotIn("LIMIT", text)


class Tables(unittest.TestCase):

  def test_two_values_of_one_id(self):
    a = ("a.csv", ["sheet_id", "action"], [["S-1", "new"], ["S-2", "old"], ["S-3", "old"]])
    b = ("b.csv", ["sheet_id", "action"], [["S-1", "new"], ["S-2", "new"], ["S-3", "old"]])
    out = cross_tables.report([a, b])
    self.assertEqual(len(out), 1)
    self.assertIn("DIFFERENT VALUE: action, 1 of 3", out[0])
    self.assertEqual(cross_tables.report([a, a]), [])

  def test_lists_and_totals(self):
    sheets = ("i.csv", ["sheet_id", "n"], [[f"S-{i}", i] for i in range(9)])
    notes = ("n.csv", ["note", "sheets"], [["x", "S-0; S-1; S-2; S-3"], ["y", "S-4; S-5; S-77"]])
    self.assertTrue(any("S-77".lower() in x for x in cross_tables.report([sheets, notes])))
    cost = ("c.csv", ["line", "usd"], [["a", 10], ["b", 20], ["total", 35]])
    self.assertIn("add to 30", cross_tables.report([cost])[0])
    cost[2][2][1] = 30
    self.assertEqual(cross_tables.report([cost]), [])


class Clauses(unittest.TestCase):

  def test_cited_clauses_of_a_long_standard(self):
    text = "cover per UFC 3-550-01 3-11.2.2 and 3-11.6, UFGS 33 71 02 3.7.9 governs; 4.2 no"
    self.assertEqual(limit_cover.cited_clauses("UFC_3-550-01_2016_C3", [text]),
                     {"3-11.2.2", "3-11.6"})
    self.assertEqual(limit_cover.cited_clauses("UFGS_33_71_02", [text]), {"3.7.9"})
    self.assertEqual(limit_cover.cited_clauses("UFC_3-501-01_2024", [text]), set())

  def test_stated_reads_only_the_cited_part(self):
    with tempfile.TemporaryDirectory() as d:
      os.mkdir(f"{d}/text")
      files = [("STD_12-3-4_2020.pdf", 300, "2-1\nOther.\nIt must not exceed 77 ft.\n"
                "5-2\nPlacing.\nThe distance must not exceed 400 ft.\n"),
               ("brief.pdf", 3, "Place them per STD 12-3-4 5-2.")]
      for i, (_, _, t) in enumerate(files):
        pathlib.Path(f"{d}/text/{i}.txt").write_text(t)
      ix = {"files": [{"path": n, "ext": ".pdf", "pages": p, "key": str(i)}
                      for i, (n, p, _) in enumerate(files)]}
      with patch.object(limit_cover, "TASK", f"{d}/none"):
        rows = limit_cover.stated(ix, d)
      self.assertEqual([(r["clause"], r["values"]) for r in rows], [("5-2", [400.0])])

  def test_register_rows_with_no_line(self):
    with tempfile.TemporaryDirectory() as d:
      os.mkdir(f"{d}/output")
      with open(f"{d}/output/constraint_register.csv", "w") as f:
        csv.writer(f).writerows([["document", "clause", "requirement", "value"],
                                 ["DC-02", "4.8", "cover", "24 in"], ["DC-02", "4.1", "gap", "5 ft"],
                                 ["DC-02", "4.9", "a duty", "required"]])
      with open(f"{d}/index.json", "w") as f:
        json.dump({"root": d, "files": []}, f)
      with patch.object(limit_cover, "START", f"{d}/none"):
        lines = limit_cover.register_report(["DC-02 4.1"], d)
      self.assertIn("1 values", lines[0])
      self.assertIn("4.8", lines[1])

  def test_clauses_with_no_row(self):
    import check_register
    with tempfile.TemporaryDirectory() as d:
      os.mkdir(f"{d}/text")
      files = [("STD_12-3-4_2020.txt", 300, "2-1 Other\nIt must be blue.\n"
                "5-2 Placing\nThe distance must not exceed 400 ft.\n"),
               ("OWNER-STD_Site_Works_Rules.txt", 3, "4.8 Cover\nPer STD 12-3-4 5-2.\n"
                "4.9 Lines\nMaximum span: 300 ft.\n4.10 Paint\nAny color.\n")]
      for i, (n, _, t) in enumerate(files):
        pathlib.Path(f"{d}/{n}").write_text(t)
        pathlib.Path(f"{d}/text/{i}.txt").write_text(t)
      ix = {"root": d, "files": [{"path": n, "ext": ".txt", "pages": p, "key": str(i), "flags": []}
                                 for i, (n, p, _) in enumerate(files)]}
      rows = [("STD 12-3-4", "9-9"), ("OWNER-STD Site Works Rules", "4.8")]
      out = check_register.without_row(ix, rows, d)
      self.assertEqual([x.split(":")[0] for x in out],
                       ["OWNER-STD_Site_Works_Rules.txt 4.9", "STD_12-3-4_2020.txt 5-2"])

  @unittest.skipUnless(has("openpyxl"), "no openpyxl")
  def test_register_as_a_sheet(self):
    import check_register
    import openpyxl
    with tempfile.TemporaryDirectory() as d:
      wb = openpyxl.Workbook()
      wb.active.append(["item", "qty"])
      ws = wb.create_sheet("Register")
      ws.append(["req_id", "document", "clause", "requirement", "value"])
      ws.append(["R-1", "DC-02", "4.8", None, "24 in"])
      wb.save(f"{d}/study.xlsx")
      name, rows = check_register.find(d)
      self.assertTrue(name.endswith("study.xlsx"))
      self.assertEqual(rows[1], ["R-1", "DC-02", "4.8", "", "24 in"])

  def test_not_binding_needs_a_reason(self):
    from limits import Limits
    L = Limits()
    with self.assertRaises(ValueError):
      L.not_binding("DC-02 4.9", "n/a")
    L.not_binding("DC-02 4.9", "no overhead line is delivered")
    self.assertEqual((L.sources, L.failed, L.lines), (["DC-02 4.9"], 0, []))


class Markups(unittest.TestCase):

  @unittest.skipUnless(has("pymupdf"), "no pymupdf")
  def test_markups_are_in_the_text(self):
    import pymupdf
    with tempfile.TemporaryDirectory() as d:
      doc = pymupdf.open()
      page = doc.new_page()
      page.insert_text((50, 50), "SHEET")
      a = page.add_rect_annot((10, 10, 60, 60))
      a.set_info(content="MOVE THE DUCT", title="", subject="Addition")
      a.update()
      doc.save(f"{d}/a.pdf")
      text = doc_index.pdf_pages(f"{d}/a.pdf")[0][0]
      self.assertIn("SHEET", text)
      self.assertIn("author: (none)", text)
      self.assertIn("text: MOVE THE DUCT", text)


class Note(unittest.TestCase):

  def test_review_carries_them(self):
    note = extras.limits_note("ok", "", "", site="ON THE PLAN x", tables="TOTAL: y")
    self.assertIn("ON THE PLAN x", note)
    self.assertIn("TOTAL: y", note)
    gap = "pass\nREGISTERED, NOT CHECKED: 2 values\nLIMITS: 3 checked, 0 failed"
    self.assertIn("REGISTERED", extras.limits_note("gap", gap, ""))


if __name__ == "__main__":
  unittest.main()
