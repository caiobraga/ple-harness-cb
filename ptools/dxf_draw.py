#!/usr/bin/env python3
"""DXF plans: layers, zones with labels, grids, dimensions, tables, and a check.

  python3 draw.py FILE.dxf        layers, entities, open polylines, labels

It needs ezdxf. Coordinates are the project's own, in the drawing's unit.
"""
from __future__ import annotations

import math
import sys

UNITS = {"in": 1, "ft": 2, "mm": 4, "cm": 5, "m": 6}


def inside(point, polygon) -> bool:
  """True if the point is strictly in the polygon [(x, y), ...]."""
  x, y = point
  hit = False
  for (x1, y1), (x2, y2) in zip(polygon, list(polygon[1:]) + [polygon[0]]):
    if (y1 > y) != (y2 > y) and x < (x2 - x1) * (y - y1) / (y2 - y1) + x1:
      hit = not hit
  return hit


def label_point(polygon) -> tuple[float, float]:
  """A point well inside the polygon, also for an L or a U shape."""
  xs, ys = [p[0] for p in polygon], [p[1] for p in polygon]
  edges = list(zip(polygon, list(polygon[1:]) + [polygon[0]]))

  def room(p):
    d = 1e99
    for (x1, y1), (x2, y2) in edges:
      L = (x2 - x1) ** 2 + (y2 - y1) ** 2
      t = max(0, min(1, ((p[0] - x1) * (x2 - x1) + (p[1] - y1) * (y2 - y1)) / L)) if L else 0
      d = min(d, math.dist(p, (x1 + t * (x2 - x1), y1 + t * (y2 - y1))))
    return d

  n, best = 24, None
  for i in range(1, n):
    for j in range(1, n):
      p = (min(xs) + (max(xs) - min(xs)) * i / n, min(ys) + (max(ys) - min(ys)) * j / n)
      if inside(p, polygon):
        # the most room, then the nearest to the middle
        score = (round(room(p), 9), -math.dist(p, (sum(xs) / len(xs), sum(ys) / len(ys))))
        if best is None or score > best[0]:
          best = (score, p)
  if best is None:
    raise ValueError("the polygon has no area")
  return best[1]


class Plan:
  """A plan in model space.

      p = Plan("ft", text=1.5)                 # text height in drawing units
      p.layer("S-ZONE", color=3)
      p.zone("S-ZONE", [(0,0),(60,0),(60,30),(0,30)], "Z1", text_layer="S-TEXT")
      p.grid({"1": 0, "2": 30}, {"A": 0, "B": 30})
      p.dim((0,0), (60,0), offset=-6)
      p.table((70, 30), [["zone","gage"],["Z1","18"]])
      print(p.save("plan.dxf"))
  """

  def __init__(self, unit: str, text: float = 1.0):
    import ezdxf
    self.doc = ezdxf.new("R2010", setup=True)
    self.doc.units = UNITS[unit]
    self.doc.header["$MEASUREMENT"] = int(unit in ("mm", "cm", "m"))
    self.space, self.height = self.doc.modelspace(), text

  def layer(self, name: str, color: int = 7, linetype: str = "CONTINUOUS") -> str:
    if name not in self.doc.layers:
      self.doc.layers.add(name, color=color, linetype=linetype)
    return name

  def line(self, layer, a, b):
    return self.space.add_line(a, b, dxfattribs={"layer": self.layer(layer)})

  def poly(self, layer, points, closed=True):
    if closed and tuple(points[0]) == tuple(points[-1]):
      points = points[:-1]
    return self.space.add_lwpolyline(points, close=closed,
                                     dxfattribs={"layer": self.layer(layer)})

  def rect(self, layer, x0, y0, x1, y1):
    return self.poly(layer, [(x0, y0), (x1, y0), (x1, y1), (x0, y1)])

  def circle(self, layer, center, radius):
    return self.space.add_circle(center, radius, dxfattribs={"layer": self.layer(layer)})

  def text(self, layer, at, words, height=None, center=True):
    """center=True: `at` is the middle of the words AND their insertion point,
    so a script that reads the insertion point finds the same place."""
    from ezdxf.enums import TextEntityAlignment as A
    e = self.space.add_text(str(words), height=height or self.height,
                            dxfattribs={"layer": self.layer(layer)})
    e.set_placement(at, align=A.MIDDLE_CENTER if center else A.LEFT)
    if center:
      e.dxf.insert = at
    return e

  def zone(self, layer, points, label, text_layer=None):
    """A closed outline with its label at a point inside it."""
    e = self.poly(layer, points)
    self.text(text_layer or layer, label_point(points), label)
    return e

  def grid(self, xs: dict, ys: dict, layer="S-GRID", beyond=None):
    """Grid lines with a bubble at one end. xs, ys: {"1": x, ...}, {"A": y, ...}."""
    r = self.height * 1.4
    out = beyond if beyond is not None else 4 * r
    x0, x1 = min(xs.values()), max(xs.values())
    y0, y1 = min(ys.values()), max(ys.values())
    self.layer(layer, 8, "CENTER")
    for name, x in xs.items():
      self.line(layer, (x, y0 - out), (x, y1 + out))
      self.circle(layer, (x, y1 + out + r), r)
      self.text(layer, (x, y1 + out + r), name)
    for name, y in ys.items():
      self.line(layer, (x0 - out, y), (x1 + out, y))
      self.circle(layer, (x0 - out - r, y), r)
      self.text(layer, (x0 - out - r, y), name)

  def dim(self, a, b, offset, layer="S-DIMS", text="<>"):
    """A dimension parallel to a-b, moved by offset to the left of a->b."""
    e = self.space.add_aligned_dim(
        p1=a, p2=b, distance=offset, text=text, dxfattribs={"layer": self.layer(layer)},
        override={"dimtxt": self.height, "dimasz": self.height, "dimscale": 1,
                  "dimexe": self.height / 2, "dimexo": self.height / 2,
                  "dimgap": self.height / 3, "dimdec": 2, "dimlfac": 1, "dimlunit": 2})
    e.render()

  def table(self, corner, rows, layer="S-TABLE", widths=None):
    """A ruled table; corner is its upper left. rows: lists of cells."""
    n = max(len(r) for r in rows)
    rows = [[str(c) for c in r] + [""] * (n - len(r)) for r in rows]
    h, (x, y) = self.height * 2, corner
    widths = widths or [max(len(r[c]) for r in rows) * self.height + self.height * 2
                        for c in range(n)]
    xs = [x + sum(widths[:c]) for c in range(n + 1)]
    for i in range(len(rows) + 1):
      self.line(layer, (xs[0], y - i * h), (xs[-1], y - i * h))
    for v in xs:
      self.line(layer, (v, y), (v, y - len(rows) * h))
    for i, r in enumerate(rows):
      for c, cell in enumerate(r):
        if cell:
          self.text(layer, (xs[c] + self.height, y - (i + .5) * h - self.height / 2),
                    cell, center=False)

  def save(self, path) -> str:
    """Writes the file, opens it again and returns the report of check_plan."""
    self.doc.saveas(path)
    return "\n".join(check_plan(path)[0])


def check_plan(path, zones=None, labels=None):
  """(report lines, faults) of a DXF. zones: a layer whose closed polylines must
  not overlap, labels: the text layer with one label inside a zone."""
  import ezdxf
  from ezdxf import recover
  try:
    doc = ezdxf.readfile(path)
  except (ezdxf.DXFStructureError, UnicodeDecodeError):
    doc, _ = recover.readfile(path)
  count, open_, shapes, words = {}, [], {}, {}
  for e in doc.modelspace():
    lay = e.dxf.layer
    count[lay, e.dxftype()] = count.get((lay, e.dxftype()), 0) + 1
    if e.dxftype() == "LWPOLYLINE":
      pts = [(float(p[0]), float(p[1])) for p in e.get_points()]
      if e.closed:
        shapes.setdefault(lay, []).append(pts)
      else:
        open_.append(lay)
    elif e.dxftype() in ("TEXT", "MTEXT"):
      text = e.dxf.text if e.dxftype() == "TEXT" else e.plain_text()
      words.setdefault(lay, []).append((text, (e.dxf.insert.x, e.dxf.insert.y)))
  lines = [f"{lay}: {n} {kind}" for (lay, kind), n in sorted(count.items())]
  faults = [] if count else ["the model space is empty"]
  errors = doc.audit().errors
  if errors:
    faults.append(f"{len(errors)} errors in the DXF structure")
  if zones:
    polys = shapes.get(zones, [])
    if not polys:
      faults.append(f"no closed polyline on layer {zones}")
    if zones in open_:
      faults.append(f"{open_.count(zones)} open polylines on layer {zones}")
    area = 0.0
    for i, a in enumerate(polys):
      area += abs(sum(p[0] * q[1] - q[0] * p[1] for p, q in zip(a, a[1:] + a[:1]))) / 2
      for j in range(i):
        if _overlap(a, polys[j]):
          faults.append(f"zones {j + 1} and {i + 1} on {zones} overlap")
    lines.append(f"{zones}: {len(polys)} closed shapes, total area {area:.2f}")
    if labels:
      found = words.get(labels, [])
      if not found:
        faults.append(f"no text on layer {labels}")
      for text, at in found:
        if not any(inside(at, p) for p in polys):
          faults.append(f"the label {text!r} is in no shape of {zones}")
  return lines + ["FAULT " + f for f in faults], faults


def _overlap(a, b) -> bool:
  """True if two polygons share an area (a common edge is not an overlap)."""
  box = lambda p: (min(x for x, _ in p), min(y for _, y in p),
                   max(x for x, _ in p), max(y for _, y in p))
  p, q = box(a), box(b)
  if min(p[2], q[2]) - max(p[0], q[0]) <= 1e-6 or min(p[3], q[3]) - max(p[1], q[1]) <= 1e-6:
    return False
  # the cells between all corner coordinates: exact for sides on x and y, and
  # a sampled test for other shapes
  xs = sorted({x for x, _ in a + b})
  ys = sorted({y for _, y in a + b})
  for x0, x1 in zip(xs, xs[1:]):
    for y0, y1 in zip(ys, ys[1:]):
      if x1 - x0 > 1e-6 and y1 - y0 > 1e-6:
        m = ((x0 + x1) / 2, (y0 + y1) / 2)
        if inside(m, a) and inside(m, b):
          return True
  return False


if __name__ == "__main__":
  if len(sys.argv) < 2:
    print(__doc__)
    sys.exit(2)
  report, wrong = check_plan(*sys.argv[1:4])
  print("\n".join(report))
  sys.exit(1 if wrong else 0)
