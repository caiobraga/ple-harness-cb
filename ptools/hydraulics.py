"""Hydrology and hydraulics: weirs, orifices, ponds, runoff and channels.

Each docstring gives the equation and the units. Coefficients have no default
when their value depends on the structure: take them from the project's
documents, which govern over this file. `metric` False means ft, cfs and
g = 32.174; True means m, m3/s and g = 9.80665. A weir coefficient C has units
(ft^0.5/s or m^0.5/s): C_metric = 0.552 C_us. Standard library only.
"""
from __future__ import annotations

import math
from bisect import bisect_right

G_US, G_SI = 32.174, 9.80665


def _g(metric):
  return G_SI if metric else G_US


def _need(**values):
  for name, v in values.items():
    if not math.isfinite(v) or v <= 0:
      raise ValueError(f"{name} must be a positive number, not {v}")


def bisect_root(f, lo, hi, steps=200):
  """x between lo and hi where f changes its sign."""
  a, b = f(lo), f(hi)
  if a == 0 or b == 0:
    return lo if a == 0 else hi
  if a * b > 0:
    raise ValueError(f"no change of sign between {lo} and {hi}")
  for _ in range(steps):
    mid = (lo + hi) / 2
    if f(mid) * a > 0:
      lo = mid
    else:
      hi = mid
  return (lo + hi) / 2


# ---- outlets --------------------------------------------------------------------
def weir(head, length, C, side=0.0, contractions=0):
  """Q = C L H^1.5, broad-crested, ogee or sharp-crested as C says. side: H per
  1 V of each end slope, adds 0.8 C side H^2.5 (both ends). contractions: number
  of end contractions, each takes 0.1 H from L (Francis). No flow for H <= 0."""
  _need(length=length, C=C)
  if head <= 0:
    return 0.0
  return C * max(0.0, length - 0.1 * contractions * head) * head**1.5 \
      + 0.8 * C * side * head**2.5


def weir_head(flow, length, C, side=0.0, contractions=0):
  """The head that passes `flow` over the weir."""
  _need(flow=flow)
  hi = 1.0
  while weir(hi, length, C, side, contractions) < flow:
    hi *= 2
    if hi > 1e4:
      raise ValueError("the weir cannot pass this flow")
  return bisect_root(lambda h: weir(h, length, C, side, contractions) - flow, 0.0, hi)


def v_notch(head, angle_deg, Cd=0.58, metric=False):
  """Q = 8/15 Cd sqrt(2g) tan(angle/2) H^2.5."""
  return 0.0 if head <= 0 else (8 / 15 * Cd * math.sqrt(2 * _g(metric))
                                * math.tan(math.radians(angle_deg) / 2) * head**2.5)


def orifice(head, area, Cd=0.6, metric=False):
  """Q = Cd A sqrt(2 g h), h from the water surface to the centre of a free
  orifice, or the difference of the levels of a submerged one."""
  _need(area=area, Cd=Cd)
  return 0.0 if head <= 0 else Cd * area * math.sqrt(2 * _g(metric) * head)


def riser(stage, crest, perimeter, area, Cw, Co=0.6, metric=False):
  """A horizontal open top: the smaller of its weir and orifice flows."""
  h = stage - crest
  return 0.0 if h <= 0 else min(weir(h, perimeter, Cw), orifice(h, area, Co, metric))


# ---- ponds ------------------------------------------------------------------------
def table(points):
  """A function that interpolates (x, y) points linearly. It refuses a value
  outside the table: extend the table, do not guess."""
  pts = sorted((float(x), float(y)) for x, y in points)
  xs = [x for x, _ in pts]
  if len(pts) < 2 or len(set(xs)) != len(xs):
    raise ValueError("a table needs two or more different x values")

  def at(x):
    if not xs[0] - 1e-9 <= x <= xs[-1] + 1e-9:
      raise ValueError(f"{x} is outside the table, {xs[0]} to {xs[-1]}")
    i = min(max(bisect_right(xs, x) - 1, 0), len(xs) - 2)
    (x0, y0), (x1, y1) = pts[i], pts[i + 1]
    return y0 + (y1 - y0) * (x - x0) / (x1 - x0)
  return at


def storage(contours, conic=False):
  """(elevation, area) -> [(elevation, volume above the lowest one)]. Average end
  area, or the conic rule h/3 (A1 + A2 + sqrt(A1 A2))."""
  pts, out = sorted(contours), []
  total = 0.0
  for n, (z, a) in enumerate(pts):
    if a < 0:
      raise ValueError("negative area")
    if n:
      z0, a0 = pts[n - 1]
      total += (z - z0) * ((a0 + a + math.sqrt(a0 * a)) / 3 if conic else (a0 + a) / 2)
    out.append((z, total))
  return out


def route_pond(inflow, dt, stage_storage, outflow, start, substeps=1):
  """Level-pool routing (storage indication, trapezoidal):
  2S2/dt + O2 = I1 + I2 + 2S1/dt - O1.

  inflow: flows at equal steps of dt seconds. stage_storage: (stage, volume) in
  ft3 or m3 (1 acre-ft = 43,560 ft3). outflow: a function of stage that gives the
  sum of ALL outlets. start: first stage. Returns peaks, the rows (t, I, O, stage)
  and the volume error, which must be near 0. Use a smaller dt or more substeps
  until the peak stage does not change. Give an inflow that ends with zeros if the
  peak is late: `peak_at_end` True means that the peak was not reached."""
  _need(dt=dt)
  vol = table(stage_storage)
  lo, hi = min(z for z, _ in stage_storage), max(z for z, _ in stage_storage)
  z, h = float(start), dt / substeps
  rows, came, went = [(0.0, inflow[0], outflow(z), z)], 0.0, 0.0
  first = vol(z)
  for n, (a, b) in enumerate(zip(inflow, inflow[1:])):
    for k in range(substeps):
      i1 = a + (b - a) * k / substeps
      i2 = a + (b - a) * (k + 1) / substeps
      o1 = outflow(z)
      right = i1 + i2 + 2 * vol(z) / h - o1
      level = lambda s: 2 * vol(s) / h + outflow(s) - right
      if level(hi) < 0:
        raise ValueError(f"the water rises above the table ({hi}) at t = {n * dt + k * h:g} s")
      z = lo if level(lo) >= 0 else bisect_root(level, lo, hi, 80)
      came += (i1 + i2) / 2 * h
      went += (o1 + outflow(z)) / 2 * h
    rows.append(((n + 1) * dt, b, outflow(z), z))
  top = max(rows, key=lambda r: r[3])
  return {"peak_stage": top[3], "time_of_peak": top[0], "peak_out": max(r[2] for r in rows),
          "peak_in": max(inflow), "peak_at_end": top is rows[-1], "rows": rows,
          "volume_error": (came - went - (vol(z) - first)) / came if came else 0.0}


def freeboard(top_of_dam, peak_stage, required):
  """Freeboard, its margin and whether it is enough."""
  have = top_of_dam - peak_stage
  return {"freeboard": have, "margin": have - required, "ok": have >= required}


# ---- runoff -----------------------------------------------------------------------
def composite_cn(parts):
  """Area-weighted curve number of (area, CN)."""
  total = sum(a for a, _ in parts)
  _need(area=total)
  if any(not 0 < cn <= 100 for _, cn in parts):
    raise ValueError("a curve number is above 0 and at most 100")
  return sum(a * cn for a, cn in parts) / total


def runoff_depth(rain, cn, ratio=0.2):
  """Inches: Q = (P - ratio S)^2 / (P + (1 - ratio) S), S = 1000/CN - 10."""
  s = 1000 / cn - 10
  return 0.0 if rain <= ratio * s else (rain - ratio * s)**2 / (rain + (1 - ratio) * s)


def rational(C, intensity, acres):
  """Peak flow in cfs, Q = C i A, with i in in/h for the time of concentration."""
  return C * intensity * acres


def sheet_flow_hours(n, feet, rain2, slope):
  """TR-55 sheet flow: 0.007 (n L)^0.8 / (P2^0.5 s^0.4). L at most 300 ft (100 ft
  in newer editions); P2 is the 2-year, 24-hour rain in inches."""
  _need(n=n, feet=feet, rain2=rain2, slope=slope)
  if feet > 300:
    raise ValueError("sheet flow is at most 300 ft")
  return 0.007 * (n * feet)**0.8 / (math.sqrt(rain2) * slope**0.4)


def shallow_flow_hours(feet, slope, paved=False):
  """TR-55 shallow concentrated flow: V = 16.1345 (20.3282 paved) s^0.5 ft/s."""
  return feet / (3600 * (20.3282 if paved else 16.1345) * math.sqrt(slope))


# The dimensionless unit hydrograph of NEH 630 chapter 16: t/Tp, q/qp
_UH = [(0, 0), (.1, .03), (.2, .1), (.3, .19), (.4, .31), (.5, .47), (.6, .66), (.7, .82),
       (.8, .93), (.9, .99), (1, 1), (1.1, .99), (1.2, .93), (1.3, .86), (1.4, .78), (1.5, .68),
       (1.6, .56), (1.7, .46), (1.8, .39), (1.9, .33), (2, .28), (2.2, .207), (2.4, .147),
       (2.6, .107), (2.8, .077), (3, .055), (3.2, .04), (3.4, .029), (3.6, .021), (3.8, .015),
       (4, .011), (4.5, .005), (5, 0)]


def unit_hydrograph(acres, tc_hours, dt_hours, factor=484):
  """SCS unit hydrograph, cfs for each inch of runoff, at steps of dt:
  Tp = dt/2 + 0.6 Tc, qp = factor A(mi2) / Tp. Use dt <= 0.133 Tc."""
  _need(acres=acres, tc_hours=tc_hours, dt_hours=dt_hours)
  tp = dt_hours / 2 + 0.6 * tc_hours
  qp, curve = factor * acres / 640 / tp, table(_UH)
  n = math.ceil(5 * tp / dt_hours)
  return [qp * curve(min(5, i * dt_hours / tp)) for i in range(n + 1)]


def scs_hydrograph(rain, cn, acres, tc_hours, dt_hours, factor=484):
  """cfs at steps of dt from the CUMULATIVE rain (in) at the same steps. The volume
  of the unit hydrograph is set to one inch exactly."""
  if any(b < a for a, b in zip(rain, rain[1:])):
    raise ValueError("the rain must be cumulative")
  depth = [runoff_depth(p, cn) for p in rain]
  excess = [b - a for a, b in zip(depth, depth[1:])]
  unit = unit_hydrograph(acres, tc_hours, dt_hours, factor)
  inch = sum(unit) * dt_hours * 3600 / (acres * 43560 / 12)
  unit = [u / inch for u in unit]
  out = [0.0] * (len(excess) + len(unit))
  for i, e in enumerate(excess):
    if e > 0:
      for j, u in enumerate(unit):
        out[i + j] += e * u
  return out


# ---- channels ---------------------------------------------------------------------
def hydraulic_jump(depth, velocity, metric=False):
  """Rectangular channel: y2 = y1/2 (sqrt(1 + 8 F1^2) - 1), loss (y2-y1)^3/(4 y1 y2)."""
  _need(depth=depth, velocity=velocity)
  fr = velocity / math.sqrt(_g(metric) * depth)
  if fr <= 1:
    return {"froude": fr, "depth": depth, "loss": 0.0, "jump": False}
  y2 = depth / 2 * (math.sqrt(1 + 8 * fr * fr) - 1)
  return {"froude": fr, "depth": y2, "loss": (y2 - depth)**3 / (4 * depth * y2), "jump": True}


def full_pipe(diameter, slope, n, metric=False):
  """Manning capacity and velocity of a circular pipe that flows full."""
  _need(diameter=diameter, slope=slope, n=n)
  v = (1.0 if metric else 1.486) / n * (diameter / 4)**(2 / 3) * math.sqrt(slope)
  return {"flow": v * math.pi * diameter**2 / 4, "velocity": v}


def culvert_outlet_control(flow, diameter, length, n, ke, tailwater, drop, barrels=1,
                           metric=False):
  """Headwater above the inlet invert of a round culvert that flows full:
  HW = TW' + (1 + ke + f) V^2/2g - drop, f = 29 n^2 L / R^1.33 (19.63 in SI),
  TW' the larger of the tailwater and (dc + D)/2, dc at most D. Compare it with inlet
  control from the chart or equation that the documents name: the larger governs."""
  _need(flow=flow, diameter=diameter, length=length, n=n)
  q, g, r = flow / barrels, _g(metric), diameter / 4
  v = q / (math.pi * diameter**2 / 4)

  def critical(y):
    t = 2 * math.acos(max(-1.0, min(1.0, 1 - 2 * y / diameter)))
    area = diameter**2 / 8 * (t - math.sin(t))
    return area**3 * g - q * q * diameter * math.sin(t / 2)
  top = diameter * .9999
  dc = diameter if critical(top) < 0 else bisect_root(critical, diameter * 1e-3, top)
  loss = (1 + ke + (19.63 if metric else 29) * n * n * length / r**(4 / 3)) * v * v / (2 * g)
  level = max(tailwater, (dc + diameter) / 2)
  return {"headwater": level + loss - drop, "loss": loss, "velocity": v, "critical_depth": dc}
