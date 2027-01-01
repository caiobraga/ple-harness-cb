"""General engineering helpers. Supply project units and limits from current inputs."""
import heapq
import math
import sys
from bisect import bisect_left
from collections import defaultdict


def interpolate(table, radius):
    """Linear capacity interpolation, only where the specification allows it."""
    points = sorted(table)
    xs = [x for x, _ in points]
    if not xs or len(set(xs)) != len(xs) or not xs[0] <= radius <= xs[-1]:
        raise ValueError("Invalid table or radius outside rated range")
    i = bisect_left(xs, radius)
    if xs[i] == radius:
        return points[i][1]
    a, b = points[i-1], points[i]
    return a[1] + (b[1]-a[1]) * (radius-a[0]) / (b[0]-a[0])


def calendar(blocks, caps):
    """Audit (start, exclusive_finish, demand_dict) integer day blocks. Return peaks and violations."""
    days = defaultdict(lambda: defaultdict(float))
    for start, finish, needs in blocks:
        if finish <= start:
            raise ValueError("Empty or reversed block")
        for resource, amount in needs.items():
            if resource not in caps or amount < 0 or not math.isfinite(amount):
                raise ValueError(resource)
            for day in range(start, finish):
                days[day][resource] += amount
    peaks = {k: max((v.get(k,0) for v in days.values()), default=0) for k in caps}
    return peaks, [(d,k,n,caps[k]) for d,v in sorted(days.items()) for k,n in v.items() if n > caps[k]]


def choose(candidates, margins, cost):
    """Minimize cost over feasible designs. margins(c) maps each check to signed slack >=0."""
    best = None
    for c in candidates:
        checks = margins(c)
        if not checks or not all(math.isfinite(v) and v >= 0 for v in checks.values()):
            continue
        value = cost(c)
        if math.isfinite(value) and (best is None or value < best[0]):
            best = value, c, checks
    if best is None:
        raise ValueError("No verified feasible candidate")
    return best


def route(start, end, bounds, obstacles, clearance=0, bend=1):
    """A* on integer XY grid. Closed rectangles (xmin,ymin,xmax,ymax).
    Supply centerline bounds and clearance including half width. Checks whole edges.
    """
    xmin,ymin,xmax,ymax = bounds
    if clearance < 0 or bend < 0 or not all(isinstance(v,int) for v in (*start,*end,*bounds)):
        raise ValueError("Invalid grid or penalty")
    boxes = list(obstacles)
    def free(p,q):
        x,y = p
        u,v = q
        return xmin <= u <= xmax and ymin <= v <= ymax and all(
            max(x,u) < a-clearance or min(x,u) > c+clearance or
            max(y,v) < b-clearance or min(y,v) > d+clearance for a,b,c,d in boxes)
    if not free(start,start) or not free(end,end):
        raise ValueError("Blocked endpoint")
    queue = [(0,0,start,0)]
    best = {(start,0):0}
    prev = {}
    while queue:
        _,g,p,last = heapq.heappop(queue)
        if g != best[p,last]:
            continue
        if p == end:
            path = [p]
            while (p,last) in prev:
                p,last = prev[p,last]
                path.append(p)
            return path[::-1]
        for dx,dy in ((1,0),(-1,0),(0,1),(0,-1)):
            q = p[0]+dx,p[1]+dy
            axis = 1 if dx else 2
            score = g+1+(bend if last and last != axis else 0)
            if score < best.get((q,axis),math.inf) and free(p,q):
                best[q,axis] = score
                prev[q,axis] = p,last
                heapq.heappush(queue,(score+abs(q[0]-end[0])+abs(q[1]-end[1]),score,q,axis))
    raise ValueError("No route within bounds")


def _positive(*values):
    if any(not math.isfinite(x) or x <= 0 for x in values):
        raise ValueError("Expected finite positive dimensions or ratings")


def phase_margins(assets, links, limits, weights, requirements):
    """Audit phased networks. assets maps node->first phase, including source.
    links: (phase, kind, u, v, measured_length). limits: phase->weighted cap.
    Each (phase, kind, source, target) in requirements is a
    required connection. Split at actual junctions before calling. Undirected.
    """
    links = list(links)
    if not limits or any(p not in limits for p in assets.values()):
        raise ValueError("Missing phase budget")
    for p, k, a, b, length in links:
        if p not in limits or max(assets[a], assets[b]) > p:
            raise ValueError("Connection precedes its endpoint")
        _positive(length, weights[k])

    def audit(requirements):
        margins = {}
        for p, cap in limits.items():
            _positive(cap)
            margins[f"budget/{p}"] = cap - math.fsum(
                weights[k]*length for q,k,a,b,length in links if q <= p)
        for i,(p,k,source,target) in enumerate(requirements):
            if p not in limits or k not in weights or max(assets[source],assets[target]) > p:
                raise ValueError("Unknown phase, network or unavailable endpoint")
            graph = defaultdict(set)
            for q,kind,a,b,_ in links:
                if q <= p and kind == k:
                    graph[a].add(b)
                    graph[b].add(a)
            seen, todo = {source}, [source]
            while todo:
                for node in graph[todo.pop()] - seen:
                    seen.add(node)
                    todo.append(node)
            margins[f"connected/{i}/{p}/{k}"] = 0 if target in seen else -1
        return margins
    return audit(requirements)


def shoring_options(area, height, pressure, grids, posts):
    """Uniform tributary area screen. posts: (id, max_extension, rating, unit_cost).
    Supply net extension and combined design pressure. Verify actual grid edges separately.
    """
    _positive(area, height, pressure)
    grids = list(grids)
    options = []
    for name, extension, rating, price in posts:
        _positive(extension, rating, price)
        for pitch in grids:
            _positive(pitch)
            demand = pressure*pitch**2
            if height <= extension and demand <= rating:
                n = math.ceil(area/pitch**2)
                options.append(dict(post=name, pitch=pitch, count=n, demand=demand,
                                    reserve=rating-demand, cost=n*price))
    return sorted(options, key=lambda x:x["cost"])


def shore_blocks(start, strike, cure, area, fraction):
    """Return calendar blocks for original shores and immediate reshoring, finish exclusive."""
    _positive(area)
    if not start < strike <= cure or not 0 <= fraction <= 1:
        raise ValueError("Invalid shore dates or fraction")
    if strike < cure and fraction == 0:
        raise ValueError("Early release requires a positive replacement fraction")
    blocks = [(start, strike, {"area":area})]
    if strike < cure:
        blocks.append((strike, cure, {"area":area*fraction}))
    return blocks


def conduit_margins(segments, od, conductors, max_fill_pct, jam_band=None):
    """Identical round cables. segments: (length, actual inside diameter).
    Optional closed jam band applies to three cables. Zero fill slack is allowed.
    """
    _positive(od, conductors, max_fill_pct)
    if int(conductors) != conductors or max_fill_pct > 100:
        raise ValueError("Invalid count or percent")
    if jam_band is not None:
        lo,hi = jam_band
        _positive(lo,hi)
        if lo >= hi or conductors != 3:
            raise ValueError("Check applicability of the three-cable band")
    margins = {}
    for i,(length,diameter) in enumerate(segments):
        _positive(length, diameter)
        ratio = diameter/od
        margins[f"fill_pp/{i}"] = max_fill_pct-100*conductors/ratio**2
        if jam_band is not None:
            margins[f"jam/{i}"] = -1 if lo <= ratio <= hi else min(abs(lo-ratio),abs(hi-ratio))
    if not margins:
        raise ValueError("No conduit segments")
    return margins


def progressive_charge(base, tiers):
    """Ordered (cumulative upper bound, fractional rate) bands. Last may end at infinity."""
    if not math.isfinite(base) or base < 0:
        raise ValueError("Invalid cost base")
    total = prev = 0
    for upper,rate in tiers:
        if not upper > prev or not math.isfinite(rate) or rate < 0:
            raise ValueError("Invalid pricing tier")
        total += max(0,min(base,upper)-prev)*rate
        prev = upper
    if prev < base:
        raise ValueError("Missing pricing tier")
    return total


def sight_clearance(observer_z, source_z, crossings):
    """Minimum line-of-sight height minus opaque barrier top. Negative means screened.
    crossings contains (entry_fraction, exit_fraction, absolute_top_z) on the ray
    from observer to source, with all elevations referred to the same datum.
    Exclude structures absent in the phase. No crossings returns positive infinity.
    """
    if not all(map(math.isfinite, (observer_z, source_z))):
        raise ValueError("Non-finite elevation")
    clearance = math.inf
    for a,b,top in crossings:
        if not 0 <= a < b <= 1 or not math.isfinite(top):
            raise ValueError("Invalid crossing")
        clearance = min(clearance, *(observer_z+t*(source_z-observer_z)-top for t in (a,b)))
    return clearance


def reconcile(expected, exported):
    """Compare exact ID multisets, including compound keys and repeated entries."""
    from collections import Counter
    want, got = Counter(expected), Counter(exported)
    return dict(missing=dict(want-got), excess=dict(got-want))


def compare_designs(candidates, margins, cost, limit=1000):
    """Bounded alternative search. Return best feasible candidate and rejection counts.
    Supply the same named constraints on every design. Cost is only read for
    feasible candidates. None means no design passed all checks in this sample.
    """
    from itertools import islice
    if not isinstance(limit, int) or limit <= 0:
        raise ValueError("Expected positive evaluation budget")
    rejected = defaultdict(int)
    best = keys = None
    n = 0
    for n, candidate in enumerate(islice(candidates, limit), 1):
        checks = dict(margins(candidate))
        if keys is None:
            keys = set(checks)
        if not checks or set(checks) != keys:
            raise ValueError("Incomplete or inconsistent set of constraints")
        failed = [k for k,v in checks.items() if not math.isfinite(v) or v < 0]
        if failed:
            for k in failed:
                rejected[k] += 1
            continue
        value = cost(candidate)
        if not math.isfinite(value):
            raise ValueError("Non-finite objective")
        if best is None or value < best[0]:
            best = value, candidate, checks
    return best, dict(rejected), n


def network3d(terminals, bounds, obstacles, clearance=0.0, bend=0.0, extra=((), (), ()),
              tries=12):
    """Short axis-aligned network that joins all terminals, on exact coordinates.

    terminals: [(x,y,z), ...], the first one is the entry. obstacles: boxes
    (xmin,ymin,zmin,xmax,ymax,zmax). bounds: one such box for the centerline.
    clearance: number or (x,y,z), half of the size of the run plus the free
    distance. A run may touch the inflated box and never enters it. Put any run
    already placed into obstacles before the next service. extra: more grid
    coordinates per axis (levels, row centers). Returns the list of paths, each
    a list of corner points; a branch starts on an earlier path. Each terminal
    is joined to the nearest part of the network, then `tries` junction points
    between the terminals are tested and kept if the network gets shorter. It
    is a good network, not a proved shortest one: compare levels and tries with
    total_length. Solids of two
    segments that meet at a corner overlap: end one at the face of the other.
    """
    import numpy as np
    clear = (clearance,)*3 if isinstance(clearance, (int,float)) else tuple(clearance)
    lo, hi = bounds[:3], bounds[3:]
    boxes = [(tuple(b[i]-clear[i] for i in range(3)), tuple(b[i+3]+clear[i] for i in range(3)))
             for b in obstacles]
    axes = []
    for i in range(3):
        values = {float(t[i]) for t in terminals} | {float(v) for v in extra[i]}
        for a,b in boxes:
            values |= {float(a[i]), float(b[i])}
        axes.append(np.array(sorted(v for v in values if lo[i] <= v <= hi[i])))
    shape = tuple(len(a) for a in axes)
    if min(shape) == 0 or shape[0]*shape[1]*shape[2] > 3_000_000:
        raise ValueError(f"Grid of {shape} points: merge obstacles or reduce extra")
    node = np.zeros(shape, bool)
    edge = [np.zeros(shape, bool) for _ in range(3)]  # from a point to the next one
    for a,b in boxes:
        inside = [slice(np.searchsorted(axes[i], a[i], "right"),
                        np.searchsorted(axes[i], b[i], "left")) for i in range(3)]
        node[tuple(inside)] = True
        for i in range(3):
            cut = list(inside)
            cut[i] = slice(max(0, np.searchsorted(axes[i], a[i], "right")-1),
                           np.searchsorted(axes[i], b[i], "left"))
            edge[i][tuple(cut)] = True
    def index(t):
        found = []
        for i in range(3):
            k = int(np.searchsorted(axes[i], float(t[i])))
            if k >= shape[i] or axes[i][k] != float(t[i]):
                raise ValueError(f"Terminal {t} outside bounds")
            found.append(k)
        if node[tuple(found)]:
            raise ValueError(f"Terminal {t} is inside an inflated obstacle")
        return tuple(found)
    def grow(points):
      tree, left, paths = {points[0]}, set(points[1:])-{points[0]}, []
      while left:
          best = {(p,3):0.0 for p in tree}
          prev, queue = {}, [(0.0,p,3) for p in tree]
          heapq.heapify(queue)
          end = None
          while queue:
              g,p,last = heapq.heappop(queue)
              if g > best[p,last]:
                  continue
              if p in left:
                  end = p,last
                  break
              for i in range(3):
                  for step in (1,-1):
                      k = p[i]+step
                      if not 0 <= k < shape[i]:
                          continue
                      q = p[:i]+(k,)+p[i+1:]
                      if edge[i][p if step > 0 else q] or node[q]:
                          continue
                      score = g+abs(float(axes[i][k]-axes[i][p[i]]))+(bend if last not in (3,i) else 0)
                      if score < best.get((q,i),math.inf)-1e-12:
                          best[q,i] = score
                          prev[q,i] = p,last
                          heapq.heappush(queue,(score,q,i))
          if end is None:
              raise ValueError(f"No route to {len(left)} terminal(s) within bounds")
          path = [end[0]]
          while end in prev:
              end = prev[end]
              path.append(end[0])
          path.reverse()
          tree.update(path)
          left -= tree
          spots = [tuple(float(axes[i][p[i]]) for i in range(3)) for p in path]
          paths.append([s for n,s in enumerate(spots) if n in (0,len(spots)-1) or
                        sum(spots[n-1][i] != spots[n+1][i] for i in range(3)) > 1])
      return paths
    points = [index(t) for t in terminals]
    best = grow(points)
    size = total_length(best)
    spots = [sorted({p[i] for p in points}) for i in range(3)]
    middle = [sorted(p[i] for p in points)[len(points)//2] for i in range(3)]
    between = sorted(((x,y,z) for x in spots[0] for y in spots[1] for z in spots[2]
                      if (x,y,z) not in points and not node[x,y,z]),
                     key=lambda p: (sum(abs(float(axes[i][p[i]]-axes[i][middle[i]]))
                                        for i in range(3)), p))
    for p in between[:tries] if len(set(points)) > 2 else ():
        try:
            other = grow(points+[p])
        except ValueError:  # the junction is closed in
            continue
        if total_length(other) < size-1e-9:
            best, size, points = other, total_length(other), points+[p]
    return best


def total_length(paths):
    """Length of the axis-aligned paths of network3d."""
    return math.fsum(abs(a[i]-b[i]) for p in paths for a,b in zip(p,p[1:]) for i in range(3))


class PlaneModel:
    """Linear in-plane model: axial bars, pure-shear panels and springs. It needs numpy.

    For roof and floor diaphragms, shear walls and plane trusses. Use one set of
    units (kip, in and kip/in, or kN and m).

        m = PlaneModel()
        m.node("A", 0, 0)                      # any hashable name
        m.bar("A", "B", EA, tag="chord")
        m.panel("A", "B", "C", "D", Gt)        # a rectangle with sides on x and y,
                                               # corners in order; Gt = force/length
        m.spring("A", "x", k, tag="frame 1")
        m.load("B", fx, fy)                    # loads at one node add up
        r = m.solve()                          # ground=1e-9: a small spring on each
                                               # free degree of freedom, times the
                                               # largest stiffness; ground_k sets it
        r["u"]["B"]        (ux, uy)
        r["bars"]          [(tag, a, b, force)], tension positive
        r["panels"]        [(tag, corners, shear flow)], force per length
        r["springs"]       [(tag, node, axis, force that the spring gives)]
        r["ground"]        share of the load carried by the small springs: near 0,
                           or the model has no load path
        r["notes"]         faults of the model or the loads; also on stderr

    A roof or a floor in one call, with the loads that go with it:

        m = PlaneModel.grid(xs, ys, Gt, EAx, EAy, EA_edge, holes=[(x0, y0, x1, y1)])
        m.spring((30, 0), "x", k)      # nodes are named (x, y), from xs and ys
        m.wind("x", total)             # half on each of the two edges PERPENDICULAR
                                       # to the force, uniform along the edge
        m.area_load("x", total)        # by tributary area: inertia, weight
        m.couple(total * e)            # an eccentricity as a couple in the plan;
                                       # solve with +e and with -e
        m.clear()                      # removes the loads for the next case

    xs, ys: the lines that have members (joists, girders, edges), no others: a line
    with no bar along it can move freely. A panel that a hole cuts carries no shear
    and is left out, so do not add lines for the holes.
    Gt, EAx, EAy: numbers or functions. Gt(x0, y0, x1, y1) of a panel, EAx(y) of the
    bars along x on the line y, EAy(x) of the bars along y; 0 is no panel or no bar.
    EA_edge is added on the four edges. Strips of different deck across one panel act
    in series: PlaneModel.series([(length, G), ...]) gives the Gt.
    m.solve(rigid_springs=True) gives the deflection of the diaphragm alone. Read in
    the governing clause if its limit is for that one or for the total movement.
    """

    @classmethod
    def grid(cls, xs, ys, Gt, EAx=0, EAy=0, EA_edge=0, holes=()):
        xs, ys = sorted({float(x) for x in xs}), sorted({float(y) for y in ys})
        get = lambda f, *a: f(*a) if callable(f) else f
        bare = [f"y={y:g}" for y in ys[1:-1] if get(EAx, y) <= 0] + [
            f"x={x:g}" for x in xs[1:-1] if get(EAy, x) <= 0]
        if bare:
            raise ValueError(f"the lines {', '.join(bare[:6])} have no bar along them, so "
                             "their nodes can move freely: use only lines with members")
        cut = lambda x0, y0, x1, y1: any(a < x1 and x0 < c and b < y1 and y0 < d
                                         for a, b, c, d in holes)
        within = lambda x, y: any(a < x < c and b < y < d for a, b, c, d in holes)
        m = cls()
        for x in xs:
            for y in ys:
                if not within(x, y):
                    m.node((x, y), x, y)
        for y in ys:
            ea = get(EAx, y) + (EA_edge if y in (ys[0], ys[-1]) else 0)
            for a, b in zip(xs, xs[1:]):
                if ea > 0 and not within((a + b) / 2, y):
                    m.bar((a, y), (b, y), ea, tag=f"y={y:g}")
        for x in xs:
            ea = get(EAy, x) + (EA_edge if x in (xs[0], xs[-1]) else 0)
            for a, b in zip(ys, ys[1:]):
                if ea > 0 and not within(x, (a + b) / 2):
                    m.bar((x, a), (x, b), ea, tag=f"x={x:g}")
        for x0, x1 in zip(xs, xs[1:]):
            for y0, y1 in zip(ys, ys[1:]):
                g = 0 if cut(x0, y0, x1, y1) else get(Gt, x0, y0, x1, y1)
                if g > 0:
                    m.panel((x0, y0), (x1, y0), (x1, y1), (x0, y1), g)
        return m

    @staticmethod
    def series(strips):
        """Gt of strips [(length, G), ...] that lie one after the other."""
        return sum(n for n, _ in strips) / sum(n / g for n, g in strips)

    def clear(self):
        self.f.clear()

    def _axis(self, axis):
        if axis not in ("x", "y"):
            raise ValueError("axis is 'x' or 'y'")
        return "xy".index(axis)

    def _weights(self):
        """Tributary area of each node from the panels."""
        w = defaultdict(float)
        for _, corners, _ in self.panels:
            (x0, y0), (x1, y1) = self.at[corners[0]], self.at[corners[2]]
            for n in corners:
                w[n] += abs((x1 - x0) * (y1 - y0)) / 4
        if not w:
            raise ValueError("the model has no panel")
        return w

    def area_load(self, axis, total):
        k, w = self._axis(axis), self._weights()
        whole = sum(w.values())
        for n, a in w.items():
            self.f[n][k] += total * a / whole

    def wind(self, axis, total):
        k = self._axis(axis)
        ends = [p[k] for p in self.at.values()]
        for end in (min(ends), max(ends)):
            line = sorted((p[1 - k], n) for n, p in self.at.items() if p[k] == end)
            length = line[-1][0] - line[0][0]
            for (a, n), (b, o) in zip(line, line[1:]):
                for node in (n, o):
                    self.f[node][k] += total / 2 * (b - a) / length / 2

    def couple(self, moment):
        """Forces with no resultant and the given moment (positive from x to y)."""
        w = self._weights()
        whole = sum(w.values())
        cx = sum(a * self.at[n][0] for n, a in w.items()) / whole
        cy = sum(a * self.at[n][1] for n, a in w.items()) / whole
        polar = sum(a * ((self.at[n][0] - cx)**2 + (self.at[n][1] - cy)**2)
                    for n, a in w.items())
        for n, a in w.items():
            self.f[n][0] -= moment * a * (self.at[n][1] - cy) / polar
            self.f[n][1] += moment * a * (self.at[n][0] - cx) / polar

    def _notes(self, ground):
        """Loads that do not go through the panels, and a model with no path."""
        out = []
        if ground > 0.02:
            out.append(f"{ground:.1%} of the load goes to the small springs, not to the "
                       "supports: the model has no complete load path")
        for k, axis in enumerate("xy"):
            lines = {self.at[n][1 - k] for _, n, a, _ in self.springs if a == axis}
            loads = [(abs(f[k]), self.at[n][1 - k]) for n, f in self.f.items()]
            total = sum(v for v, _ in loads)
            other = sum(abs(f[1 - k]) for f in self.f.values())
            direct = sum(v for v, c in loads if c in lines)
            if self.panels and total > 1e-9 and total >= other and direct > 0.6 * total:
                where = ", ".join(f"{'yx'[k]}={c:g}" for c in sorted(lines))
                out.append(f"{direct / total:.0%} of the load along {axis} is applied on the "
                           f"lines of its own supports ({where}), so it does not cross the "
                           "diaphragm. Wind enters at the edges perpendicular to the force: "
                           "use m.wind()")
        return out

    def __init__(self):
        self.at, self.f = {}, defaultdict(lambda: [0.0, 0.0])
        self.bars, self.panels, self.springs = [], [], []

    def node(self, name, x, y):
        if name in self.at and self.at[name] != (float(x), float(y)):
            raise ValueError(f"node {name!r} has two positions")
        self.at[name] = (float(x), float(y))
        return name

    def bar(self, a, b, EA, tag=""):
        if math.dist(self.at[a], self.at[b]) <= 0 or EA <= 0:
            raise ValueError(f"bar {a!r}-{b!r}: no length or no stiffness")
        self.bars.append((tag, a, b, float(EA)))

    def panel(self, a, b, c, d, Gt, tag=""):
        pts = [self.at[n] for n in (a, b, c, d)]
        xs, ys = {p[0] for p in pts}, {p[1] for p in pts}
        if len(xs) != 2 or len(ys) != 2 or len(set(pts)) != 4 or Gt <= 0:
            raise ValueError("a panel is a rectangle with sides on x and y, and Gt > 0")
        self.panels.append((tag, (a, b, c, d), float(Gt)))

    def spring(self, node, axis, k, tag=""):
        if axis not in ("x", "y") or k <= 0 or node not in self.at:
            raise ValueError("axis is 'x' or 'y', k > 0, on a node of the model")
        self.springs.append((tag, node, axis, float(k)))

    def load(self, node, fx=0.0, fy=0.0):
        if node not in self.at:
            raise ValueError(f"no node {node!r}")
        self.f[node][0] += fx
        self.f[node][1] += fy

    def _strain(self, corners):
        """(dof, coefficient) pairs of the mean shear strain, and the area."""
        pts = [self.at[n] for n in corners]
        x0, x1 = min(p[0] for p in pts), max(p[0] for p in pts)
        y0, y1 = min(p[1] for p in pts), max(p[1] for p in pts)
        w, h = x1 - x0, y1 - y0
        row = []
        for n, (x, y) in zip(corners, pts):
            row.append((2 * self.i[n], (1 if y == y1 else -1) / (2 * h)))
            row.append((2 * self.i[n] + 1, (1 if x == x1 else -1) / (2 * w)))
        return row, w * h

    def solve(self, ground=1e-9, ground_k=None, rigid_springs=False):
        import numpy as np
        self.i = {n: k for k, n in enumerate(self.at)}
        size = 2 * len(self.i)
        K, F, terms = np.zeros((size, size)), np.zeros(size), []
        for tag, a, b, EA in self.bars:
            (xa, ya), (xb, yb) = self.at[a], self.at[b]
            L = math.hypot(xb - xa, yb - ya)
            c, s = (xb - xa) / L, (yb - ya) / L
            i, j = 2 * self.i[a], 2 * self.i[b]
            terms.append(([(i, -c), (i + 1, -s), (j, c), (j + 1, s)], EA / L))
        for tag, corners, Gt in self.panels:
            row, area = self._strain(corners)
            terms.append((row, Gt * area))
        springs = [(t, n, a, k * (1e4 if rigid_springs else 1)) for t, n, a, k in self.springs]
        for tag, n, axis, k in springs:
            terms.append(([(2 * self.i[n] + (axis == "y"), 1.0)], k))
        for row, k in terms:
            idx, v = [d for d, _ in row], np.array([c for _, c in row])
            K[np.ix_(idx, idx)] += k * np.outer(v, v)
        for n, (fx, fy) in self.f.items():
            F[2 * self.i[n]] += fx
            F[2 * self.i[n] + 1] += fy
        small = ground_k if ground_k is not None else ground * K.max()
        K[np.diag_indices(size)] += small
        u = np.linalg.solve(K, F)
        value = lambda row: float(sum(c * u[d] for d, c in row))
        nb, np_ = len(self.bars), len(self.panels)
        share = float(small * np.abs(u).sum() / max(np.abs(F).sum(), 1e-300))
        notes = self._notes(share)
        for n in notes:
            print("PLANE MODEL:", n, file=sys.stderr)
        return {
            "u": {n: (float(u[2 * k]), float(u[2 * k + 1])) for n, k in self.i.items()},
            "bars": [(t, a, b, value(terms[k][0]) * terms[k][1])
                     for k, (t, a, b, _) in enumerate(self.bars)],
            "panels": [(t, c, value(terms[nb + k][0]) * Gt)
                       for k, (t, c, Gt) in enumerate(self.panels)],
            "springs": [(t, n, axis, -value(terms[nb + np_ + k][0]) * s)
                        for k, (t, n, axis, s) in enumerate(springs)],
            "ground": share,
            "notes": notes,
        }
