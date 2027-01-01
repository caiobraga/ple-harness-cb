#!/usr/bin/env python3
"""Runs every example of the catalogue and checks the calculations against known
values.  python3 devtools/test_catalog.py  (needs numpy, openpyxl, ezdxf,
python-docx and ifcopenshell; a missing library skips its cards and says so)"""
import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PT = os.path.join(ROOT, "ptools")
sys.path.insert(0, PT)
import catalog  # noqa: E402
import check_columns  # noqa: E402
import check_names  # noqa: E402
import check_register  # noqa: E402
import formulas as f  # noqa: E402
import ifc_model as model  # noqa: E402


class Cards(unittest.TestCase):

  def test_every_example_runs(self):
    for t in catalog.TOOLS:
      with self.subTest(t["name"]):
        if catalog.missing(t):
          print("skipped, no", catalog.missing(t), t["name"])
          continue
        if t["example"].startswith("python3 "):  # a command: its script exists
          script = os.path.basename(t["example"].split()[1])
          self.assertTrue(os.path.exists(os.path.join(PT, script)), script)
          continue
        self.assertTrue(callable(catalog.target(t)))
        r = subprocess.run([sys.executable, "-c", t["example"]], capture_output=True,
                           text=True, cwd=tempfile.gettempdir(),
                           env={**os.environ, "PYTHONPATH": PT})
        self.assertEqual(r.returncode, 0, r.stderr[-600:])

  def test_cards_are_complete_and_short(self):
    self.assertEqual(len(catalog.BY_NAME), len(catalog.TOOLS))
    for t in catalog.TOOLS:
      self.assertTrue(t["what"] and t["when"] and t["example"], t["name"])
      self.assertLess(len(catalog.card(t, full=False)), 1300, t["name"])

  def test_choice(self):
    names = lambda text, d="": [t["name"] for t, _ in catalog.select(text, d)]
    catalog.missing, old = (lambda t: []), catalog.missing
    try:
      a = names("Deliver plan.dxf and schedule.xlsx for the roof diaphragm.")
      self.assertTrue({"dxf_draw.Plan", "sheets.write_book", "engineering.PlaneModel"} <= set(a))
      b = names("Write memo.docx on the settlement of the footing.")
      self.assertIn("formulas.consolidation", b)
      self.assertNotIn("dxf_draw.Plan", b)
      self.assertLessEqual(len(names("beam pump feeder .dxf .ifc .xlsx .docx settlement "
                                     "spillway earthwork register minimize")), catalog.MOST)
      self.assertIn("limits.Limits", names(""))
    finally:
      catalog.missing = old


class Formulas(unittest.TestCase):

  def near(self, a, b, tol=.005):
    self.assertLess(abs(a - b), tol * max(1e-9, abs(b)), f"{a} is not near {b}")

  def test_beams(self):
    r = f.beam(10, [(0, "pin"), (10, "pin")], lines=[(0, 10, 2)], EI=1000)
    self.near(r["M_max"], 25), self.near(r["y_max"], 5 * 2 * 1e4 / 384 / 1000)
    r = f.beam(20, [(0, "pin"), (10, "pin"), (20, "pin")], lines=[(0, 20, 2)])
    self.near(r["M_min"], -25), self.near(r["reactions"][10], 25)
    r = f.beam(4, [(0, "fix")], points=[(4, 3)], EI=1000)
    self.near(r["M_min"], -12), self.near(r["y_max"], .064)
    self.assertLess(abs(r["M_max"]), 1e-6)
    r = f.beam(8, [(0, "fix"), (8, "fix")], points=[(4, 16)], EI=100)
    self.near(r["M_max"], 16), self.near(r["M_min"], -16)
    r = f.beam(12, [(0, "pin"), (10, "pin")], points=[(12, 5)])  # overhang
    self.near(r["M_min"], -10), self.near(r["reactions"][0], -1)

  def test_sections(self):
    self.near(f.section("pipe", 6.625, .280)["I"], 28.1)  # NPS 6 schedule 40
    self.near(f.section("rect", 2, 6)["S"], 12)
    p = f.polygon([(0, 0), (4, 0), (4, 2), (0, 2)])
    self.near(p["Ix"], 8 / 3), self.near(p["x"], 2)

  def test_water(self):
    self.near(f.pipe_loss(.02, .1, 100, 0)["f"], .0149, .02)      # Moody, smooth
    self.near(f.hazen_williams(100, 4.026, 100, 120), .3680, .02)
    y = f.open_channel(20, .013, .001, 5)
    self.near(y["critical_depth"], (16 / f.G)**(1 / 3))
    self.near(f.pump_power(.1, 10, 1, 1000), 9.80665)

  def test_electrical(self):
    self.near(f.three_phase_current(1000, 480), 1202.8)
    i = f.fault_current(480, [f.transformer_impedance(1000, 480, 5.75, 6)])
    self.near(i["amps"], 1202.8 / .0575), self.near(i["x_over_r"], 6)
    v = f.voltage_drop(480, 100, .1, 0, 1, 1)
    self.near(v["drop"], 17.32), self.near(v["exact_drop"], 17.32)
    self.near(f.voltage_drop(120, 10, .1, 0, 1, 1, phases=1)["drop"], 2)

  def test_soil(self):
    self.near(f.stress_under_corner(1, 1, 1, 1), .1752)
    self.near(4 * f.stress_under_corner(1, 5, 5, .5), 1)          # just under the load
    s, _ = f.consolidation([dict(H=1, e0=1, Cc=.2, Cr=.02, s0=100, ds=100, pc=100)])
    self.near(s, .5 * .2 * .30103)

  def test_cost_time_quantities(self):
    self.near(f.annual_present_value(.03, 20), 14.8775)
    self.near(f.annual_present_value(.03, 20, 1, .03), 20)
    out, end, crit = f.critical_path({"a": (3, []), "b": (2, ["a"]), "c": (4, ["a"]),
                                      "d": (1, ["b", "c"])})
    self.assertEqual((end, crit, out["b"]["float"]), (8, ["a", "c", "d"], 2))
    self.assertEqual(f.grid_volume([[1, 1], [1, 1]], [[0, 0], [0, 0]], 50), (50, 0))
    self.near(f.end_area_volume([(0, 10), (50, 14)]), 600)
    with self.assertRaises(ValueError):
      f.critical_path({"a": (1, ["b"]), "b": (1, ["a"])})

  def test_numbers(self):
    self.assertEqual((f.round_half_up(2.5), f.round_half_up(1.005, 2)), (3, 1.01))
    self.assertEqual(f.significant(.012345), .0123)
    self.near(f.convert(212, "F", "C"), 100), self.near(f.convert(1, "tonR", "kW"), 3.517)
    with self.assertRaises(ValueError):
      f.convert(1, "psf", "kip")
    g = f.grid_convergence(6.063, 5.972, 5.863, 1.5, 1.333)       # NASA/ASME example
    self.near(g["extrapolated"], 6.1685), self.near(g["gci_fine_pct"], 2.17)


class Model(unittest.TestCase):

  def overlap(self, a, b):
    return all(min(a[i + 3], b[i + 3]) - max(a[i], b[i]) > 1e-9 for i in range(3))

  def test_runs_meet_at_the_faces(self):
    s = model.segments([[(0, 0, 3), (6, 0, 3), (6, 5, 3), (6, 5, 1)], [(3, 0, 3), (3, 4, 3)],
                        [(2, 0, 3), (4, 0, 3), (4, -3, 3)]][:2], .2)
    self.assertEqual(len(s), 4)
    for i, a in enumerate(s):
      for b in s[i + 1:]:
        self.assertFalse(self.overlap(a, b), (a, b))
    self.assertAlmostEqual(s[1][1], .1)                           # starts at the face
    self.assertAlmostEqual(s[3][1], .1)                           # so does the branch
    with self.assertRaises(ValueError):
      model.segments([[(0, 0, 0), (1, 1, 0)]], .2)


@unittest.skipIf(importlib.util.find_spec("numpy") is None, "no numpy")
class Diaphragm(unittest.TestCase):

  def model(self, **k):
    from engineering import PlaneModel
    m = PlaneModel.grid(range(0, 121, 10), range(0, 61, 10), 300, 2e5, 9e4, 7e4, **k)
    for x in (30, 60):
      m.spring((x, 0), "x", 600), m.spring((x, 60), "x", 600)
    m.spring((0, 30), "y", 600), m.spring((120, 30), "y", 600)
    return m

  def forces(self, r, axis):
    return sum(f for _, _, a, f in r["springs"] if a == axis)

  def test_loads_balance_and_shear_is_right(self):
    for load in ("wind", "area_load"):
      m = self.model()
      getattr(m, load)("y", 100)
      r = m.solve()
      self.assertAlmostEqual(self.forces(r, "y"), -100, 2)
      self.assertEqual(r["notes"], [])
      self.assertLess(r["ground"], 1e-3)
    # a simple span between two equal walls: half of the load over the depth
    m = self.model()
    m.area_load("y", 100)
    mean = [abs(q) for _, c, q in m.solve()["panels"] if c[0][0] == 0]
    self.assertAlmostEqual(sum(mean) * 10, 50 * 11 / 12, 0)

  def test_wind_enters_at_the_perpendicular_edges(self):
    m = self.model()
    m.wind("x", 80)
    loaded = {n[0] for n, f in m.f.items() if f[0]}
    self.assertEqual(loaded, {0, 120})
    self.assertAlmostEqual(sum(f[0] for f in m.f.values()), 80)

  def test_wind_on_the_wrong_walls_is_reported(self):
    m = self.model()
    for x in range(0, 121, 10):
      m.load((x, 0), 3, 0), m.load((x, 60), 3, 0)
    self.assertIn("perpendicular", " ".join(m.solve()["notes"]))

  def test_couple_and_holes(self):
    m = self.model(holes=[(40, 20, 60, 40)])
    self.assertEqual(len(m.panels), 12 * 6 - 4)
    # a hole between the lines takes out each panel that it cuts, and nothing leaks
    cut = self.model(holes=[(42, 22, 58, 38)])
    self.assertEqual(len(cut.panels), 12 * 6 - 4)
    cut.wind("x", 80)
    r = cut.solve()
    self.assertEqual(r["notes"], [])
    self.assertAlmostEqual(self.forces(r, "x"), -80, 2)
    self.assertNotIn((50, 30), m.at)
    m.couple(500)
    f = m.f
    self.assertAlmostEqual(sum(v[0] for v in f.values()), 0)
    self.assertAlmostEqual(sum(n[0] * v[1] - n[1] * v[0] for n, v in f.items()), 500)
    from engineering import PlaneModel
    with self.assertRaises(ValueError):  # a line with no member
      PlaneModel.grid([0, 10, 20], [0, 5, 10], 300, lambda y: 0 if y == 5 else 1e5, 1e5)

  def test_series_and_rigid_supports(self):
    from engineering import PlaneModel
    self.assertAlmostEqual(PlaneModel.series([(10, 20), (10, 60)]), 30)
    m = self.model()
    m.area_load("y", 100)
    top = lambda r: max(abs(u[1]) for u in r["u"].values())
    self.assertLess(top(m.solve(rigid_springs=True)), top(m.solve()))


class Names(unittest.TestCase):

  def test_shortened_name(self):
    with tempfile.TemporaryDirectory() as d:
      os.makedirs(os.path.join(d, "ix", "text"))
      with open(os.path.join(d, "ix", "index.json"), "w") as h:
        json.dump({"files": [{"key": "a"}]}, h)
      with open(os.path.join(d, "ix", "text", "a.txt"), "w") as h:
        h.write("Sidelap connector SCREW-10 at PUMP-2. Class HIGH.")
      path = os.path.join(d, "s.csv")
      with open(path, "w") as h:
        h.write("zone,kind\nZ1,SCREW\nZ2,SCREW-10\nZ3,HIGH\nPUMP_2,x\n")
      lines = "\n".join(check_names.check([path], os.path.join(d, "ix")))
      self.assertIn("'SCREW'", lines), self.assertIn("'PUMP_2'", lines)
      self.assertEqual(lines.count("\n"), 1, lines)


class Tables(unittest.TestCase):

  def test_columns_next_to_the_task(self):
    task = ("* **Bands**: `id`, `from_ft`, `to_ft` - one row each. `from_ft` and `to_ft` "
            "run from the face outwards.\n\n**Conventions.** A cell that touches an "
            "opening carries no deck.\n")
    lines = "\n".join(check_columns.compare(
        task, [("t.xlsx Bands", ["id", "from_ft", "to_ft"], [("A", 41, 60)])]))
    self.assertIn("from the face outwards", lines), self.assertIn("from_ft: 41", lines)
    self.assertIn("touches an opening", lines)
    self.assertEqual(check_columns.compare("Write a memo.", [("t", ["id"], [("A",)])]), [])

  def test_joined_register_values(self):
    joined = lambda v: bool(check_register.faults("DC-01", "5.1", v))
    for v in ("Ce = 0.90 + Ct = 1.0", "not more than 2 gages + 3 patterns", "38 kip; 58 kip"):
      self.assertTrue(joined(v), v)
    for v in ("gamma = 0.13 pg + 14 = 22.19 pcf", "0.9D + 1.0W", "a = min(0.1 x 180 + 0.4 x "
              "32) = 12.8 ft", "GCpi = +/- 0.18", "joist EA = 87,580 kip"):
      self.assertFalse(joined(v), v)
    self.assertEqual(check_register.row_limit("Only the first 150 rows are read."), 150)
    self.assertEqual(check_register.row_limit("one row per item"), 0)

  def test_register_value_that_points_elsewhere(self):
    far = lambda v: any("elsewhere" in x for x in check_register.faults("DC-01", "5.1", v))
    for v in ("see Pulls", "per RFP 3.7", "dates", "Varies", "See Markups"):
      self.assertTrue(far(v), v)
    for v in ("50", "45 kW", "CEDB required", "", "none permitted", "lowest total cost"):
      self.assertFalse(far(v), v)


if __name__ == "__main__":
  unittest.main()
