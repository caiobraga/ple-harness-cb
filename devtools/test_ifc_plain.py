#!/usr/bin/env python3
"""The IFC writer and reader without ifcopenshell, and the contact rule.
python3 devtools/test_ifc_plain.py   (the comparisons need ifcopenshell and numpy)"""
import contextlib
import importlib.util
import io
import os
import pathlib
import sys
import tempfile
import unittest
from unittest import mock

PT = pathlib.Path(__file__).resolve().parent.parent / "ptools"
sys.path.insert(0, str(PT))
import ifc_model  # noqa: E402
import ifc_plain as plain  # noqa: E402

FULL = all(importlib.util.find_spec(m) for m in ("ifcopenshell", "numpy"))
HIDE = {"ifcopenshell": None, "ifcopenshell.geom": None, "ifcopenshell.guid": None}


def build(path, hide, unit="m", k=1.0):
  with mock.patch.dict(sys.modules, HIDE) if hide else contextlib.nullcontext():
    m = ifc_model.Model("Sítio d'água", unit=unit)
    m.box("IfcPump", "P-1", (0, 0, 0), (1 * k, 1 * k, 1 * k), {"kW": 12, "ok": True, "q": 1e-7}, system="CHW")
    m.run("IfcPipeSegment", "CHW", [[(.5 * k, .5 * k, 3 * k), (5 * k, .5 * k, 3 * k), (5 * k, 4 * k, 3 * k)]],
          .2 * k, round_=True, system="CHW")
    m.prism("IfcBuildingElementProxy", "B1",
            [(x * k, y * k) for x, y in ((10, 0), (16, 0), (16, 2), (12, 2), (12, 5), (10, 5))], 0, 4 * k)
    m.save(path)


def volume(points, faces):
  total = 0
  for f in faces:
    a, b, c = (points[int(i)] for i in f)
    total += (a[0] * (b[1] * c[2] - b[2] * c[1]) - a[1] * (b[0] * c[2] - b[2] * c[0])
              + a[2] * (b[0] * c[1] - b[1] * c[0])) / 6
  return total


def check(path, hide=False):
  import clash
  out = io.StringIO()
  with (mock.patch.dict(sys.modules, HIDE) if hide else contextlib.nullcontext()), \
      mock.patch.object(sys, "argv", ["clash.py", str(path)]), contextlib.redirect_stdout(out):
    code = clash.main()
  return code, out.getvalue()


class Plain(unittest.TestCase):

  def setUp(self):
    self.dir = tempfile.TemporaryDirectory()
    self.addCleanup(self.dir.cleanup)
    self.file = os.path.join(self.dir.name, "m.ifc")

  def test_round_trip(self):
    for unit, k in (("m", 1.0), ("mm", 1000.0)):
      build(self.file, True, unit, k)
      good, bad, unread = plain.Reader(self.file).shapes()
      self.assertEqual((len(good), bad, unread), (4, [], []))
      size = {e.Name: volume(p, f) for e, p, f in good}
      self.assertAlmostEqual(size["P-1"], 1, 6)
      self.assertAlmostEqual(size["B1"], 4 * (12 + 6), 6)

  def test_solids_that_cannot_be_built(self):
    build(self.file, True)
    text = pathlib.Path(self.file).read_text()
    first = text.index("IFCEXTRUDEDAREASOLID")
    end = text.index(");", first)
    depth = text.rindex(",", first, end)
    cases = {"depth": text[:depth] + ",-1." + text[end:],
             "missing": text[:depth] + ",1." + text[end:].replace("=IFCPOLYLINE(", "=IFCPOLYLIN(", 1)}
    points = text.index("IFCPOLYLINE((") + 13
    stop = text.index(")", points)
    refs = text[points:stop].split(",")
    cases["integer"] = text[:depth] + ",4" + text[end:]
    cases["crossing"] = text[:points] + ",".join([refs[0], refs[2], refs[1], *refs[3:]]) + text[stop:]
    for name, t in cases.items():
      pathlib.Path(self.file).write_text(t)
      good, bad, unread = plain.Reader(self.file).shapes()
      self.assertEqual(len(bad) + len(unread), 1, name)
      self.assertEqual(len(good), 3, name)
    for t in ("", "DATA;ENDSEC;", "not a model"):
      pathlib.Path(self.file).write_text(t)
      with self.assertRaises(ValueError):
        plain.Reader(self.file)

  def test_outlines(self):
    self.assertTrue(plain.simple([(0, 0), (4, 0), (4, 4), (0, 4)]))
    self.assertFalse(plain.simple([(0, 0), (4, 4), (4, 0), (0, 4)]))
    self.assertFalse(plain.simple([(0, 0), (4, 0), (2, 0)]))
    shape = [(0, 0), (6, 0), (6, 2), (4, 2), (4, 1), (2, 1), (2, 3), (0, 3)]
    area = sum(abs(plain._turn(*(shape[i] for i in t))) / 2 for t in plain.triangles(shape))
    self.assertAlmostEqual(area, plain.signed(shape))
    with self.assertRaises(ValueError), mock.patch.dict(sys.modules, HIDE):
      ifc_model.Model("x").prism("IfcWall", "w", [(0, 0), (4, 4), (4, 0), (0, 4)], 0, 1)
    with self.assertRaises(ValueError), mock.patch.dict(sys.modules, HIDE):
      ifc_model.Model("x").box("IfcDoor", "d", (0, 0, 0), (1, 1, 1))

  @unittest.skipUnless(FULL, "no ifcopenshell or numpy")
  def test_class_table(self):
    import ifcopenshell.ifcopenshell_wrapper as w
    schema = w.schema_by_name("IFC4")
    for k in plain.BARE | plain.TYPED:
      e = schema.declaration_by_name(k).as_entity()
      names = [a.name() for a in e.all_attributes()]
      self.assertEqual(names[7:], ["Tag"] + ["PredefinedType"] * (k in plain.TYPED), k)
      up, x = set(), e
      while x:
        up.add(x.name())
        x = x.supertype()
      mine = plain.Element(1, k.upper(), [], {k.upper(): k})
      for group in ("IfcDistributionElement", "IfcFurnishingElement", "IfcWall"):
        self.assertEqual(mine.is_a(group), group in up, f"{k} {group}")
    for k, names in plain.ATTRS.items():
      e = schema.declaration_by_name(k).as_entity()
      self.assertEqual(len(e.all_attributes()), len(names), k)

  @unittest.skipUnless(FULL, "no ifcopenshell or numpy")
  def test_same_as_ifcopenshell(self):
    import ifcopenshell
    import ifcopenshell.geom
    import ifcopenshell.validate
    for hide in (True, False):
      for unit, k in (("m", 1.0), ("mm", 1000.0)):
        build(self.file, hide, unit, k)
        model = ifcopenshell.open(self.file)
        log = ifcopenshell.validate.json_logger()
        ifcopenshell.validate.validate(model, log)
        if hide:
          self.assertEqual([str(s)[:300] for s in log.statements], [])
          self.assertEqual(model.by_type("IfcProject")[0].Name, "Sítio d'água")
        settings = ifcopenshell.geom.settings()
        settings.set("use-world-coords", True)
        mine = {e.GlobalId: (p, f) for e, p, f in plain.Reader(self.file).shapes()[0]}
        self.assertEqual(len(mine), 4)
        for e in model.by_type("IfcElement"):
          s = ifcopenshell.geom.create_shape(settings, e).geometry
          v = [s.verts[i:i + 3] for i in range(0, len(s.verts), 3)]
          p, f = mine[e.GlobalId]
          for i in range(3):
            for side in (min, max):
              self.assertAlmostEqual(side(q[i] for q in v), side(q[i] for q in p), 2)
          t = [s.faces[i:i + 3] for i in range(0, len(s.faces), 3)]
          self.assertLess(abs(volume(v, t) - volume(p, f)), .03 * volume(p, f))

  @unittest.skipUnless(FULL, "no ifcopenshell or numpy")
  def test_same_verdict_as_ifcopenshell(self):
    """An integer for a REAL is refused by both; an outline left open by none."""
    build(self.file, True)
    text = pathlib.Path(self.file).read_text()
    first = text.index("IFCEXTRUDEDAREASOLID")
    end = text.index(");", first)
    depth = text.rindex(",", first, end)
    points = text.index("IFCPOLYLINE((") + 13
    stop = text.index(")", points)
    opened = ",".join(text[points:stop].split(",")[:-1])
    for changed, code in ((text[:depth] + ",4" + text[end:], 1),
                          (text[:points] + opened + text[stop:], 0)):
      pathlib.Path(self.file).write_text(changed)
      for hide in (False, True):
        got, out = check(self.file, hide)
        self.assertEqual((got, "NO SHAPE" in out), (code, bool(code)), out)
        self.assertEqual("needs a decimal point" in out, bool(code), out)

  @unittest.skipUnless(FULL, "no ifcopenshell or numpy")
  def test_contact(self):
    def model(gap, kind, other, side=1):
      m = ifc_model.Model("c")
      m.box(kind, "A", (0, 0, 2), (4, .2, 2.2))
      low = [1, .05, 2.05]
      low[side] = (.2, 2.2)[side - 1] + gap
      m.box(other, "B", low, [v + .1 for v in low])
      m.save(self.file)
    tray, board, pipe = "IfcCableCarrierSegment", "IfcElectricDistributionBoard", "IfcPipeSegment"
    for hide in (False, True):
      for args, count in (((0, tray, board), 1), ((.005, tray, board), 0),
                          ((0, tray, tray), 0),             # one service
                          ((0, tray, "IfcBuildingElementProxy"), 1),
                          ((0, tray, board, 2), 0),         # it rests on the other
                          ((0, "IfcWall", board), 1), ((0, "IfcWall", "IfcFurniture"), 1),
                          ((0, pipe, "IfcSlab"), 0), ((0, "IfcWall", "IfcBeam"), 0),
                          ((0, "IfcFurniture", board), 0)):  # a row of racks and units
        model(*args)
        code, text = check(self.file, hide)
        self.assertEqual((code, "CONTACT: 1" in text), (count, bool(count)), f"{args} {text}")
      model(-.05, tray, board)
      code, text = check(self.file, hide)
      self.assertEqual(code, 1)
      self.assertIn("OVERLAP: 1", text)


if __name__ == "__main__":
  unittest.main()
