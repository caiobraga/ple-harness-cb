#!/usr/bin/env python3
"""Hydraulics against published or closed-form values; the order of steps.
python3 devtools/test_hydraulics.py"""
import math
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "ptools"))
import hydraulics as h  # noqa: E402
import sequence  # noqa: E402


class Hydraulics(unittest.TestCase):

  def near(self, a, b, tol=.005):
    self.assertLess(abs(a - b), tol * max(1e-9, abs(b)), f"{a} is not near {b}")

  def test_outlets(self):
    self.near(h.weir(1, 20, 3.0), 60)
    self.near(h.weir(4, 10, 3.33, contractions=2), 3.33 * 9.2 * 8)
    self.near(h.weir_head(h.weir(1.7, 25, 2.8, side=3), 25, 2.8, side=3), 1.7, 1e-6)
    self.near(h.v_notch(1, 90), 2.48, .01)       # the usual 2.48 to 2.5 H^2.5
    self.near(h.v_notch(1, 90, metric=True), 1.37, .01)
    self.near(h.orifice(4, 1), .6 * math.sqrt(2 * 32.174 * 4))
    self.assertEqual(h.weir(-1, 20, 3.0), 0)
    self.near(h.riser(10.1, 10, 12, 9, 3.3), 3.3 * 12 * .1**1.5)
    self.near(h.riser(14, 10, 12, 9, 3.3), .6 * 9 * math.sqrt(2 * 32.174 * 4))
    with self.assertRaises(ValueError):
      h.weir(1, 0, 3)

  def test_runoff(self):
    self.near(h.runoff_depth(6.0, 75), 3.28, .005)    # TR-55 example 2-1, CN 75, 6.0 in
    self.assertEqual(h.runoff_depth(.3, 75), 0)
    self.near(h.composite_cn([(75, 61), (100, 74), (75, 80)]), 71.9)
    self.near(h.sheet_flow_hours(.24, 100, 3.6, .01), .30, .02)  # TR-55 example 3-1
    self.near(h.shallow_flow_hours(1400, .01), .24, .02)
    unit = h.unit_hydrograph(640, 1.0, .1)
    self.near(max(unit), 484 / .65, .01)
    self.near(sum(unit) * 360 / (640 * 43560 / 12), 1, .02)   # one inch on the basin
    rain = [min(6, .2 * i) for i in range(60)]
    flow = h.scs_hydrograph(rain, 75, 640, 1.0, .1)
    self.near(sum(flow) * 360 / (640 * 43560 / 12), h.runoff_depth(5.9999999, 75), .001)

  def test_pond(self):
    # a linear reservoir S = K O has the exact answer O = I (1 - exp(-t/K))
    K, rows = 3600, [(0, 0), (100, 360000)]
    r = h.route_pond([50] * 61, 60, rows, lambda z: z, 0)
    self.near(r["rows"][-1][2], 50 * (1 - math.exp(-1)), .0005)
    self.assertTrue(r["peak_at_end"])
    self.assertLess(abs(r["volume_error"]), 1e-9)
    wave = [0, 20, 60, 100, 80, 50, 30, 10, 0, 0, 0, 0]
    r = h.route_pond(wave, 600, rows, lambda z: z, 0, substeps=4)
    self.assertFalse(r["peak_at_end"])
    self.assertLess(r["peak_out"], 100)
    i = next(n for n, x in enumerate(r["rows"]) if x[3] == r["peak_stage"])
    self.assertLess(abs(r["rows"][i][1] - r["rows"][i][2]), 12)  # the peak is on the falling limb
    with self.assertRaises(ValueError):
      h.route_pond([500] * 50, 600, rows, lambda z: 0, 0)

  def test_storage_and_freeboard(self):
    self.assertEqual(h.storage([(10, 100), (12, 300)])[-1], (12, 400))
    self.near(h.storage([(0, 0), (3, 9)], conic=True)[-1][1], 9)
    self.near(h.freeboard(100, 98.4, 1)["margin"], .6)
    self.assertFalse(h.freeboard(100, 99.5, 1)["ok"])

  def test_channels(self):
    r = h.hydraulic_jump(1, 3 * math.sqrt(32.174))
    self.near(r["froude"], 3), self.near(r["depth"], (math.sqrt(73) - 1) / 2)
    self.assertFalse(h.hydraulic_jump(4, 2)["jump"])
    self.near(h.full_pipe(2, .01, .013)["flow"], 22.6, .01)   # 24 in at 1 %, n .013
    c = h.culvert_outlet_control(70, 4, 100, .012, .5, 0, 1)
    v = 70 / (math.pi * 4)
    self.near(c["loss"], (1.5 + 29 * .012**2 * 100) * v * v / 64.348)
    self.assertTrue(2 < c["critical_depth"] < 3)


class Order(unittest.TestCase):

  def test_loop_by_id_and_by_words(self):
    rows = [{"id": "S1", "step": "open valve", "needs": ["pressure"]},
            {"id": "S2", "step": "start pump", "needs": ["S3"], "gives": ["Pressure"]},
            {"id": "S3", "step": "prove flow", "needs": ["S1"]},
            {"id": "S4", "step": "sign", "needs": ["S3"]}]
    lines = sequence.report(rows)
    self.assertEqual(len(lines), 1)
    self.assertTrue(lines[0].startswith("LOOP") and "S4" not in lines[0])
    rows.append({"id": "S5", "step": "use the spare pump", "gives": ["pressure"]})
    self.assertEqual(sequence.report(rows), [])   # another step gives it

  def test_need_with_no_step(self):
    lines = sequence.report([{"id": 1, "step": "a", "needs": ["the permit"]}])
    self.assertEqual(lines, ["NO STEP GIVES: 1 (a) needs: the permit"])

  def test_bad_input(self):
    for rows in (None, 3, [], [3], [{"id": "x"}], [{"id": "a", "step": "b", "needs": "c"}]):
      self.assertEqual(sequence.report(rows), [])
    self.assertEqual(len(sequence.report([{"id": "a", "step": "b", "needs": ["a"]}])), 1)


if __name__ == "__main__":
  unittest.main()
