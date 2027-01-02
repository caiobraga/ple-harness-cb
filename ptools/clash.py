"""Overlaps between the solids of an IFC model, and the parts of each network.

  python3 /tmp/ptools/clash.py MODEL.ifc [--tol-mm 2] [--join-mm 20]

Reads the exported file, so it sees what a coordination check sees: every pair
of elements, also two segments of the same service at their joint. It needs
numpy; without ifcopenshell it reads extruded solids with ifc_plain.py. Exit code:
0 no overlap, 1 overlaps or elements with no usable shape, 2 not checked.
It also lists side-by-side contact with a gap of zero: equipment, furniture or a
run on a wall or column, and two services of different kinds. Clash tools differ
on such faces, and some count them. What rests on, or hangs from, another element
and racks or units in one row are not listed.
"""
import argparse
import collections
import itertools
import sys

SKIP = ("IfcOpeningElement", "IfcSpatialElement", "IfcSpatialStructureElement",
        "IfcAnnotation", "IfcGrid", "IfcPort", "IfcVirtualElement")


CONTACT = 1e-5  # m: two faces nearer than this lie on each other


def contact(np, p, q, tol):
  """Side by side with no gap: the fit-out on a wall or column, or two services."""
  a, b = p.owner, q.owner
  fixed = [x.is_a("IfcWall") or x.is_a("IfcColumn") for x in (a, b)]
  flow = [x.is_a("IfcDistributionElement") for x in (a, b)]
  if any(flow):  # a tap or a drop is often modelled as a proxy
    flow = [f or x.is_a("IfcBuildingElementProxy") for f, x in zip(flow, (a, b))]
  loose = [f or x.is_a("IfcFurnishingElement") for f, x in zip(flow, (a, b))]
  if not (fixed[0] and loose[1] or fixed[1] and loose[0]
          or all(flow) and label(a) != label(b)):
    return False
  side = np.minimum(p.hi, q.hi) - np.maximum(p.lo, q.lo)
  thin = int(np.argmin(side))
  return (abs(float(side[thin])) < CONTACT and float(np.sort(side)[1]) > tol
          and (thin < 2 or any(fixed)))


def unique_axes(np, vectors, limit=64):
  """Unit vectors with no two parallel."""
  out = []
  for v in vectors:
    n = np.linalg.norm(v)
    if n < 1e-12:
      continue
    v = v / n
    if all(abs(float(v @ w)) < 1 - 1e-7 for w in out):
      out.append(v)
      if len(out) >= limit:
        break
  return out


class Part:
  """One connected piece of the mesh of an element."""

  def __init__(self, np, owner, verts, faces):
    self.owner, self.v = owner, verts
    tri = verts[faces]
    self.lo, self.hi = verts.min(0), verts.max(0)
    normals = np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0])
    size = np.linalg.norm(normals, axis=1)
    keep = size > 1e-12
    normals, tri = normals[keep] / size[keep][:, None], tri[keep]
    self.normals = unique_axes(np, normals)
    # an edge between two faces of one plane is no edge of the solid
    seen = collections.defaultdict(list)
    for f, n in zip(faces[keep], normals):
      for a, b in ((0, 1), (1, 2), (2, 0)):
        seen[tuple(sorted((int(f[a]), int(f[b]))))].append(n)
    self.edges = unique_axes(np, [
        verts[a] - verts[b] for (a, b), ns in seen.items()
        if len(ns) < 2 or abs(float(ns[0] @ ns[1])) < 1 - 1e-7])
    offset = np.einsum("ij,ij->i", normals, tri[:, 0]) if len(tri) else np.zeros(0)
    out = (verts @ normals.T - offset) if len(tri) else np.zeros((1, 1))
    # convex: all points on one side of each face, whatever its orientation
    self.convex = bool(np.all((out.max(0) < 1e-5) | (out.min(0) > -1e-5)))


def parts(np, owner, verts, faces):
  """Splits a mesh into its connected pieces (points at one place are one)."""
  _, first, same = np.unique(np.round(verts, 6), axis=0, return_index=True,
                             return_inverse=True)
  verts, faces = verts[first], np.asarray(same).reshape(-1)[faces]
  root = list(range(len(verts)))

  def find(i):
    while root[i] != i:
      root[i] = root[root[i]]
      i = root[i]
    return i

  for a, b, c in faces:
    root[find(int(a))] = find(int(b))
    root[find(int(b))] = find(int(c))
  groups = collections.defaultdict(list)
  for f in faces:
    groups[find(int(f[0]))].append(f)
  for some in groups.values():
    used, index = np.unique(np.array(some), return_inverse=True)
    yield Part(np, owner, verts[used], np.asarray(index).reshape(-1, 3))


def depth(np, a, b):
  """Least translation that separates two convex parts (0 when they are apart)."""
  axes = [*a.normals, *b.normals,
          *unique_axes(np, [np.cross(x, y) for x in a.edges for y in b.edges], 256)]
  if not axes:
    return 0.0
  m = np.array(axes).T
  pa, pb = a.v @ m, b.v @ m
  overlap = np.minimum(pa.max(0) - pb.min(0), pb.max(0) - pa.min(0))
  return max(0.0, float(overlap.min()))


def label(e):
  kind = getattr(e, "ObjectType", None) or getattr(e, "PredefinedType", None)
  return e.is_a() + (f"/{kind}" if kind else "")


def load_plain(path):
  """The same as load() for a container with no ifcopenshell."""
  import numpy as np
  import ifc_plain
  model = ifc_plain.Reader(path)
  good, bad, unread = model.shapes()
  pieces = []
  for e, verts, faces in good:
    if e.is_a() in ("IFCBUILDING", "IFCBUILDINGSTOREY"):
      continue
    pieces += parts(np, e, np.array(verts, float), np.array(faces, int))
  if unread:
    print(f"NOT READ: {len(unread)} elements with a shape of another type "
          f"({', '.join(sorted({k for _, k in unread})[:4])})")
  return np, model, pieces, [f"{label(e)} {e.Name or e.GlobalId}: {why}" for e, why in bad], \
      model.hosts()


def load(path):
  try:
    import ifcopenshell
    import ifcopenshell.geom
  except ImportError:
    return load_plain(path)
  import numpy as np
  model = ifcopenshell.open(path)
  settings = ifcopenshell.geom.settings()
  try:
    settings.set("use-world-coords", True)
  except Exception:  # older versions name it in another way
    settings.set(settings.USE_WORLD_COORDS, True)
  hosts = set()
  for rel in model.by_type("IfcRelFillsElement"):
    void = rel.RelatingOpeningElement
    for r in getattr(void, "VoidsElements", ()):
      hosts.add(frozenset((r.RelatingBuildingElement.id(),
                           rel.RelatedBuildingElement.id())))
  pieces, bad, skip = [], [], known(model)
  for e in model.by_type("IfcProduct"):
    space = e.is_a("IfcBuilding") or e.is_a("IfcBuildingStorey")
    if not e.Representation or any(e.is_a(k) for k in skip) and not space:
      continue
    try:
      shape = ifcopenshell.geom.create_shape(settings, e)
      if space:
        continue
      verts = np.array(shape.geometry.verts, float).reshape(-1, 3)
      faces = np.array(shape.geometry.faces, int).reshape(-1, 3)
      if len(faces):
        pieces += parts(np, e, verts, faces)
      else:
        bad.append(f"{label(e)} {e.Name or e.GlobalId}: the solid has no faces")
    except Exception as exc:  # one element with no usable shape
      bad.append(f"{label(e)} {e.Name or e.GlobalId}: {type(exc).__name__}")
  if bad:  # ifcopenshell does not say why; the plain reader often knows
    try:
      import ifc_plain
      why = {e.Name or e.GlobalId: w for e, w in ifc_plain.Reader(path).shapes()[1]}
      bad = [next((f"{line.rsplit(': ', 1)[0]}: {w}" for n, w in why.items()
                   if n and f" {n}: " in line), line) for line in bad]
    except Exception:  # the list of elements is enough
      pass
  return np, model, pieces, bad, hosts


def known(model):
  """The names in SKIP that this file's schema has."""
  names = []
  for k in SKIP:
    try:
      model.by_type(k)
      names.append(k)
    except Exception:  # not in this schema
      pass
  return names


def pairs(np, pieces, gap):
  """Index pairs whose bounding boxes come nearer than `gap` (sweep on x)."""
  order = sorted(range(len(pieces)), key=lambda i: pieces[i].lo[0])
  active = []
  for i in order:
    p = pieces[i]
    active = [j for j in active if pieces[j].hi[0] + gap >= p.lo[0]]
    for j in active:
      q = pieces[j]
      if (p.lo[1] <= q.hi[1] + gap and q.lo[1] <= p.hi[1] + gap
          and p.lo[2] <= q.hi[2] + gap and q.lo[2] <= p.hi[2] + gap):
        yield i, j
    active.append(i)


def main():
  ap = argparse.ArgumentParser()
  ap.add_argument("model")
  ap.add_argument("--tol-mm", type=float, default=2.0)
  ap.add_argument("--join-mm", type=float, default=20.0)
  ap.add_argument("--show", type=int, default=12)
  a = ap.parse_args()
  try:
    np, _, pieces, bad, hosts = load(a.model)
  except ImportError as exc:  # no numpy: the solids can still be looked at
    import ifc_plain
    print(f"CLASH: not checked, {exc}")
    sys.argv = [sys.argv[0], a.model]
    return ifc_plain.main() or 2
  except Exception as exc:
    print(f"CLASH: not checked, {type(exc).__name__}: {exc}")
    return 2
  tol, join = a.tol_mm / 1000, a.join_mm / 1000
  found, unsure, touch = {}, {}, {}
  for i, j in pairs(np, pieces, CONTACT):
    p, q = pieces[i], pieces[j]
    ids = frozenset((p.owner.id(), q.owner.id()))
    if len(ids) < 2 or ids in hosts:
      continue
    box = np.minimum(p.hi, q.hi) - np.maximum(p.lo, q.lo)
    if p.convex and q.convex and contact(np, p, q, tol):
      touch[ids] = (p.owner, q.owner)
    if float(box.min()) <= tol:
      continue
    d = depth(np, p, q)
    if d <= tol:
      continue
    into = found if p.convex and q.convex else unsure
    at = (np.minimum(p.hi, q.hi) + np.maximum(p.lo, q.lo)) / 2
    if ids not in into or into[ids][0] < d:
      into[ids] = (d, p.owner, q.owner, at)
  elements = {p.owner.id() for p in pieces}
  print(f"CLASH: {len(elements)} solids, {len(found)} overlaps deeper than "
        f"{a.tol_mm:g} mm, {len(unsure)} to look at, {len(bad)} with no shape")
  for title, rows in (("OVERLAP", found), ("LOOK AT (a shape is not convex)", unsure)):
    kinds = collections.Counter(
        " x ".join(sorted((label(x), label(y)))) for _, x, y, _ in rows.values())
    for kind, n in kinds.most_common(10):
      print(f"{title}: {n} of {kind}")
    for d, x, y, at in sorted(rows.values(), key=lambda r: -r[0])[:a.show]:
      print(f"- {x.Name or x.GlobalId} ({x.GlobalId}) x {y.Name or y.GlobalId} "
            f"({y.GlobalId}): {d * 1000:.1f} mm near "
            f"({at[0]:.3f}, {at[1]:.3f}, {at[2]:.3f}) m")
  if touch:
    print(f"CONTACT: {len(touch)} items lie beside an element of another kind with a gap of 0 mm")
    for x, y in list(touch.values())[:a.show]:
      print(f"- {x.Name or x.GlobalId} x {y.Name or y.GlobalId}")
  # Networks: the flow parts of one kind that touch
  flow = [k for k, p in enumerate(pieces) if p.owner.is_a("IfcDistributionElement")
          and ("Segment" in p.owner.is_a() or "Fitting" in p.owner.is_a())]
  kinds = collections.defaultdict(list)
  for k in flow:
    kinds[label(pieces[k].owner)].append(k)
  for kind, members in sorted(kinds.items()):
    some = [pieces[k] for k in members]
    root = list(range(len(some)))

    def find(i, root=root):
      while root[i] != i:
        i = root[i]
      return i

    for i, j in pairs(np, some, join):
      root[find(i)] = find(j)
    where = {}
    for i, p in enumerate(some):
      where.setdefault(p.owner.id(), i)
      root[find(i)] = find(where[p.owner.id()])
    n = len({find(i) for i in range(len(some))})
    print(f"NETWORK: {kind}, {len(where)} elements, {n} separate group"
          f"{'' if n == 1 else 's'} (parts nearer than {a.join_mm:g} mm are joined)")
  for line in bad[:5]:
    print("NO SHAPE:", line)
  return 1 if found or touch or bad else 0


if __name__ == "__main__":
  sys.exit(main())
