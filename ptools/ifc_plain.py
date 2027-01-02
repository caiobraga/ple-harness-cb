"""IFC4 files without ifcopenshell: what ifc_model.Model needs to write one, and a
reader of extruded solids that says which of them cannot be built.

  python3 /tmp/ptools/ifc_plain.py MODEL.ifc     exit code 1: a solid is not valid

Standard library only. The reader knows extrusions of rectangles, circles and
straight-sided outlines; other shapes are counted as not read.
"""
from __future__ import annotations

import math
import re
import sys
import uuid

_ROOT = "GlobalId OwnerHistory Name Description "
_PRODUCT = _ROOT + "ObjectType ObjectPlacement Representation "
ATTRS = {k: v.split() for k, v in {
    "IfcProject": _ROOT + "ObjectType LongName Phase RepresentationContexts UnitsInContext",
    "IfcSite": _PRODUCT + "LongName CompositionType RefLatitude RefLongitude RefElevation "
               "LandTitleNumber SiteAddress",
    "IfcBuilding": _PRODUCT + "LongName CompositionType ElevationOfRefHeight "
                   "ElevationOfTerrain BuildingAddress",
    "IfcBuildingStorey": _PRODUCT + "LongName CompositionType Elevation",
    "IfcRelAggregates": _ROOT + "RelatingObject RelatedObjects",
    "IfcRelContainedInSpatialStructure": _ROOT + "RelatedElements RelatingStructure",
    "IfcRelDefinesByProperties": _ROOT + "RelatedObjects RelatingPropertyDefinition",
    "IfcRelAssignsToGroup": _ROOT + "RelatedObjects RelatedObjectsType RelatingGroup",
    "IfcPropertySet": _ROOT + "HasProperties",
    "IfcPropertySingleValue": "Name Description NominalValue Unit",
    "IfcDistributionSystem": _ROOT + "ObjectType LongName PredefinedType",
    "IfcLocalPlacement": "PlacementRelTo RelativePlacement",
    "IfcGeometricRepresentationContext": "ContextIdentifier ContextType Dimension Precision "
                                         "World TrueNorth",
    "IfcGeometricRepresentationSubContext": "ContextIdentifier ContextType D1 D2 D3 D4 Parent "
                                            "TargetScale TargetView UserDefined",
    "IfcSIUnit": "Dimensions UnitType Prefix Name",
    "IfcUnitAssignment": "Units",
    "IfcCartesianPoint": "Coordinates",
    "IfcDirection": "DirectionRatios",
    "IfcAxis2Placement3D": "Location Axis RefDirection",
    "IfcAxis2Placement2D": "Location RefDirection",
    "IfcRectangleProfileDef": "ProfileType ProfileName Position XDim YDim",
    "IfcCircleProfileDef": "ProfileType ProfileName Position Radius",
    "IfcArbitraryClosedProfileDef": "ProfileType ProfileName OuterCurve",
    "IfcPolyline": "Points",
    "IfcExtrudedAreaSolid": "SweptArea Position ExtrudedDirection Depth",
    "IfcShapeRepresentation": "ContextOfItems RepresentationIdentifier RepresentationType Items",
    "IfcProductDefinitionShape": "Name Description Representations",
}.items()}
ENUMS = {("IfcSIUnit", "UnitType"), ("IfcSIUnit", "Prefix"), ("IfcSIUnit", "Name"),
         ("IfcGeometricRepresentationSubContext", "TargetView"), ("*", "ProfileType"),
         ("*", "PredefinedType"), ("*", "CompositionType")}
DERIVED = {("IfcSIUnit", "Dimensions"), *(
    ("IfcGeometricRepresentationSubContext", d) for d in ("D1", "D2", "D3", "D4"))}
VALUES = ("IfcBoolean", "IfcInteger", "IfcReal", "IfcLabel", "IfcText")

# Elements: with no attribute after Tag, and with PredefinedType only
BARE = set("""IfcDistributionElement IfcDistributionFlowElement IfcDistributionControlElement
IfcFlowSegment IfcFlowFitting IfcFlowTerminal IfcFlowController IfcFlowMovingDevice
IfcEnergyConversionDevice IfcFlowStorageDevice IfcFlowTreatmentDevice IfcFurnishingElement
IfcCivilElement""".split())
FLOW = set("""IfcAirTerminal IfcAirTerminalBox IfcAirToAirHeatRecovery IfcBoiler IfcBurner
IfcCableCarrierFitting IfcCableCarrierSegment IfcCableFitting IfcCableSegment IfcChiller IfcCoil
IfcCompressor IfcCondenser IfcCooledBeam IfcCoolingTower IfcDamper IfcDistributionChamberElement
IfcDuctFitting IfcDuctSegment IfcDuctSilencer IfcElectricAppliance
IfcElectricDistributionBoard IfcElectricFlowStorageDevice IfcElectricGenerator IfcElectricMotor
IfcElectricTimeControl IfcEngine IfcEvaporativeCooler IfcEvaporator IfcFan IfcFilter
IfcFireSuppressionTerminal IfcFlowMeter IfcHeatExchanger IfcHumidifier IfcInterceptor
IfcJunctionBox IfcLamp IfcLightFixture IfcMotorConnection IfcOutlet IfcPipeFitting
IfcPipeSegment IfcProtectiveDevice IfcPump IfcSanitaryTerminal IfcSolarDevice IfcSpaceHeater
IfcStackTerminal IfcSwitchingDevice IfcTank IfcTransformer IfcTubeBundle IfcUnitaryEquipment
IfcValve IfcWasteTerminal IfcActuator IfcAlarm IfcController IfcFlowInstrument
IfcProtectiveDeviceTrippingUnit IfcSensor IfcUnitaryControlElement IfcAudioVisualAppliance
IfcCommunicationsAppliance IfcMedicalDevice""".split())
FURNISH = {"IfcFurniture", "IfcSystemFurnitureElement"}
OTHER = set("""IfcWall IfcWallStandardCase IfcColumn IfcBeam IfcMember IfcPlate IfcSlab IfcFooting
IfcRoof IfcRamp IfcRampFlight IfcStair IfcRailing IfcCovering IfcCurtainWall IfcChimney
IfcShadingDevice IfcBuildingElementProxy IfcGeographicElement IfcTransportElement
IfcDiscreteAccessory""".split())
TYPED = FLOW | FURNISH | OTHER


def guid():
  n, out = uuid.uuid4().int, ""
  chars = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz_$"
  for _ in range(22):
    n, r = divmod(n, 64)
    out = chars[r] + out
  return out


class Entity:

  def __init__(self, number, kind, names, values):
    self.number, self.kind, self.names, self.values = number, kind, names, values


class Typed:

  def __init__(self, kind, value):
    self.kind, self.value = kind, value


def _string(text):
  out = ""
  for c in str(text):
    if c in "'\\":
      out += c * 2
    elif 32 <= ord(c) < 127:
      out += c
    else:
      data = c.encode("utf-16-be").hex().upper()
      out += f"\\X2\\{data}\\X0\\"
  return f"'{out}'"


def _write(v):
  if v is None:
    return "$"
  if isinstance(v, Entity):
    return f"#{v.number}"
  if isinstance(v, Typed):
    return f"{v.kind.upper()}({_write(v.value)})"
  if isinstance(v, bool):
    return ".T." if v else ".F."
  if isinstance(v, int):
    return str(v)
  if isinstance(v, float):
    if not math.isfinite(v):
      raise ValueError("a number of the model is not finite")
    text = repr(v).upper()
    return text if "." in text else text.replace("E", ".E") if "E" in text else text + "."
  if isinstance(v, str):
    return _string(v)
  return "(" + ",".join(_write(x) for x in v) + ")"


class File:
  """The part of ifcopenshell.file that ifc_model.Model uses."""

  def __init__(self):
    self.rows = []

  def create_entity(self, kind, *args, **named):
    if kind in VALUES:
      return Typed(kind, args[0])
    names = ATTRS.get(kind)
    if names is None:
      if kind in BARE:
        names = (_PRODUCT + "Tag").split()
      elif kind in TYPED:
        names = (_PRODUCT + "Tag PredefinedType").split()
      else:
        raise ValueError(f"{kind} is not known here: use a class of ifc_plain.TYPED or BARE")
    values = dict(zip(names, args))
    if len(args) > len(names) or set(named) - set(names):
      raise ValueError(f"wrong attributes for {kind}")
    values.update(named)
    e = Entity(len(self.rows) + 1, kind, names, values)
    self.rows.append(e)
    return e

  def write(self, path):
    lines = ["ISO-10303-21;", "HEADER;",
             "FILE_DESCRIPTION(('ViewDefinition [CoordinationView]'),'2;1');",
             "FILE_NAME('model.ifc','2000-01-01T00:00:00',(''),(''),'','','');",
             "FILE_SCHEMA(('IFC4'));", "ENDSEC;", "DATA;"]
    for e in self.rows:
      cells = []
      for n in e.names:
        v = e.values.get(n)
        if (e.kind, n) in DERIVED:
          cells.append("*")
        elif v is not None and ((e.kind, n) in ENUMS or ("*", n) in ENUMS):
          cells.append(f".{v}.")
        else:
          cells.append(_write(v))
      lines.append(f"#{e.number}={e.kind.upper()}({','.join(cells)});")
    with open(path, "w", encoding="ascii") as f:
      f.write("\n".join([*lines, "ENDSEC;", "END-ISO-10303-21;", ""]))


# ---- reader -----------------------------------------------------------------------
TOKEN = re.compile(r"\s+|/\*.*?\*/|('(?:[^']|'')*')|(#\d+)|(\.[A-Z0-9_]+\.)|"
                   r"([-+]?\d+(?:\.\d*)?(?:[Ee][-+]?\d+)?)|([A-Za-z]\w*)|(\"[0-9A-Fa-f]*\")|(.)",
                   re.S)


class Ref(int):
  """The number of an entity."""


class Bad(Exception):
  """Why a solid cannot be built."""


class Unread(Exception):
  """A shape that this reader does not know."""


def parse(text):
  """{number: (TYPE, [arguments])} of the DATA section."""
  start = re.search(r"\bDATA\s*(?:\(.*?\))?\s*;", text)
  if not start:
    raise ValueError("the file has no DATA section")
  rows, stack, head, name = {}, [], None, None
  for m in TOKEN.finditer(text, start.end()):
    s, ref, enum, num, word, binary, other = m.groups()
    if m.lastindex is None:
      continue
    if not stack:
      if ref:
        head = int(ref[1:])
      elif word:
        if word.upper() == "ENDSEC":
          break
        name = word.upper()
      elif other == "(" and name:
        stack = [[]]
        top = (head, name)
      elif other == ";":
        head = name = None
      continue
    if other == "(":
      stack.append([])
    elif other == ")":
      done = stack.pop()
      if not stack:
        rows[top[0]] = (top[1], done)
      elif stack[-1] and isinstance(stack[-1][-1], tuple) and stack[-1][-1][0] == "type":
        stack[-1][-1] = (stack[-1][-1][1], done[0] if done else None)
      else:
        stack[-1].append(done)
    elif s is not None:
      stack[-1].append(s[1:-1].replace("''", "'"))
    elif ref:
      stack[-1].append(Ref(ref[1:]))
    elif enum:
      stack[-1].append(enum)
    elif num:
      stack[-1].append(float(num) if re.search(r"[.Ee]", num) else int(num))
    elif word:
      stack[-1].append(("type", word.upper()))
    elif binary or other in "$*":
      stack[-1].append(None)
  if not rows:
    raise ValueError("the DATA section has no entity")
  return rows


def _unit(v, name):
  n = math.sqrt(sum(x * x for x in v))
  if n < 1e-12:
    raise Bad(f"{name} has no length")
  return tuple(x / n for x in v)


def _cross(a, b):
  return (a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0])


def real(v):
  """A REAL of the file. An integer there makes ifcopenshell refuse the solid."""
  if isinstance(v, int) and not isinstance(v, bool):
    raise Bad(f"a length or coordinate is written as the integer {v}: a REAL needs a decimal "
              f"point ({v}.)")
  if not isinstance(v, float):
    raise Bad(f"a length or coordinate is not a number: {v}")
  return v


class Element:
  """What clash.py asks of an element."""

  def __init__(self, number, kind, args, names):
    self._id, self._kind = number, names.get(kind, kind)
    text = lambda i: args[i] if len(args) > i and isinstance(args[i], str) else None
    self.GlobalId, self.Name, self.ObjectType = text(0), text(2), text(4)
    self.PredefinedType = (text(8) or "").strip(".") or None
    k = self._kind
    self._up = {k, "IfcProduct", "IfcElement"}
    if k in FLOW or k in BARE - {"IfcFurnishingElement", "IfcCivilElement"}:
      self._up.add("IfcDistributionElement")
    if k in FURNISH:
      self._up.add("IfcFurnishingElement")
    if k == "IfcWallStandardCase":
      self._up.add("IfcWall")

  def id(self):
    return self._id

  def is_a(self, kind=None):
    return self._kind if kind is None else kind in self._up


class Reader:

  def __init__(self, path):
    with open(path, encoding="utf-8", errors="replace") as f:
      self.rows = parse(f.read())
    self.scale = self._scale()

  def get(self, ref, *kinds):
    if not isinstance(ref, Ref) or ref not in self.rows:
      raise Bad(f"a reference to {kinds[0] if kinds else 'an entity'} is missing ({ref})")
    kind, args = self.rows[ref]
    if kinds and kind not in kinds:
      raise Unread(kind)
    return kind, args

  def _scale(self):
    for kind, a in self.rows.values():
      if kind == "IFCSIUNIT" and ".LENGTHUNIT." in a:
        return {".MILLI.": 1e-3, ".CENTI.": 1e-2, ".DECI.": .1, ".KILO.": 1e3}.get(a[2], 1.0)
      if kind == "IFCCONVERSIONBASEDUNIT" and ".LENGTHUNIT." in a:
        try:
          value, unit = self.rows[a[3]][1]
          prefix = self.rows[unit][1][2]
          return float(value[1]) * {".MILLI.": 1e-3, ".CENTI.": 1e-2}.get(prefix, 1.0)
        except (KeyError, TypeError, IndexError, ValueError):
          return 1.0
    return 1.0

  def numbers(self, ref, kind, size):
    values = self.get(ref, kind)[1][0]
    if not isinstance(values, list) or len(values) < size:
      raise Bad(f"{kind} #{ref} needs {size} numbers")
    return tuple(real(v) for v in values[:size])

  def axes(self, ref):
    """(origin, x, y, z) of an axis placement."""
    if ref is None:
      return (0., 0., 0.), (1., 0., 0.), (0., 1., 0.), (0., 0., 1.)
    a = (self.get(ref, "IFCAXIS2PLACEMENT3D")[1] + [None] * 3)[:3]
    at = self.numbers(a[0], "IFCCARTESIANPOINT", 3)
    z = _unit(self.numbers(a[1], "IFCDIRECTION", 3), "an axis") if a[1] else (0., 0., 1.)
    x = self.numbers(a[2], "IFCDIRECTION", 3) if a[2] else (
        (1., 0., 0.) if abs(z[0]) < .99 else (0., 1., 0.))
    d = sum(p * q for p, q in zip(x, z))
    x = _unit([p - d * q for p, q in zip(x, z)], "a reference direction")
    return at, x, _cross(z, x), z

  def place(self, ref, deep=0):
    """The functions (from the local system to the world) from the inside out."""
    if ref is None:
      return []
    if deep > 40:
      raise Bad("a placement refers to itself")
    a = (self.get(ref, "IFCLOCALPLACEMENT")[1] + [None] * 2)[:2]
    return [self.axes(a[1]), *self.place(a[0], deep + 1)]

  def outline(self, ref):
    kind, a = self.get(ref, "IFCRECTANGLEPROFILEDEF", "IFCCIRCLEPROFILEDEF",
                       "IFCARBITRARYCLOSEDPROFILEDEF")
    if kind == "IFCARBITRARYCLOSEDPROFILEDEF":
      curve, c = self.get(a[2], "IFCPOLYLINE", "IFCINDEXEDPOLYCURVE")
      if curve == "IFCPOLYLINE":
        pts = [self.numbers(p, "IFCCARTESIANPOINT", 2) for p in c[0] or []]
      else:
        if len(c) > 1 and c[1] and any(s[0] != "IFCLINEINDEX" for s in c[1]):
          raise Unread("a curved outline")
        pts = [(real(p[0]), real(p[1])) for p in self.get(c[0], "IFCCARTESIANPOINTLIST2D")[1][0]]
      if pts and math.dist(pts[0], pts[-1]) < 1e-6:  # an open one is closed by the readers
        pts = pts[:-1]
      pts = [p for n, p in enumerate(pts) if math.dist(p, pts[n - 1]) > 1e-9]
      if simple(pts) is False:
        raise Bad("the outline crosses or touches itself")
      if abs(signed(pts)) < 1e-12:
        raise Bad("the outline has no area")
      return pts
    size = a[3:5] if kind == "IFCRECTANGLEPROFILEDEF" else a[3:4]
    if not size or not all(real(v) > 0 for v in size):
      raise Bad(f"the size of the profile is not positive: {size}")
    if kind == "IFCRECTANGLEPROFILEDEF":
      x, y = size[0] / 2, size[1] / 2
      pts = [(-x, -y), (x, -y), (x, y), (-x, y)]
    else:
      pts = [(size[0] * math.cos(t * math.pi / 12), size[0] * math.sin(t * math.pi / 12))
             for t in range(24)]
    if a[2] is not None:
      p = (self.get(a[2], "IFCAXIS2PLACEMENT2D")[1] + [None])[:2]
      ox, oy = self.numbers(p[0], "IFCCARTESIANPOINT", 2)
      cx, cy = _unit(self.numbers(p[1], "IFCDIRECTION", 2), "an axis") if p[1] else (1., 0.)
      pts = [(ox + x * cx - y * cy, oy + x * cy + y * cx) for x, y in pts]
    return pts

  def solid(self, ref, placement):
    a = self.get(ref, "IFCEXTRUDEDAREASOLID")[1]
    if len(a) != 4:
      raise Bad("an extrusion needs a profile, a position, a direction and a depth")
    if not real(a[3]) > 0:
      raise Bad(f"the depth of the extrusion is not positive: {a[3]}")
    pts, d = self.outline(a[0]), _unit(self.numbers(a[2], "IFCDIRECTION", 3), "the direction")
    if abs(d[2]) < 1e-9:
      raise Bad("the direction of the extrusion lies in the plane of the profile")
    if signed(pts) < 0:
      pts = pts[::-1]
    local = [(x, y, 0.) for x, y in pts] + [
        (x + d[0] * a[3], y + d[1] * a[3], d[2] * a[3]) for x, y in pts]
    for o, x, y, z in [self.axes(a[1]), *placement]:
      local = [tuple(o[i] + p[0] * x[i] + p[1] * y[i] + p[2] * z[i] for i in range(3))
               for p in local]
    n, faces = len(pts), []
    for i, j, k in triangles(pts):
      faces += [(k, j, i), (i + n, j + n, k + n)]
    for i in range(n):
      j = (i + 1) % n
      faces += [(i, j, j + n), (i, j + n, i + n)]
    return [tuple(v * self.scale for v in p) for p in local], faces

  def products(self):
    """(element, representation, placement reference) of each element with a shape."""
    names = {k.upper(): k for k in BARE | TYPED}
    for number, (kind, a) in sorted(self.rows.items()):
      if len(a) < 7 or not isinstance(a[6], Ref) or kind.startswith("IFCREL"):
        continue
      if self.rows.get(a[6], ("",))[0] == "IFCPRODUCTDEFINITIONSHAPE" or (
          a[6] not in self.rows and kind in names):
        yield Element(number, kind, a, names), a[6], a[5]

  def shapes(self):
    """(good: element, points, faces), (bad: element, reason), (unread: element, type)."""
    good, bad, unread = [], [], []
    for e, shape, place in self.products():
      if e.is_a() in ("IFCOPENINGELEMENT", "IFCSITE", "IFCSPACE", "IFCANNOTATION", "IFCGRID"):
        continue
      try:
        where, some = self.place(place), False
        for r in self.get(shape, "IFCPRODUCTDEFINITIONSHAPE")[1][2] or []:
          rep = self.get(r, "IFCSHAPEREPRESENTATION")[1]
          if rep[1] not in ("Body", None):
            continue
          for item in rep[3] or []:
            good.append((e, *self.solid(item, where)))
            some = True
        if not some:
          raise Bad("no body with a solid")
      except Unread as exc:
        unread.append((e, str(exc)))
      except Bad as exc:
        bad.append((e, str(exc)))
      except (TypeError, IndexError, ValueError, AttributeError) as exc:
        bad.append((e, f"an entity has wrong attributes ({type(exc).__name__})"))
    return good, bad, unread

  def hosts(self):
    void, out = {}, set()
    for kind, a in self.rows.values():
      if kind == "IFCRELVOIDSELEMENT" and len(a) > 5:
        void[a[5]] = a[4]
    for kind, a in self.rows.values():
      if kind == "IFCRELFILLSELEMENT" and len(a) > 5 and a[4] in void:
        out.add(frozenset((int(void[a[4]]), int(a[5]))))
    return out


def signed(pts):
  return sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(pts, pts[1:] + pts[:1])) / 2


def _turn(a, b, c):
  return (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])


def simple(pts):
  """True when no two sides of the outline cross or touch, except at a corner."""
  n = len(pts)
  if n < 3:
    return False

  def on(a, b, p):
    return abs(_turn(a, b, p)) < 1e-12 and min(a[0], b[0]) - 1e-12 <= p[0] <= max(
        a[0], b[0]) + 1e-12 and min(a[1], b[1]) - 1e-12 <= p[1] <= max(a[1], b[1]) + 1e-12
  for i in range(n):
    a, b = pts[i], pts[(i + 1) % n]
    for j in range(i + 1, n):
      c, d = pts[j], pts[(j + 1) % n]
      if j == i + 1 or (i == 0 and j == n - 1):
        if on(a, b, d if j == i + 1 else c):
          return False
        continue
      if _turn(a, b, c) * _turn(a, b, d) < 0 and _turn(c, d, a) * _turn(c, d, b) < 0:
        return False
      if on(a, b, c) or on(a, b, d) or on(c, d, a) or on(c, d, b):
        return False
  return True


def triangles(pts):
  """Ear clipping of a simple outline in the positive direction."""
  left, out = list(range(len(pts))), []
  while len(left) > 3:
    for n, i in enumerate(left):
      h, j = left[n - 1], left[(n + 1) % len(left)]
      a, b, c = pts[h], pts[i], pts[j]
      if _turn(a, b, c) <= 1e-15:
        continue
      if any(min(_turn(a, b, pts[k]), _turn(b, c, pts[k]), _turn(c, a, pts[k])) >= 0
             for k in left if k not in (h, i, j)):
        continue
      out.append((h, i, j))
      left.pop(n)
      break
    else:  # points on one line: drop the flattest corner
      n = min(range(len(left)), key=lambda n: abs(_turn(
          pts[left[n - 1]], pts[left[n]], pts[left[(n + 1) % len(left)]])))
      left.pop(n)
  return [*out, tuple(left)]


def main():
  try:
    good, bad, unread = Reader(sys.argv[1]).shapes()
  except (OSError, ValueError, IndexError) as exc:
    print(f"SHAPES: the file cannot be read: {exc}")
    return 1
  print(f"SHAPES: {len(good)} solids, {len(bad)} elements not valid, {len(unread)} not read here")
  for e, why in bad[:12]:
    print(f"NO SHAPE: {e.is_a()} {e.Name or e.GlobalId}: {why}")
  return 1 if bad else 0


if __name__ == "__main__":
  sys.exit(main())
