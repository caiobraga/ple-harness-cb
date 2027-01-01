"""The checks before delivery: hard limits, overlaps in a model, 3D routes."""
import asyncio
import math
import pathlib
import subprocess
import sys
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "ptools")]
import engineering
import extras

DESIGN = "Design the frame. Every hard constraint must be met at the lowest cost."


class Local:
  """A task session whose container is this computer."""

  def __init__(self, workdir):
    self.workdir = str(workdir)

  async def exec(self, command, timeout_sec=60):
    r = subprocess.run(["sh", "-c", command], capture_output=True, text=True,
                       timeout=timeout_sec)
    return {"output": r.stdout}


class Limits(unittest.TestCase):

  def report(self, body, instruction=DESIGN):
    with tempfile.TemporaryDirectory() as d:
      d = pathlib.Path(d)
      (d / "value.txt").write_text("41")
      script = d / "check_limits.py"
      if body is not None:
        script.write_text(
            f"import sys; sys.path.insert(0, {str(ROOT / 'ptools')!r})\n"
            "from limits import Limits\nL = Limits()\n" + body + "\nL.finish()\n")
      before, extras.LIMITS = extras.LIMITS, str(script)
      # macOS has no `timeout`
      class S(Local):
        async def exec(self, command, timeout_sec=60):
          return await super().exec(command.replace("timeout 240 ", ""), timeout_sec)
      try:
        return asyncio.run(extras.limits_report(S(d), instruction))
      finally:
        extras.LIMITS = before

  READ = "v = float(open('value.txt').read())\n"

  def test_states(self):
    self.assertEqual(self.report(None)[0], "absent")
    self.assertEqual(self.report(None, "Reply to the letter.")[0], "")
    self.assertEqual(self.report("L.at_most('a', 1, 2, 'kW', 'D p.1')")[0], "typed")
    good = self.READ + "L.at_most('load', v, 45, 'kW', 'D p.1')"
    self.assertEqual(self.report(good)[0], "goal")
    self.assertEqual(self.report(
        good + "\nL.objective('cost', 9, 'min', tried=40)")[0], "ok")
    self.assertEqual(self.report(good, "Every hard constraint must be met.")[0], "ok")

  def test_failures(self):
    for line in ("L.at_most('load', v, 40, 'kW', 'D p.1')",
                 "L.at_least('gap', v, 42, 'm', 'D p.1')",
                 "L.at_most('load', float('nan'), 45, 'kW', 'D p.1')",
                 "L.at_most('load', None, 45, 'kW', 'D p.1')",
                 "L.at_most('load', v, 45, 'kW', '')",
                 "L.true('joined', False, 'D p.1')", "1/0", "pass"):
      state, text = self.report(self.READ + line)
      self.assertEqual(state, "fail", line)
      self.assertTrue(text, line)
    _, text = self.report(self.READ + "L.at_most('ok', 1, 2, 'm', 'D')\n"
                          "L.at_most('load', v, 40, 'kW', 'D p.1')")
    self.assertIn("FAIL | load", text)
    self.assertNotIn("| ok |", text)

  def test_note(self):
    for state in ("fail", "absent", "typed", "goal"):
      self.assertIn("check_limits.py", extras.limits_note(state, "x", ""))
    self.assertEqual(extras.limits_note("ok", "", ""), "")
    self.assertIn("OVERLAP", extras.limits_note("ok", "", "OVERLAP: 1"))
    self.assertIn("LIMIT-NOTE", extras.review_prompt("", "", limits="LIMIT-NOTE"))


class Network(unittest.TestCase):

  BOUNDS = (0, 0, 0, 10, 10, 4)

  def crosses(self, paths, boxes, clear):
    for p in paths:
      for a, b in zip(p, p[1:]):
        self.assertEqual(sum(x != y for x, y in zip(a, b)), 1)
        for o in boxes:
          if all(min(a[i], b[i]) < o[i+3] + clear - 1e-9 and
                 max(a[i], b[i]) > o[i] - clear + 1e-9 for i in range(3)):
            return True
    return False

  def test_around_a_wall(self):
    wall = [(4, -1, -1, 5, 8, 5)]
    paths = engineering.network3d([(1, 1, 1), (9, 1, 1)], self.BOUNDS, wall, 0.5)
    self.assertFalse(self.crosses(paths, wall, 0.5))
    self.assertAlmostEqual(engineering.total_length(paths), 8 + 2 * 7.5)

  def test_over_an_obstacle(self):
    box = [(4, -1, 0, 5, 11, 2)]
    paths = engineering.network3d([(1, 1, 1), (9, 1, 1)], self.BOUNDS, box, 0.25)
    self.assertAlmostEqual(engineering.total_length(paths), 8 + 2 * 1.25)

  def test_branches_are_joined(self):
    ends = [(1, 5, 1), (9, 5, 1), (5, 9, 1), (5, 1, 1)]
    paths = engineering.network3d(ends, self.BOUNDS, [])
    self.assertAlmostEqual(engineering.total_length(paths), 16)

  def test_no_route(self):
    with self.assertRaises(ValueError):
      engineering.network3d([(1, 1, 1), (9, 1, 1)], self.BOUNDS,
                            [(4, -1, -1, 5, 11, 5)])
    with self.assertRaises(ValueError):
      engineering.network3d([(1, 1, 1), (4.5, 1, 1)], self.BOUNDS,
                            [(4, 0, 0, 5, 2, 2)])

  def test_size(self):
    import time
    racks = [(1 + 2 * i, 1 + 2 * j, 0, 2 + 2 * i, 2 + 2 * j, 2)
             for i in range(12) for j in range(10)]
    start = time.time()
    paths = engineering.network3d(
        [(0, 0, 1), (25, 21, 1), (0, 21, 3), (25, 0, 3)], (0, 0, 0, 25, 21, 4),
        racks, 0.2)
    self.assertFalse(self.crosses(paths, racks, 0.2))
    self.assertLess(time.time() - start, 30)


class Clash(unittest.TestCase):

  def run_on(self, boxes):
    """boxes: (class, name, size x/y/z, origin, turn about z in degrees)."""
    try:
      import ifcopenshell
      import ifcopenshell.geom  # noqa: F401
    except ImportError:
      self.skipTest("ifcopenshell is not installed")
    f = ifcopenshell.file(schema="IFC4")
    point = lambda *c: f.createIfcCartesianPoint([float(x) for x in c])
    way = lambda *c: f.createIfcDirection([float(x) for x in c])
    unit = f.createIfcSIUnit(None, "LENGTHUNIT", None, "METRE")
    context = f.createIfcGeometricRepresentationContext(
        None, "Model", 3, 1e-6, f.createIfcAxis2Placement3D(point(0, 0, 0)))
    f.createIfcProject(ifcopenshell.guid.new(), None, "P", None, None, None,
                       None, [context], f.createIfcUnitAssignment([unit]))
    for kind, name, (x, y, z), at, turn in boxes:
      t = math.radians(turn)
      profile = f.createIfcRectangleProfileDef("AREA", None, None, float(x), float(y))
      if name.startswith("round"):
        profile = f.createIfcCircleProfileDef("AREA", None, None, float(x) / 2)
      solid = f.createIfcExtrudedAreaSolid(
          profile, f.createIfcAxis2Placement3D(point(0, 0, 0)), way(0, 0, 1), float(z))
      f.create_entity(
          kind, GlobalId=ifcopenshell.guid.new(), Name=name,
          ObjectPlacement=f.createIfcLocalPlacement(None, f.createIfcAxis2Placement3D(
              point(*at), way(0, 0, 1), way(math.cos(t), math.sin(t), 0))),
          Representation=f.createIfcProductDefinitionShape(None, None, [
              f.createIfcShapeRepresentation(context, "Body", "SweptSolid", [solid])]))
    with tempfile.TemporaryDirectory() as d:
      f.write(f"{d}/m.ifc")
      r = subprocess.run([sys.executable, str(ROOT / "ptools/clash.py"), f"{d}/m.ifc"],
                         capture_output=True, text=True, timeout=60)
    self.assertIn("CLASH:", r.stdout, r.stderr)
    return r.returncode, r.stdout

  def test_overlap_and_touch(self):
    code, out = self.run_on([("IfcColumn", "c", (1, 1, 3), (0, 0, 0), 0),
                             ("IfcPipeSegment", "p", (4, .2, .2), (0, 0, 1), 0)])
    self.assertEqual(code, 1, out)
    self.assertIn("1 overlaps", out)
    for kind, x, expected in (("IfcPipeSegment", 1, 1), ("IfcPipeSegment", 1.003, 0),
                              ("IfcSlab", 1, 0)):  # a slab may rest on a column
      code, out = self.run_on([("IfcColumn", "c", (1, 1, 3), (0, 0, 0), 0),
                               (kind, "p", (1, .2, .2), (x, 0, 1), 0)])
      self.assertEqual(code, expected, out)
      self.assertIn("0 overlaps", out)
      self.assertEqual("CONTACT: 1 items" in out, bool(expected), out)

  def test_tolerance(self):
    for shift, expected in ((.999, 0), (.997, 1)):
      code, out = self.run_on([("IfcColumn", "a", (1, 1, 3), (0, 0, 0), 0),
                               ("IfcColumn", "b", (1, 1, 3), (shift, 0, 0), 0)])
      self.assertEqual(code, expected, out)

  def test_turned_boxes_do_not_collide_by_their_bounds(self):
    code, out = self.run_on([("IfcColumn", "a", (4, .2, 1), (0, 0, 0), 45),
                             ("IfcColumn", "b", (4, .2, 1), (1, -1, 0), 45)])
    self.assertEqual(code, 0, out)
    self.assertIn("0 to look at", out)

  def test_round(self):
    for at, expected in ((.72, 0), (.6, 1)):
      code, out = self.run_on([("IfcPipeSegment", "round a", (1, 1, 1), (0, 0, 0), 0),
                               ("IfcPipeSegment", "round b", (1, 1, 1), (at, at, 0), 0)])
      self.assertEqual(code, expected, out)

  def test_same_service_joint_and_groups(self):
    pipe = "IfcPipeSegment"
    code, out = self.run_on([(pipe, "a", (4, .2, .2), (0, 0, 1), 0),
                             (pipe, "b", (.2, 4, .2), (2, 2, 1), 0)])
    self.assertEqual(code, 1, out)
    code, out = self.run_on([(pipe, "a", (4, .2, .2), (0, 0, 1), 0),
                             (pipe, "b", (.2, 4, .2), (1.9, 2.1, 1), 0),
                             (pipe, "c", (.2, 1, .2), (9, 9, 1), 0)])
    self.assertEqual(code, 0, out)
    self.assertIn("3 elements, 2 separate groups", out)


CRITERIA = """1 Scope
1.1 This document gives the criteria.
2 Rules
2.1 Deflection. The in-plane deflection of the roof must not
exceed 1.60 in.
2.2 Racks are to use not more than 14 rectangles in total.
2.3 The bearing shall be not less than 1.5 in at each support.
2.4 The colour is blue.
3 Notes
3.1 None.
"""


class Cover(unittest.TestCase):

  def setUp(self):
    import doc_index
    self.d = tempfile.TemporaryDirectory()
    root = pathlib.Path(self.d.name) / "project"
    root.mkdir()
    (root / "DC-02_Criteria_Rev2.txt").write_text(CRITERIA)
    self.ix = str(pathlib.Path(self.d.name) / "ix")
    subprocess.run([sys.executable, str(ROOT / "ptools/doc_index.py"), "build",
                    str(root), "--out", self.ix], check=True, capture_output=True)

  def tearDown(self):
    self.d.cleanup()

  def clauses(self, limits, sources):
    import limit_cover
    return " ".join(limit_cover.report(limits, sources, self.ix))

  def test_a_clause_is_covered_by_its_number_or_its_label(self):
    every = self.clauses([], [])
    for c in ("2.1:", "2.2:", "2.3:"):
      self.assertIn(c, every)
    self.assertNotIn("2.4:", every)
    left = self.clauses([1.6], ["DC-02 Criteria cl. 2.2", "XY-07 cl. 2.3"])
    self.assertNotIn("2.1:", left)
    self.assertNotIn("2.2:", left)
    self.assertNotIn("12.3", left)
    self.assertEqual(self.clauses([1.6, 14, 1.5], []), "")

  def test_label_is_not_a_part_of_another(self):
    left = self.clauses([], ["DC-02 cl. 12.1", "DC-02 cl. 2.11"])
    self.assertIn("2.1:", left)

  def test_no_index(self):
    import limit_cover
    self.assertEqual(limit_cover.report([], [], "/nonexistent"), [])

  def test_the_task_text_counts(self):
    import limit_cover
    task = pathlib.Path(self.d.name) / "task.md"
    task.write_text("Route the pipes. The slope must not be less than 1.25 %.")
    before, limit_cover.TASK = limit_cover.TASK, str(task)
    try:
      self.assertIn("1.25 %", " ".join(limit_cover.report([], [], "/nonexistent")))
      self.assertEqual(limit_cover.report([1.25], [], "/nonexistent"), [])
    finally:
      limit_cover.TASK = before


class Gap(unittest.TestCase):

  def test_state_and_note(self):
    class S:
      workdir = "/w"
      async def exec(self, command, timeout_sec=60):
        if "NO-LIMITS" in command:
          return {"output": "open('x')"}
        return {"output": "OBJECTIVE | cost | 9 (min) | 1 designs compared\n"
                "NOT COMPARED: 1 limits\n- DC-02 2.1: must not exceed 1.60 in\n"
                "LIMITS: 5 checked, 0 failed\n\nEXIT 0"}
    state, text = asyncio.run(extras.limits_report(S(), DESIGN))
    self.assertEqual(state, "gap")
    note = extras.limits_note(state, text, "")
    self.assertIn("1.60 in", note)
    self.assertIn("search over the alternatives", note)

  def test_task_text_and_library_note(self):
    task = pathlib.Path("/tmp/.ple_task.md")
    text = "Limite: \u2264 1.60 in; it's \"hard\" $HOME `x`\n"
    asyncio.run(extras.save_task(Local("/tmp"), text))
    self.assertEqual(task.read_text(), text)
    task.unlink()
    self.assertIn("Missing: ", asyncio.run(extras.modules_note(Local("/tmp"))))

  def test_unfinished(self):
    self.assertTrue(extras.unfinished(
        "The search found a better design. Let me verify and integrate it."))
    self.assertFalse(extras.unfinished("All files are written. Let me know if "
                                       "you want another format."))
    self.assertFalse(extras.unfinished("I delivered the plan. All limits pass."))


class Plane(unittest.TestCase):

  def setUp(self):
    try:
      import numpy  # noqa: F401
    except ImportError:
      self.skipTest("numpy")

  def test_shear_beam(self):
    # a diaphragm L x B with stiff bars and supports at both ends: the middle
    # moves w L^2 / (8 Gt B), and the end shear flow is w L / (2 B)
    n, L, B, Gt, w = 16, 160.0, 40.0, 20.0, 0.5
    m = engineering.PlaneModel()
    for i in range(n + 1):
      for j in (0, 1):
        m.node((i, j), i * L / n, j * B)
    for i in range(n + 1):
      m.bar((i, 0), (i, 1), 1e7)
      m.load((i, 0), 0, w * L / n / (2 if i in (0, n) else 1))
    for i in range(n):
      m.panel((i, 0), (i + 1, 0), (i + 1, 1), (i, 1), Gt)
      for j in (0, 1):
        m.bar((i, j), (i + 1, j), 1e7)
    for i in (0, n):
      m.spring((i, 0), "y", 1e6)
    m.spring((0, 0), "x", 1e6)
    r = m.solve(ground=1e-12)
    self.assertAlmostEqual(r["u"][(n // 2, 0)][1] / (w * L * L / (8 * Gt * B)), 1, 2)
    end = abs(r["panels"][0][2])
    self.assertAlmostEqual(end / (w * L / (2 * B) * (1 - 1 / n)), 1, 3)
    up = sum(f for _, _, axis, f in r["springs"] if axis == "y")
    self.assertAlmostEqual(up / (w * L), -1, 4)
    self.assertLess(r["ground"], 0.001)

  def test_truss_and_no_load_path(self):
    m = engineering.PlaneModel()
    m.node("a", 0, 0); m.node("b", 6, 0); m.node("c", 3, 4)
    for p, q in ("ab", "bc", "ac"):
      m.bar(p, q, 1000)
    m.spring("a", "x", 1e6); m.spring("a", "y", 1e6); m.spring("b", "y", 1e6)
    m.load("c", 0, -80)
    force = {(a, b): f for _, a, b, f in m.solve(ground=1e-9)["bars"]}
    self.assertAlmostEqual(force["a", "c"], -50, 2)
    self.assertAlmostEqual(force["a", "b"], 30, 2)
    m.springs = m.springs[:1]
    self.assertGreater(m.solve()["ground"], 0.02)


if __name__ == "__main__":
  unittest.main()
