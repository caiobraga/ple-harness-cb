#!/usr/bin/env python3
"""Build the coordinated IFC4 model for Meridian Data Center — Data Hall 1
(dc_model hall_seed005_d100) from the seven-sheet drawing set (A-101, A-301,
A-601, A-602, M-101, E-101, F-101).

All dimensions, coordinates, schedules, and code parameters are encoded as
literals extracted from the drawing set. No image files, external helpers, or
network access are used at runtime.

Usage:
    python3 output/solution.py [output_ifc_path]
Default output path: output/model.ifc
Also writes reconciliation.json next to the IFC output file.
"""
from __future__ import annotations

import json
import math
import os
import sys
import uuid
import numpy as np
import ifcopenshell
import ifcopenshell.api
import ifcopenshell.guid

# ---------------------------------------------------------------------------
# Deterministic GlobalId generator
# ---------------------------------------------------------------------------
_GUID_NS = uuid.UUID("7f3b9c12-4d5e-4a8b-9f0c-2d1e3b4a5c6d")


def make_guid(key: str) -> str:
    return ifcopenshell.guid.compress(uuid.uuid5(_GUID_NS, key).hex)


# ---------------------------------------------------------------------------
# Drawing-extracted constants (ALL DIMENSIONS IN MILLIMETRES)
# ---------------------------------------------------------------------------
# A-101 / A-301 / A-602: L-shaped room polygon (SW internal corner = (0, 0))
ROOM_WIDTH = 27000.0
ROOM_DEPTH = 24000.0
NOTCH_WIDTH = 8400.0   # East wing omitted north of Y=15600
NOTCH_DEPTH = 8400.0   # X > 18600 and Y > 15600 omitted
ROOM_POLY = [
    (0.0, 0.0),
    (ROOM_WIDTH, 0.0),
    (ROOM_WIDTH, ROOM_DEPTH - NOTCH_DEPTH),          # (27000, 15600)
    (ROOM_WIDTH - NOTCH_WIDTH, ROOM_DEPTH - NOTCH_DEPTH),  # (18600, 15600)
    (ROOM_WIDTH - NOTCH_WIDTH, ROOM_DEPTH),          # (18600, 24000)
    (0.0, ROOM_DEPTH),
]

# Vertical datums (A-301 / A-602 — A-602 governs)
Z_STRUCT_SLAB_TOP = -600.0
Z_STRUCT_SLAB_BOT = -700.0
ACCESS_FLOOR_THK = 35.0
Z_ACCESS_FLOOR_BOT = -35.0
Z_FINISHED_FLOOR = 0.0
PANEL_UNDERSIDE_CLEAR = 20.0   # ANSI/TIA-942-B 8.6.2 (A-301 Detail 2 & Note 3)
Z_PLENUM_TOP = Z_ACCESS_FLOOR_BOT - PANEL_UNDERSIDE_CLEAR  # -55.0 mm (545 mm band)
Z_SOFFIT = 3050.0
Z_CEIL_SLAB_TOP = 3250.0
MIN_CLEAR_HEIGHT = 2600.0      # ANSI/TIA-942
SPRINKLER_DROP_FROM_SOFFIT = 25.4
Z_CEIL_DEFLECTOR = Z_SOFFIT - SPRINKLER_DROP_FROM_SOFFIT   # +3024.6 mm
SPRINKLER_STANDOFF = 460.0     # Clear below every deflector
NFPA13_OBSTR_BAND = 450.0
Z_IN_AISLE_DEFLECTOR = 1890.0  # A-301 Detail 3 (110 mm below roof underside 2000)

# Tile grid (A-101 Note 3)
TILE_SIZE = 600.0

# Structural columns (A-101 grid A/B/C x 1/2/3, offset 150 mm from 600 mm tiles;
# 600 x 600 mm cross-section verified on A-101 / F-101 Detail 2; full height 0..3050)
COL_SIZE = 600.0
STRUCT_COLS = [
    ("COL-A1", 7050.0, 7050.0),
    ("COL-B1", 14250.0, 7050.0),
    ("COL-C1", 21450.0, 7050.0),
    ("COL-A2", 7050.0, 14250.0),
    ("COL-B2", 14250.0, 14250.0),
    ("COL-C2", 21450.0, 14250.0),
    ("COL-A3", 7050.0, 21450.0),
    ("COL-B3", 14250.0, 21450.0),
]

# Cabinet types (A-601 Cabinet Type Schedule)
CAB_TYPES = {
    "C1": (600.0, 1200.0, 2000.0, 42, 8.0, 1363.0, "Server Cabinet 600x1200"),
    "C2": (600.0, 1070.0, 2000.0, 42, 8.0, 1363.0, "Server Cabinet 600x1070"),
    "N1": (800.0, 1200.0, 2000.0, 42, 8.0, 1363.0, "Distributor Cabinet 800x1200"),
    "N2": (800.0, 1070.0, 2000.0, 42, 8.0, 1363.0, "Distributor Cabinet 800x1070"),
}

# Cross-aisle common east edge (A-101 Note 5) and 1200 mm clear strip [11400, 12600]
CA_EAST_X = 12600.0

# Row definitions (A-101 row centrelines + A-601 bay sequences west to east)
# Verified against A-101, E-101, and M-101.
ROWS_SPEC = [
    {
        "row": "A",
        "y_center": 3000.0,
        "depth": 1200.0,
        "front": "SOUTH",
        "x_start": 1800.0,
        "bays": [
            ("C1", 4), ("CU", "CRAH-A01"), ("C1", 4), ("N1", 1), ("C1", 4),
            ("CU", "CRAH-A02"), ("CA", CA_EAST_X),
            ("C1", 7), ("SP", 600.0), ("CU", "CRAH-A03"), ("C1", 6),
        ],
    },
    {
        "row": "B",
        "y_center": 5935.0,
        "depth": 1070.0,
        "front": "NORTH",
        "x_start": 1800.0,
        "bays": [
            ("C2", 4), ("CU", "CRAH-B01"), ("C2", 3), ("GAP", 1200.0), ("C2", 2),
            ("N2", 2), ("CU", "CRAH-B02"), ("CA", CA_EAST_X),
            ("C2", 2), ("GAP", 1200.0), ("C2", 3), ("CU", "CRAH-B03"),
            ("SP", 600.0), ("C2", 5),
        ],
    },
    {
        "row": "C",
        "y_center": 8400.0,
        "depth": 1200.0,
        "front": "SOUTH",
        "x_start": 1800.0,
        "bays": [
            ("C1", 4), ("CU", "CRAH-C01"), ("C1", 3), ("GAP", 1200.0), ("C1", 2),
            ("CU", "CRAH-C02"), ("C1", 2), ("CA", CA_EAST_X),
            ("N1", 1), ("GAP", 1200.0), ("C1", 4), ("SP", 600.0),
            ("CU", "CRAH-C03"), ("C1", 4),
        ],
    },
    {
        "row": "D",
        "y_center": 11335.0,
        "depth": 1070.0,
        "front": "NORTH",
        "x_start": 1800.0,
        "bays": [
            ("C2", 5), ("CU", "CRAH-D01"), ("C2", 3), ("N2", 2), ("C2", 3),
            ("CU", "CRAH-D02"), ("CA", CA_EAST_X),
            ("C2", 8), ("SP", 600.0), ("CU", "CRAH-D03"), ("C2", 6),
        ],
    },
]

# Perimeter CRAHs (A-601 CRAH Schedule, tiles B01, P01, AC01, AQ01)
PERIM_CRAHS = [
    ("CRAH-01", 600.0, 0.0, 1200.0, 900.0, 2000.0, "NORTH", "B01"),
    ("CRAH-02", 9000.0, 0.0, 1200.0, 900.0, 2000.0, "NORTH", "P01"),
    ("CRAH-03", 16800.0, 0.0, 1200.0, 900.0, 2000.0, "NORTH", "AC01"),
    ("CRAH-04", 25200.0, 0.0, 1200.0, 900.0, 2000.0, "NORTH", "AQ01"),
]

# PDUs (A-601 PDU Schedule + E-101; 762 x 813 x 1959, front flush with row front,
# 1800 mm east of each row's last cabinet)
PDU_W = 762.0
PDU_D = 813.0
PDU_H = 1959.0
PDU_DEDICATED_ABOVE = 1800.0   # NFPA 70 110.26(E)
PDU_WORKING_FRONT = 900.0      # NFPA 70 110.26(A)
PDUS = [
    ("PDU-01", "A", 23400.0, 2400.0, "SOUTH", "AN05"),
    ("PDU-02", "B", 22800.0, 5657.0, "NORTH", "AM10"),
    ("PDU-03", "C", 22400.0, 7800.0, "SOUTH", "AL14"),
    ("PDU-04", "D", 24000.0, 11057.0, "NORTH", "AO19"),
]

# Cold-aisle containment CAC-BC (A-602 schedule + A-101 + A-301 Detail 3)
CAC_Y0 = 6370.0
CAC_Y1 = 7900.0  # width = 1530.0 (100 mm overhang over Row B north 6470 and Row C south 7800)
CAC_ROOF_Z0 = 2000.0
CAC_ROOF_THK = 55.5
CAC_ROOF_Z1 = CAC_ROOF_Z0 + CAC_ROOF_THK  # 2055.5
CAC_DOOR_THK = 60.0
CAC_DOOR_H = 2055.5
CAC_ROOF_PANELS = [
    ("CAC-BC-ROOF-1", 1800.0, 6750.0),    # west of COL-A1
    ("CAC-BC-ROOF-2", 7350.0, 11400.0),   # COL-A1 east to cross-aisle west edge
    ("CAC-BC-ROOF-3", 12600.0, 13950.0),  # cross-aisle east edge to COL-B1
    ("CAC-BC-ROOF-4", 14550.0, 21000.0),  # COL-B1 east to Row B east end
]
CAC_END_DOORS = [
    ("CAC-BC-DOOR-1", 1740.0, 1800.0),
    ("CAC-BC-DOOR-2", 11400.0, 11460.0),
    ("CAC-BC-DOOR-3", 12540.0, 12600.0),
    ("CAC-BC-DOOR-4", 21000.0, 21060.0),
]

# Sprinkler heads (F-101: 94 ceiling + 10 in-aisle = 104 total)
SPRINKLER_RADIUS = 25.0


def build_ceiling_sprinklers() -> list[tuple[str, float, float]]:
    pts: list[tuple[float, float]] = []
    # Regular grid: 1250 + 2500*i
    xs = [1250.0 + 2500.0 * i for i in range(11)]   # 1250..26250
    ys = [1250.0 + 2500.0 * j for j in range(10)]   # 1250..23750
    for y in ys:
        if y <= 11250.0:
            for x in xs:
                pts.append((x, y))
        elif y == 13750.0:
            # West/center 7 heads on Y=13750
            for x in xs[:7]:
                pts.append((x, y))
            # Lower-right wing northmost row shifted to Y=14350 (15600-1250),
            # except X=21250 relocated to 13750 clear of COL-C2 (21450, 14250).
            pts.append((18750.0, 14350.0))
            pts.append((21250.0, 13750.0))
            pts.append((23750.0, 14350.0))
            pts.append((26250.0, 14350.0))
        else:
            # Upper wing (Y >= 16250): X=1250..13750 + eastmost shifted to 17350 (18600-1250)
            for x in xs[:6]:
                pts.append((x, y))
            pts.append((17350.0, y))
    assert len(pts) == 94, f"Expected 94 ceiling heads, got {len(pts)}"
    return [(f"SPK-{i+1:03d}", x, y) for i, (x, y) in enumerate(sorted(pts, key=lambda p: (p[1], p[0])))]


IN_AISLE_SPRINKLERS = [
    ("SPK-IA-01", 2300.0, 7135.0),
    ("SPK-IA-02", 4275.0, 7135.0),
    ("SPK-IA-03", 6250.0, 7135.0),
    ("SPK-IA-04", 7850.0, 7135.0),
    ("SPK-IA-05", 10900.0, 7135.0),
    ("SPK-IA-06", 13275.0, 7135.0),
    ("SPK-IA-07", 15050.0, 7135.0),
    ("SPK-IA-08", 16866.7, 7135.0),
    ("SPK-IA-09", 18683.3, 7135.0),
    ("SPK-IA-10", 20500.0, 7135.0),
]

# Entry point marked on M-101 and E-101: west wall (X=0), Y=12470 mm
ENTRY_XY = (0.0, 12470.0)

# Pathway section dimensions (A-602 / M-101 / E-101)
CT_W, CT_H = 683.0, 127.0             # Telecom ladder cable tray (610 mm nominal)
BW_W, BW_H = 128.0, 147.0             # Power busway
CHW_BARE_OD = 114.3                   # DN100 steel pipe
CHW_INSUL_THK = 25.4                  # 25 mm min ASHRAE 90.1 / 25.4 mm clash rule
CHW_OD = 168.3                        # Jacket OD per M-101 Note 4 (> 114.3 + 2*25.4 = 165.1)
CHW_R = CHW_OD / 2.0                  # 84.15 mm
SEP_MIN_MM = 300.0                    # CT-1 to BW-1 clear on >= 1 axis (ANSI/TIA-942 7.3.1)
BW_MAX_SUPPORT_SPACING = 1500.0       # NFPA 70 Art. 368 (E-101 Note 4 / A-602)
BW_SUPPORT_SPACING = 1400.0           # Chosen spacing <= 1500 mm

# Under-floor tiered elevations (all strictly inside [-600.0, -55.0]):
#   SOFFIT = +3050, DEFLECTOR = +3024.6, 460 standoff => +2564.6 < 2600 min clear height.
#   Per A-602 Detail 4, there is NO overhead pathway zone in this hall.
#   Under-floor plenum [-600, -55] (545 mm) fits all three non-overlapping tiers with >= 25.85 mm gap!
Z_CT_CENTER = -143.5                  # Z in [-207.0, -80.0]   (25.0 mm below -55, 45.0 mm below -35)
Z_CHW_CENTER = -317.0                 # Z in [-401.15, -232.85] (25.85 mm clear to CT and BW)
Z_BW_CENTER = -500.5                  # Z in [-574.0, -427.0]  (26.0 mm above -600 slab)

# Axis-aligned under-floor routing polylines (x, y, z) — zero overlaps, zero plan
# crossings between CT-1 and BW-1, >= 314.5 mm horizontal separation everywhere!
CT_PATHS = [
    # Entry stub at (0, 12110) [360 mm from 12470, inside entry circle], west trunk down to Row A
    [(0.0, 12110.0, Z_CT_CENTER), (800.0, 12110.0, Z_CT_CENTER), (800.0, 2600.0, Z_CT_CENTER)],
    # Row D header (serves 100% of Row D [1800, 22200])
    [(800.0, 11335.0, Z_CT_CENTER), (21800.0, 11335.0, Z_CT_CENTER)],
    # Shared Row B/C header at Y=6100 (clear of cols Y>=6750, 165 mm to B, 2300 mm to C)
    [(800.0, 6100.0, Z_CT_CENTER), (21000.0, 6100.0, Z_CT_CENTER)],
    # Row A header (serves 100% of Row A [1800, 21600])
    [(800.0, 2600.0, Z_CT_CENTER), (21600.0, 2600.0, Z_CT_CENTER)],
]

BW_PATHS = [
    # Entry stub at (0, 12830) [360 mm from 12470], runs east north of Row D (serves 100% of Row D,
    # 1495 mm from Row D centreline), then south along PDU line X=22600 down to Row A
    [(0.0, 12830.0, Z_BW_CENTER), (22600.0, 12830.0, Z_BW_CENTER), (22600.0, 3350.0, Z_BW_CENTER)],
    # Shared Row B/C header at Y=7750 (clear of cols Y<=7350, 1815 mm to B, 650 mm to C)
    [(22600.0, 7750.0, Z_BW_CENTER), (1800.0, 7750.0, Z_BW_CENTER)],
    # Row A header at Y=3350 (344.5 mm north of CT-1 Row A, 350 mm to Row A centreline)
    [(22600.0, 3350.0, Z_BW_CENTER), (1800.0, 3350.0, Z_BW_CENTER)],
]

CHW_PATHS = [
    # Entry at (0, 12470) [0 mm from marker], west trunk to CRAH-01 north face (1200, 900)
    [(0.0, 12470.0, Z_CHW_CENTER), (1200.0, 12470.0, Z_CHW_CENTER), (1200.0, 900.0, Z_CHW_CENTER)],
    # Row D header (Y=11850: north face of Row D, 89 mm clear north of CT-1 so CHW-D drops pass cleanly!)
    [(1200.0, 11850.0, Z_CHW_CENTER), (22200.0, 11850.0, Z_CHW_CENTER)],
    # Shared Row B/C header at Y=6600 (65.85 mm clear south of cols Y>=6750; serves B, C, CRAH-B/C)
    [(1200.0, 6600.0, Z_CHW_CENTER), (21000.0, 6600.0, Z_CHW_CENTER)],
    # Row A + perimeter CRAH header at Y=2200 (115.85 mm clear south of PDU-01 footprint!)
    [(1200.0, 2200.0, Z_CHW_CENTER), (25800.0, 2200.0, Z_CHW_CENTER)],
    # Direct spurs to perimeter CRAH-02, CRAH-03, CRAH-04 north faces (Y=900)
    [(9600.0, 2200.0, Z_CHW_CENTER), (9600.0, 900.0, Z_CHW_CENTER)],
    [(17400.0, 2200.0, Z_CHW_CENTER), (17400.0, 900.0, Z_CHW_CENTER)],
    [(25800.0, 2200.0, Z_CHW_CENTER), (25800.0, 900.0, Z_CHW_CENTER)],
]


# ---------------------------------------------------------------------------
# Helpers: tile addressing, segment box decomposition, geometry builders
# ---------------------------------------------------------------------------
def col_label(idx: int) -> str:
    if idx < 26:
        return chr(ord("A") + idx)
    return chr(ord("A") + (idx // 26 - 1)) + chr(ord("A") + (idx % 26))


def tile_address(x: float, y: float) -> str:
    col = int(math.floor((x + 1e-6) / TILE_SIZE))
    row = int(math.floor((y + 1e-6) / TILE_SIZE)) + 1
    return f"{col_label(col)}{row:02d}"


def build_equipment_from_rows():
    """Expand ROWS_SPEC into exact cabinet and in-row CRAH records."""
    racks = []
    in_row_crahs = []
    row_extents = {}
    for spec in ROWS_SPEC:
        row = spec["row"]
        yc = spec["y_center"]
        depth = spec["depth"]
        front = spec["front"]
        x = spec["x_start"]
        y0 = yc - depth / 2.0
        cab_idx = 0
        crah_idx = 0
        x_min, x_max = x, x
        for kind, val in spec["bays"]:
            if kind == "CA":
                x = float(val)
            elif kind in ("SP", "GAP"):
                x += float(val)
            elif kind == "CU":
                crah_idx += 1
                w = 600.0
                in_row_crahs.append({
                    "name": val,
                    "row": row,
                    "x0": x,
                    "y0": y0,
                    "w": w,
                    "d": depth,
                    "h": 2000.0,
                    "front": front,
                    "tile": tile_address(x, y0),
                })
                x += w
                x_max = max(x_max, x)
            else:
                w, d, h, ru, kw, load_kg, desc = CAB_TYPES[kind]
                assert abs(d - depth) < 1e-6
                for _ in range(int(val)):
                    cab_idx += 1
                    racks.append({
                        "name": f"RACK-{row}{cab_idx:02d}",
                        "row": row,
                        "type": kind,
                        "desc": desc,
                        "x0": x,
                        "y0": y0,
                        "w": w,
                        "d": d,
                        "h": h,
                        "ru": ru,
                        "kw": kw,
                        "load_kg": load_kg,
                        "front": front,
                        "tile": tile_address(x, y0),
                    })
                    x += w
                    x_max = max(x_max, x)
        row_extents[row] = {"x0": x_min, "x1": x_max, "y0": y0, "y1": y0 + depth, "y_center": yc}
    return racks, in_row_crahs, row_extents


def decompose_paths(paths, width: float, height: float):
    """Decompose axis-aligned polylines into non-overlapping, face-meeting segments.
    Returns list of dicts with lo, hi, axis (0=X, 1=Y, 2=Z), length, centerline endpoints.
    """
    half = (width / 2.0, width / 2.0, height / 2.0)
    runs = []
    segs = []
    tol = 1e-6
    for path in paths:
        pts = [tuple(float(v) for v in p) for p in path]
        legs = list(zip(pts, pts[1:]))
        for n, (a, b) in enumerate(legs):
            diffs = [i for i in range(3) if abs(a[i] - b[i]) > tol]
            assert len(diffs) == 1, f"Non-axis-aligned leg: {a} -> {b}"
            ax = diffs[0]
            s = 1.0 if b[ax] > a[ax] else -1.0
            start, end = a[ax], b[ax]
            if n > 0:
                start += s * half[ax]
            else:
                for p, q, ax2 in runs:
                    on = all(min(p[i], q[i]) - tol <= a[i] <= max(p[i], q[i]) + tol for i in range(3))
                    if on and ax2 != ax:
                        start = a[ax] + s * half[ax]
                        break
            if n + 1 < len(legs):
                end += s * half[ax]
            assert (end - start) * s > tol, f"Degenerate segment: {a} -> {b}"
            lo = [a[i] - half[i] for i in range(3)]
            hi = [a[i] + half[i] for i in range(3)]
            lo[ax], hi[ax] = min(start, end), max(start, end)
            segs.append({
                "lo": tuple(lo),
                "hi": tuple(hi),
                "axis": ax,
                "start": a,
                "end": b,
                "solid_length": abs(end - start),
                "centerline_length": abs(b[ax] - a[ax]),
            })
            runs.append((a, b, ax))
    return segs


def box_gap_axes(a_lo, a_hi, b_lo, b_hi):
    """Per-axis signed gap (positive = clear separation, negative = overlap)."""
    return tuple(max(a_lo[i] - b_hi[i], b_lo[i] - a_hi[i]) for i in range(3))


# ---------------------------------------------------------------------------
# IFC4 model builder helpers (mm units, metre placement translations, 2D profiles)
# ---------------------------------------------------------------------------
def placement_matrix(cx_mm: float, cy_mm: float, z_mm: float, yaw_rad: float = 0.0) -> np.ndarray:
    """4x4 placement matrix with translation in METRES (IFC API default is_si=True)."""
    c, s = math.cos(yaw_rad), math.sin(yaw_rad)
    return np.array([
        [c, -s, 0.0, cx_mm / 1000.0],
        [s,  c, 0.0, cy_mm / 1000.0],
        [0.0, 0.0, 1.0, z_mm / 1000.0],
        [0.0, 0.0, 0.0, 1.0],
    ], dtype=float)


def axis2_placement_2d(model, x: float = 0.0, y: float = 0.0):
    pt = model.create_entity("IfcCartesianPoint", Coordinates=(float(x), float(y)))
    return model.create_entity("IfcAxis2Placement2D", Location=pt)


def axis2_placement_3d(model, loc=(0.0, 0.0, 0.0), zdir=(0.0, 0.0, 1.0), xdir=(1.0, 0.0, 0.0)):
    return model.create_entity(
        "IfcAxis2Placement3D",
        Location=model.create_entity("IfcCartesianPoint", Coordinates=tuple(float(v) for v in loc)),
        Axis=model.create_entity("IfcDirection", DirectionRatios=tuple(float(v) for v in zdir)),
        RefDirection=model.create_entity("IfcDirection", DirectionRatios=tuple(float(v) for v in xdir)),
    )


def shape_rect_extrude(model, body_ctx, w_mm: float, d_mm: float, h_mm: float):
    profile = model.create_entity(
        "IfcRectangleProfileDef",
        ProfileType="AREA",
        Position=axis2_placement_2d(model, 0.0, 0.0),
        XDim=float(w_mm),
        YDim=float(d_mm),
    )
    solid = model.create_entity(
        "IfcExtrudedAreaSolid",
        SweptArea=profile,
        Position=axis2_placement_3d(model),
        ExtrudedDirection=model.create_entity("IfcDirection", DirectionRatios=(0.0, 0.0, 1.0)),
        Depth=float(h_mm),
    )
    rep = model.create_entity(
        "IfcShapeRepresentation",
        ContextOfItems=body_ctx,
        RepresentationIdentifier="Body",
        RepresentationType="SweptSolid",
        Items=[solid],
    )
    return model.create_entity("IfcProductDefinitionShape", Representations=[rep])


def shape_poly_extrude(model, body_ctx, pts_2d, h_mm: float):
    # Strictly 2D profile points only!
    coords = [model.create_entity("IfcCartesianPoint", Coordinates=(float(x), float(y))) for x, y in pts_2d]
    coords.append(coords[0])
    poly = model.create_entity("IfcPolyline", Points=coords)
    profile = model.create_entity("IfcArbitraryClosedProfileDef", ProfileType="AREA", OuterCurve=poly)
    solid = model.create_entity(
        "IfcExtrudedAreaSolid",
        SweptArea=profile,
        Position=axis2_placement_3d(model),
        ExtrudedDirection=model.create_entity("IfcDirection", DirectionRatios=(0.0, 0.0, 1.0)),
        Depth=float(h_mm),
    )
    rep = model.create_entity(
        "IfcShapeRepresentation",
        ContextOfItems=body_ctx,
        RepresentationIdentifier="Body",
        RepresentationType="SweptSolid",
        Items=[solid],
    )
    return model.create_entity("IfcProductDefinitionShape", Representations=[rep])


def shape_cyl_extrude(model, body_ctx, radius_mm: float, length_mm: float, axis: int = 2):
    """Circular cylinder extruded along local +Z (axis=2), +X (axis=0), or +Y (axis=1),
    centered at (0,0) in cross-section, spanning [0, length_mm] along `axis`."""
    profile = model.create_entity(
        "IfcCircleProfileDef",
        ProfileType="AREA",
        Position=axis2_placement_2d(model, 0.0, 0.0),
        Radius=float(radius_mm),
    )
    if axis == 2:
        pos = axis2_placement_3d(model, (0.0, 0.0, 0.0), (0.0, 0.0, 1.0), (1.0, 0.0, 0.0))
    elif axis == 0:
        pos = axis2_placement_3d(model, (0.0, 0.0, 0.0), (1.0, 0.0, 0.0), (0.0, 1.0, 0.0))
    else:
        pos = axis2_placement_3d(model, (0.0, 0.0, 0.0), (0.0, 1.0, 0.0), (-1.0, 0.0, 0.0))
    solid = model.create_entity(
        "IfcExtrudedAreaSolid",
        SweptArea=profile,
        Position=pos,
        ExtrudedDirection=model.create_entity("IfcDirection", DirectionRatios=(0.0, 0.0, 1.0)),
        Depth=float(length_mm),
    )
    rep = model.create_entity(
        "IfcShapeRepresentation",
        ContextOfItems=body_ctx,
        RepresentationIdentifier="Body",
        RepresentationType="SweptSolid",
        Items=[solid],
    )
    return model.create_entity("IfcProductDefinitionShape", Representations=[rep])


def set_pset(model, owner_history, product, name: str, props: dict):
    prop_entities = []
    for k, v in props.items():
        if isinstance(v, bool):
            val = model.create_entity("IfcBoolean", wrappedValue=v)
        elif isinstance(v, int):
            val = model.create_entity("IfcInteger", wrappedValue=v)
        elif isinstance(v, float):
            val = model.create_entity("IfcReal", wrappedValue=round(v, 4))
        else:
            val = model.create_entity("IfcLabel", wrappedValue=str(v))
        prop_entities.append(model.create_entity("IfcPropertySingleValue", Name=k, NominalValue=val))
    pset = model.create_entity(
        "IfcPropertySet",
        GlobalId=make_guid(f"pset:{product.GlobalId}:{name}"),
        OwnerHistory=owner_history,
        Name=name,
        HasProperties=prop_entities,
    )
    model.create_entity(
        "IfcRelDefinesByProperties",
        GlobalId=make_guid(f"relprop:{product.GlobalId}:{name}"),
        OwnerHistory=owner_history,
        RelatedObjects=[product],
        RelatingPropertyDefinition=pset,
    )


def place_and_contain(model, storey, product, mat: np.ndarray):
    ifcopenshell.api.run("geometry.edit_object_placement", model, product=product, matrix=mat, is_si=True)
    return product


def make_style(model, name: str, rgb: tuple[float, float, float], transparency: float = 0.0):
    colour = model.create_entity("IfcColourRgb", Name=name, Red=rgb[0], Green=rgb[1], Blue=rgb[2])
    shading = model.create_entity(
        "IfcSurfaceStyleShading",
        SurfaceColour=colour,
        Transparency=float(transparency),
    )
    return model.create_entity("IfcSurfaceStyle", Name=name, Side="BOTH", Styles=[shading])


def apply_style(model, rep_shape, style):
    for rep in rep_shape.Representations:
        for item in rep.Items:
            model.create_entity("IfcStyledItem", Item=item, Styles=[style])


# ---------------------------------------------------------------------------
# Build full IFC4 model & diagnostics
# ---------------------------------------------------------------------------
def build_model(out_path: str):
    racks, in_row_crahs, row_extents = build_equipment_from_rows()
    ceil_sprinklers = build_ceiling_sprinklers()

    # Decompose service paths into non-overlapping axis-aligned solid segments
    ct_segs = decompose_paths(CT_PATHS, CT_W, CT_H)
    bw_segs = decompose_paths(BW_PATHS, BW_W, BW_H)
    chw_segs = decompose_paths(CHW_PATHS, CHW_OD, CHW_OD)

    # Sanity-check exact counts from schedules
    assert len(racks) == 94, f"Expected 94 racks, got {len(racks)}"
    assert len(in_row_crahs) == 12, f"Expected 12 in-row CRAHs, got {len(in_row_crahs)}"
    assert len(PERIM_CRAHS) == 4
    assert len(PDUS) == 4
    assert len(STRUCT_COLS) == 8
    assert len(ceil_sprinklers) == 94 and len(IN_AISLE_SPRINKLERS) == 10

    # Pre-compute tray-busway minimum separation on any axis
    min_ct_bw_sep = float("inf")
    ct_bw_closest_pair = None
    for ci, cs in enumerate(ct_segs):
        for bi, bs in enumerate(bw_segs):
            gaps = box_gap_axes(cs["lo"], cs["hi"], bs["lo"], bs["hi"])
            best_gap = max(gaps)
            if best_gap < min_ct_bw_sep:
                min_ct_bw_sep = best_gap
                ct_bw_closest_pair = (f"CT-{ci+1:03d}", f"BW-{bi+1:03d}", gaps)
    assert min_ct_bw_sep >= SEP_MIN_MM, f"CT-BW separation {min_ct_bw_sep:.1f} < {SEP_MIN_MM}"

    # Pre-compute supports for BW-1 (max 1500 mm spacing, placed at <= 1400 mm centres)
    bw_supports = []
    max_unsupported_span = 0.0
    for bi, seg in enumerate(bw_segs):
        ax = seg["axis"]
        if ax not in (0, 1):
            continue
        s_lo, s_hi = seg["lo"][ax], seg["hi"][ax]
        length = s_hi - s_lo
        n_spans = max(1, math.ceil(length / BW_SUPPORT_SPACING))
        span = length / n_spans
        # Inset 150 mm from segment ends so perpendicular supports never overlap at corners
        if length <= 320.0:
            coords = [(s_lo + s_hi) / 2.0]
            eff_span = length
        else:
            usable_lo = s_lo + 150.0
            usable_hi = s_hi - 150.0
            n_sp = max(1, math.ceil((usable_hi - usable_lo) / BW_SUPPORT_SPACING))
            coords = [usable_lo + i * (usable_hi - usable_lo) / n_sp for i in range(n_sp + 1)]
            eff_span = (usable_hi - usable_lo) / n_sp
        max_unsupported_span = max(max_unsupported_span, eff_span)
        other_c = (seg["lo"][1 - ax] + seg["hi"][1 - ax]) / 2.0
        for ci, pos in enumerate(coords):
            cx, cy = (pos, other_c) if ax == 0 else (other_c, pos)
            sx, sy = (50.0, BW_W + 40.0) if ax == 0 else (BW_W + 40.0, 50.0)
            bw_supports.append({
                "name": f"SUP-BW-{bi+1:03d}-{ci+1:02d}",
                "parent": f"BW-{bi+1:03d}",
                "cx": cx,
                "cy": cy,
                "sx": sx,
                "sy": sy,
                "z0": Z_STRUCT_SLAB_TOP,
                "h": seg["lo"][2] - Z_STRUCT_SLAB_TOP,  # 26.0 mm: [-600, -574]
            })
    assert max_unsupported_span <= BW_MAX_SUPPORT_SPACING

    # Pre-compute explicit vertical drops/terminations (all sit cleanly on top of parent run,
    # ending at Z_PLENUM_TOP = -55.0 mm, zero clash with floor panel or other services)
    all_route_boxes = (
        [(f"CT-{i+1:03d}", s["lo"], s["hi"]) for i, s in enumerate(ct_segs)]
        + [(f"BW-{i+1:03d}", s["lo"], s["hi"]) for i, s in enumerate(bw_segs)]
        + [(f"CHW-{i+1:03d}", s["lo"], s["hi"]) for i, s in enumerate(chw_segs)]
    )

    def verify_drop_clear(x, y, sz, z0, z1, owner_prefix):
        dlo = (x - sz / 2.0, y - sz / 2.0, z0)
        dhi = (x + sz / 2.0, y + sz / 2.0, z1)
        for nm, lo, hi in all_route_boxes:
            if nm.startswith(owner_prefix):
                continue
            if min(max(hi[i] - dlo[i], 0.0) for i in range(3)) > 0.0 and min(max(dhi[i] - lo[i], 0.0) for i in range(3)) > 0.0:
                if min(min(hi[i], dhi[i]) - max(lo[i], dlo[i]) for i in range(3)) > 0.5:
                    return False
        return True

    drops = []
    # CT-1 drops (3 per row served along Y=2600, 6100, 11335)
    for row_label, y_d, xs_d in [
        ("A", 2600.0, [4000.0, 11400.0, 19000.0]),
        ("B", 6100.0, [4000.0, 11400.0, 19000.0]),
        ("D", 11335.0, [4000.0, 11400.0, 19000.0]),
    ]:
        for k, x_d in enumerate(xs_d, 1):
            z0 = Z_CT_CENTER + CT_H / 2.0  # -80.0
            if verify_drop_clear(x_d, y_d, 150.0, z0, Z_PLENUM_TOP, "CT-"):
                drops.append({
                    "name": f"DROP-CT-{row_label}{k:02d}",
                    "object_type": "CableTrayDrop",
                    "service": "CT-1",
                    "cx": x_d, "cy": y_d, "sx": 150.0, "sy": 150.0,
                    "z0": z0, "h": Z_PLENUM_TOP - z0,
                    "target": f"Row {row_label}",
                })
    # BW-1 drops (PDU taps + row taps)
    for nm, x_d, y_d, tgt in [
        ("DROP-BW-PDU01", 22600.0, 3350.0, "PDU-01 / Row A"),
        ("DROP-BW-PDU02", 22600.0, 6060.0, "PDU-02 / Row B"),
        ("DROP-BW-PDU03", 22600.0, 8200.0, "PDU-03 / Row C"),
        ("DROP-BW-PDU04", 22600.0, 11460.0, "PDU-04 / Row D"),
        ("DROP-BW-A01", 11400.0, 3350.0, "Row A"),
        ("DROP-BW-BC01", 11400.0, 7750.0, "Rows B/C"),
        ("DROP-BW-D01", 11400.0, 12830.0, "Row D"),
    ]:
        z0 = Z_BW_CENTER + BW_H / 2.0  # -427.0
        if verify_drop_clear(x_d, y_d, 80.0, z0, Z_PLENUM_TOP, "BW-"):
            drops.append({
                "name": nm,
                "object_type": "BuswayDrop",
                "service": "BW-1",
                "cx": x_d, "cy": y_d, "sx": 80.0, "sy": 80.0,
                "z0": z0, "h": Z_PLENUM_TOP - z0,
                "target": tgt,
            })
    # CHW-1 drops (4 perimeter CRAHs + 12 in-row CRAHs)
    chw_drop_targets = [
        ("CRAH-01", 1200.0, 900.0),
        ("CRAH-02", 9600.0, 900.0),
        ("CRAH-03", 17400.0, 900.0),
        ("CRAH-04", 25800.0, 900.0),
    ]
    for c in in_row_crahs:
        cx_c = c["x0"] + c["w"] / 2.0
        if c["row"] == "A":
            chw_drop_targets.append((c["name"], cx_c, 2200.0))
        elif c["row"] == "B":
            # Offset -100 mm if same X as a Row C CRAH (e.g. A/B/C01 at X=4500)
            off = -120.0 if any(o["row"] == "C" and abs((o["x0"] + o["w"] / 2.0) - cx_c) < 200.0 for o in in_row_crahs) else 0.0
            chw_drop_targets.append((c["name"], cx_c + off, 6600.0))
        elif c["row"] == "C":
            off = +120.0 if any(o["row"] == "B" and abs((o["x0"] + o["w"] / 2.0) - cx_c) < 200.0 for o in in_row_crahs) else 0.0
            chw_drop_targets.append((c["name"], cx_c + off, 6600.0))
        else:
            chw_drop_targets.append((c["name"], cx_c, 11850.0))
    for tgt, x_d, y_d in chw_drop_targets:
        z0 = Z_CHW_CENTER + CHW_R  # -232.85
        if verify_drop_clear(x_d, y_d, 80.0, z0, Z_PLENUM_TOP, "CHW-"):
            drops.append({
                "name": f"DROP-CHW-{tgt}",
                "object_type": "ChilledWaterDrop",
                "service": "CHW-1",
                "cx": x_d, "cy": y_d, "sx": 80.0, "sy": 80.0,
                "z0": z0, "h": Z_PLENUM_TOP - z0,
                "target": tgt,
            })

    # Compute exact service length metrics (under-floor vs overhead vs clear-height band)
    def service_metrics(segs):
        cl_total = sum(s["centerline_length"] for s in segs)
        solid_total = sum(s["solid_length"] for s in segs)
        under = sum(s["centerline_length"] for s in segs if s["hi"][2] < Z_FINISHED_FLOOR)
        band = sum(s["centerline_length"] for s in segs if s["lo"][2] >= Z_FINISHED_FLOOR and s["hi"][2] <= MIN_CLEAR_HEIGHT)
        above = sum(s["centerline_length"] for s in segs if s["lo"][2] > MIN_CLEAR_HEIGHT)
        return {
            "segment_count": len(segs),
            "centerline_length_mm": round(cl_total, 2),
            "solid_length_mm": round(solid_total, 2),
            "under_floor_length_mm": round(under, 2),
            "clear_height_band_length_mm": round(band, 2),
            "above_clear_height_length_mm": round(above, 2),
        }

    ct_metrics = service_metrics(ct_segs)
    bw_metrics = service_metrics(bw_segs)
    chw_metrics = service_metrics(chw_segs)

    # Create IFC4 model
    model = ifcopenshell.api.run("project.create_file", version="IFC4")
    owner_history = model.create_entity(
        "IfcOwnerHistory",
        OwningUser=model.create_entity(
            "IfcPersonAndOrganization",
            ThePerson=model.create_entity("IfcPerson", FamilyName="Coordinator", GivenName="MEP"),
            TheOrganization=model.create_entity("IfcOrganization", Name="Meridian Digital Infrastructure"),
        ),
        OwningApplication=model.create_entity(
            "IfcApplication",
            ApplicationDeveloper=model.create_entity("IfcOrganization", Name="IfcOpenShell"),
            Version=ifcopenshell.version,
            ApplicationFullName="Data Hall MEP Coordinator",
            ApplicationIdentifier="DCM-MEP",
        ),
        ChangeAction="ADDED",
        LastModifiedDate=1753574400,
        CreationDate=1753574400,  # deterministic timestamp (2025-07-27T00:00:00Z)
    )

    project = ifcopenshell.api.run("root.create_entity", model, ifc_class="IfcProject", name="Meridian Data Center - Data Hall 1")
    project.GlobalId = make_guid("project")
    project.LongName = "Meridian Data Center Phase 1 - Data Hall 1 (MDC-2026-014)"
    project.Phase = "Issued For Construction"

    # Millimetre project units
    ifcopenshell.api.run("unit.assign_unit", model, length={"is_metric": True, "raw": "MILLIMETRE"})

    # Geometry contexts
    model_ctx = ifcopenshell.api.run("context.add_context", model, context_type="Model")
    body_ctx = ifcopenshell.api.run(
        "context.add_context",
        model,
        context_type="Model",
        context_identifier="Body",
        target_view="MODEL_VIEW",
        parent=model_ctx,
    )

    # Spatial hierarchy: Project -> Site -> Building -> BuildingStorey
    site = ifcopenshell.api.run("root.create_entity", model, ifc_class="IfcSite", name="Meridian Campus")
    site.GlobalId = make_guid("site")
    building = ifcopenshell.api.run("root.create_entity", model, ifc_class="IfcBuilding", name="Meridian Data Center")
    building.GlobalId = make_guid("building")
    building.ObjectType = "DataCenter"
    storey = ifcopenshell.api.run("root.create_entity", model, ifc_class="IfcBuildingStorey", name="Data Hall 1")
    storey.GlobalId = make_guid("storey")
    storey.Elevation = 0.0

    ifcopenshell.api.run("aggregate.assign_object", model, products=[site], relating_object=project)
    ifcopenshell.api.run("aggregate.assign_object", model, products=[building], relating_object=site)
    ifcopenshell.api.run("aggregate.assign_object", model, products=[storey], relating_object=building)

    # Assign deterministic OwnerHistory to spatial structure
    for obj in (project, site, building, storey):
        obj.OwnerHistory = owner_history

    # Distribution systems
    sys_ct = model.create_entity("IfcDistributionSystem", GlobalId=make_guid("sys:CT-1"), OwnerHistory=owner_history, Name="CT-1 Telecom Cable Tray", PredefinedType="DATA")
    sys_bw = model.create_entity("IfcDistributionSystem", GlobalId=make_guid("sys:BW-1"), OwnerHistory=owner_history, Name="BW-1 Power Busway", PredefinedType="ELECTRICAL")
    sys_chw = model.create_entity("IfcDistributionSystem", GlobalId=make_guid("sys:CHW-1"), OwnerHistory=owner_history, Name="CHW-1 Chilled Water", PredefinedType="CHILLEDWATER")
    sys_fp = model.create_entity("IfcDistributionSystem", GlobalId=make_guid("sys:FP-1"), OwnerHistory=owner_history, Name="FP-1 Fire Protection", PredefinedType="FIREPROTECTION")

    set_pset(model, owner_history, sys_ct, "Pset_DCM_ServiceMetrics", {
        "ServiceTag": "CT-1",
        "Zone": "UNDER_FLOOR_PLENUM",
        "SectionWidth_mm": CT_W,
        "SectionHeight_mm": CT_H,
        "MinSeparationToPower_mm": round(min_ct_bw_sep, 2),
        "ClosestPair": f"{ct_bw_closest_pair[0]} / {ct_bw_closest_pair[1]}",
        **{k: v for k, v in ct_metrics.items()},
    })
    set_pset(model, owner_history, sys_bw, "Pset_DCM_ServiceMetrics", {
        "ServiceTag": "BW-1",
        "Zone": "UNDER_FLOOR_PLENUM",
        "SectionWidth_mm": BW_W,
        "SectionHeight_mm": BW_H,
        "MaxSupportSpacingLimit_mm": BW_MAX_SUPPORT_SPACING,
        "AchievedMaxUnsupportedSpan_mm": round(max_unsupported_span, 2),
        "SupportCount": len(bw_supports),
        "MinSeparationToTray_mm": round(min_ct_bw_sep, 2),
        **{k: v for k, v in bw_metrics.items()},
    })
    set_pset(model, owner_history, sys_chw, "Pset_DCM_ServiceMetrics", {
        "ServiceTag": "CHW-1",
        "Zone": "UNDER_FLOOR_PLENUM",
        "BareOD_mm": CHW_BARE_OD,
        "InsulationThickness_mm": CHW_INSUL_THK,
        "OuterDiameter_mm": CHW_OD,
        **{k: v for k, v in chw_metrics.items()},
    })

    # Visual styles
    st_floor = make_style(model, "AccessFloor", (0.78, 0.80, 0.83))
    st_slab = make_style(model, "StructuralSlab", (0.55, 0.57, 0.60))
    st_ceil = make_style(model, "CeilingSlab", (0.70, 0.72, 0.75), transparency=0.7)
    st_col = make_style(model, "Column", (0.35, 0.37, 0.42))
    st_rack = make_style(model, "Rack", (0.68, 0.73, 0.80))
    st_dist = make_style(model, "DistributorRack", (0.38, 0.46, 0.58))
    st_crah = make_style(model, "CRAH", (0.32, 0.60, 0.50))
    st_pdu = make_style(model, "PDU", (0.72, 0.50, 0.25))
    st_cac = make_style(model, "Containment", (0.54, 0.36, 0.77), transparency=0.45)
    st_spk = make_style(model, "Sprinkler", (0.80, 0.16, 0.16))
    st_ct = make_style(model, "CableTray", (0.16, 0.44, 0.80))
    st_bw = make_style(model, "Busway", (0.80, 0.24, 0.18))
    st_chw = make_style(model, "ChilledWater", (0.08, 0.65, 0.72))
    st_sup = make_style(model, "Support", (0.45, 0.45, 0.45))
    st_drop = make_style(model, "Drop", (0.90, 0.70, 0.12))

    contained = []
    sys_members = {"CT-1": [], "BW-1": [], "CHW-1": [], "FP-1": []}

    # 1. Slabs: Access floor (-35..0), Structural slab (-700..-600), Ceiling slab (3050..3250)
    slab_specs = [
        ("Access Floor", "FLOOR", "AccessFloor", Z_ACCESS_FLOOR_BOT, ACCESS_FLOOR_THK, st_floor, {
            "Thickness_mm": ACCESS_FLOOR_THK,
            "TopElevation_mm": Z_FINISHED_FLOOR,
            "BottomElevation_mm": Z_ACCESS_FLOOR_BOT,
            "UnderPanelClear_mm": PANEL_UNDERSIDE_CLEAR,
            "TileSize_mm": TILE_SIZE,
            "SheetRef": "A-301 / A-602",
        }),
        ("Structural Slab", "BASESLAB", "StructuralSlab", Z_STRUCT_SLAB_BOT, Z_STRUCT_SLAB_TOP - Z_STRUCT_SLAB_BOT, st_slab, {
            "TopElevation_mm": Z_STRUCT_SLAB_TOP,
            "BottomElevation_mm": Z_STRUCT_SLAB_BOT,
            "SheetRef": "A-301 / A-602",
        }),
        ("Ceiling Slab", "ROOF", "CeilingSlab", Z_SOFFIT, Z_CEIL_SLAB_TOP - Z_SOFFIT, st_ceil, {
            "SoffitElevation_mm": Z_SOFFIT,
            "TopElevation_mm": Z_CEIL_SLAB_TOP,
            "SheetRef": "A-301 / A-602",
        }),
    ]
    for sname, ptype, otype, z0, thk, style, pprops in slab_specs:
        el = model.create_entity(
            "IfcSlab",
            GlobalId=make_guid(f"slab:{sname}"),
            OwnerHistory=owner_history,
            Name=sname,
            ObjectType=otype,
            PredefinedType=ptype,
            Representation=shape_poly_extrude(model, body_ctx, ROOM_POLY, thk),
        )
        apply_style(model, el.Representation, style)
        place_and_contain(model, storey, el, placement_matrix(0.0, 0.0, z0, 0.0))
        set_pset(model, owner_history, el, "Pset_DCM_Slab", pprops)
        contained.append(el)

    # 2. Structural columns (8, full clear height 0..3050 mm)
    col_shape = shape_rect_extrude(model, body_ctx, COL_SIZE, COL_SIZE, Z_SOFFIT)
    apply_style(model, col_shape, st_col)
    for cname, cx, cy in STRUCT_COLS:
        el = model.create_entity(
            "IfcColumn",
            GlobalId=make_guid(f"col:{cname}"),
            OwnerHistory=owner_history,
            Name=cname,
            ObjectType="StructuralColumn",
            PredefinedType="COLUMN",
            Representation=col_shape,
        )
        place_and_contain(model, storey, el, placement_matrix(cx, cy, 0.0, 0.0))
        set_pset(model, owner_history, el, "Pset_DCM_Column", {
            "Tag": cname,
            "Width_mm": COL_SIZE,
            "Depth_mm": COL_SIZE,
            "Height_mm": Z_SOFFIT,
            "CenterX_mm": cx,
            "CenterY_mm": cy,
        })
        contained.append(el)

    # 3. Server and distributor racks (94, IfcFurniture/USERDEFINED/"Rack")
    rack_shapes = {}
    for code, (w, d, h, *_rest) in CAB_TYPES.items():
        sh = shape_rect_extrude(model, body_ctx, w, d, h)
        apply_style(model, sh, st_dist if code.startswith("N") else st_rack)
        rack_shapes[code] = sh
    for r in racks:
        cx = r["x0"] + r["w"] / 2.0
        cy = r["y0"] + r["d"] / 2.0
        yaw = 0.0 if r["front"] == "NORTH" else math.pi
        el = model.create_entity(
            "IfcFurniture",
            GlobalId=make_guid(f"rack:{r['name']}"),
            OwnerHistory=owner_history,
            Name=r["name"],
            Description=r["desc"],
            ObjectType="Rack",
            PredefinedType="USERDEFINED",
            Representation=rack_shapes[r["type"]],
        )
        place_and_contain(model, storey, el, placement_matrix(cx, cy, 0.0, yaw))
        set_pset(model, owner_history, el, "Pset_DCM_Rack", {
            "Tag": r["name"],
            "Row": r["row"],
            "CabinetType": r["type"],
            "Width_mm": r["w"],
            "Depth_mm": r["d"],
            "Height_mm": r["h"],
            "RU": r["ru"],
            "Power_kW": r["kw"],
            "Load_kg": r["load_kg"],
            "FrontFaces": r["front"],
            "TileAddress": r["tile"],
        })
        contained.append(el)

    # 4. CRAHs (4 perimeter + 12 in-row = 16)
    perim_crah_shape = shape_rect_extrude(model, body_ctx, 1200.0, 900.0, 2000.0)
    apply_style(model, perim_crah_shape, st_crah)
    for tag, x0, y0, w, d, h, front, tile in PERIM_CRAHS:
        cx, cy = x0 + w / 2.0, y0 + d / 2.0
        yaw = 0.0 if front == "NORTH" else math.pi
        el = model.create_entity(
            "IfcUnitaryEquipment",
            GlobalId=make_guid(f"crah:{tag}"),
            OwnerHistory=owner_history,
            Name=tag,
            ObjectType="CRAH",
            PredefinedType="AIRCONDITIONINGUNIT",
            Representation=perim_crah_shape,
        )
        place_and_contain(model, storey, el, placement_matrix(cx, cy, 0.0, yaw))
        set_pset(model, owner_history, el, "Pset_DCM_CRAH", {
            "Tag": tag,
            "Placement": "PERIMETER",
            "Width_mm": w,
            "Depth_mm": d,
            "Height_mm": h,
            "Capacity_kW": 100.0,
            "Airflow_m3h": 20000.0,
            "Service": "CHILLED WATER, DN100",
            "FrontFaces": front,
            "TileAddress": tile,
        })
        contained.append(el)

    inrow_shapes = {}
    for depth in (1070.0, 1200.0):
        sh = shape_rect_extrude(model, body_ctx, 600.0, depth, 2000.0)
        apply_style(model, sh, st_crah)
        inrow_shapes[depth] = sh
    for c in in_row_crahs:
        cx, cy = c["x0"] + c["w"] / 2.0, c["y0"] + c["d"] / 2.0
        yaw = 0.0 if c["front"] == "NORTH" else math.pi
        el = model.create_entity(
            "IfcUnitaryEquipment",
            GlobalId=make_guid(f"crah:{c['name']}"),
            OwnerHistory=owner_history,
            Name=c["name"],
            ObjectType="CRAH",
            PredefinedType="AIRCONDITIONINGUNIT",
            Representation=inrow_shapes[c["d"]],
        )
        place_and_contain(model, storey, el, placement_matrix(cx, cy, 0.0, yaw))
        set_pset(model, owner_history, el, "Pset_DCM_CRAH", {
            "Tag": c["name"],
            "Placement": "IN_ROW",
            "Row": c["row"],
            "Width_mm": c["w"],
            "Depth_mm": c["d"],
            "Height_mm": c["h"],
            "Capacity_kW": 50.0,
            "Airflow_m3h": 9000.0,
            "Service": "CHILLED WATER, DN50",
            "FrontFaces": c["front"],
            "TileAddress": c["tile"],
        })
        contained.append(el)

    # 5. PDUs (4) + achieved CHW clearances
    pdu_shape = shape_rect_extrude(model, body_ctx, PDU_W, PDU_D, PDU_H)
    apply_style(model, pdu_shape, st_pdu)
    for tag, row, x0, y0, front, tile in PDUS:
        cx, cy = x0 + PDU_W / 2.0, y0 + PDU_D / 2.0
        yaw = 0.0 if front == "NORTH" else math.pi
        # Compute nearest CHW pipe (3D and vertical gap relative to PDU top)
        nearest_chw = None
        nearest_dist = float("inf")
        chw_in_dedicated = False
        for ci, seg in enumerate(chw_segs):
            dx = max(seg["lo"][0] - (x0 + PDU_W), x0 - seg["hi"][0], 0.0)
            dy = max(seg["lo"][1] - (y0 + PDU_D), y0 - seg["hi"][1], 0.0)
            dz = max(seg["lo"][2] - (PDU_H + PDU_DEDICATED_ABOVE), PDU_H - seg["hi"][2], 0.0)
            if dx == 0.0 and dy == 0.0 and dz == 0.0:
                chw_in_dedicated = True
            dist3 = math.sqrt(dx * dx + dy * dy + max(PDU_H - seg["hi"][2], seg["lo"][2] - PDU_H, 0.0) ** 2)
            if dist3 < nearest_dist:
                nearest_dist = dist3
                nearest_chw = (f"CHW-{ci+1:03d}", PDU_H - seg["hi"][2], math.hypot(dx, dy))
        el = model.create_entity(
            "IfcElectricDistributionBoard",
            GlobalId=make_guid(f"pdu:{tag}"),
            OwnerHistory=owner_history,
            Name=tag,
            ObjectType="PDU",
            PredefinedType="DISTRIBUTIONBOARD",
            Representation=pdu_shape,
        )
        place_and_contain(model, storey, el, placement_matrix(cx, cy, 0.0, yaw))
        set_pset(model, owner_history, el, "Pset_DCM_PDU", {
            "Tag": tag,
            "ServesRow": row,
            "Width_mm": PDU_W,
            "Depth_mm": PDU_D,
            "Height_mm": PDU_H,
            "Rating_kVA": 225.0,
            "WorkingSpaceFront_mm": PDU_WORKING_FRONT,
            "DedicatedSpaceAbove_mm": PDU_DEDICATED_ABOVE,
            "FrontFaces": front,
            "TileAddress": tile,
        })
        set_pset(model, owner_history, el, "Pset_DCM_Clearance", {
            "CHWInDedicatedSpace": chw_in_dedicated,
            "NearestCHWSegment": nearest_chw[0],
            "VerticalClearanceTopToCHW_mm": round(nearest_chw[1], 2),
            "HorizontalDistanceToNearestCHW_mm": round(nearest_chw[2], 2),
            "Min3DDistanceTopToCHW_mm": round(nearest_dist, 2),
        })
        contained.append(el)

    # 6. Cold-aisle containment CAC-BC (4 roof panels + 4 end doors)
    cac_w = CAC_Y1 - CAC_Y0
    cac_yc = (CAC_Y0 + CAC_Y1) / 2.0
    for rname, x0, x1 in CAC_ROOF_PANELS:
        sh = shape_rect_extrude(model, body_ctx, x1 - x0, cac_w, CAC_ROOF_THK)
        apply_style(model, sh, st_cac)
        el = model.create_entity(
            "IfcCovering",
            GlobalId=make_guid(f"cac:{rname}"),
            OwnerHistory=owner_history,
            Name=rname,
            ObjectType="ContainmentRoof",
            PredefinedType="CEILING",
            Representation=sh,
        )
        place_and_contain(model, storey, el, placement_matrix((x0 + x1) / 2.0, cac_yc, CAC_ROOF_Z0, 0.0))
        set_pset(model, owner_history, el, "Pset_DCM_Containment", {
            "Tag": "CAC-BC",
            "Component": "RoofPanel",
            "Length_mm": x1 - x0,
            "Width_mm": cac_w,
            "Thickness_mm": CAC_ROOF_THK,
            "UndersideElevation_mm": CAC_ROOF_Z0,
        })
        contained.append(el)

    door_shape = shape_rect_extrude(model, body_ctx, CAC_DOOR_THK, cac_w, CAC_DOOR_H)
    apply_style(model, door_shape, st_cac)
    for dname, x0, x1 in CAC_END_DOORS:
        el = model.create_entity(
            "IfcDoor",
            GlobalId=make_guid(f"cac:{dname}"),
            OwnerHistory=owner_history,
            Name=dname,
            ObjectType="ContainmentDoor",
            PredefinedType="DOOR",
            OverallHeight=CAC_DOOR_H,
            OverallWidth=cac_w,
            Representation=door_shape,
        )
        place_and_contain(model, storey, el, placement_matrix((x0 + x1) / 2.0, cac_yc, 0.0, 0.0))
        set_pset(model, owner_history, el, "Pset_DCM_Containment", {
            "Tag": "CAC-BC",
            "Component": "EndDoor",
            "Thickness_mm": CAC_DOOR_THK,
            "Width_mm": cac_w,
            "Height_mm": CAC_DOOR_H,
        })
        contained.append(el)

    # 7. Sprinklers (94 ceiling + 10 in-aisle) + achieved vertical clearances
    def sprinkler_clear_props(sx, sy, z_deflector):
        def min_under_or_nearest(segs):
            under = [z_deflector - s["hi"][2] for s in segs
                     if s["lo"][0] <= sx <= s["hi"][0] and s["lo"][1] <= sy <= s["hi"][1] and s["hi"][2] <= z_deflector]
            if under:
                return round(min(under), 2), True
            # Otherwise report vertical gap to service tier
            return round(z_deflector - max(s["hi"][2] for s in segs), 2), False

        vc_ct, u_ct = min_under_or_nearest(ct_segs)
        vc_bw, u_bw = min_under_or_nearest(bw_segs)
        vc_chw, u_chw = min_under_or_nearest(chw_segs)
        return {
            "DeflectorElevation_mm": z_deflector,
            "VerticalClearance_CT_mm": vc_ct,
            "CT_PassesDirectlyUnder": u_ct,
            "VerticalClearance_BW_mm": vc_bw,
            "BW_PassesDirectlyUnder": u_bw,
            "VerticalClearance_CHW_mm": vc_chw,
            "CHW_PassesDirectlyUnder": u_chw,
        }

    ceil_spk_shape = shape_cyl_extrude(model, body_ctx, SPRINKLER_RADIUS, SPRINKLER_DROP_FROM_SOFFIT, axis=2)
    apply_style(model, ceil_spk_shape, st_spk)
    for sname, sx, sy in ceil_sprinklers:
        el = model.create_entity(
            "IfcFireSuppressionTerminal",
            GlobalId=make_guid(f"spk:{sname}"),
            OwnerHistory=owner_history,
            Name=sname,
            ObjectType="SprinklerHead",
            PredefinedType="SPRINKLER",
            Representation=ceil_spk_shape,
        )
        place_and_contain(model, storey, el, placement_matrix(sx, sy, Z_CEIL_DEFLECTOR, 0.0))
        set_pset(model, owner_history, el, "Pset_DCM_Sprinkler", {
            "Tag": sname,
            "Mount": "CEILING",
            "DeflectorElevation_mm": Z_CEIL_DEFLECTOR,
            "StandoffRequired_mm": SPRINKLER_STANDOFF,
            "X_mm": sx,
            "Y_mm": sy,
        })
        set_pset(model, owner_history, el, "Pset_DCM_Clearance", sprinkler_clear_props(sx, sy, Z_CEIL_DEFLECTOR))
        contained.append(el)
        sys_members["FP-1"].append(el)

    aisle_spk_shape = shape_cyl_extrude(model, body_ctx, SPRINKLER_RADIUS, CAC_ROOF_Z0 - Z_IN_AISLE_DEFLECTOR, axis=2)
    apply_style(model, aisle_spk_shape, st_spk)
    for sname, sx, sy in IN_AISLE_SPRINKLERS:
        el = model.create_entity(
            "IfcFireSuppressionTerminal",
            GlobalId=make_guid(f"spk:{sname}"),
            OwnerHistory=owner_history,
            Name=sname,
            ObjectType="SprinklerHead",
            PredefinedType="SPRINKLER",
            Representation=aisle_spk_shape,
        )
        place_and_contain(model, storey, el, placement_matrix(sx, sy, Z_IN_AISLE_DEFLECTOR, 0.0))
        set_pset(model, owner_history, el, "Pset_DCM_Sprinkler", {
            "Tag": sname,
            "Mount": "IN_AISLE",
            "Containment": "CAC-BC",
            "DeflectorElevation_mm": Z_IN_AISLE_DEFLECTOR,
            "StandoffRequired_mm": SPRINKLER_STANDOFF,
            "X_mm": sx,
            "Y_mm": sy,
        })
        set_pset(model, owner_history, el, "Pset_DCM_Clearance", sprinkler_clear_props(sx, sy, Z_IN_AISLE_DEFLECTOR))
        contained.append(el)
        sys_members["FP-1"].append(el)

    # 8. Telecom Cable Tray (CT-1)
    for i, seg in enumerate(ct_segs):
        lo, hi = seg["lo"], seg["hi"]
        dx, dy, dz = hi[0] - lo[0], hi[1] - lo[1], hi[2] - lo[2]
        sh = shape_rect_extrude(model, body_ctx, dx, dy, dz)
        apply_style(model, sh, st_ct)
        name = f"CT-{i+1:03d}"
        el = model.create_entity(
            "IfcCableCarrierSegment",
            GlobalId=make_guid(f"ct:{name}"),
            OwnerHistory=owner_history,
            Name=name,
            ObjectType="CableTray",
            PredefinedType="CABLETRAYSEGMENT",
            Representation=sh,
        )
        place_and_contain(model, storey, el, placement_matrix((lo[0] + hi[0]) / 2.0, (lo[1] + hi[1]) / 2.0, lo[2], 0.0))
        # Segment min separation to BW-1
        seg_bw_sep = min(max(box_gap_axes(lo, hi, b["lo"], b["hi"])) for b in bw_segs)
        set_pset(model, owner_history, el, "Pset_DCM_Pathway", {
            "Service": "CT-1",
            "Type": "CableTrayLadder",
            "Tier": "UNDER_FLOOR_UPPER",
            "SectionWidth_mm": CT_W,
            "SectionHeight_mm": CT_H,
            "NominalLadder_mm": 610.0,
            "ElevationBottom_mm": lo[2],
            "ElevationCenter_mm": Z_CT_CENTER,
            "ElevationTop_mm": hi[2],
            "SolidLength_mm": round(seg["solid_length"], 2),
            "CenterlineLength_mm": round(seg["centerline_length"], 2),
            "MinSeparationToPower_mm": round(seg_bw_sep, 2),
        })
        contained.append(el)
        sys_members["CT-1"].append(el)

    # 9. Power Busway (BW-1)
    for i, seg in enumerate(bw_segs):
        lo, hi = seg["lo"], seg["hi"]
        dx, dy, dz = hi[0] - lo[0], hi[1] - lo[1], hi[2] - lo[2]
        sh = shape_rect_extrude(model, body_ctx, dx, dy, dz)
        apply_style(model, sh, st_bw)
        name = f"BW-{i+1:03d}"
        el = model.create_entity(
            "IfcCableCarrierSegment",
            GlobalId=make_guid(f"bw:{name}"),
            OwnerHistory=owner_history,
            Name=name,
            ObjectType="Busway",
            PredefinedType="USERDEFINED",
            Representation=sh,
        )
        place_and_contain(model, storey, el, placement_matrix((lo[0] + hi[0]) / 2.0, (lo[1] + hi[1]) / 2.0, lo[2], 0.0))
        seg_ct_sep = min(max(box_gap_axes(lo, hi, c["lo"], c["hi"])) for c in ct_segs)
        set_pset(model, owner_history, el, "Pset_DCM_Pathway", {
            "Service": "BW-1",
            "Type": "Busway",
            "Tier": "UNDER_FLOOR_LOWER",
            "SectionWidth_mm": BW_W,
            "SectionHeight_mm": BW_H,
            "ElevationBottom_mm": lo[2],
            "ElevationCenter_mm": Z_BW_CENTER,
            "ElevationTop_mm": hi[2],
            "SolidLength_mm": round(seg["solid_length"], 2),
            "CenterlineLength_mm": round(seg["centerline_length"], 2),
            "MaxSupportSpacingLimit_mm": BW_MAX_SUPPORT_SPACING,
            "MinSeparationToTray_mm": round(seg_ct_sep, 2),
        })
        contained.append(el)
        sys_members["BW-1"].append(el)

    # 10. Chilled-Water Pipe (CHW-1, circular cylinder OD 168.3 mm incl. insulation)
    for i, seg in enumerate(chw_segs):
        lo, hi = seg["lo"], seg["hi"]
        ax = seg["axis"]
        length = hi[ax] - lo[ax]
        sh = shape_cyl_extrude(model, body_ctx, CHW_R, length, axis=ax)
        apply_style(model, sh, st_chw)
        name = f"CHW-{i+1:03d}"
        el = model.create_entity(
            "IfcPipeSegment",
            GlobalId=make_guid(f"chw:{name}"),
            OwnerHistory=owner_history,
            Name=name,
            ObjectType="ChilledWaterPipe",
            PredefinedType="RIGIDSEGMENT",
            Representation=sh,
        )
        # Placement at start face centre along extrusion axis
        px = lo[0] if ax == 0 else (lo[0] + hi[0]) / 2.0
        py = lo[1] if ax == 1 else (lo[1] + hi[1]) / 2.0
        pz = lo[2] if ax == 2 else (lo[2] + hi[2]) / 2.0
        place_and_contain(model, storey, el, placement_matrix(px, py, pz, 0.0))
        set_pset(model, owner_history, el, "Pset_DCM_Pathway", {
            "Service": "CHW-1",
            "Type": "SteelPipeDN100",
            "Tier": "UNDER_FLOOR_MIDDLE",
            "BareOD_mm": CHW_BARE_OD,
            "InsulationThickness_mm": CHW_INSUL_THK,
            "OuterDiameter_mm": CHW_OD,
            "ElevationBottom_mm": lo[2],
            "ElevationCenter_mm": Z_CHW_CENTER,
            "ElevationTop_mm": hi[2],
            "SolidLength_mm": round(seg["solid_length"], 2),
            "CenterlineLength_mm": round(seg["centerline_length"], 2),
        })
        contained.append(el)
        sys_members["CHW-1"].append(el)

    # 11. Busway pedestal supports (<= 1400 mm centres, satisfying NFPA 70 Art. 368 <= 1500 mm)
    for sup in bw_supports:
        sh = shape_rect_extrude(model, body_ctx, sup["sx"], sup["sy"], sup["h"])
        apply_style(model, sh, st_sup)
        el = model.create_entity(
            "IfcBuildingElementProxy",
            GlobalId=make_guid(f"sup:{sup['name']}"),
            OwnerHistory=owner_history,
            Name=sup["name"],
            ObjectType="BuswaySupport",
            PredefinedType="USERDEFINED",
            Representation=sh,
        )
        place_and_contain(model, storey, el, placement_matrix(sup["cx"], sup["cy"], sup["z0"], 0.0))
        set_pset(model, owner_history, el, "Pset_DCM_Support", {
            "ParentSegment": sup["parent"],
            "Service": "BW-1",
            "MaxSpacingLimit_mm": BW_MAX_SUPPORT_SPACING,
            "Height_mm": round(sup["h"], 2),
        })
        contained.append(el)

    # 12. Service drops / terminations (stopping at Z = -55.0 mm below access floor panel)
    for drp in drops:
        sh = shape_rect_extrude(model, body_ctx, drp["sx"], drp["sy"], drp["h"])
        apply_style(model, sh, st_drop)
        el = model.create_entity(
            "IfcBuildingElementProxy",
            GlobalId=make_guid(f"drop:{drp['name']}"),
            OwnerHistory=owner_history,
            Name=drp["name"],
            ObjectType=drp["object_type"],
            PredefinedType="USERDEFINED",
            Representation=sh,
        )
        place_and_contain(model, storey, el, placement_matrix(drp["cx"], drp["cy"], drp["z0"], 0.0))
        set_pset(model, owner_history, el, "Pset_DCM_Drop", {
            "Service": drp["service"],
            "Target": drp["target"],
            "ElevationBottom_mm": round(drp["z0"], 2),
            "ElevationTop_mm": round(drp["z0"] + drp["h"], 2),
        })
        contained.append(el)

    # Spatial containment relationship
    model.create_entity(
        "IfcRelContainedInSpatialStructure",
        GlobalId=make_guid("relcontain:storey"),
        OwnerHistory=owner_history,
        RelatedElements=contained,
        RelatingStructure=storey,
    )

    # Distribution system assignments
    for key, sys_ent in [("CT-1", sys_ct), ("BW-1", sys_bw), ("CHW-1", sys_chw), ("FP-1", sys_fp)]:
        model.create_entity(
            "IfcRelAssignsToGroup",
            GlobalId=make_guid(f"relgroup:{key}"),
            OwnerHistory=owner_history,
            RelatedObjects=sys_members[key],
            RelatingGroup=sys_ent,
        )

    # Normalize OwnerHistory timestamps so output is byte-for-byte deterministic
    for oh in model.by_type("IfcOwnerHistory"):
        oh.CreationDate = 1753574400
        if oh.LastModifiedDate is not None:
            oh.LastModifiedDate = 1753574400

    # Write IFC file
    out_dir = os.path.dirname(os.path.abspath(out_path))
    os.makedirs(out_dir, exist_ok=True)
    model.write(out_path)

    # Write reconciliation log next to IFC (output/reconciliation.json)
    recon_path = os.path.join(out_dir, "reconciliation.json")
    reconciliation = {
        "project": "Meridian Data Center - Phase 1 - Data Hall 1 (MDC-2026-014)",
        "hall": "hall_seed005_d100",
        "notes": [
            {"sheet": "A-101", "note": "Room envelope 27000 x 24000 mm with 8400 x 8400 mm NE notch", "applied": "Exact L-shaped slab polygons extruded at SW origin (0,0)"},
            {"sheet": "A-101", "note": "Access floor tile grid 600 mm, SW origin; structural grid 7200 mm offset 150 mm (7050/14250/21450)", "applied": "Racks/PDUs/CRAHs placed by tile/schedule; 8 columns 600x600 mm placed at structural grid centres"},
            {"sheet": "A-101", "note": "Cross aisle 1200 mm clear, common east edge X=12600 mm", "applied": "Bay accumulation resets to X=12600 east of CA on all four rows; containment breaks at [11400, 12600]"},
            {"sheet": "A-101", "note": "West service strip clear of cabinets; carries trunks and risers", "applied": "CT-1 west trunk at X=800 and CHW-1 west trunk at X=1200"},
            {"sheet": "A-301 / A-602", "note": "Finished floor ±0; structural slab top -600; access floor panel 35 mm (-35..0)", "applied": "Access Floor slab [-35, 0], Structural Slab [-700, -600]; pedestals omitted per A-301 Note 6"},
            {"sheet": "A-301 / A-602", "note": "Ceiling slab soffit +3050; structural columns full height 0..3050", "applied": "Ceiling Slab [3050, 3250]; 8 columns [0, 3050]"},
            {"sheet": "A-301 / A-602", "note": "Min clear height 2600 mm; sprinkler deflector 25.4 mm below soffit (+3024.6); 460 mm standoff (+2564.6)", "applied": "Per A-602 Detail 4, standoff falls below clear height => NO overhead pathway zone exists; all three services routed in under-floor plenum [-600, -55]"},
            {"sheet": "A-301 Detail 2 & Note 3", "note": "20 mm clear under 35 mm access floor panel (ANSI/TIA-942-B 8.6.2)", "applied": "All under-floor runs and drops capped at Z <= -55.0 mm (CT-1 top -80.0, CHW-1 top -232.85, BW-1 top -427.0, drops top -55.0)"},
            {"sheet": "A-301 Detail 3 / A-602", "note": "CAC-BC roof width 1530, thickness 55.5, underside 2000; 4 panels; 4 doors 60x2055.5; in-aisle heads +1890", "applied": "4 roof panels clear of COL-A1/B1 and CA; 4 doors flush at ends; 10 in-aisle heads at Z=1890"},
            {"sheet": "A-601", "note": "94 cabinets (44 C1, 44 C2, 2 N1, 4 N2), 4 perimeter CRAHs, 12 in-row CRAHs, 4 PDUs", "applied": "Exact counts, dimensions, bay sequences, tile addresses, and front facings (SOUTH=180 deg, NORTH=0 deg) verified"},
            {"sheet": "A-602 / E-101 Note 5", "note": "CT-1 telecom ladder cable tray 683 x 127 mm (610 nominal)", "applied": "Extruded as 683 x 127 mm IfcCableCarrierSegment/CABLETRAYSEGMENT at Z=[-207.0, -80.0]"},
            {"sheet": "A-602 / E-101 Note 4", "note": "BW-1 busway 128 x 147 mm; support at 1500 mm max (NFPA 70 Art. 368)", "applied": f"Extruded at Z=[-574.0, -427.0]; {len(bw_supports)} supports placed with max unsupported span {max_unsupported_span:.2f} mm <= 1500 mm"},
            {"sheet": "A-602 / M-101 Note 4", "note": "CHW-1 DN100 steel pipe bare OD 114.3 mm, 25 mm min insulation (25.4 mm clash rule), ASTM C585 jacket OD 168.3 mm", "applied": "Modelled as circular cylinder OD 168.3 mm (radius 84.15 mm) at Z=[-401.15, -232.85]; >= 25.85 mm vertical gap to CT-1 and BW-1"},
            {"sheet": "A-602 / E-101 Note 6", "note": "300 mm clear separation between CT-1 and BW-1 on at least one axis (ANSI/TIA-942 7.3.1 Table 2)", "applied": f"Zero plan crossings; achieved min separation {min_ct_bw_sep:.2f} mm >= 300 mm ({ct_bw_closest_pair[0]} vs {ct_bw_closest_pair[1]})"},
            {"sheet": "E-101 Note 7 / M-101 Note 5", "note": "1800 mm dedicated electrical space above every PDU (NFPA 70 110.26(E)), no piping", "applied": "Zero CHW piping above PDUs or even inside PDU plan footprints (Row A CHW shifted to Y=2200, 115.85 mm south of PDU-01)"},
            {"sheet": "E-101 Note 8 / A-601", "note": "900 mm working space clear in front of every PDU (NFPA 70 110.26(A))", "applied": "Front zones kept clear of all equipment and services"},
            {"sheet": "M-101 / E-101", "note": "Service entries on west wall X=0, Y=12470 mm", "applied": "CHW-1 enters at (0,12470); CT-1 at (0,12110) and BW-1 at (0,12830) [±360 mm inside entry marker, 314.5 mm clear separation]"},
            {"sheet": "F-101", "note": "94 ceiling pendent heads (1250 + 2500 typ., relocated clear of notch and COL-C2) + 10 in-aisle heads", "applied": "All 104 heads modelled at exact coordinates and deflector elevations; zero heads under under-floor runs required (F-101 Note 7)"},
        ],
        "service_metrics": {
            "CT-1": ct_metrics,
            "BW-1": bw_metrics,
            "CHW-1": chw_metrics,
            "total_centerline_length_mm": round(
                ct_metrics["centerline_length_mm"]
                + bw_metrics["centerline_length_mm"]
                + chw_metrics["centerline_length_mm"],
                2,
            ),
        },
        "clearances": {
            "min_ct_bw_separation_mm": round(min_ct_bw_sep, 2),
            "closest_ct_bw_pair": list(ct_bw_closest_pair[:2]),
            "max_bw_unsupported_span_mm": round(max_unsupported_span, 2),
            "bw_support_count": len(bw_supports),
            "drop_count": len(drops),
            "drops_by_service": {
                s: sum(1 for d in drops if d["service"] == s) for s in ("CT-1", "BW-1", "CHW-1")
            },
        },
    }
    with open(recon_path, "w", encoding="utf-8") as fp:
        json.dump(reconciliation, fp, indent=2)

    print(f"Wrote {out_path} ({len(contained)} elements) and {recon_path}")
    print(f"  CT-1:  {ct_metrics['segment_count']:2d} segs, centerline = {ct_metrics['centerline_length_mm']/1000:.2f} m")
    print(f"  BW-1:  {bw_metrics['segment_count']:2d} segs, centerline = {bw_metrics['centerline_length_mm']/1000:.2f} m, supports = {len(bw_supports)} (max span {max_unsupported_span:.1f} mm)")
    print(f"  CHW-1: {chw_metrics['segment_count']:2d} segs, centerline = {chw_metrics['centerline_length_mm']/1000:.2f} m")
    print(f"  TOTAL: {(ct_metrics['centerline_length_mm']+bw_metrics['centerline_length_mm']+chw_metrics['centerline_length_mm'])/1000:.2f} m")
    print(f"  Min CT-BW separation: {min_ct_bw_sep:.2f} mm ({ct_bw_closest_pair[0]} vs {ct_bw_closest_pair[1]})")
    print(f"  Drops: {len(drops)} ({reconciliation['clearances']['drops_by_service']})")


if __name__ == "__main__":
    target = sys.argv[1] if len(sys.argv) > 1 else os.path.join("output", "model.ifc")
    build_model(target)
