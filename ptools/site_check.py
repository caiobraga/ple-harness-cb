#!/usr/bin/env python3
"""Routes and points of a deliverable, compared with the project's plan (DXF).

  python3 site_check.py PLAN.dxf "0,0; 50,0; 50,80"       one route
  python3 site_check.py --auto OUTPUT... [--since FILE]    every route and point
                                    of the delivered tables, on the project plans

For each route it prints the shapes that it passes through (layer, label and
length), the angle at which it meets each edge, and the near shapes with the
clear distance. For each point: the shapes that hold it and the near ones. It
does not know the rules: compare each line with the clause that sets a distance,
an angle, a cover or a method for that place. Coordinates and distances are in
the unit of the drawing. It needs ezdxf.
"""
from __future__ import annotations

import csv
import io
import json
import math
import os
import re
import sys
import zipfile

PAIR = r"\(?\s*-?\d+(?:\.\d+)?\s*,\s*-?\d+(?:\.\d+)?\s*\)?"
ROUTE = re.compile(rf"^\s*{PAIR}(?:\s*(?:;|\||->|\s)\s*{PAIR})+\s*;?\s*$")
NUMS = re.compile(r"-?\d+(?:\.\d+)?")
QUIET = re.compile(r"(?i)grid|title|border|defpoint|dim|hatch|legend|note|viewport|frame|table")
NEAR = 60.0       # drawing units
SHOWN_NEAR = 6
MAX_ROWS = 60


def points(text: str) -> list[tuple[float, float]]:
  n = [float(x) for x in NUMS.findall(text)]
  return list(zip(n[::2], n[1::2]))


def to_segment(p, a, b) -> float:
  L = (b[0] - a[0]) ** 2 + (b[1] - a[1]) ** 2
  t = max(0, min(1, ((p[0] - a[0]) * (b[0] - a[0]) + (p[1] - a[1]) * (b[1] - a[1])) / L)) if L else 0
  return math.dist(p, (a[0] + t * (b[0] - a[0]), a[1] + t * (b[1] - a[1])))


def crossing(a, b, c, d):
  """The fraction of a-b where it meets c-d, or None (None if parallel)."""
  r, s = (b[0] - a[0], b[1] - a[1]), (d[0] - c[0], d[1] - c[1])
  k = r[0] * s[1] - r[1] * s[0]
  if abs(k) < 1e-12:
    return None
  q = (c[0] - a[0], c[1] - a[1])
  t, u = (q[0] * s[1] - q[1] * s[0]) / k, (q[0] * r[1] - q[1] * r[0]) / k
  return t if -1e-9 <= t <= 1 + 1e-9 and -1e-9 <= u <= 1 + 1e-9 else None


def angle(a, b, c, d) -> float:
  """The angle between two lines, 0 to 90 degrees."""
  x = abs(math.degrees(math.atan2(b[1] - a[1], b[0] - a[0]) - math.atan2(d[1] - c[1], d[0] - c[0]))) % 180
  return min(x, 180 - x)


def between(a, b, c, d) -> float:
  if crossing(a, b, c, d) is not None:
    return 0.0
  return min(to_segment(a, c, d), to_segment(b, c, d), to_segment(c, a, b), to_segment(d, a, b))


class Shape:

  def __init__(self, layer, pts, closed=False, radius=0.0):
    self.layer, self.pts, self.closed, self.radius, self.label = layer, pts, closed, radius, ""
    ring = pts + [pts[0]] if closed else pts
    self.edges = list(zip(ring, ring[1:]))

  def __str__(self):
    size = f", radius {self.radius:g}" if self.radius else ""
    return f"{self.layer}{size}" + (f" '{self.label[:60]}'" if self.label else "")

  def holds(self, p) -> bool:
    if self.radius:
      return math.dist(p, self.pts[0]) < self.radius - 1e-9
    if not self.closed or min(to_segment(p, *e) for e in self.edges) < 1e-6:
      return False
    hit = False
    for (x1, y1), (x2, y2) in self.edges:
      if (y1 > p[1]) != (y2 > p[1]) and p[0] < (x2 - x1) * (p[1] - y1) / (y2 - y1) + x1:
        hit = not hit
    return hit

  def gap(self, a, b=None) -> float:
    """Clear distance from the outline to a point or to a segment."""
    if not self.edges:
      d = math.dist(a, self.pts[0]) if b is None else to_segment(self.pts[0], a, b)
      return abs(d - self.radius) if self.radius and b is None else max(0.0, d - self.radius)
    return min(to_segment(a, *e) if b is None else between(a, b, *e) for e in self.edges)


def read_plan(path: str) -> tuple[list[Shape], tuple]:
  """(shapes, extent of the drawing as x0, y0, x1, y1)."""
  import ezdxf
  shapes, labels = [], []
  for e in ezdxf.readfile(path).modelspace():
    layer, kind = e.dxf.layer, e.dxftype()
    if kind in ("TEXT", "MTEXT"):
      words = e.dxf.text if kind == "TEXT" else e.plain_text()
      labels.append((layer, tuple(e.dxf.insert)[:2], " ".join(words.split())))
    if QUIET.search(layer):
      continue
    if kind == "LWPOLYLINE":
      pts = [tuple(p) for p in e.get_points("xy")]
      closed = bool(e.closed) or len(pts) > 3 and math.dist(pts[0], pts[-1]) < 1e-9
      pts = pts[:-1] if closed and len(pts) > 1 and math.dist(pts[0], pts[-1]) < 1e-9 else pts
      if len(pts) > 1:
        shapes.append(Shape(layer, pts, closed))
    elif kind == "LINE":
      shapes.append(Shape(layer, [tuple(e.dxf.start)[:2], tuple(e.dxf.end)[:2]]))
    elif kind == "CIRCLE":
      shapes.append(Shape(layer, [tuple(e.dxf.center)[:2]], radius=e.dxf.radius))
    elif kind == "POINT":
      shapes.append(Shape(layer, [tuple(e.dxf.location)[:2]]))
  # the project limit holds everything: it says nothing of a route
  xs, ys = [p[0] for s in shapes for p in s.pts], [p[1] for s in shapes for p in s.pts]
  extent = (min(xs), min(ys), max(xs), max(ys)) if shapes else (0, 0, 0, 0)
  whole = (extent[2] - extent[0]) * (extent[3] - extent[1])
  size = lambda s: ((max(p[0] for p in s.pts) - min(p[0] for p in s.pts))
                    * (max(p[1] for p in s.pts) - min(p[1] for p in s.pts)))
  shapes = [s for s in shapes if not (s.closed and whole and size(s) > 0.8 * whole)]
  # each text goes to the nearest shape of its layer; a text in a shape, to it
  for layer, at, words in labels:
    own = [s for s in shapes if s.layer == layer]
    if own:
      s = min(own, key=lambda s: 0 if s.holds(at) else s.gap(at) + 1e-6)
      if words not in s.label:
        s.label = f"{s.label} {words}".strip()
  # a cross or a small mark of a layer whose shapes have names is only its symbol
  named = {s.layer for s in shapes if s.label}
  return [s for s in shapes if s.label or s.layer not in named
          or (s.closed or s.radius) and size(s) > 1e-3 * whole], extent


def route_lines(pts, shapes) -> list[str]:
  out, segs = [], [(a, b) for a, b in zip(pts, pts[1:]) if math.dist(a, b) > 1e-9]
  near = []
  for s in shapes:
    length, met = 0.0, []
    for n, (a, b) in enumerate(segs, 1):
      L = math.dist(a, b)
      cuts = {0.0, 1.0}
      for c, d in s.edges:
        t = crossing(a, b, c, d)
        if t is not None:
          t = min(1.0, max(0.0, t))
          cuts.add(t)
          at = (a[0] + t * (b[0] - a[0]), a[1] + t * (b[1] - a[1]))
          met.append((n, tuple(round(v, 1) for v in at), round(angle(a, b, c, d))))
      if s.radius:
        dx, dy = b[0] - a[0], b[1] - a[1]
        cx, cy = a[0] - s.pts[0][0], a[1] - s.pts[0][1]
        k = (cx * dx + cy * dy) ** 2 - L * L * (cx * cx + cy * cy - s.radius ** 2)
        if k > 0:
          cuts |= {min(1.0, max(0.0, (-(cx * dx + cy * dy) + q * math.sqrt(k)) / (L * L))) for q in (-1, 1)}
      if s.closed or s.radius:
        cuts = sorted(cuts)
        for t0, t1 in zip(cuts, cuts[1:]):
          m = (t0 + t1) / 2
          if t1 - t0 > 1e-9 and s.holds((a[0] + m * (b[0] - a[0]), a[1] + m * (b[1] - a[1]))):
            length += (t1 - t0) * L
    if length > 1e-6:
      out.append(f"  inside {s}: {length:.1f} long" + ("" if not met else "; meets its edge " + ", ".join(
          f"at ({p[0]:g}, {p[1]:g}) {g} degrees" for _, p, g in list(dict.fromkeys(met))[:4])))
    elif met:
      places = list(dict.fromkeys(met))[:4]
      out.append(f"  meets {s}: " + "; ".join(
          f"at ({p[0]:g}, {p[1]:g}), {g} degrees to the line" for _, p, g in places))
    if length <= 1e-6 and not met and segs:
      g, (a, b) = min(((s.gap(*x), x) for x in segs), key=lambda x: x[0])
      if g <= NEAR:
        side = min((angle(a, b, *e) for e in s.edges), default=None)
        near.append((g, f"{s} {g:.1f}" + (" parallel" if side is not None and side < 1 else "")))
  if near:
    out.append("  clear distance to: " + "; ".join(x for _, x in sorted(near)[:SHOWN_NEAR]))
  return out


def point_lines(p, shapes) -> list[str]:
  inside = [str(s) for s in shapes if s.holds(p)]
  near = sorted((s.gap(p), str(s)) for s in shapes if s.gap(p) <= NEAR)
  out = [f"  inside {'; '.join(inside)}"] if inside else []
  if near:
    out.append("  distance to the outline of: " + "; ".join(f"{t} {g:.1f}" for g, t in near[:SHOWN_NEAR]))
  return out


def tables(path: str):
  """(name, header, rows) of each table in a file, a zip or a folder."""
  def read(name, data):
    low = name.lower()
    if low.endswith(".csv"):
      rows = [r for r in csv.reader(io.StringIO(data.decode("utf-8-sig", "replace"))) if any(r)]
      if rows:
        yield name, rows[0], rows[1:]
    elif low.endswith(".xlsx"):
      from openpyxl import load_workbook
      for ws in load_workbook(io.BytesIO(data), data_only=True).worksheets:
        rows = [["" if v is None else str(v) for v in r] for r in ws.iter_rows(values_only=True)]
        rows = [r for r in rows if any(r)]
        if rows:
          yield f"{name} {ws.title}", rows[0], rows[1:]
  if path.lower().endswith(".zip"):
    with zipfile.ZipFile(path) as z:
      for n in z.namelist():
        yield from read(n, z.read(n))
  else:
    with open(path, "rb") as f:
      yield from read(os.path.basename(path), f.read())


def located(head, rows):
  """(row label, points, is a route) for the cells that give a place."""
  low = [h.lower().strip() for h in head]
  ix = next((i for i, h in enumerate(low) if re.fullmatch(r"(?:x|easting)(?:_?(?:ft|m|mm|in))?", h)), None)
  iy = next((i for i, h in enumerate(low) if re.fullmatch(r"(?:y|northing)(?:_?(?:ft|m|mm|in))?", h)), None)
  for r in rows:
    label = " ".join(x for x in r[:2] if len(x) < 25)
    for v in r:
      if ROUTE.match(v):
        yield label, points(v), True
    if ix is not None and iy is not None and max(ix, iy) < len(r):
      try:
        yield label, [(float(r[ix]), float(r[iy]))], False
      except ValueError:
        pass


def auto(outputs: list[str], since: float = 0, index="/tmp/doc_index/index.json") -> str:
  with open(index) as f:
    ix = json.load(f)
  plans = []
  for f in ix.get("files", []):
    if f["ext"] == ".dxf" and not f.get("older_than") and "NAME/FOLDER SAYS STALE" not in f.get("flags", ()):
      p = f["path"] if os.path.isabs(f["path"]) else os.path.join(ix.get("root", ""), f["path"])
      try:
        plans.append((os.path.basename(p), *read_plan(p)))
      except Exception:  # an odd drawing never hides the others
        continue
  files = []
  for o in outputs:
    if os.path.isfile(o):
      files.append(o)
    for d, _, fs in os.walk(o):
      files += [os.path.join(d, f) for f in fs if f.lower().endswith((".xlsx", ".csv"))]
  files = [f for f in dict.fromkeys(files) if os.path.getmtime(f) > since]
  out, spots, count = [], [], 0
  if not plans:
    return ""
  for path in files:
    for name, head, rows in tables(path):
      for label, pts, is_route in located(head, rows):
        # the plan whose extent holds the place; the smallest one if several do
        fits = []
        for plan, shapes, (x0, y0, x1, y1) in plans:
          if x1 > x0 and all(x0 - 1 <= x <= x1 + 1 and y0 - 1 <= y <= y1 + 1 for x, y in pts):
            fits.append(((x1 - x0) * (y1 - y0), plan, shapes))
        if not fits:
          continue
        _, plan, shapes = min(fits, key=lambda x: x[0])
        lines = route_lines(pts, shapes) if is_route else point_lines(pts[0], shapes)
        if lines:
          count += 1
          if count <= MAX_ROWS:
            where = "; ".join(f"{x:g},{y:g}" for x, y in pts[:6])
            (out if is_route else spots).extend(
                [f"{name}: {label} ({where}) on {plan}"] + lines)
  if count > MAX_ROWS:
    out.append(f"... and {count - MAX_ROWS} more rows: run this script yourself")
  out = spots + out  # the points first: they are short
  return "\n".join(["ON THE PLAN: what each delivered route and point touches"] + out) if out else ""


if __name__ == "__main__":
  a = sys.argv[1:]
  if len(a) < 2:
    print(__doc__)
    sys.exit(2)
  if a[0] == "--auto":
    newer = 0.0
    if "--since" in a:
      i = a.index("--since")
      newer = os.path.getmtime(a[i + 1]) if os.path.exists(a[i + 1]) else 0.0
      del a[i:i + 2]
    print(auto(a[1:], newer))
  else:
    drawn, _ = read_plan(a[0])
    for text in a[1:]:
      p = points(text)
      print(text, *(route_lines(p, drawn) if len(p) > 1 else point_lines(p[0], drawn)), sep="\n")
