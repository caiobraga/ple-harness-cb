"""IFC models: boxes, walls, pipes and trays with real solids, and runs that meet
at the faces (no overlap at a corner or a branch). Without ifcopenshell it writes
the same file with ifc_plain.py.

    from ifc_model import Model, segments
    m = Model("Hall 1", unit="m")
    m.box("IfcFurniture", "RACK-01", (0, 0, 0), (0.6, 1.2, 2.2), {"Load_kW": 12})
    m.run("IfcPipeSegment", "CHWS", paths, 0.2, system="CHWS")      # square
    m.run("IfcPipeSegment", "CHWR", paths, 0.2, round_=True)        # round
    m.prism("IfcBuildingElementProxy", "BLDG-1", [(0, 0), (9, 0), (9, 4), (0, 4)], 0, 6)
    print(m.save("hall.ifc"))

`paths` is the result of engineering.network3d: lists of corner points.
"""
from __future__ import annotations


def segments(paths, width, height=None):
  """Boxes (x0,y0,z0,x1,y1,z1) for axis-aligned paths that touch and do not
  overlap. Each corner belongs to the run that arrives there; the next run, and
  a branch, start at its face. width: size in plan, height: size in z."""
  height = width if height is None else height
  half = (width / 2, width / 2, height / 2)
  runs, out, tol = [], [], 1e-9
  for path in paths:
    pts = [tuple(float(v) for v in p) for p in path]
    straight = [pts[0]]
    for a, b in zip(pts, pts[1:]):
      d = [i for i in range(3) if abs(a[i] - b[i]) > tol]
      if not d:
        continue
      if len(d) > 1:
        raise ValueError(f"{a} to {b} is not parallel to an axis")
      if len(straight) > 1:
        p, q = straight[-2:]
        if [i for i in range(3) if abs(p[i] - q[i]) > tol] == d and \
            (q[d[0]] - p[d[0]]) * (b[d[0]] - a[d[0]]) > 0:
          straight.pop()
      straight.append(b)
    legs = list(zip(straight, straight[1:]))
    for n, (a, b) in enumerate(legs):
      ax = next(i for i in range(3) if abs(a[i] - b[i]) > tol)
      s = 1 if b[ax] > a[ax] else -1
      start, end = a[ax], b[ax]
      if n:  # the run before covers the corner
        start += s * half[ax]
      else:  # a branch starts at the face of the run that it leaves
        for p, q, ax2 in runs:
          on = all(min(p[i], q[i]) - tol <= a[i] <= max(p[i], q[i]) + tol for i in range(3))
          if on and ax2 != ax:
            start = a[ax] + s * half[ax]
      if n + 1 < len(legs):
        end += s * half[ax]
      if (end - start) * s <= tol:
        raise ValueError(f"the run from {a} to {b} is shorter than its own width")
      lo, hi = [a[i] - half[i] for i in range(3)], [a[i] + half[i] for i in range(3)]
      lo[ax], hi[ax] = min(start, end), max(start, end)
      out.append((*lo, *hi))
      runs.append((a, b, ax))
  return out


class Model:

  def __init__(self, name, unit="m", storey="Level 1", elevation=0.0):
    try:
      import ifcopenshell
      import ifcopenshell.guid
      self.guid, self.f = ifcopenshell.guid.new, ifcopenshell.file(schema="IFC4")
    except ImportError:
      import ifc_plain
      self.guid, self.f = ifc_plain.guid, ifc_plain.File()
    f, new = self.f, self.f.create_entity
    prefix = {"m": None, "mm": "MILLI"}[unit]
    self.origin = new("IfcAxis2Placement3D", new("IfcCartesianPoint", (0., 0., 0.)))
    context = new("IfcGeometricRepresentationContext", None, "Model", 3, 1e-5, self.origin)
    self.body = new("IfcGeometricRepresentationSubContext", "Body", "Model", None, None, None,
                    None, context, None, "MODEL_VIEW", None)
    units = new("IfcUnitAssignment", [
        new("IfcSIUnit", None, "LENGTHUNIT", prefix, "METRE"),
        new("IfcSIUnit", None, "AREAUNIT", None, "SQUARE_METRE"),
        new("IfcSIUnit", None, "VOLUMEUNIT", None, "CUBIC_METRE"),
        new("IfcSIUnit", None, "PLANEANGLEUNIT", None, "RADIAN")])
    project = new("IfcProject", self.guid(), None, name, RepresentationContexts=[context],
                  UnitsInContext=units)
    self.place = new("IfcLocalPlacement", None, self.origin)
    site = new("IfcSite", self.guid(), None, "Site", ObjectPlacement=self.place)
    building = new("IfcBuilding", self.guid(), None, name, ObjectPlacement=self.place)
    self.storey = new("IfcBuildingStorey", self.guid(), None, storey,
                      ObjectPlacement=self.place, Elevation=float(elevation))
    for a, b in ((project, site), (site, building), (building, self.storey)):
      new("IfcRelAggregates", self.guid(), RelatingObject=a, RelatedObjects=[b])
    self.items, self.systems = [], {}

  def _solid(self, lo, hi, axis=2, round_=False):
    """An extrusion along `axis` that fills the box lo-hi (or its inner round)."""
    new, d = self.f.create_entity, [hi[i] - lo[i] for i in range(3)]
    if min(d) <= 0:
      raise ValueError(f"no volume between {lo} and {hi}")
    mid = [(lo[i] + hi[i]) / 2 for i in range(3)]
    mid[axis] = lo[axis]
    z = [float(i == axis) for i in range(3)]
    x = [float(i == (axis + 1) % 3) for i in range(3)]
    at = new("IfcAxis2Placement3D", new("IfcCartesianPoint", [float(v) for v in mid]),
             new("IfcDirection", z), new("IfcDirection", x))
    flat = new("IfcAxis2Placement2D", new("IfcCartesianPoint", (0., 0.)))
    if round_:
      shape = new("IfcCircleProfileDef", "AREA", None, flat,
                  float(min(d[(axis + 1) % 3], d[(axis + 2) % 3])) / 2)
    else:
      shape = new("IfcRectangleProfileDef", "AREA", None, flat,
                  float(d[(axis + 1) % 3]), float(d[(axis + 2) % 3]))
    return new("IfcExtrudedAreaSolid", shape, at, new("IfcDirection", (0., 0., 1.)),
               float(d[axis]))

  def box(self, ifc_class, name, low, high, props=None, axis=2, round_=False, system=None):
    """An element that fills the box from `low` to `high`, with its properties."""
    return self._element(ifc_class, name, self._solid(low, high, axis, round_), props, system)

  def prism(self, ifc_class, name, points, bottom, height, props=None, system=None):
    """An element with a straight-sided plan outline (any simple polygon, in order,
    the first point not repeated), from z = bottom up by height."""
    from ifc_plain import signed, simple
    new, pts = self.f.create_entity, [(float(x), float(y)) for x, y in points]
    if not height > 0 or not simple(pts) or abs(signed(pts)) < 1e-12:
      raise ValueError(f"{name}: the outline crosses itself, has no area, or has no height")
    flat = [new("IfcCartesianPoint", p) for p in pts]
    outline = new("IfcArbitraryClosedProfileDef", "AREA", None,
                  new("IfcPolyline", [*flat, flat[0]]))
    at = new("IfcAxis2Placement3D", new("IfcCartesianPoint", (0., 0., float(bottom))))
    solid = new("IfcExtrudedAreaSolid", outline, at, new("IfcDirection", (0., 0., 1.)),
                float(height))
    return self._element(ifc_class, name, solid, props, system)

  def _element(self, ifc_class, name, solid, props, system):
    f, new = self.f, self.f.create_entity
    shape = new("IfcShapeRepresentation", self.body, "Body", "SweptSolid", [solid])
    e = new(ifc_class, self.guid(), None, name,
            ObjectPlacement=new("IfcLocalPlacement", self.place, self.origin),
            Representation=new("IfcProductDefinitionShape", None, None, [shape]))
    if props:
      kinds = {bool: "IfcBoolean", int: "IfcInteger", float: "IfcReal"}
      values = [new("IfcPropertySingleValue", str(k), None,
                    f.create_entity(kinds.get(type(v), "IfcLabel"),
                                    v if type(v) in kinds else str(v))) for k, v in props.items()]
      new("IfcRelDefinesByProperties", self.guid(), RelatedObjects=[e],
          RelatingPropertyDefinition=new("IfcPropertySet", self.guid(), None,
                                         "Pset_Project", None, values))
    self.items.append(e)
    if system:
      self.systems.setdefault(system, []).append(e)
    return e

  def run(self, ifc_class, name, paths, width, height=None, round_=False, props=None,
          system=None):
    """One element for each straight part of the paths, named NAME-001, ..."""
    out = []
    for n, b in enumerate(segments(paths, width, height), 1):
      size = [b[i + 3] - b[i] for i in range(3)]
      section_ = (width, width, width if height is None else height)
      axis = max(range(3), key=lambda i: size[i] - section_[i])
      out.append(self.box(ifc_class, f"{name}-{n:03d}", b[:3], b[3:], props, axis, round_,
                          system))
    return out

  def save(self, path):
    new = self.f.create_entity
    if not self.items:
      raise ValueError("the model has no element")
    new("IfcRelContainedInSpatialStructure", self.guid(), RelatedElements=self.items,
        RelatingStructure=self.storey)
    for name, parts in self.systems.items():
      s = new("IfcDistributionSystem", self.guid(), None, name)
      new("IfcRelAssignsToGroup", self.guid(), RelatedObjects=parts, RelatingGroup=s)
    self.f.write(str(path))
    return f"wrote {path}: {len(self.items)} elements, {len(self.systems)} systems"
