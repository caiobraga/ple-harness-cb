"""General engineering calculations with known closed forms.

Each docstring gives the equation, the units and the sign. The project's
documents govern: when a document gives its own equation, coefficient or
rounding, use that one and take only the arithmetic from here. Standard library
only.
"""
from __future__ import annotations

import math
from decimal import ROUND_HALF_UP, Decimal

# ---- units --------------------------------------------------------------------
G = 9.80665
_UNITS = {
    "length": {"m": 1, "mm": 1e-3, "cm": 1e-2, "km": 1e3, "in": .0254, "ft": .3048,
               "yd": .9144, "mi": 1609.344},
    "area": {"m2": 1, "mm2": 1e-6, "cm2": 1e-4, "ha": 1e4, "in2": .0254**2,
             "ft2": .3048**2, "sf": .3048**2, "yd2": .9144**2, "acre": 43560 * .3048**2},
    "volume": {"m3": 1, "L": 1e-3, "in3": .0254**3, "ft3": .3048**3, "cf": .3048**3,
               "yd3": .9144**3, "cy": .9144**3, "gal": 231 * .0254**3,
               "acre-ft": 43560 * .3048**3},
    "force": {"N": 1, "kN": 1e3, "MN": 1e6, "lb": 4.4482216152605, "lbf": 4.4482216152605,
              "kip": 4448.2216152605, "kgf": G},
    "mass": {"kg": 1, "g": 1e-3, "t": 1e3, "lbm": .45359237, "ton": 907.18474},
    "pressure": {"Pa": 1, "kPa": 1e3, "MPa": 1e6, "GPa": 1e9, "bar": 1e5,
                 "psi": 6894.757293168, "ksi": 6894757.293168, "psf": 47.88025898034,
                 "ksf": 47880.25898034, "ftH2O": 2989.0669, "inH2O": 249.08891,
                 "mH2O": 9806.65, "atm": 101325},
    "line load": {"N/m": 1, "kN/m": 1e3, "plf": 14.593902937, "klf": 14593.902937,
                  "lb/in": 175.126835, "kip/in": 175126.835},
    "moment": {"N*m": 1, "kN*m": 1e3, "lb*ft": 1.3558179483, "kip*ft": 1355.8179483,
               "kip*in": 112.98482903, "lb*in": .11298482903},
    "flow": {"m3/s": 1, "L/s": 1e-3, "m3/h": 1 / 3600, "gpm": 231 * .0254**3 / 60,
             "cfs": .3048**3, "cfm": .3048**3 / 60, "mgd": 1e6 * 231 * .0254**3 / 86400},
    "speed": {"m/s": 1, "km/h": 1 / 3.6, "ft/s": .3048, "fpm": .3048 / 60, "mph": .44704},
    "power": {"W": 1, "kW": 1e3, "MW": 1e6, "hp": 745.69987158, "Btu/h": .29307107,
              "tonR": 3516.8528, "MBH": 293.07107},
    "energy": {"J": 1, "kJ": 1e3, "MJ": 1e6, "kWh": 3.6e6, "MWh": 3.6e9, "Btu": 1055.05585,
               "therm": 1.0550558526e8, "MMBtu": 1.05505585e9},
    "density": {"kg/m3": 1, "pcf": 16.018463374, "g/cm3": 1000},
    "unit weight": {"kN/m3": 1, "lbf/ft3": .15708746},
}


def convert(value, a, b):
  """convert(100, "psf", "kPa"). Temperatures: "C", "F", "K". Both units must be
  of one kind; unit names as in _UNITS (kip*ft, in2, gpm, tonR, MBH...)."""
  temp = {"C": (1, 273.15), "K": (1, 0), "F": (5 / 9, 459.67 * 5 / 9)}
  if a in temp and b in temp:
    return (value * temp[a][0] + temp[a][1] - temp[b][1]) / temp[b][0]
  for table in _UNITS.values():
    if a in table and b in table:
      return value * table[a] / table[b]
  raise ValueError(f"no conversion from {a!r} to {b!r}")


def round_half_up(x, places=0):
  """Rounding as in most codes and price sheets: 2.5 -> 3, 1.005 -> 1.01.
  Python's round() gives 2 and 1.0."""
  q = Decimal(1).scaleb(-places)
  return float(Decimal(repr(float(x))).quantize(q, ROUND_HALF_UP))


def significant(x, digits=3):
  """x rounded to a number of significant digits."""
  return 0.0 if x == 0 else round_half_up(x, digits - 1 - math.floor(math.log10(abs(x))))


def combinations(effects, table):
  """Load combinations. effects: {"D": 10, "L": 20}; table: {"1.2D+1.6L": {"D":
  1.2, "L": 1.6}} with the factors of the governing document. Returns (values,
  name of the largest, name of the smallest). A load that is missing is an
  error, not zero."""
  values = {n: math.fsum(f * effects[k] for k, f in c.items()) for n, c in table.items()}
  return values, max(values, key=values.get), min(values, key=values.get)


# ---- sections and beams -------------------------------------------------------
def polygon(points):
  """Area, centroid, perimeter and second moments about the centroid of a
  polygon [(x, y), ...]. Any direction of the points."""
  p = list(points)
  if len(p) > 1 and tuple(p[0]) == tuple(p[-1]):
    p = p[:-1]
  a = cx = cy = ix = iy = 0.0
  for (x1, y1), (x2, y2) in zip(p, p[1:] + p[:1]):
    c = x1 * y2 - x2 * y1
    a += c / 2
    cx += (x1 + x2) * c / 6
    cy += (y1 + y2) * c / 6
    ix += (y1 * y1 + y1 * y2 + y2 * y2) * c / 12
    iy += (x1 * x1 + x1 * x2 + x2 * x2) * c / 12
  if abs(a) < 1e-12:
    raise ValueError("the polygon has no area")
  cx, cy = cx / a, cy / a
  s = 1 if a > 0 else -1
  return {"area": abs(a), "x": cx, "y": cy, "Ix": s * ix - abs(a) * cy**2,
          "Iy": s * iy - abs(a) * cx**2,
          "perimeter": math.fsum(math.dist(q, r) for q, r in zip(p, p[1:] + p[:1]))}


def section(kind, *size):
  """Area, I, S and r about the strong axis, in the unit of the sizes.

  "rect" (b, h); "pipe" (outside diameter, wall); "rod" (d); "I" (depth, flange
  width, flange thickness, web thickness), without fillets; "box" (b, h, wall).
  """
  if kind == "rect":
    b, h = size
    a, i, c = b * h, b * h**3 / 12, h / 2
  elif kind in ("pipe", "rod"):
    d = size[0]
    di = d - 2 * size[1] if kind == "pipe" else 0
    if not 0 <= di < d:
      raise ValueError("the wall is too thick")
    a, i, c = math.pi * (d**2 - di**2) / 4, math.pi * (d**4 - di**4) / 64, d / 2
  elif kind == "I":
    h, b, tf, tw = size
    hw = h - 2 * tf
    a, i, c = 2 * b * tf + hw * tw, (b * h**3 - (b - tw) * hw**3) / 12, h / 2
  elif kind == "box":
    b, h, t = size
    bi, hi = b - 2 * t, h - 2 * t
    a, i, c = b * h - bi * hi, (b * h**3 - bi * hi**3) / 12, h / 2
  else:
    raise ValueError(kind)
  return {"A": a, "I": i, "S": i / c, "r": math.sqrt(i / a)}


def _solve(K, F):
  """Gauss elimination with partial pivoting for a banded or small matrix."""
  n = len(F)
  A = [row[:] + [F[i]] for i, row in enumerate(K)]
  for i in range(n):
    p = max(range(i, n), key=lambda r: abs(A[r][i]))
    if abs(A[p][i]) < 1e-30:
      raise ValueError("the structure is not stable: add a support")
    A[i], A[p] = A[p], A[i]
    for r in range(i + 1, n):
      if A[r][i]:
        f = A[r][i] / A[i][i]
        for c in range(i, n + 1):
          if A[i][c]:
            A[r][c] -= f * A[i][c]
  x = [0.0] * n
  for i in reversed(range(n)):
    x[i] = (A[i][n] - math.fsum(A[i][c] * x[c] for c in range(i + 1, n) if A[i][c])) / A[i][i]
  return x


def beam(length, supports, points=(), lines=(), EI=1.0, parts=48):
  """Reactions, moments, shears and deflection of a straight beam, also over
  several spans and with overhangs.

  supports: [(x, "pin") or (x, "fix")]. points: [(x, P)], P positive down.
  lines: [(x0, x1, w)], a constant load per length, positive down. EI in the same
  units (kip and in: EI in kip*in2; kN and m: kN*m2). Returns reactions {x: up},
  M_max (sagging, positive) and M_min (hogging) with their x, V_max (absolute),
  y_max (largest movement down, positive) with its x. With EI=1 the forces are
  right and the deflection is not. Moments are exact at supports and loads, and
  sampled at `parts` points between.
  """
  xs = {0.0, float(length)} | {float(s[0]) for s in supports} | {float(p[0]) for p in points}
  for a, b, _ in lines:
    if not 0 <= a < b <= length:
      raise ValueError("a line load is outside of the beam")
    xs |= {float(a), float(b)}
  if min(xs) < 0 or max(xs) > length:
    raise ValueError("a support or load is outside of the beam")
  base = sorted(xs)
  for a, b in zip(base, base[1:]):
    n = max(2, round(parts * (b - a) / length))
    xs |= {a + (b - a) * k / n for k in range(1, n)}
  xs = sorted(xs)
  at = {x: i for i, x in enumerate(xs)}
  n = 2 * len(xs)
  K, F = [[0.0] * n for _ in range(n)], [0.0] * n
  load = []
  for e, (a, b) in enumerate(zip(xs, xs[1:])):
    L, m = b - a, (a + b) / 2
    w = math.fsum(q for x0, x1, q in lines if x0 <= m <= x1)
    load.append(w)
    k = [[12, 6 * L, -12, 6 * L], [6 * L, 4 * L * L, -6 * L, 2 * L * L],
         [-12, -6 * L, 12, -6 * L], [6 * L, 2 * L * L, -6 * L, 4 * L * L]]
    f = [w * L / 2, w * L * L / 12, w * L / 2, -w * L * L / 12]
    for i in range(4):
      F[2 * e + i] += f[i]
      for j in range(4):
        K[2 * e + i][2 * e + j] += k[i][j] * EI / L**3
  for x, P in points:
    F[2 * at[float(x)]] += P
  fixed = set()
  for x, kind in supports:
    if kind not in ("pin", "fix"):
      raise ValueError("a support is 'pin' or 'fix'")
    fixed |= {2 * at[float(x)]} | ({2 * at[float(x)] + 1} if kind == "fix" else set())
  free = [i for i in range(n) if i not in fixed]
  part = _solve([[K[i][j] for j in free] for i in free], [F[i] for i in free])
  u = [0.0] * n
  for i, v in zip(free, part):
    u[i] = v
  react = {}
  for x, _ in supports:
    i = 2 * at[float(x)]
    react[x] = -(math.fsum(K[i][j] * u[j] for j in range(n)) - F[i])
  # u is positive down, so the reaction up is the load less the stiffness force
  M, V, reach = [], [], sorted((float(x), r) for x, r in react.items())
  fix_moment = {float(x): math.fsum(K[2 * at[float(x)] + 1][j] * u[j] for j in range(n))
                - F[2 * at[float(x)] + 1] for x, kind in supports if kind == "fix"}
  for x in xs:
    m = math.fsum(r * (x - a) for a, r in reach if a < x) - math.fsum(
        P * (x - a) for a, P in points if a < x)
    v = math.fsum(r for a, r in reach if a < x) - math.fsum(P for a, P in points if a < x)
    after = math.fsum(r for a, r in reach if a <= x) - math.fsum(
        P for a, P in points if a <= x)
    q = 0.0
    for a, b, w in lines:
      if x > a:
        d = min(x, b) - a
        m -= w * d * (x - a - d / 2)
        q += w * d
    left = m + math.fsum(k for a, k in fix_moment.items() if a < x)
    M += [(left, x), (m + math.fsum(k for a, k in fix_moment.items() if a <= x), x)]
    V += [abs(v - q), abs(after - q) if x < length else 0.0]
  hi, lo = max(M), min(M)
  y = max((u[2 * i], x) for i, x in enumerate(xs))
  return {"reactions": react, "M_max": hi[0], "x_M_max": hi[1], "M_min": lo[0],
          "x_M_min": lo[1], "V_max": max(V), "y_max": y[0], "x_y_max": y[1]}


# ---- water ------------------------------------------------------------------
def pipe_loss(flow, diameter, length, roughness=4.5e-5, viscosity=1.004e-6, fittings=0.0):
  """Head loss in m of a full pipe, Darcy-Weisbach with Colebrook-White (laminar
  below Re 2300). SI: m3/s, m, m, m, m2/s. fittings: the sum of K."""
  v = flow / (math.pi * diameter**2 / 4)
  re = v * diameter / viscosity
  if re < 2300:
    f = 64 / re
  else:
    f = .02
    for _ in range(60):
      f = (-2 * math.log10(roughness / diameter / 3.7 + 2.51 / (re * math.sqrt(f))))**-2
  return {"velocity": v, "Re": re, "f": f,
          "head": (f * length / diameter + fittings) * v * v / (2 * G)}


def hazen_williams(gpm, inside_in, feet, C):
  """Friction loss in psi: 4.52 Q^1.85 / (C^1.85 d^4.87) per foot."""
  return 4.52 * gpm**1.85 / (C**1.85 * inside_in**4.87) * feet


def open_channel(flow, n, slope, bottom, side=0.0, metric=True):
  """Normal and critical depth of a trapezoidal channel (Manning). side: H per
  1 V. metric: m3/s and m; else cfs and ft (1.486). Returns the depths, the
  velocity, the area and the Froude number at normal depth."""
  k, g = (1.0, G) if metric else (1.486, 32.174)
  area = lambda y: y * (bottom + side * y)
  top = lambda y: bottom + 2 * side * y

  def root(f):
    hi = 1.0
    while f(hi) < 0:
      hi *= 2
      if hi > 1e6:
        raise ValueError("no depth found")
    lo = 0.0
    for _ in range(200):
      mid = (lo + hi) / 2
      lo, hi = (mid, hi) if f(mid) < 0 else (lo, mid)
    return hi

  def capacity(y):
    a = area(y)
    return k / n * a * (a / (bottom + 2 * y * math.hypot(1, side)))**(2 / 3) * math.sqrt(slope)
  yn = root(lambda y: capacity(y) - flow)
  yc = root(lambda y: area(y)**3 * g - flow**2 * top(y))
  v = flow / area(yn)
  return {"normal_depth": yn, "critical_depth": yc, "velocity": v, "area": area(yn),
          "froude": v / math.sqrt(g * area(yn) / top(yn))}


def pump_power(flow, head, efficiency, density=998.2):
  """Shaft power in kW: density g Q H / efficiency. m3/s, m, 0 to 1, kg/m3."""
  if not 0 < efficiency <= 1:
    raise ValueError("the efficiency is a fraction between 0 and 1")
  return density * G * flow * head / efficiency / 1000


# ---- electrical -----------------------------------------------------------------
def three_phase_current(kva, volts):
  """Line current in A from kVA and line-to-line volts."""
  return kva * 1000 / (math.sqrt(3) * volts)


def voltage_drop(volts, amps, r, x, length, pf, sets=1, phases=3):
  """Voltage drop: k I (R cos + X sin), line to line. r, x: ohm per length unit
  of one conductor, `length` one way in that unit, sets: conductors in parallel.
  k is sqrt(3) for 3 phases and 2 for a single-phase circuit. Lagging pf > 0.
  Also the exact drop |Vs| - |Vr|, with volts at the source."""
  k = math.sqrt(3) if phases == 3 else 2.0
  R, X, sin = r * length / sets, x * length / sets, math.sqrt(1 - pf * pf)
  drop = k * amps * (R * pf + X * sin)
  a, b = drop, k * amps * (X * pf - R * sin)
  exact = volts - (math.sqrt(volts**2 - b**2) - a)
  return {"drop": drop, "percent": 100 * drop / volts, "exact_drop": exact,
          "exact_percent": 100 * exact / volts}


def transformer_impedance(kva, volts, percent_z, x_over_r):
  """(R, X) in ohm, referred to `volts` (line to line)."""
  z = percent_z / 100 * volts**2 / (kva * 1000)
  r = z / math.hypot(1, x_over_r)
  return r, r * x_over_r


def fault_current(volts, impedances, motor_amps=0.0):
  """Three-phase bolted fault in A (symmetrical, rms): V / (sqrt(3) |Z|), Z the
  sum of the (R, X) in series from the source to the fault, all referred to
  `volts`. A utility source: X = volts^2 / (MVA 1e6). motor_amps is added."""
  r, x = math.fsum(z[0] for z in impedances), math.fsum(z[1] for z in impedances)
  return {"amps": volts / (math.sqrt(3) * math.hypot(r, x)) + motor_amps,
          "x_over_r": x / r if r else math.inf, "R": r, "X": x}


# ---- soil ---------------------------------------------------------------------
def stress_under_corner(q, B, L, z):
  """Vertical stress under the corner of a uniform load on a rectangle
  (Boussinesq, Newmark). For the center use four quarters: 4 times the corner of
  B/2 by L/2."""
  m, n = B / z, L / z
  s = m * m + n * n + 1
  t = 2 * m * n * math.sqrt(s)
  angle = math.atan2(t, s - m * m * n * n)
  return q / (4 * math.pi) * (t / (s + m * m * n * n) * (s + 1) / s + angle)


def stress_2to1(q, B, L, z):
  """Average vertical stress at depth z with the 2V:1H spread."""
  return q * B * L / ((B + z) * (L + z))


def consolidation(layers):
  """Primary settlement of clay layers, in the unit of H. layers: dicts with H,
  e0, Cc, Cr, s0 (initial effective stress at mid layer), ds (increase) and pc
  (preconsolidation stress; s0 for a normally consolidated clay)."""
  total, rows = 0.0, []
  for a in layers:
    s1, pc = a["s0"] + a["ds"], max(a["pc"], a["s0"])
    first = a["Cr"] * math.log10(min(s1, pc) / a["s0"])
    second = a["Cc"] * math.log10(s1 / pc) if s1 > pc else 0.0
    rows.append(a["H"] / (1 + a["e0"]) * (first + second))
    total += rows[-1]
  return total, rows


# ---- quantities, cost, time ---------------------------------------------------
def end_area_volume(stations):
  """Average end area volume. stations: [(distance, area), ...] in order. In
  cubic units of length; divide by 27 for yd3 from ft."""
  return math.fsum((b[0] - a[0]) * (a[1] + b[1]) / 2 for a, b in zip(stations, stations[1:]))


def grid_volume(existing, proposed, cell_area):
  """(cut, fill) from two grids of levels at the corners of equal cells: rows of
  numbers. Each cell gives the mean difference of its corners times its area, so
  a cell that changes sign gives only the net part."""
  cut = fill = 0.0
  for r in range(len(existing) - 1):
    for c in range(len(existing[0]) - 1):
      d = math.fsum(proposed[i][j] - existing[i][j]
                    for i in (r, r + 1) for j in (c, c + 1)) / 4 * cell_area
      fill, cut = fill + max(d, 0), cut + max(-d, 0)
  return cut, fill


def present_value(rate, flows):
  """flows: {year: amount}; year 0 is today, others at the end of the year."""
  return math.fsum(a / (1 + rate)**y for y, a in flows.items())


def annual_present_value(rate, years, annual=1.0, escalation=0.0):
  """Present value of an amount at the end of each year. With escalation, year 1
  is annual (1+e), as in the uniform present value with price growth."""
  k = (1 + escalation) / (1 + rate)
  return annual * (years if abs(k - 1) < 1e-12 else k * (1 - k**years) / (1 - k))


def critical_path(tasks):
  """tasks: {name: (duration, [predecessors])}, finish to start, no lag. Returns
  {name: {ES, EF, LS, LF, float}}, the length, and the critical tasks."""
  order, seen = [], {}

  def visit(n):
    if seen.get(n) == 1:
      raise ValueError(f"the tasks make a loop at {n!r}")
    if n not in seen:
      seen[n] = 1
      for p in tasks[n][1]:
        visit(p)
      seen[n] = 2
      order.append(n)
  for n in tasks:
    visit(n)
  out = {}
  for n in order:
    es = max((out[p]["EF"] for p in tasks[n][1]), default=0)
    out[n] = {"ES": es, "EF": es + tasks[n][0]}
  end = max(v["EF"] for v in out.values())
  for n in reversed(order):
    lf = min((out[s]["LS"] for s in tasks if n in tasks[s][1]), default=end)
    out[n].update(LF=lf, LS=lf - tasks[n][0], float=lf - out[n]["EF"])
  return out, end, [n for n in order if abs(out[n]["float"]) < 1e-9]


def grid_convergence(fine, medium, coarse, r21, r32, safety=1.25):
  """Observed order, extrapolated value and grid convergence index in percent
  (Roache, three grids). r21, r32: refinement ratios > 1. The method needs
  results that approach the limit from one side: `monotonic` says it."""
  e32, e21 = coarse - medium, medium - fine
  if e21 == 0 or e32 == 0:
    raise ValueError("two grids give the same value")
  s, p = (1 if e32 / e21 > 0 else -1), 2.0
  for _ in range(200):
    q = math.log((r21**p - s) / (r32**p - s)) if abs(r21 - r32) > 1e-12 else 0.0
    new = abs(math.log(abs(e32 / e21)) + q) / math.log(r21)
    if abs(new - p) < 1e-10:
      break
    p = new
  limit = fine + (fine - medium) / (r21**p - 1)
  return {"order": p, "extrapolated": limit, "monotonic": e32 / e21 > 0,
          "gci_fine_pct": 100 * safety * abs((fine - medium) / fine) / (r21**p - 1),
          "gci_medium_pct": 100 * safety * abs((medium - coarse) / medium) / (r32**p - 1)}


# ---- take-off -----------------------------------------------------------------
# US deformed bar: number -> (diameter in, weight lb/ft), ASTM A615
REBAR = {3: (.375, .376), 4: (.5, .668), 5: (.625, 1.043), 6: (.75, 1.502), 7: (.875, 2.044),
         8: (1.0, 2.670), 9: (1.128, 3.400), 10: (1.270, 4.303), 11: (1.410, 5.313),
         14: (1.693, 7.65), 18: (2.257, 13.60)}


def duct_bank(rows, columns, outside, spacing, cover, length, net=True):
  """Concrete envelope of a duct bank: width, height and volume.

  All sizes in one unit (ft gives ft3; divide by 27 for yd3). spacing is the
  clear distance between ducts, cover the concrete outside them. net=True takes
  the ducts out of the volume. Use the document's rule if it measures gross.
  """
  width = columns * outside + (columns - 1) * spacing + 2 * cover
  height = rows * outside + (rows - 1) * spacing + 2 * cover
  area = width * height - (rows * columns * math.pi * outside ** 2 / 4 if net else 0)
  return {"width": width, "height": height, "area": area, "volume": area * length}


def trench(length, bottom, depth, side=0.0):
  """Bank volume of a trench: side is horizontal per 1 vertical, on each side."""
  top = bottom + 2 * side * depth
  return {"top": top, "volume": (bottom + top) / 2 * depth * length}


def rebar(bars, length, ties=None, spacing=None, tie_length=None, lap=0.0, stock=None):
  """Weight in lb of longitudinal bars and ties; lengths in ft.

  bars: {bar number: count}; ties: the bar number; one tie at each end and at
  each spacing. lap is added for each stock length that ends in the run.
  """
  laps = max(0, math.ceil(length / stock - 1e-9) - 1) if stock else 0
  long = sum(n * (length + laps * lap) * REBAR[k][1] for k, n in bars.items())
  count = math.floor(length / spacing + 1e-9) + 1 if ties else 0
  tie = count * tie_length * REBAR[ties][1] if ties else 0.0
  return {"longitudinal_lb": long, "ties": count, "ties_lb": tie, "total_lb": long + tie}


def cost_roll_up(direct, steps):
  """A price from its direct cost and markups, each on the base it names.

  steps: [(name, rate, base)], in order. base is "direct", "running" (the
  subtotal at that point) or a list of names. Returns each amount and the total.
      cost_roll_up(1000, [("overhead", .10, "direct"), ("profit", .08, "running")])
  """
  parts, total = {"direct": float(direct)}, float(direct)
  for name, rate, base in steps:
    if name in parts:
      raise ValueError(f"{name} is there twice")
    on = total if base == "running" else sum(parts[b] for b in ([base] if isinstance(base, str) else base))
    parts[name] = on * rate
    total += parts[name]
  return {**parts, "total": total}


# ---- dates --------------------------------------------------------------------
def add_days(start, days, working=False, holidays=(), count_start=False):
  """The date some days after start (ISO text or date); negative goes back.

  working=True counts Monday to Friday without the holidays. count_start=True
  makes the start day number 1. The contract says which one applies.
  """
  from datetime import date, timedelta
  read = lambda d: d if isinstance(d, date) else date.fromisoformat(str(d))
  day, off = read(start), {read(h) for h in holidays}
  free = lambda d: working and (d.weekday() > 4 or d in off)
  step, left = (1 if days >= 0 else -1), abs(int(days))
  if count_start and left and not free(day):
    left -= 1
  while left:
    day += timedelta(step)
    left -= not free(day)
  return day


def days_between(start, end, working=False, holidays=()):
  """Days after start up to and including end; negative if end is earlier."""
  from datetime import date, timedelta
  read = lambda d: d if isinstance(d, date) else date.fromisoformat(str(d))
  a, b, off = read(start), read(end), {read(h) for h in holidays}
  if b < a:
    return -days_between(b, a, working, holidays)
  if not working:
    return (b - a).days
  return sum((a + timedelta(i)).weekday() < 5 and a + timedelta(i) not in off
             for i in range(1, (b - a).days + 1))
