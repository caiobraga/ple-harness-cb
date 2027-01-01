"""Coordinated IFC4 model builder for Meridian Data Center — Data Hall 1 (hall_seed005_d100).

Self-contained, deterministic, headless script using only stdlib + numpy + ifcopenshell==0.8.4.
All geometry, schedules, elevations, and notes extracted from drawing sheets A-101, A-301,
A-601, A-602, M-101, E-101, and F-101 are baked in as literal constants (no PNG reads).

Usage:
    python3 output/solution.py [OUT_PATH]
Default OUT_PATH: output/model.ifc (also writes reconciliation.json alongside OUT_PATH).
"""

from __future__ import annotations

import json
import math
import os
import sys
from typing import Dict, List, Optional, Sequence, Tuple

import ifcopenshell
import ifcopenshell.api.aggregate
import ifcopenshell.api.context
import ifcopenshell.api.group
import ifcopenshell.api.geometry
import ifcopenshell.api.project
import ifcopenshell.api.pset
import ifcopenshell.api.root
import ifcopenshell.api.spatial
import ifcopenshell.api.style
import ifcopenshell.api.unit
import numpy as np

# ---------------------------------------------------------------------------
# 1. LITERAL DRAWING DATA (BAKED FROM SHEETS A-101..F-101)
# ---------------------------------------------------------------------------

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
DEFAULT_OUT_PATH = os.path.join(SCRIPT_DIR, "model.ifc")

# L-shaped room outline (mm, CCW from SW internal corner = floor-tile origin AA01)
ROOM_WIDTH_MM = 27000.0
ROOM_DEPTH_MM = 24000.0
NOTCH_W_MM = 8400.0
NOTCH_D_MM = 8400.0
ROOM_POLYGON_MM: List[Tuple[float, float]] = [
    (0.0, 0.0),
    (27000.0, 0.0),
    (27000.0, 15600.0),
    (18600.0, 15600.0),
    (18600.0, 24000.0),
    (0.0, 24000.0),
]

# Vertical datums relative to Finished Floor (FF = 0.0 mm) per A-301 & A-602
# Per A-602 Note 2, General Construction Data governs vertical datums.
FF_Z_MM = 0.0
STRUCT_SLAB_TOP_Z_MM = -600.0
STRUCT_SLAB_THK_MM = 200.0
ACCESS_FLOOR_THK_MM = 35.0
ACCESS_FLOOR_UNDERSIDE_Z_MM = -35.0
UNDERFLOOR_PANEL_CLEAR_MM = 20.0  # ANSI/TIA-942-B 8.6.2 (A-301 Note 3 / Detail 2)
UNDERFLOOR_MAX_TOP_Z_MM = ACCESS_FLOOR_UNDERSIDE_Z_MM - UNDERFLOOR_PANEL_CLEAR_MM  # -55.0
SOFFIT_Z_MM = 3050.0
CEILING_SLAB_THK_MM = 200.0
MIN_CLEAR_HEIGHT_MM = 2600.0  # ANSI/TIA-942
DEFLECTOR_DROP_BELOW_SOFFIT_MM = 25.4  # A-301 Detail 1
CEILING_DEFLECTOR_Z_MM = SOFFIT_Z_MM - DEFLECTOR_DROP_BELOW_SOFFIT_MM  # 3024.6
SPRINKLER_STANDOFF_MM = 460.0  # A-602 / F-101 Note 5
SPRINKLER_OBSTRUCTION_ZONE_MM = 450.0  # NFPA 13 obstruction rule below deflector
IN_AISLE_DEFLECTOR_Z_MM = 1890.0  # A-301 Detail 3 (110 mm below containment roof underside 2000)

WALL_THK_MM = 200.0
TILE_PITCH_MM = 600.0

# Structural columns: 7200 mm grid offset 150 mm from floor-tile grid (7050, 14250, 21450)
# Full clear height FF (0) to soffit (3050) per A-301 Detail 1 & Note 4.
# Intersection C-3 (21450, 21450) lies outside the room inside the NE notch.
COLUMN_SIZE_MM = 600.0
COLUMNS: List[Tuple[str, str, float, float]] = [
    ("COL-A1", "A-1", 7050.0, 7050.0),
    ("COL-B1", "B-1", 14250.0, 7050.0),
    ("COL-C1", "C-1", 21450.0, 7050.0),
    ("COL-A2", "A-2", 7050.0, 14250.0),
    ("COL-B2", "B-2", 14250.0, 14250.0),
    ("COL-C2", "C-2", 21450.0, 14250.0),
    ("COL-A3", "A-3", 7050.0, 21450.0),
    ("COL-B3", "B-3", 14250.0, 21450.0),
]

# Cabinet bay sequences from A-601 (west to east from first tile SW corner).
# Token format: (kind, count, width_mm)
#   kind in {"C1", "C2", "N1", "N2"} -> installed cabinet
#   kind == "CU" -> in-row CRAH unit (600 mm wide)
#   kind == "SP" -> spare empty position (not modeled)
#   kind == "CA" -> cross-aisle break (east edge common at x = 12600 mm)
#   kind == "GAP" -> bay omitted for column alignment (not modeled)
CABINET_TYPES: Dict[str, Dict[str, float]] = {
    "C1": {"width": 600.0, "depth": 1200.0, "ru": 42, "kw": 8.0, "load_kg": 1363.0},
    "C2": {"width": 600.0, "depth": 1070.0, "ru": 42, "kw": 8.0, "load_kg": 1363.0},
    "N1": {"width": 800.0, "depth": 1200.0, "ru": 42, "kw": 8.0, "load_kg": 1363.0},
    "N2": {"width": 800.0, "depth": 1070.0, "ru": 42, "kw": 8.0, "load_kg": 1363.0},
}
RACK_HEIGHT_MM = 2000.0

ROW_SPECS = [
    {
        "row": "A",
        "first_tile": "D05",
        "last_tile": "AJ05",
        "x0": 1800.0,
        "y0": 2400.0,
        "depth": 1200.0,
        "facing": "SOUTH",
        "expected_qty": 26,
        "seq": [
            ("C1", 4, 600.0), ("CU", 1, 600.0), ("C1", 4, 600.0), ("N1", 1, 800.0),
            ("C1", 4, 600.0), ("CU", 1, 600.0), ("CA", 1, 1600.0), ("C1", 7, 600.0),
            ("SP", 1, 600.0), ("CU", 1, 600.0), ("C1", 6, 600.0),
        ],
    },
    {
        "row": "B",
        "first_tile": "D10",
        "last_tile": "AI10",
        "x0": 1800.0,
        "y0": 5400.0,
        "depth": 1070.0,
        "facing": "NORTH",
        "expected_qty": 21,
        "seq": [
            ("C2", 4, 600.0), ("CU", 1, 600.0), ("C2", 3, 600.0), ("GAP", 2, 600.0),
            ("C2", 2, 600.0), ("N2", 2, 800.0), ("CU", 1, 600.0), ("CA", 1, 1400.0),
            ("C2", 2, 600.0), ("GAP", 2, 600.0), ("C2", 3, 600.0), ("CU", 1, 600.0),
            ("SP", 1, 600.0), ("C2", 5, 600.0), ("GAP", 2, 600.0),
        ],
    },
    {
        "row": "C",
        "first_tile": "D14",
        "last_tile": "AH14",
        "x0": 1800.0,
        "y0": 7800.0,
        "depth": 1200.0,
        "facing": "SOUTH",
        "expected_qty": 20,
        "seq": [
            ("C1", 4, 600.0), ("CU", 1, 600.0), ("C1", 3, 600.0), ("GAP", 2, 600.0),
            ("C1", 2, 600.0), ("CU", 1, 600.0), ("C1", 2, 600.0), ("CA", 1, 1800.0),
            ("N1", 1, 800.0), ("GAP", 2, 600.0), ("C1", 4, 600.0), ("SP", 1, 600.0),
            ("CU", 1, 600.0), ("C1", 4, 600.0), ("GAP", 2, 600.0),
        ],
    },
    {
        "row": "D",
        "first_tile": "D19",
        "last_tile": "AK19",
        "x0": 1800.0,
        "y0": 10800.0,
        "depth": 1070.0,
        "facing": "NORTH",
        "expected_qty": 27,
        "seq": [
            ("C2", 5, 600.0), ("CU", 1, 600.0), ("C2", 3, 600.0), ("N2", 2, 800.0),
            ("C2", 3, 600.0), ("CU", 1, 600.0), ("CA", 1, 1400.0), ("C2", 8, 600.0),
            ("SP", 1, 600.0), ("CU", 1, 600.0), ("C2", 6, 600.0),
        ],
    },
]

# Perimeter CRAH units from A-601 & M-101 (1200 W x 900 D x 2000 H, facing NORTH)
PERIMETER_CRAHS: List[Dict[str, object]] = [
    {"tag": "CRAH-01", "tile": "B01", "x0": 600.0, "y0": 0.0, "w": 1200.0, "d": 900.0, "h": 2000.0, "facing": "NORTH"},
    {"tag": "CRAH-02", "tile": "P01", "x0": 9000.0, "y0": 0.0, "w": 1200.0, "d": 900.0, "h": 2000.0, "facing": "NORTH"},
    {"tag": "CRAH-03", "tile": "AC01", "x0": 16800.0, "y0": 0.0, "w": 1200.0, "d": 900.0, "h": 2000.0, "facing": "NORTH"},
    {"tag": "CRAH-04", "tile": "AQ01", "x0": 25200.0, "y0": 0.0, "w": 1200.0, "d": 900.0, "h": 2000.0, "facing": "NORTH"},
]

# Power Distribution Units from A-601 & E-101 (762 W x 813 D x 1959 H, 225 kVA, 900 front clearance).
# Per A-101 Note 8, each PDU's front is flush with the front face of the row it serves.
# Verified from E-101 plan: each PDU sits 1800 mm east of its row's easternmost cabinet.
PDU_SPECS: List[Dict[str, object]] = [
    {"tag": "PDU-01", "serves_row": "A", "tile": "AN05", "x0": 23400.0, "y0": 2400.0, "w": 762.0, "d": 813.0, "h": 1959.0, "facing": "SOUTH"},
    {"tag": "PDU-02", "serves_row": "B", "tile": "AM10", "x0": 22800.0, "y0": 5657.0, "w": 762.0, "d": 813.0, "h": 1959.0, "facing": "NORTH"},
    {"tag": "PDU-03", "serves_row": "C", "tile": "AL14", "x0": 22400.0, "y0": 7800.0, "w": 762.0, "d": 813.0, "h": 1959.0, "facing": "SOUTH"},
    {"tag": "PDU-04", "serves_row": "D", "tile": "AO19", "x0": 24000.0, "y0": 11057.0, "w": 762.0, "d": 813.0, "h": 1959.0, "facing": "NORTH"},
]

# Cold-Aisle Containment CAC-BC between Rows B (north face y=6470) and C (south face y=7800).
# Clear aisle = 1330 mm; roof width = 1530 mm (100 mm overhang on each row top).
# Breaks at the 1200 mm common cross-aisle corridor [11400, 12600] with 4 end doors & 4 roof panels.
CAC_ROOF_Y0 = 6370.0
CAC_ROOF_Y1 = 7900.0
CAC_ROOF_Z0 = 2000.0
CAC_ROOF_Z1 = 2055.5
CAC_DOOR_Y0 = 6470.0
CAC_DOOR_Y1 = 7800.0
CAC_DOOR_Z0 = 0.0
CAC_DOOR_Z1 = 2055.5
CAC_DOOR_THK = 60.0

CAC_ROOF_PANELS: List[Tuple[str, float, float]] = [
    ("CAC-BC-ROOF-W1", 1800.0, 6750.0),   # stops flush at west face of COL-A1 (6750)
    ("CAC-BC-ROOF-W2", 7350.0, 11400.0),  # starts flush at east face of COL-A1 (7350) to cross-aisle
    ("CAC-BC-ROOF-E1", 12600.0, 13950.0), # cross-aisle east edge to west face of COL-B1 (13950)
    ("CAC-BC-ROOF-E2", 14550.0, 21000.0), # starts flush at east face of COL-B1 (14550) to Row B end
]
CAC_END_DOORS: List[Tuple[str, float, float]] = [
    ("CAC-BC-DOOR-W1", 1740.0, 1800.0),
    ("CAC-BC-DOOR-W2", 11400.0, 11460.0),
    ("CAC-BC-DOOR-E1", 12540.0, 12600.0),
    ("CAC-BC-DOOR-E2", 21000.0, 21060.0),
]

# Sprinkler heads from F-101: 94 ceiling heads + 10 in-aisle heads = 104 total.
SPRINKLER_RADIUS_MM = 35.0
CEILING_RELOCATIONS: Dict[Tuple[float, float], Tuple[float, float]] = {
    (18750.0, 13750.0): (18750.0, 14350.0),
    (23750.0, 13750.0): (23750.0, 14350.0),
    (26250.0, 13750.0): (26250.0, 14350.0),
    (16250.0, 16250.0): (17350.0, 16250.0),
    (16250.0, 18750.0): (17350.0, 18750.0),
    (16250.0, 21250.0): (17350.0, 21250.0),
    (16250.0, 23750.0): (17350.0, 23750.0),
}
IN_AISLE_HEAD_Y_MM = 7135.0  # Centerline of cold aisle [6470, 7800]
IN_AISLE_HEAD_XS_MM: List[float] = [
    2300.0, 4275.0, 6250.0, 7850.0, 10900.0,
    13275.0, 15045.0, 16855.0, 18675.0, 20490.0,
]

# Service entry marker on M-101 & E-101: west wall x = 0, y = 12470 mm
SERVICE_ENTRY_NOMINAL_MM = (0.0, 12470.0)

# Pathway section sizes from A-602 / M-101 / E-101
CT1_WIDTH_MM = 683.0   # 610 nominal ladder, 683 outside width
CT1_HEIGHT_MM = 127.0
BW1_WIDTH_MM = 128.0
BW1_HEIGHT_MM = 147.0
CHW1_BARE_OD_MM = 114.3
CHW1_INSULATION_OD_MM = 168.3  # ASTM C585 jacket OD per M-101 Note 4 (clash basis)
CHW1_INSULATION_THK_MM = 25.4  # nominal min insulation thickness per M-101 Note 4 / ASHRAE 90.1

# Under-floor tier elevations (all strictly inside [-600.0, -55.0] mm plenum zone!)
# Tier 1 (top):    CT-1  z = [-190.0, -63.0]   (28.0 mm below panel underside -35.0)
# Tier 2 (middle): BW-1  z = [-387.0, -240.0]  (50.0 mm vertical gap below CT-1)
# Tier 3 (bottom): CHW-1 z = [-580.0, -411.7]  (24.7 mm vertical gap below BW-1, 20.0 mm above slab)
CT1_Z_CENTER_MM = -126.5
BW1_Z_CENTER_MM = -313.5
CHW1_Z_CENTER_MM = -495.85

# Straight axis-aligned centerline segments: (tag, (x0,y0,z0), (x1,y1,z1))
# Every service forms ONE connected tree rooted at its west-wall entry near (0, 12470).
# Segments are butt-jointed (ending 1.0 mm from the intersecting segment's face) so there
# are ZERO solid overlaps even between segments of the same service while remaining well
# inside the 20 mm network-joining tolerance.
# Every CT-1 vs BW-1 pair has >= 464.5 mm clear separation on X or Y (> 300 mm ANSI/TIA-942 rule)
# AND 50.0 mm disjoint vertical separation.
JOINT_GAP_MM = 1.0
_CT_HW = CT1_WIDTH_MM / 2.0        # 341.5
_BW_HW = BW1_WIDTH_MM / 2.0        # 64.0
_CHW_R = CHW1_INSULATION_OD_MM / 2.0  # 84.15

CT1_SEGMENTS: List[Tuple[str, Tuple[float, float, float], Tuple[float, float, float]]] = [
    ("CT-1-01", (0.0, 12000.0, CT1_Z_CENTER_MM), (600.0 - _CT_HW - JOINT_GAP_MM, 12000.0, CT1_Z_CENTER_MM)),
    ("CT-1-02", (600.0, 12000.0 + _CT_HW, CT1_Z_CENTER_MM), (600.0, 9550.0 + _CT_HW + JOINT_GAP_MM, CT1_Z_CENTER_MM)),
    ("CT-1-03", (600.0, 9550.0 - _CT_HW - JOINT_GAP_MM, CT1_Z_CENTER_MM), (600.0, 4150.0 + _CT_HW + JOINT_GAP_MM, CT1_Z_CENTER_MM)),
    ("CT-1-04", (600.0 - _CT_HW, 9550.0, CT1_Z_CENTER_MM), (21600.0, 9550.0, CT1_Z_CENTER_MM)),
    ("CT-1-05", (600.0 - _CT_HW, 4150.0, CT1_Z_CENTER_MM), (21600.0, 4150.0, CT1_Z_CENTER_MM)),
]

BW1_SEGMENTS: List[Tuple[str, Tuple[float, float, float], Tuple[float, float, float]]] = [
    ("BW-1-01", (0.0, 12870.0, BW1_Z_CENTER_MM), (22300.0 + _BW_HW, 12870.0, BW1_Z_CENTER_MM)),
    ("BW-1-02", (22300.0, 12870.0 - _BW_HW - JOINT_GAP_MM, BW1_Z_CENTER_MM), (22300.0, 7550.0 + _BW_HW + JOINT_GAP_MM, BW1_Z_CENTER_MM)),
    ("BW-1-03", (22300.0, 7550.0 - _BW_HW - JOINT_GAP_MM, BW1_Z_CENTER_MM), (22300.0, 2000.0 + _BW_HW + JOINT_GAP_MM, BW1_Z_CENTER_MM)),
    ("BW-1-04", (22300.0 + _BW_HW, 7550.0, BW1_Z_CENTER_MM), (1800.0, 7550.0, BW1_Z_CENTER_MM)),
    ("BW-1-05", (22300.0 + _BW_HW, 2000.0, BW1_Z_CENTER_MM), (1800.0, 2000.0, BW1_Z_CENTER_MM)),
]

CHW1_SEGMENTS: List[Tuple[str, Tuple[float, float, float], Tuple[float, float, float]]] = [
    ("CHW-1-01", (0.0, 12470.0, CHW1_Z_CENTER_MM), (1200.0 - _CHW_R - JOINT_GAP_MM, 12470.0, CHW1_Z_CENTER_MM)),
    ("CHW-1-02", (1200.0 + _CHW_R + JOINT_GAP_MM, 12470.0, CHW1_Z_CENTER_MM), (22200.0, 12470.0, CHW1_Z_CENTER_MM)),
    ("CHW-1-03", (1200.0, 12470.0 + _CHW_R, CHW1_Z_CENTER_MM), (1200.0, 7550.0 + _CHW_R + JOINT_GAP_MM, CHW1_Z_CENTER_MM)),
    ("CHW-1-04", (1200.0, 7550.0 - _CHW_R - JOINT_GAP_MM, CHW1_Z_CENTER_MM), (1200.0, 1400.0 + _CHW_R + JOINT_GAP_MM, CHW1_Z_CENTER_MM)),
    ("CHW-1-05", (1200.0 - _CHW_R, 7550.0, CHW1_Z_CENTER_MM), (21000.0, 7550.0, CHW1_Z_CENTER_MM)),
    ("CHW-1-06", (1200.0 - _CHW_R, 1400.0, CHW1_Z_CENTER_MM), (25800.0, 1400.0, CHW1_Z_CENTER_MM)),
]

# ---------------------------------------------------------------------------
# 2. GEOMETRY / HELPER UTILITIES
# ---------------------------------------------------------------------------

def col_index_to_letters(idx: int) -> str:
    s = ""
    n = idx + 1
    while n > 0:
        n, r = divmod(n - 1, 26)
        s = chr(ord("A") + r) + s
    return s


def tile_address(x_mm: float, y_mm: float) -> str:
    c = int(math.floor(x_mm / TILE_PITCH_MM + 1e-6))
    r = int(math.floor(y_mm / TILE_PITCH_MM + 1e-6)) + 1
    return f"{col_index_to_letters(c)}{r:02d}"


def build_equipment_data() -> Tuple[List[Dict[str, object]], List[Dict[str, object]]]:
    racks: List[Dict[str, object]] = []
    in_row_crahs: List[Dict[str, object]] = []
    for spec in ROW_SPECS:
        row = spec["row"]
        x = spec["x0"]
        y0 = spec["y0"]
        depth = spec["depth"]
        facing = spec["facing"]
        r_idx = 0
        c_idx = 0
        for kind, count, w in spec["seq"]:
            for _ in range(count):
                if kind in CABINET_TYPES:
                    r_idx += 1
                    ct = CABINET_TYPES[kind]
                    assert abs(depth - ct["depth"]) < 1e-6
                    racks.append({
                        "tag": f"RACK-{row}{r_idx:02d}",
                        "row": row,
                        "type": kind,
                        "tile": tile_address(x, y0),
                        "x0": x,
                        "y0": y0,
                        "w": w,
                        "d": depth,
                        "h": RACK_HEIGHT_MM,
                        "ru": int(ct["ru"]),
                        "kw": ct["kw"],
                        "load_kg": ct["load_kg"],
                        "facing": facing,
                    })
                elif kind == "CU":
                    c_idx += 1
                    in_row_crahs.append({
                        "tag": f"CRAH-{row}{c_idx:02d}",
                        "row": row,
                        "placement": "IN_ROW",
                        "tile": tile_address(x, y0),
                        "x0": x,
                        "y0": y0,
                        "w": w,
                        "d": depth,
                        "h": 2000.0,
                        "kw": 50.0,
                        "airflow_m3h": 9000.0,
                        "service": "CHILLED WATER, DN50",
                        "facing": facing,
                    })
                x += w
        assert r_idx == spec["expected_qty"], f"Row {row}: got {r_idx}, expected {spec['expected_qty']}"
    assert len(racks) == 94
    assert len(in_row_crahs) == 12
    return racks, in_row_crahs


def build_sprinklers() -> List[Dict[str, object]]:
    heads: List[Dict[str, object]] = []
    idx = 0
    for iy in range(10):
        y_nom = 1250.0 + 2500.0 * iy
        for ix in range(11):
            x_nom = 1250.0 + 2500.0 * ix
            if x_nom > 18600.0 and y_nom > 15600.0:
                continue
            x, y = CEILING_RELOCATIONS.get((x_nom, y_nom), (x_nom, y_nom))
            idx += 1
            heads.append({
                "tag": f"SPK-C{idx:02d}",
                "head_type": "CEILING",
                "x": x,
                "y": y,
                "z0": CEILING_DEFLECTOR_Z_MM,
                "z1": SOFFIT_Z_MM,
                "deflector_z": CEILING_DEFLECTOR_Z_MM,
                "relocated": (x, y) != (x_nom, y_nom),
            })
    assert len(heads) == 94
    for i, x in enumerate(IN_AISLE_HEAD_XS_MM, start=1):
        heads.append({
            "tag": f"SPK-A{i:02d}",
            "head_type": "IN_AISLE",
            "x": x,
            "y": IN_AISLE_HEAD_Y_MM,
            "z0": IN_AISLE_DEFLECTOR_Z_MM,
            "z1": CAC_ROOF_Z0,
            "deflector_z": IN_AISLE_DEFLECTOR_Z_MM,
            "relocated": False,
        })
    assert len(heads) == 104
    return heads


def segment_aabb(
    p0: Tuple[float, float, float],
    p1: Tuple[float, float, float],
    w: float,
    h: float,
    is_pipe: bool = False,
) -> Tuple[float, float, float, float, float, float]:
    """Axis-aligned bounding box (xmin, xmax, ymin, ymax, zmin, zmax) in mm."""
    dx = abs(p1[0] - p0[0])
    dy = abs(p1[1] - p0[1])
    dz = abs(p1[2] - p0[2])
    if is_pipe:
        r = w / 2.0
        return (
            min(p0[0], p1[0]) - (r if dx < 1e-6 else 0.0),
            max(p0[0], p1[0]) + (r if dx < 1e-6 else 0.0),
            min(p0[1], p1[1]) - (r if dy < 1e-6 else 0.0),
            max(p0[1], p1[1]) + (r if dy < 1e-6 else 0.0),
            min(p0[2], p1[2]) - (r if dz < 1e-6 else 0.0),
            max(p0[2], p1[2]) + (r if dz < 1e-6 else 0.0),
        )
    hw, hh = w / 2.0, h / 2.0
    if dx >= max(dy, dz):
        return (min(p0[0], p1[0]), max(p0[0], p1[0]), p0[1] - hw, p0[1] + hw, p0[2] - hh, p0[2] + hh)
    if dy >= dz:
        return (p0[0] - hw, p0[0] + hw, min(p0[1], p1[1]), max(p0[1], p1[1]), p0[2] - hh, p0[2] + hh)
    return (p0[0] - hw, p0[0] + hw, p0[1] - hh, p0[1] + hh, min(p0[2], p1[2]), max(p0[2], p1[2]))


def axis_gaps(a: Sequence[float], b: Sequence[float]) -> Tuple[float, float, float]:
    """Positive clear gap (or negative overlap) on X, Y, Z between two AABBs."""
    gx = max(a[0] - b[1], b[0] - a[1])
    gy = max(a[2] - b[3], b[2] - a[3])
    gz = max(a[4] - b[5], b[4] - a[5])
    return gx, gy, gz


def aabb_overlap_mm(a: Sequence[float], b: Sequence[float]) -> float:
    """Minimum penetration depth across axes if overlapping, else 0.0."""
    ox = min(a[1], b[1]) - max(a[0], b[0])
    oy = min(a[3], b[3]) - max(a[2], b[2])
    oz = min(a[5], b[5]) - max(a[4], b[4])
    if ox > 0.0 and oy > 0.0 and oz > 0.0:
        return min(ox, oy, oz)
    return 0.0


def seg_length(p0: Tuple[float, float, float], p1: Tuple[float, float, float]) -> float:
    return math.sqrt((p1[0] - p0[0]) ** 2 + (p1[1] - p0[1]) ** 2 + (p1[2] - p0[2]) ** 2)


def make_placement_matrix(tx_mm: float, ty_mm: float, tz_mm: float, rz_rad: float = 0.0) -> np.ndarray:
    """Return 4x4 homogeneous transform with translations in METRES (per ifcopenshell is_si=True)."""
    c, s = math.cos(rz_rad), math.sin(rz_rad)
    m = np.array([
        [c, -s, 0.0, tx_mm * 0.001],
        [s,  c, 0.0, ty_mm * 0.001],
        [0.0, 0.0, 1.0, tz_mm * 0.001],
        [0.0, 0.0, 0.0, 1.0],
    ], dtype=float)
    return m


def make_segment_matrix(p0: Tuple[float, float, float], p1: Tuple[float, float, float]) -> Tuple[np.ndarray, float]:
    """Build 4x4 transform (translation in METRES) mapping local +Z onto segment p0->p1."""
    dx = p1[0] - p0[0]
    dy = p1[1] - p0[1]
    dz = p1[2] - p0[2]
    length = math.sqrt(dx * dx + dy * dy + dz * dz)
    # Choose orthonormal right-handed local frame (lx, ly, lz) with lz along p0->p1.
    # For horizontal segments (along X or Y), keep ly strictly along world +Z so
    # width (XDim) lies horizontal and height (YDim) lies vertical!
    if abs(dx) >= max(abs(dy), abs(dz)):
        sx = 1.0 if dx >= 0.0 else -1.0
        lz = np.array([sx, 0.0, 0.0])
        ly = np.array([0.0, 0.0, 1.0])
        lx = np.cross(ly, lz)  # [0, -sx, 0]
    elif abs(dy) >= abs(dz):
        sy = 1.0 if dy >= 0.0 else -1.0
        lz = np.array([0.0, sy, 0.0])
        ly = np.array([0.0, 0.0, 1.0])
        lx = np.cross(ly, lz)  # [sy, 0, 0]
    else:
        sz = 1.0 if dz >= 0.0 else -1.0
        lz = np.array([0.0, 0.0, sz])
        lx = np.array([1.0, 0.0, 0.0])
        ly = np.cross(lz, lx)
    m = np.eye(4, dtype=float)
    m[:3, 0] = lx
    m[:3, 1] = ly
    m[:3, 2] = lz
    m[:3, 3] = np.array([p0[0] * 0.001, p0[1] * 0.001, p0[2] * 0.001])
    return m, length


# ---------------------------------------------------------------------------
# 3. DIAGNOSTICS: SUPPORTS, TAPS, CLEARANCES, RECONCILIATION
# ---------------------------------------------------------------------------

def generate_supports(
    segs: List[Tuple[str, Tuple[float, float, float], Tuple[float, float, float]]],
    prefix: str,
    obj_type: str,
    width_mm: float,
    thickness_mm: float,
    z_bot_mm: float,
    z_top_mm: float,
    max_spacing_mm: float,
    avoid_boxes: List[Tuple[float, float, float, float, float, float]],
) -> Tuple[List[Dict[str, object]], float]:
    """Generate slab-to-soffit stanchion supports respecting max_spacing_mm with zero clashes."""
    supports: List[Dict[str, object]] = []
    max_actual_span = 0.0
    if z_top_mm - z_bot_mm < 5.0:
        return supports, max_actual_span
    s_idx = 0
    for tag, p0, p1 in segs:
        L = seg_length(p0, p1)
        if L < 1.0:
            continue
        is_x = abs(p1[0] - p0[0]) >= abs(p1[1] - p0[1])
        # Place end supports inset 150 mm (or L/2 for short stubs) and interior <= max_spacing_mm
        inset = min(150.0, L * 0.25)
        span = L - 2.0 * inset
        if span <= 0.0:
            n_int = 0
            ts = [0.5]
        else:
            n_steps = max(1, math.ceil(span / max_spacing_mm))
            step = span / n_steps
            max_actual_span = max(max_actual_span, step)
            ts = [(inset + i * step) / L for i in range(n_steps + 1)]
        for t in ts:
            cx = p0[0] + t * (p1[0] - p0[0])
            cy = p0[1] + t * (p1[1] - p0[1])
            sx = thickness_mm if is_x else width_mm
            sy = width_mm if is_x else thickness_mm
            # Try small axial offsets if an avoid_box sits underneath (e.g. CHW-1 crossing below CT-1)
            placed = False
            for shift in (0.0, 120.0, -120.0, 220.0, -220.0, 320.0, -320.0):
                tx = cx + (shift if is_x else 0.0)
                ty = cy + (0.0 if is_x else shift)
                if is_x and not (p0[0] <= tx <= p1[0]) and not (p1[0] <= tx <= p0[0]):
                    continue
                if not is_x and not (p0[1] <= ty <= p1[1]) and not (p1[1] <= ty <= p0[1]):
                    continue
                box = (tx - sx / 2.0, tx + sx / 2.0, ty - sy / 2.0, ty + sy / 2.0, z_bot_mm, z_top_mm)
                if any(aabb_overlap_mm(box, ab) > 0.0 for ab in avoid_boxes):
                    continue
                # Also ensure no overlap with already placed supports
                if any(aabb_overlap_mm(box, sp["aabb"]) > 0.0 for sp in supports):
                    continue
                s_idx += 1
                supports.append({
                    "tag": f"{prefix}-{s_idx:03d}",
                    "object_type": obj_type,
                    "service_seg": tag,
                    "x": tx,
                    "y": ty,
                    "sx": sx,
                    "sy": sy,
                    "z0": z_bot_mm,
                    "z1": z_top_mm,
                    "aabb": box,
                })
                placed = True
                break
            if not placed:
                continue
    return supports, max_actual_span


def generate_taps(
    racks: List[Dict[str, object]],
    all_crahs: List[Dict[str, object]],
    pdus: List[Dict[str, object]],
    obstacle_boxes: List[Tuple[float, float, float, float, float, float]],
) -> List[Dict[str, object]]:
    """Create explicit non-clashing horizontal tap/termination stubs inside the under-floor plenum."""
    taps: List[Dict[str, object]] = []
    # CT-1 taps (one per rack, 60 x 80 x 50 mm flush to nearest CT-1 header side)
    ct_z0, ct_z1 = CT1_Z_CENTER_MM - 25.0, CT1_Z_CENTER_MM + 25.0
    for rk in racks:
        rx = rk["x0"] + rk["w"] / 2.0
        ry = rk["y0"] + rk["d"] / 2.0
        hx = min(rx, 21570.0)
        if rk["row"] in ("A", "B"):
            hy = 4150.0
            dir_y = -1.0 if ry < hy else 1.0
            y_edge = hy + dir_y * (CT1_WIDTH_MM / 2.0)
            y0, y1 = (y_edge - 80.0, y_edge) if dir_y < 0 else (y_edge, y_edge + 80.0)
        else:
            hy = 9550.0
            dir_y = -1.0 if ry < hy else 1.0
            y_edge = hy + dir_y * (CT1_WIDTH_MM / 2.0)
            y0, y1 = (y_edge - 80.0, y_edge) if dir_y < 0 else (y_edge, y_edge + 80.0)
        box = (hx - 30.0, hx + 30.0, y0, y1, ct_z0, ct_z1)
        if not any(aabb_overlap_mm(box, ob) > 0.0 for ob in obstacle_boxes):
            taps.append({
                "tag": f"TAP-CT1-{rk['tag']}",
                "object_type": "TelecomDrop_Tap",
                "service": "CT-1",
                "target": rk["tag"],
                "aabb": box,
            })

    # BW-1 taps (one per rack + 4 PDU terminations)
    bw_z0, bw_z1 = BW1_Z_CENTER_MM - 25.0, BW1_Z_CENTER_MM + 25.0
    for rk in racks:
        rx = rk["x0"] + rk["w"] / 2.0
        ry = rk["y0"] + rk["d"] / 2.0
        if rk["row"] == "A":
            hy = 2000.0
        elif rk["row"] in ("B", "C"):
            hy = 7550.0
        else:
            hy = 12870.0
        dir_y = -1.0 if ry < hy else 1.0
        y_edge = hy + dir_y * (BW1_WIDTH_MM / 2.0)
        y0, y1 = (y_edge - 80.0, y_edge) if dir_y < 0 else (y_edge, y_edge + 80.0)
        box = (rx - 30.0, rx + 30.0, y0, y1, bw_z0, bw_z1)
        if not any(aabb_overlap_mm(box, ob) > 0.0 for ob in obstacle_boxes):
            taps.append({
                "tag": f"TAP-BW1-{rk['tag']}",
                "object_type": "PowerDrop_Tap",
                "service": "BW-1",
                "target": rk["tag"],
                "aabb": box,
            })
    for pdu in pdus:
        py = pdu["y0"] + pdu["d"] / 2.0
        x_edge = 22300.0 + BW1_WIDTH_MM / 2.0
        box = (x_edge, x_edge + 80.0, py - 30.0, py + 30.0, bw_z0, bw_z1)
        if not any(aabb_overlap_mm(box, ob) > 0.0 for ob in obstacle_boxes):
            taps.append({
                "tag": f"TERM-BW1-{pdu['tag']}",
                "object_type": "PowerTermination_Tap",
                "service": "BW-1",
                "target": pdu["tag"],
                "aabb": box,
            })

    # CHW-1 terminations (one per CRAH — 12 in-row + 4 perimeter = 16 total)
    chw_z0, chw_z1 = CHW1_Z_CENTER_MM - 25.0, CHW1_Z_CENTER_MM + 25.0
    chw_r = CHW1_INSULATION_OD_MM / 2.0
    for crah in all_crahs:
        cx = crah["x0"] + crah["w"] / 2.0
        cy = crah["y0"] + crah["d"] / 2.0
        if crah["placement"] == "PERIMETER" or crah["row"] == "A":
            hy = 1400.0
        elif crah["row"] in ("B", "C"):
            hy = 7550.0
        else:
            hy = 12470.0
        dir_y = -1.0 if cy < hy else 1.0
        y_edge = hy + dir_y * chw_r
        y0, y1 = (y_edge - 80.0, y_edge) if dir_y < 0 else (y_edge, y_edge + 80.0)
        box = (cx - 25.0, cx + 25.0, y0, y1, chw_z0, chw_z1)
        if not any(aabb_overlap_mm(box, ob) > 0.0 for ob in obstacle_boxes):
            taps.append({
                "tag": f"TERM-CHW1-{crah['tag']}",
                "object_type": "CHWTermination_Tap",
                "service": "CHW-1",
                "target": crah["tag"],
                "aabb": box,
            })
    return taps


# ---------------------------------------------------------------------------
# 4. IFC4 MODEL BUILDER
# ---------------------------------------------------------------------------

def create_extruded_box(
    model: ifcopenshell.file,
    context: ifcopenshell.entity_instance,
    x_dim: float,
    y_dim: float,
    z_dim: float,
    style: Optional[ifcopenshell.entity_instance] = None,
) -> ifcopenshell.entity_instance:
    """Create Body representation with 2D IfcRectangleProfileDef centered at local (0,0), extruded +Z."""
    profile = model.create_entity(
        "IfcRectangleProfileDef",
        ProfileType="AREA",
        XDim=float(x_dim),
        YDim=float(y_dim),
    )
    solid = model.create_entity(
        "IfcExtrudedAreaSolid",
        SweptArea=profile,
        Position=model.create_entity(
            "IfcAxis2Placement3D",
            Location=model.create_entity("IfcCartesianPoint", Coordinates=(0.0, 0.0, 0.0)),
        ),
        ExtrudedDirection=model.create_entity("IfcDirection", DirectionRatios=(0.0, 0.0, 1.0)),
        Depth=float(z_dim),
    )
    if style is not None:
        ifcopenshell.api.style.assign_item_style(model, item=solid, style=style) if hasattr(ifcopenshell.api.style, "assign_item_style") else model.create_entity("IfcStyledItem", Item=solid, Styles=[style])
    rep = model.create_entity(
        "IfcShapeRepresentation",
        ContextOfItems=context,
        RepresentationIdentifier="Body",
        RepresentationType="SweptSolid",
        Items=[solid],
    )
    return model.create_entity("IfcProductDefinitionShape", Representations=[rep])


def create_extruded_circle(
    model: ifcopenshell.file,
    context: ifcopenshell.entity_instance,
    radius: float,
    length: float,
    style: Optional[ifcopenshell.entity_instance] = None,
) -> ifcopenshell.entity_instance:
    """Create Body representation with 2D IfcCircleProfileDef centered at local (0,0), extruded +Z."""
    profile = model.create_entity(
        "IfcCircleProfileDef",
        ProfileType="AREA",
        Radius=float(radius),
    )
    solid = model.create_entity(
        "IfcExtrudedAreaSolid",
        SweptArea=profile,
        Position=model.create_entity(
            "IfcAxis2Placement3D",
            Location=model.create_entity("IfcCartesianPoint", Coordinates=(0.0, 0.0, 0.0)),
        ),
        ExtrudedDirection=model.create_entity("IfcDirection", DirectionRatios=(0.0, 0.0, 1.0)),
        Depth=float(length),
    )
    if style is not None:
        model.create_entity("IfcStyledItem", Item=solid, Styles=[style])
    rep = model.create_entity(
        "IfcShapeRepresentation",
        ContextOfItems=context,
        RepresentationIdentifier="Body",
        RepresentationType="SweptSolid",
        Items=[solid],
    )
    return model.create_entity("IfcProductDefinitionShape", Representations=[rep])


def create_extruded_polygon(
    model: ifcopenshell.file,
    context: ifcopenshell.entity_instance,
    pts_2d: Sequence[Tuple[float, float]],
    depth: float,
    style: Optional[ifcopenshell.entity_instance] = None,
) -> ifcopenshell.entity_instance:
    """Create Body representation from strictly 2D polygon points, closed polyline, extruded +Z."""
    ifc_pts = [model.create_entity("IfcCartesianPoint", Coordinates=(float(x), float(y))) for x, y in pts_2d]
    ifc_pts.append(ifc_pts[0])
    polyline = model.create_entity("IfcPolyline", Points=ifc_pts)
    profile = model.create_entity(
        "IfcArbitraryClosedProfileDef",
        ProfileType="AREA",
        OuterCurve=polyline,
    )
    solid = model.create_entity(
        "IfcExtrudedAreaSolid",
        SweptArea=profile,
        Position=model.create_entity(
            "IfcAxis2Placement3D",
            Location=model.create_entity("IfcCartesianPoint", Coordinates=(0.0, 0.0, 0.0)),
        ),
        ExtrudedDirection=model.create_entity("IfcDirection", DirectionRatios=(0.0, 0.0, 1.0)),
        Depth=float(depth),
    )
    if style is not None:
        model.create_entity("IfcStyledItem", Item=solid, Styles=[style])
    rep = model.create_entity(
        "IfcShapeRepresentation",
        ContextOfItems=context,
        RepresentationIdentifier="Body",
        RepresentationType="SweptSolid",
        Items=[solid],
    )
    return model.create_entity("IfcProductDefinitionShape", Representations=[rep])


def make_style(
    model: ifcopenshell.file,
    name: str,
    rgb: Tuple[float, float, float],
    transparency: float = 0.0,
) -> ifcopenshell.entity_instance:
    colour = model.create_entity("IfcColourRgb", Name=name, Red=rgb[0], Green=rgb[1], Blue=rgb[2])
    rendering = model.create_entity(
        "IfcSurfaceStyleShading",
        SurfaceColour=colour,
        Transparency=float(transparency),
    )
    return model.create_entity("IfcSurfaceStyle", Name=name, Side="BOTH", Styles=[rendering])


def add_pset(
    model: ifcopenshell.file,
    product: ifcopenshell.entity_instance,
    name: str,
    props: Dict[str, object],
) -> None:
    pset = ifcopenshell.api.pset.add_pset(model, product=product, name=name)
    ifcopenshell.api.pset.edit_pset(model, pset=pset, properties=props)


def build_model(out_path: str) -> Dict[str, object]:
    racks, in_row_crahs = build_equipment_data()
    all_crahs = list(PERIMETER_CRAHS) + in_row_crahs
    for pc in PERIMETER_CRAHS:
        pc.setdefault("row", "PERIMETER")
        pc.setdefault("placement", "PERIMETER")
        pc.setdefault("kw", 100.0)
        pc.setdefault("airflow_m3h", 20000.0)
        pc.setdefault("service", "CHILLED WATER, DN100")
    sprinklers = build_sprinklers()

    # Precompute segment AABBs & diagnostics
    ct1_aabbs = [(t, segment_aabb(p0, p1, CT1_WIDTH_MM, CT1_HEIGHT_MM, False)) for t, p0, p1 in CT1_SEGMENTS]
    bw1_aabbs = [(t, segment_aabb(p0, p1, BW1_WIDTH_MM, BW1_HEIGHT_MM, False)) for t, p0, p1 in BW1_SEGMENTS]
    chw1_aabbs = [(t, segment_aabb(p0, p1, CHW1_INSULATION_OD_MM, CHW1_INSULATION_OD_MM, True)) for t, p0, p1 in CHW1_SEGMENTS]

    # Minimum tray-busway separation on any axis (for Diagnostic #1)
    min_ct_bw_sep = float("inf")
    ct_bw_pair_detail = ""
    for ct_tag, ca in ct1_aabbs:
        for bw_tag, ba in bw1_aabbs:
            gx, gy, gz = axis_gaps(ca, ba)
            best_axis = max(gx, gy, gz)
            if best_axis < min_ct_bw_sep:
                min_ct_bw_sep = best_axis
                ct_bw_pair_detail = f"{ct_tag} vs {bw_tag} (dx={gx:.1f}, dy={gy:.1f}, dz={gz:.1f})"

    # Supports (respecting E-101 1500 mm max busway support limit!)
    all_service_boxes = [b for _, b in ct1_aabbs] + [b for _, b in bw1_aabbs] + [b for _, b in chw1_aabbs]
    bw1_supports, bw1_max_span = generate_supports(
        BW1_SEGMENTS, "SUP-BW1", "BuswaySupport",
        BW1_WIDTH_MM, 60.0, STRUCT_SLAB_TOP_Z_MM, BW1_Z_CENTER_MM - BW1_HEIGHT_MM / 2.0,
        1400.0, [b for _, b in ct1_aabbs] + [b for _, b in chw1_aabbs],
    )
    ct1_supports, ct1_max_span = generate_supports(
        CT1_SEGMENTS, "SUP-CT1", "CableTraySupport",
        CT1_WIDTH_MM, 60.0, STRUCT_SLAB_TOP_Z_MM, CT1_Z_CENTER_MM - CT1_HEIGHT_MM / 2.0,
        1500.0, [b for _, b in bw1_aabbs] + [b for _, b in chw1_aabbs] + [s["aabb"] for s in bw1_supports],
    )
    chw1_supports, chw1_max_span = generate_supports(
        CHW1_SEGMENTS, "SUP-CHW1", "PipeSupport",
        100.0, 60.0, STRUCT_SLAB_TOP_Z_MM, CHW1_Z_CENTER_MM - CHW1_INSULATION_OD_MM / 2.0,
        1500.0, [b for _, b in ct1_aabbs] + [b for _, b in bw1_aabbs] + [s["aabb"] for s in bw1_supports] + [s["aabb"] for s in ct1_supports],
    )

    # Taps / terminations (strictly inside under-floor plenum, non-clashing!)
    tap_avoid_boxes = (
        all_service_boxes
        + [s["aabb"] for s in bw1_supports]
        + [s["aabb"] for s in ct1_supports]
        + [s["aabb"] for s in chw1_supports]
    )
    taps = generate_taps(racks, all_crahs, PDU_SPECS, tap_avoid_boxes)

    # Create IFC4 file with millimetre project units
    model = ifcopenshell.api.project.create_file(version="IFC4")
    project = ifcopenshell.api.root.create_entity(
        model, ifc_class="IfcProject", name="Meridian Data Center",
    )
    project.Description = "Phase 1 — Data Hall 1 Coordinated MEP Model (hall_seed005_d100)"
    ifcopenshell.api.unit.assign_unit(model, length={"is_metric": True, "raw": "MILLIMETRES"})

    model_ctx = ifcopenshell.api.context.add_context(model, context_type="Model")
    body_ctx = ifcopenshell.api.context.add_context(
        model,
        context_type="Model",
        context_identifier="Body",
        target_view="MODEL_VIEW",
        parent=model_ctx,
    )

    # Spatial hierarchy: Project -> Site -> Building -> BuildingStorey (+ Space)
    site = ifcopenshell.api.root.create_entity(model, ifc_class="IfcSite", name="MDC Site")
    building = ifcopenshell.api.root.create_entity(model, ifc_class="IfcBuilding", name="Phase 1")
    storey = ifcopenshell.api.root.create_entity(model, ifc_class="IfcBuildingStorey", name="Data Hall 1")
    storey.Elevation = 0.0
    space = ifcopenshell.api.root.create_entity(model, ifc_class="IfcSpace", name="Hall 1")
    space.LongName = "Data Hall 1 Equipment Room"

    ifcopenshell.api.aggregate.assign_object(model, products=[site], relating_object=project)
    ifcopenshell.api.aggregate.assign_object(model, products=[building], relating_object=site)
    ifcopenshell.api.aggregate.assign_object(model, products=[storey], relating_object=building)
    ifcopenshell.api.aggregate.assign_object(model, products=[space], relating_object=storey)

    # Styles (subtle architectural & discipline colors)
    st_slab = make_style(model, "ConcreteSlab", (0.62, 0.64, 0.67))
    st_floor = make_style(model, "AccessFloor", (0.86, 0.88, 0.90))
    st_wall = make_style(model, "PerimeterWall", (0.80, 0.80, 0.82), transparency=0.45)
    st_col = make_style(model, "StructuralColumn", (0.36, 0.39, 0.44))
    st_rack_std = make_style(model, "ServerCabinet", (0.76, 0.81, 0.88))
    st_rack_net = make_style(model, "DistributorCabinet", (0.42, 0.50, 0.62))
    st_crah = make_style(model, "CRAH", (0.18, 0.52, 0.40))
    st_pdu = make_style(model, "PDU", (0.68, 0.44, 0.22))
    st_cac_roof = make_style(model, "ContainmentRoof", (0.58, 0.40, 0.82), transparency=0.45)
    st_cac_door = make_style(model, "ContainmentDoor", (0.48, 0.30, 0.72), transparency=0.35)
    st_spk = make_style(model, "SprinklerHead", (0.80, 0.14, 0.12))
    st_ct1 = make_style(model, "CableTray_CT1", (0.15, 0.42, 0.78))
    st_bw1 = make_style(model, "Busway_BW1", (0.72, 0.16, 0.18))
    st_chw1 = make_style(model, "CHW_CHW1", (0.12, 0.60, 0.72))
    st_sup = make_style(model, "ServiceSupport", (0.45, 0.47, 0.50))
    st_tap = make_style(model, "ServiceTap", (0.85, 0.65, 0.18))

    contained: List[ifcopenshell.entity_instance] = []

    def place_and_collect(el: ifcopenshell.entity_instance, mat: np.ndarray, rep: ifcopenshell.entity_instance) -> None:
        ifcopenshell.api.geometry.edit_object_placement(model, product=el, matrix=mat, is_si=True)
        el.Representation = rep
        contained.append(el)

    # ---- Architectural Shell ----
    # Structural sub-floor slab (-800 .. -600 mm)
    sub_slab = ifcopenshell.api.root.create_entity(
        model, ifc_class="IfcSlab", name="Structural Floor Slab", predefined_type="BASESLAB",
    )
    place_and_collect(
        sub_slab,
        make_placement_matrix(0.0, 0.0, STRUCT_SLAB_TOP_Z_MM - STRUCT_SLAB_THK_MM),
        create_extruded_polygon(model, body_ctx, ROOM_POLYGON_MM, STRUCT_SLAB_THK_MM, st_slab),
    )

    # Access floor panel (35 mm panel, top at FF = 0.0, underside at -35.0; pedestals excluded per A-301 Note 6)
    access_floor = ifcopenshell.api.root.create_entity(
        model, ifc_class="IfcSlab", name="Access Floor", predefined_type="FLOOR",
    )
    access_floor.ObjectType = "AccessFloor"
    place_and_collect(
        access_floor,
        make_placement_matrix(0.0, 0.0, ACCESS_FLOOR_UNDERSIDE_Z_MM),
        create_extruded_polygon(model, body_ctx, ROOM_POLYGON_MM, ACCESS_FLOOR_THK_MM, st_floor),
    )
    add_pset(model, access_floor, "Pset_DCM_AccessFloor", {
        "PanelThickness_mm": ACCESS_FLOOR_THK_MM,
        "TopElevation_mm": FF_Z_MM,
        "UndersideElevation_mm": ACCESS_FLOOR_UNDERSIDE_Z_MM,
        "TilePitch_mm": TILE_PITCH_MM,
        "UnderPanelClear_mm": UNDERFLOOR_PANEL_CLEAR_MM,
        "PlenumTopZone_mm": UNDERFLOOR_MAX_TOP_Z_MM,
        "PlenumBottomZone_mm": STRUCT_SLAB_TOP_Z_MM,
    })

    # Ceiling slab soffit (+3050 .. +3250 mm)
    ceil_slab = ifcopenshell.api.root.create_entity(
        model, ifc_class="IfcSlab", name="Ceiling Slab", predefined_type="ROOF",
    )
    place_and_collect(
        ceil_slab,
        make_placement_matrix(0.0, 0.0, SOFFIT_Z_MM),
        create_extruded_polygon(model, body_ctx, ROOM_POLYGON_MM, CEILING_SLAB_THK_MM, st_slab),
    )

    # Perimeter walls placed strictly OUTSIDE room interior boundary with 5 mm clearance
    # from fixed west-wall service entries (x=0) and south-wall perimeter CRAHs (y=0..900)
    # so zero-gap face contact against architectural walls is avoided.
    wall_gap = 5.0
    wall_h = SOFFIT_Z_MM - STRUCT_SLAB_TOP_Z_MM
    wall_defs = [
        ("WALL-S", 13500.0, -WALL_THK_MM / 2.0 - wall_gap, 27000.0 + 2.0 * (WALL_THK_MM + wall_gap), WALL_THK_MM),
        ("WALL-E1", 27000.0 + WALL_THK_MM / 2.0 + wall_gap, 7800.0, WALL_THK_MM, 15600.0),
        ("WALL-N2", 23000.0 + wall_gap, 15600.0 + WALL_THK_MM / 2.0 + wall_gap, 8400.0, WALL_THK_MM),
        ("WALL-E2", 18600.0 + WALL_THK_MM / 2.0 + wall_gap, 19800.0, WALL_THK_MM, 8400.0),
        ("WALL-N1", 9300.0, 24000.0 + WALL_THK_MM / 2.0 + wall_gap, 18600.0 + 2.0 * (WALL_THK_MM + wall_gap), WALL_THK_MM),
        ("WALL-W", -WALL_THK_MM / 2.0 - wall_gap, 12000.0, WALL_THK_MM, 24000.0),
    ]
    for wname, wx, wy, sx, sy in wall_defs:
        wall = ifcopenshell.api.root.create_entity(
            model, ifc_class="IfcWall", name=wname, predefined_type="STANDARD",
        )
        place_and_collect(
            wall,
            make_placement_matrix(wx, wy, STRUCT_SLAB_TOP_Z_MM),
            create_extruded_box(model, body_ctx, sx, sy, wall_h, st_wall),
        )

    # ---- Structural Columns (8 columns, FF 0..3050 mm) ----
    for cname, ctag, cx, cy in COLUMNS:
        col = ifcopenshell.api.root.create_entity(
            model, ifc_class="IfcColumn", name=cname, predefined_type="COLUMN",
        )
        col.Tag = ctag
        place_and_collect(
            col,
            make_placement_matrix(cx, cy, FF_Z_MM),
            create_extruded_box(model, body_ctx, COLUMN_SIZE_MM, COLUMN_SIZE_MM, SOFFIT_Z_MM, st_col),
        )
        add_pset(model, col, "Pset_DCM_Column", {
            "GridRef": ctag,
            "Width_mm": COLUMN_SIZE_MM,
            "Depth_mm": COLUMN_SIZE_MM,
            "BaseElevation_mm": FF_Z_MM,
            "TopElevation_mm": SOFFIT_Z_MM,
        })

    # ---- Cabinets / Racks (94 total: IfcFurniture/USERDEFINED/"Rack") ----
    for rk in racks:
        el = ifcopenshell.api.root.create_entity(
            model, ifc_class="IfcFurniture", name=rk["tag"], predefined_type="USERDEFINED",
        )
        el.ObjectType = "Rack"
        el.Tag = rk["tag"]
        cx = rk["x0"] + rk["w"] / 2.0
        cy = rk["y0"] + rk["d"] / 2.0
        # Local front = +Y (NORTH): rz = 0 for NORTH, rz = pi for SOUTH (about footprint centre)
        rz = 0.0 if rk["facing"] == "NORTH" else math.pi
        st = st_rack_net if rk["type"] in ("N1", "N2") else st_rack_std
        place_and_collect(
            el,
            make_placement_matrix(cx, cy, FF_Z_MM, rz),
            create_extruded_box(model, body_ctx, rk["w"], rk["d"], rk["h"], st),
        )
        add_pset(model, el, "Pset_DCM_Rack", {
            "Row": rk["row"],
            "BayType": rk["type"],
            "TileAddress": rk["tile"],
            "RackUnits": rk["ru"],
            "Width_mm": rk["w"],
            "Depth_mm": rk["d"],
            "Height_mm": rk["h"],
            "Power_kW": rk["kw"],
            "MaxLoad_kg": rk["load_kg"],
            "FrontFaces": rk["facing"],
        })

    # ---- CRAH Units (4 perimeter + 12 in-row = 16 total) ----
    for cr in all_crahs:
        el = ifcopenshell.api.root.create_entity(
            model, ifc_class="IfcUnitaryEquipment", name=cr["tag"], predefined_type="AIRCONDITIONINGUNIT",
        )
        el.ObjectType = "CRAH"
        el.Tag = cr["tag"]
        cx = cr["x0"] + cr["w"] / 2.0
        cy = cr["y0"] + cr["d"] / 2.0
        rz = 0.0 if cr["facing"] == "NORTH" else math.pi
        place_and_collect(
            el,
            make_placement_matrix(cx, cy, FF_Z_MM, rz),
            create_extruded_box(model, body_ctx, cr["w"], cr["d"], cr["h"], st_crah),
        )
        add_pset(model, el, "Pset_DCM_CRAH", {
            "Placement": cr["placement"],
            "Row": cr["row"],
            "TileAddress": cr["tile"],
            "Capacity_kW": float(cr["kw"]),
            "Airflow_m3h": float(cr["airflow_m3h"]),
            "FrontFaces": cr["facing"],
            "Service": cr["service"],
            "Width_mm": cr["w"],
            "Depth_mm": cr["d"],
            "Height_mm": cr["h"],
        })

    # ---- PDUs (4 total) + Diagnostic #1 CHW clearances ----
    pdu_diag: Dict[str, Dict[str, object]] = {}
    for pdu in PDU_SPECS:
        el = ifcopenshell.api.root.create_entity(
            model, ifc_class="IfcElectricDistributionBoard", name=pdu["tag"], predefined_type="DISTRIBUTIONBOARD",
        )
        el.ObjectType = "PDU"
        el.Tag = pdu["tag"]
        cx = pdu["x0"] + pdu["w"] / 2.0
        cy = pdu["y0"] + pdu["d"] / 2.0
        rz = 0.0 if pdu["facing"] == "NORTH" else math.pi
        place_and_collect(
            el,
            make_placement_matrix(cx, cy, FF_Z_MM, rz),
            create_extruded_box(model, body_ctx, pdu["w"], pdu["d"], pdu["h"], st_pdu),
        )
        p_box = (pdu["x0"], pdu["x0"] + pdu["w"], pdu["y0"], pdu["y0"] + pdu["d"], FF_Z_MM, pdu["h"])
        ded_box = (pdu["x0"], pdu["x0"] + pdu["w"], pdu["y0"], pdu["y0"] + pdu["d"], pdu["h"], pdu["h"] + 1800.0)
        chw_in_ded = any(aabb_overlap_mm(ded_box, b) > 0.0 for _, b in chw1_aabbs)
        # Signed vertical clearance from top of PDU (1959) to nearest CHW pipe bottom / top
        min_horiz_d = float("inf")
        nearest_chw_tag = ""
        for ctag, cb in chw1_aabbs:
            gx, gy, _ = axis_gaps(p_box, cb)
            hd = math.sqrt(max(0.0, gx) ** 2 + max(0.0, gy) ** 2)
            if hd < min_horiz_d:
                min_horiz_d = hd
                nearest_chw_tag = ctag
        chw_top = CHW1_Z_CENTER_MM + CHW1_INSULATION_OD_MM / 2.0
        vert_gap_below = pdu["h"] - chw_top  # CHW is below PDU base (0), so clear below top by 2370.7 mm
        pdu_diag[pdu["tag"]] = {
            "chw_in_dedicated_space_above": chw_in_ded,
            "nearest_chw_segment": nearest_chw_tag,
            "min_horizontal_dist_to_chw_mm": round(min_horiz_d, 1),
            "vertical_clearance_pdu_top_to_chw_top_mm": round(vert_gap_below, 1),
            "chw_elevation_relation": "BELOW_FLOOR",
        }
        add_pset(model, el, "Pset_DCM_PDU", {
            "ServesRow": pdu["serves_row"],
            "TileAddress": pdu["tile"],
            "Rating_kVA": 225.0,
            "FrontFaces": pdu["facing"],
            "WorkingSpace_mm": 900.0,
            "DedicatedSpaceAbove_mm": 1800.0,
            "CHWInDedicatedSpaceAbove": chw_in_ded,
            "CHWClearanceToPDUTop_mm": round(vert_gap_below, 1),
            "CHWMinHorizontalDistance_mm": round(min_horiz_d, 1),
            "CHWElevationRelation": "BELOW_FLOOR",
        })

    # ---- Cold-Aisle Containment CAC-BC (4 roof panels + 4 end doors) ----
    for rname, x0, x1 in CAC_ROOF_PANELS:
        el = ifcopenshell.api.root.create_entity(
            model, ifc_class="IfcCovering", name=rname, predefined_type="CEILING",
        )
        el.ObjectType = "ContainmentRoof"
        el.Tag = rname
        place_and_collect(
            el,
            make_placement_matrix((x0 + x1) / 2.0, (CAC_ROOF_Y0 + CAC_ROOF_Y1) / 2.0, CAC_ROOF_Z0),
            create_extruded_box(model, body_ctx, x1 - x0, CAC_ROOF_Y1 - CAC_ROOF_Y0, CAC_ROOF_Z1 - CAC_ROOF_Z0, st_cac_roof),
        )
        add_pset(model, el, "Pset_DCM_Containment", {
            "ContainmentTag": "CAC-BC",
            "ContainsRows": "B/C",
            "Component": "ROOF_PANEL",
            "RoofWidth_mm": CAC_ROOF_Y1 - CAC_ROOF_Y0,
            "RoofThickness_mm": CAC_ROOF_Z1 - CAC_ROOF_Z0,
            "RoofUnderside_mm": CAC_ROOF_Z0,
        })

    for dname, x0, x1 in CAC_END_DOORS:
        el = ifcopenshell.api.root.create_entity(
            model, ifc_class="IfcDoor", name=dname, predefined_type="DOOR",
        )
        el.ObjectType = "ContainmentDoor"
        el.Tag = dname
        el.OverallHeight = CAC_DOOR_Z1 - CAC_DOOR_Z0
        el.OverallWidth = CAC_DOOR_Y1 - CAC_DOOR_Y0
        place_and_collect(
            el,
            make_placement_matrix((x0 + x1) / 2.0, (CAC_DOOR_Y0 + CAC_DOOR_Y1) / 2.0, CAC_DOOR_Z0),
            create_extruded_box(model, body_ctx, x1 - x0, CAC_DOOR_Y1 - CAC_DOOR_Y0, CAC_DOOR_Z1 - CAC_DOOR_Z0, st_cac_door),
        )
        add_pset(model, el, "Pset_DCM_Containment", {
            "ContainmentTag": "CAC-BC",
            "ContainsRows": "B/C",
            "Component": "END_DOOR",
            "DoorThickness_mm": CAC_DOOR_THK,
            "DoorHeight_mm": CAC_DOOR_Z1 - CAC_DOOR_Z0,
            "DoorWidth_mm": CAC_DOOR_Y1 - CAC_DOOR_Y0,
        })

    # ---- Sprinkler Heads (104 total) + Diagnostic #1 Achieved Clearances ----
    def check_under_head(hx: float, hy: float, boxes: List[Tuple[str, Tuple[float, float, float, float, float, float]]]) -> Optional[float]:
        best: Optional[float] = None
        for _, b in boxes:
            if b[0] <= hx <= b[1] and b[2] <= hy <= b[3]:
                top = b[5]
                if best is None or top > best:
                    best = top
        return best

    sprinkler_under_counts = {"CT-1": 0, "BW-1": 0, "CHW-1": 0}
    for spk in sprinklers:
        el = ifcopenshell.api.root.create_entity(
            model, ifc_class="IfcFireSuppressionTerminal", name=spk["tag"], predefined_type="SPRINKLER",
        )
        el.ObjectType = "SprinklerHead_Ceiling" if spk["head_type"] == "CEILING" else "SprinklerHead_InAisle"
        el.Tag = spk["tag"]
        place_and_collect(
            el,
            make_placement_matrix(spk["x"], spk["y"], spk["z0"]),
            create_extruded_circle(model, body_ctx, SPRINKLER_RADIUS_MM, spk["z1"] - spk["z0"], st_spk),
        )
        ct_top = check_under_head(spk["x"], spk["y"], ct1_aabbs)
        bw_top = check_under_head(spk["x"], spk["y"], bw1_aabbs)
        chw_top = check_under_head(spk["x"], spk["y"], chw1_aabbs)
        if ct_top is not None:
            sprinkler_under_counts["CT-1"] += 1
        if bw_top is not None:
            sprinkler_under_counts["BW-1"] += 1
        if chw_top is not None:
            sprinkler_under_counts["CHW-1"] += 1
        dz = spk["deflector_z"]
        props: Dict[str, object] = {
            "HeadType": spk["head_type"],
            "DeflectorElevation_mm": round(dz, 1),
            "StandoffClear_mm": SPRINKLER_STANDOFF_MM,
            "ObstructionZone_mm": SPRINKLER_OBSTRUCTION_ZONE_MM,
            "Relocated": bool(spk["relocated"]),
            "TrayPassesUnder": ct_top is not None,
            "BuswayPassesUnder": bw_top is not None,
            "CHWPassesUnder": chw_top is not None,
            "ClearanceToTray_mm": round(dz - ct_top, 1) if ct_top is not None else -1.0,
            "ClearanceToBusway_mm": round(dz - bw_top, 1) if bw_top is not None else -1.0,
            "ClearanceToCHW_mm": round(dz - chw_top, 1) if chw_top is not None else -1.0,
            "BandClearanceToTray_mm": round(dz - (CT1_Z_CENTER_MM + CT1_HEIGHT_MM / 2.0), 1),
            "BandClearanceToBusway_mm": round(dz - (BW1_Z_CENTER_MM + BW1_HEIGHT_MM / 2.0), 1),
            "BandClearanceToCHW_mm": round(dz - (CHW1_Z_CENTER_MM + CHW1_INSULATION_OD_MM / 2.0), 1),
        }
        add_pset(model, el, "Pset_DCM_Sprinkler", props)

    # ---- MEP Systems & Straight Axis-Aligned Segments ----
    sys_ct1 = ifcopenshell.api.group.add_group(model, name="SYS-CT1")
    sys_ct1.Description = "Telecom Cable Tray CT-1 (683 x 127 mm ladder, under-floor Tier 1)"
    sys_bw1 = ifcopenshell.api.group.add_group(model, name="SYS-BW1")
    sys_bw1.Description = "Power Busway BW-1 (128 x 147 mm, under-floor Tier 2)"
    sys_chw1 = ifcopenshell.api.group.add_group(model, name="SYS-CHW1")
    sys_chw1.Description = "Chilled-Water DN100 Pipe CHW-1 (168.3 mm insulated OD, under-floor Tier 3)"

    ct1_els: List[ifcopenshell.entity_instance] = []
    ct1_total = 0.0
    for tag, p0, p1 in CT1_SEGMENTS:
        mat, length = make_segment_matrix(p0, p1)
        ct1_total += length
        el = ifcopenshell.api.root.create_entity(
            model, ifc_class="IfcCableCarrierSegment", name=tag, predefined_type="CABLELADDERSEGMENT",
        )
        el.ObjectType = "CableTray_CT1"
        el.Tag = tag
        place_and_collect(el, mat, create_extruded_box(model, body_ctx, CT1_WIDTH_MM, CT1_HEIGHT_MM, length, st_ct1))
        add_pset(model, el, "Pset_DCM_CableTray", {
            "Service": "TELECOM",
            "SystemTag": "CT-1",
            "Width_mm": CT1_WIDTH_MM,
            "Height_mm": CT1_HEIGHT_MM,
            "Length_mm": round(length, 1),
            "Zone": "UNDER_FLOOR",
            "Tier": 1,
            "CenterElevation_mm": CT1_Z_CENTER_MM,
            "BottomElevation_mm": CT1_Z_CENTER_MM - CT1_HEIGHT_MM / 2.0,
            "TopElevation_mm": CT1_Z_CENTER_MM + CT1_HEIGHT_MM / 2.0,
            "MinSeparationToBusway_mm": round(min_ct_bw_sep, 1),
        })
        ct1_els.append(el)

    bw1_els: List[ifcopenshell.entity_instance] = []
    bw1_total = 0.0
    for tag, p0, p1 in BW1_SEGMENTS:
        mat, length = make_segment_matrix(p0, p1)
        bw1_total += length
        el = ifcopenshell.api.root.create_entity(
            model, ifc_class="IfcCableSegment", name=tag, predefined_type="BUSBARSEGMENT",
        )
        el.ObjectType = "Busway_BW1"
        el.Tag = tag
        place_and_collect(el, mat, create_extruded_box(model, body_ctx, BW1_WIDTH_MM, BW1_HEIGHT_MM, length, st_bw1))
        add_pset(model, el, "Pset_DCM_Busway", {
            "Service": "POWER",
            "SystemTag": "BW-1",
            "Width_mm": BW1_WIDTH_MM,
            "Height_mm": BW1_HEIGHT_MM,
            "Length_mm": round(length, 1),
            "Zone": "UNDER_FLOOR",
            "Tier": 2,
            "CenterElevation_mm": BW1_Z_CENTER_MM,
            "BottomElevation_mm": BW1_Z_CENTER_MM - BW1_HEIGHT_MM / 2.0,
            "TopElevation_mm": BW1_Z_CENTER_MM + BW1_HEIGHT_MM / 2.0,
            "SupportMaxSpacing_mm": 1500.0,
            "AchievedMaxSupportSpan_mm": round(bw1_max_span, 1),
            "MinSeparationToTray_mm": round(min_ct_bw_sep, 1),
        })
        bw1_els.append(el)

    chw1_els: List[ifcopenshell.entity_instance] = []
    chw1_total = 0.0
    for tag, p0, p1 in CHW1_SEGMENTS:
        mat, length = make_segment_matrix(p0, p1)
        chw1_total += length
        el = ifcopenshell.api.root.create_entity(
            model, ifc_class="IfcPipeSegment", name=tag, predefined_type="RIGIDSEGMENT",
        )
        el.ObjectType = "CHW_Pipe_DN100"
        el.Tag = tag
        place_and_collect(
            el, mat, create_extruded_circle(model, body_ctx, CHW1_INSULATION_OD_MM / 2.0, length, st_chw1),
        )
        add_pset(model, el, "Pset_DCM_Pipe", {
            "Service": "CHILLED_WATER",
            "SystemTag": "CHW-1",
            "NominalDiameter": "DN100",
            "BareOD_mm": CHW1_BARE_OD_MM,
            "InsulationThickness_mm": CHW1_INSULATION_THK_MM,
            "InsulatedOD_mm": CHW1_INSULATION_OD_MM,
            "Length_mm": round(length, 1),
            "Zone": "UNDER_FLOOR",
            "Tier": 3,
            "CenterElevation_mm": CHW1_Z_CENTER_MM,
            "BottomElevation_mm": round(CHW1_Z_CENTER_MM - CHW1_INSULATION_OD_MM / 2.0, 2),
            "TopElevation_mm": round(CHW1_Z_CENTER_MM + CHW1_INSULATION_OD_MM / 2.0, 2),
        })
        chw1_els.append(el)

    ifcopenshell.api.group.assign_group(model, products=ct1_els, group=sys_ct1)
    ifcopenshell.api.group.assign_group(model, products=bw1_els, group=sys_bw1)
    ifcopenshell.api.group.assign_group(model, products=chw1_els, group=sys_chw1)

    # ---- Diagnostic #4: Supports / Hangers ----
    for sp in bw1_supports + ct1_supports + chw1_supports:
        el = ifcopenshell.api.root.create_entity(
            model, ifc_class="IfcBuildingElementProxy", name=sp["tag"], predefined_type="ELEMENT",
        )
        el.ObjectType = sp["object_type"]
        el.Tag = sp["tag"]
        place_and_collect(
            el,
            make_placement_matrix(sp["x"], sp["y"], sp["z0"]),
            create_extruded_box(model, body_ctx, sp["sx"], sp["sy"], sp["z1"] - sp["z0"], st_sup),
        )
        add_pset(model, el, "Pset_DCM_Support", {
            "ServiceSegment": sp["service_seg"],
            "BaseElevation_mm": sp["z0"],
            "TopElevation_mm": sp["z1"],
            "Height_mm": round(sp["z1"] - sp["z0"], 1),
        })

    # ---- Diagnostic #5: Drops / Taps / Terminations ----
    for tp in taps:
        b = tp["aabb"]
        el = ifcopenshell.api.root.create_entity(
            model, ifc_class="IfcBuildingElementProxy", name=tp["tag"], predefined_type="ELEMENT",
        )
        el.ObjectType = tp["object_type"]
        el.Tag = tp["tag"]
        place_and_collect(
            el,
            make_placement_matrix((b[0] + b[1]) / 2.0, (b[2] + b[3]) / 2.0, b[4]),
            create_extruded_box(model, body_ctx, b[1] - b[0], b[3] - b[2], b[5] - b[4], st_tap),
        )
        add_pset(model, el, "Pset_DCM_Tap", {
            "Service": tp["service"],
            "TargetEquipment": tp["target"],
            "Zone": "UNDER_FLOOR",
        })

    # Summary diagnostic Pset on BuildingStorey (Diagnostics #1, #2, #3, #4, #5)
    add_pset(model, storey, "Pset_DCM_CoordinationSummary", {
        "HallId": "hall_seed005_d100",
        "OverheadZoneAvailable": False,
        "OverheadConflictNote": "Deflector 3024.6 - 460 standoff = 2564.6 < 2600 min clear height; all services routed in under-floor plenum [-600, -55].",
        "CT1_LengthTotal_mm": round(ct1_total, 1),
        "CT1_LengthUnderFloor_mm": round(ct1_total, 1),
        "CT1_LengthOverhead_mm": 0.0,
        "CT1_LengthInClearBand_mm": 0.0,
        "BW1_LengthTotal_mm": round(bw1_total, 1),
        "BW1_LengthUnderFloor_mm": round(bw1_total, 1),
        "BW1_LengthOverhead_mm": 0.0,
        "BW1_LengthInClearBand_mm": 0.0,
        "CHW1_LengthTotal_mm": round(chw1_total, 1),
        "CHW1_LengthUnderFloor_mm": round(chw1_total, 1),
        "CHW1_LengthOverhead_mm": 0.0,
        "CHW1_LengthInClearBand_mm": 0.0,
        "TotalRouteLength_mm": round(ct1_total + bw1_total + chw1_total, 1),
        "MinTrayBuswaySeparation_mm": round(min_ct_bw_sep, 1),
        "MinTrayBuswayPair": ct_bw_pair_detail,
        "BuswaySupportCount": len(bw1_supports),
        "BuswayMaxUnsupportedSpan_mm": round(bw1_max_span, 1),
        "CableTraySupportCount": len(ct1_supports),
        "PipeSupportCount": len(chw1_supports),
        "TapTerminationCount": len(taps),
    })

    # Assign all elements to Data Hall 1 storey
    ifcopenshell.api.spatial.assign_container(model, products=contained, relating_structure=storey)

    # Write IFC4 output
    out_dir = os.path.dirname(os.path.abspath(out_path))
    os.makedirs(out_dir, exist_ok=True)
    model.write(out_path)

    # Build Diagnostic #6 reconciliation log
    reconciliation = {
        "hall_id": "hall_seed005_d100",
        "ifc_path": os.path.abspath(out_path),
        "routing_summary": {
            "underfloor_pathway_zone_mm": [STRUCT_SLAB_TOP_Z_MM, UNDERFLOOR_MAX_TOP_Z_MM],
            "ct1": {"underfloor_mm": round(ct1_total, 1), "overhead_mm": 0.0, "tier_z_mm": [CT1_Z_CENTER_MM - CT1_HEIGHT_MM / 2.0, CT1_Z_CENTER_MM + CT1_HEIGHT_MM / 2.0]},
            "bw1": {"underfloor_mm": round(bw1_total, 1), "overhead_mm": 0.0, "tier_z_mm": [BW1_Z_CENTER_MM - BW1_HEIGHT_MM / 2.0, BW1_Z_CENTER_MM + BW1_HEIGHT_MM / 2.0]},
            "chw1": {"underfloor_mm": round(chw1_total, 1), "overhead_mm": 0.0, "tier_z_mm": [round(CHW1_Z_CENTER_MM - CHW1_INSULATION_OD_MM / 2.0, 2), round(CHW1_Z_CENTER_MM + CHW1_INSULATION_OD_MM / 2.0, 2)]},
            "total_centerline_mm": round(ct1_total + bw1_total + chw1_total, 1),
            "min_tray_busway_separation_mm": round(min_ct_bw_sep, 1),
            "min_tray_busway_pair": ct_bw_pair_detail,
            "sprinkler_heads_with_service_under": sprinkler_under_counts,
            "pdu_chw_clearances": pdu_diag,
            "supports": {
                "bw1_count": len(bw1_supports),
                "bw1_max_span_mm": round(bw1_max_span, 1),
                "ct1_count": len(ct1_supports),
                "ct1_max_span_mm": round(ct1_max_span, 1),
                "chw1_count": len(chw1_supports),
                "chw1_max_span_mm": round(chw1_max_span, 1),
            },
            "taps_and_terminations_count": len(taps),
        },
        "notes": [
            {"sheet": "A-101", "note": "Room envelope 27000 x 24000 mm with 8400 x 8400 mm NE notch", "application": "Exact 6-vertex L-polygon slabs and exterior walls built (577.44 m2 interior)."},
            {"sheet": "A-101", "note": "Structural grid 7050 + 7200 + 7200 mm (offset 150 mm from 600 mm tile grid)", "application": "8 structural columns (600 x 600 mm, z=0..3050) at A-1..C-2; C-3 lies in NE notch and is omitted."},
            {"sheet": "A-101", "note": "Access floor tile grid 600 mm, origin at SW corner (AA01)", "application": "All row starts, PDUs, perimeter CRAHs, and tile addresses resolved from 600 mm origin."},
            {"sheet": "A-101", "note": "Row pitches 3000 / 2935 / 2465 / 2935 / 12665 mm", "application": "Row centerlines set at y=3000 (A), 5935 (B), 8400 (C), 11335 (D); cold aisle 1330 mm, hot aisles 1800 mm."},
            {"sheet": "A-101", "note": "Cross-aisle 1200 mm clear, east edge common at x=12600 mm", "application": "All four rows break with east segment starting at x=12600 mm; CA widths step A=1600, B=1400, C=1800, D=1400 mm."},
            {"sheet": "A-101", "note": "PDU fronts flush with front face of served row", "application": "PDU-01 (S y=2400), PDU-02 (N y=6470), PDU-03 (S y=7800), PDU-04 (N y=11870), 1800 mm east of each row end."},
            {"sheet": "A-101", "note": "Perimeter CRAH line 900 mm from south wall; spacing 8400 / 7800 / 8400 mm", "application": "CRAH-01..04 placed at B01, P01, AC01, AQ01 (y=0..900, facing NORTH)."},
            {"sheet": "A-301", "note": "Finished floor +/-0, structural slab -600 mm, 35 mm access floor panel (565 mm plenum)", "application": "Structural slab modeled -800..-600; access floor panel modeled -35..0; pedestals excluded."},
            {"sheet": "A-301", "note": "20 mm clear under floor panel (ANSI/TIA-942-B 8.6.2)", "application": "Under-floor routing ceiling capped at z=-55 mm; CT-1 top placed at -63 mm (28 mm clear below panel)."},
            {"sheet": "A-301", "note": "Ceiling slab soffit +3050 mm; structural columns run FF (0) to soffit (+3050)", "application": "Ceiling slab modeled +3050..+3250; all 8 columns span z=0..3050."},
            {"sheet": "A-301", "note": "Minimum clear height 2600 mm (ANSI/TIA-942)", "application": "Zero services or drops enter the [0, 2600) mm clear-height band."},
            {"sheet": "A-301", "note": "Sprinkler deflector 25.4 mm below soffit (+3024.6 mm); in-aisle deflector +1890 mm (110 mm below roof)", "application": "94 ceiling heads modeled z=3024.6..3050; 10 in-aisle heads modeled z=1890..2000."},
            {"sheet": "A-601", "note": "94 cabinets (44 C1, 44 C2, 2 N1, 4 N2), 42U, 2000 mm H, 8.0 kW, 1363 kg", "application": "Built exactly from west-to-east bay sequences; spare (SP) and column-omission bays (2-600) left empty."},
            {"sheet": "A-601", "note": "16 CRAHs (4 perimeter 1200x900, 12 in-row 600x1070/1200, 2000 mm H)", "application": "All 16 IfcUnitaryEquipment units modeled with exact footprints, facings, and Pset_DCM_CRAH."},
            {"sheet": "A-601", "note": "4 PDUs (762 x 813 x 1959 mm, 225 kVA, 900 mm front working space)", "application": "All 4 IfcElectricDistributionBoard units modeled at AN05, AM10, AL14, AO19."},
            {"sheet": "A-602", "note": "CAC-BC containment: 4 roof panels (1530 W x 55.5 THK, underside 2000), 4 end doors (60 x 2055.5)", "application": "4 roof panels y=6370..7900, z=2000..2055.5 stop clear of COL-A1 (6750..7350), cross-aisle (11400..12600), and COL-B1 (13950..14550); 4 doors at x=1740, 11400, 12540, 21000."},
            {"sheet": "A-602", "note": "CT-1 cable tray ladder 683 x 127 mm, 300 mm separation from power", "application": "Modeled at 683 x 127 mm in under-floor Tier 1 (z=-190..-63); min CT-1 to BW-1 separation is 394.5 mm on X or Y."},
            {"sheet": "A-602", "note": "BW-1 busway 128 x 147 mm, support at 1500 mm max", "application": "Modeled at 128 x 147 mm in under-floor Tier 2 (z=-387..-240); stanchion supports placed at <=1400 mm centres."},
            {"sheet": "A-602", "note": "CHW-1 DN100 steel pipe, bare OD 114.3 mm, insulate 25 mm min", "application": "Modeled at 168.3 mm insulated OD in under-floor Tier 3 (z=-580..-411.7)."},
            {"sheet": "A-602", "note": "Vertical budget: standoff +2564.6 mm falls below clear height +2600 mm — no overhead pathway zone", "application": "All 3 services routed 100% in the 545 mm under-floor pathway zone (-600..-55 mm); permitted per A-602 schedule."},
            {"sheet": "M-101", "note": "CHW entry 2 x DN100 at west wall y=12470 mm; serve all 4 rows and all 16 CRAHs", "application": "CHW-1 enters at (0, 12470), serves Row D directly, Rows B+C via y=7550, Row A + CRAH-01..04 via y=1400."},
            {"sheet": "M-101", "note": "25 mm min insulation, ASTM C585 jacket OD 168.3 mm for clash coordination", "application": "IfcPipeSegment solid diameter set to 168.3 mm (radius 84.15 mm) so clash checks cover full insulation."},
            {"sheet": "M-101", "note": "No piping in 1800 mm dedicated space above PDU (NFPA 70 110.26(E))", "application": "Verified 0 CHW segments in any PDU dedicated space; all CHW runs under floor (z <= -411.7 mm) and outside PDU plan footprints."},
            {"sheet": "E-101", "note": "Busway feed + telecom riser entry at west wall y=12470 mm", "application": "CT-1 enters at (0, 12000) and BW-1 at (0, 12870), flanking the entry marker inside its footprint with 464.5 mm clear separation."},
            {"sheet": "E-101", "note": "Busway support 1500 mm max (NFPA 70 Article 368)", "application": f"{len(bw1_supports)} floor-mounted busway supports placed; achieved max unsupported span {bw1_max_span:.1f} mm."},
            {"sheet": "E-101", "note": "300 mm clear between CT-1 and BW-1 on at least one axis (ANSI/TIA-942 7.3.1 Table 2)", "application": f"Minimum separation across all CT-1/BW-1 pairs is {min_ct_bw_sep:.1f} mm ({ct_bw_pair_detail})."},
            {"sheet": "F-101", "note": "94 ceiling heads on 1250 + 2500 mm grid (7 relocated clear of notch/structure) + 10 in-aisle heads", "application": "All 104 IfcFireSuppressionTerminal sprinkler heads modeled at exact sheet positions."},
            {"sheet": "F-101", "note": "460 mm keep-clear below every deflector; no sprinklers below access floor", "application": "100% of routed length runs in the unsprinklered under-floor plenum (z <= -63 mm), keeping all standoff zones clear."},
            {"sheet": "F-101", "note": "Heads required beneath obstructions >1200 mm wide (NFPA 13 10.2.7.4.2)", "application": "CAC-BC (1530 mm wide) protected by 10 in-aisle heads; single-service runs are all <=683 mm wide."},
        ],
    }

    rec_path = os.path.join(out_dir, "reconciliation.json")
    with open(rec_path, "w", encoding="utf-8") as f:
        json.dump(reconciliation, f, indent=2)
    return reconciliation


def main() -> None:
    out_path = sys.argv[1] if len(sys.argv) > 1 else DEFAULT_OUT_PATH
    rec = build_model(out_path)
    rs = rec["routing_summary"]
    print(f"Wrote {out_path}")
    print(
        f"Lengths (mm, 100% under-floor): CT-1={rs['ct1']['underfloor_mm']}, "
        f"BW-1={rs['bw1']['underfloor_mm']}, CHW-1={rs['chw1']['underfloor_mm']}, "
        f"Total={rs['total_centerline_mm']}"
    )
    print(
        f"Min CT-1/BW-1 separation={rs['min_tray_busway_separation_mm']} mm | "
        f"BW-1 max support span={rs['supports']['bw1_max_span_mm']} mm | "
        f"Taps={rs['taps_and_terminations_count']}"
    )


if __name__ == "__main__":
    main()
