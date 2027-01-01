"""Build the coordinated IFC4 data-hall model for dc_model hall_seed000_d000.

All dimensions, schedules, elevations, and equipment locations are transcribed
directly from the seven issued drawing sheets (A-101, A-301, A-601, A-602,
M-101, E-101, F-101) — no input images are read at runtime.

Usage:
    python3 output/solution.py [OUT_PATH]
Default OUT_PATH: output/model.ifc (next to this script).
"""
from __future__ import annotations

import os
import sys
import numpy as np
import ifcopenshell
import ifcopenshell.api.aggregate
import ifcopenshell.api.context
import ifcopenshell.api.geometry
import ifcopenshell.api.project
import ifcopenshell.api.pset
import ifcopenshell.api.root
import ifcopenshell.api.spatial
import ifcopenshell.api.unit

# ---------------------------------------------------------------------------
# Global datums & dimensions (mm) — Sheets A-101, A-301, A-602
# ---------------------------------------------------------------------------
ROOM_W = 27000.0
ROOM_D = 21000.0
TILE_SIZE = 600.0

FF_Z = 0.0
STRUCT_SLAB_TOP_Z = -900.0
STRUCT_SLAB_THK = 200.0
ACCESS_FLOOR_THK = 35.0
ACCESS_FLOOR_BOT_Z = FF_Z - ACCESS_FLOOR_THK  # -35.0
UNDERFLOOR_CLEAR_BELOW_PANEL = 20.0
UNDERFLOOR_MAX_TOP_Z = ACCESS_FLOOR_BOT_Z - UNDERFLOOR_CLEAR_BELOW_PANEL  # -55.0

SOFFIT_Z = 3600.0
CEILING_SLAB_THK = 200.0
MIN_CLEAR_HEIGHT = 2600.0

CEILING_DEFLECTOR_OFFSET = 25.4  # 1/A-301: 25.4 mm below soffit
CEILING_DEFLECTOR_Z = SOFFIT_Z - CEILING_DEFLECTOR_OFFSET  # 3574.6 mm
SPRINKLER_STANDOFF = 460.0
OVERHEAD_MAX_TOP_Z = CEILING_DEFLECTOR_Z - SPRINKLER_STANDOFF  # 3114.6 mm

IN_AISLE_DEFLECTOR_Z = 1890.0  # 3/A-301: 110 mm below roof underside 2000

# ---------------------------------------------------------------------------
# Structural columns (mm) — Sheet A-101 (grid A/B/C at 8400, 1/2 at 8400)
# ---------------------------------------------------------------------------
COL_SIZE = 600.0
COL_GRID_X = (("A", 8400.0), ("B", 16800.0), ("C", 25200.0))
COL_GRID_Y = (("1", 8400.0), ("2", 16800.0))

# ---------------------------------------------------------------------------
# Cabinet rows (mm) — Sheets A-101, A-601
# Common row west edge X = 1800 (tile D); common cross-aisle east edge X = 11400
# ---------------------------------------------------------------------------
ROW_WEST_X = 1800.0
CROSS_AISLE_EAST_X = 11400.0
CAB_DEPTH = 1200.0
CAB_HEIGHT = 2000.0
CAB_W = {"C1": 600.0, "N1": 800.0}
CAB_RU = 42
CAB_KW = 8.0
CAB_LOAD_KG = 1363.0

# Row tuples: (row_letter, y_south, front_faces, west_tokens, east_tokens)
# Token types: "C1", "N1", "CU" (in-row CRAH 600), "SP" (empty 600), "GAP600" (omitted 600)
ROW_SPECS = [
    (
        "A", 2400.0, "SOUTH",
        ["C1"] * 4 + ["CU"] + ["C1"] * 3 + ["N1"] + ["C1"] * 3 + ["CU"],
        ["C1"] * 6 + ["SP", "CU"] + ["C1"] * 5,
    ),
    (
        "B", 5400.0, "NORTH",
        ["C1"] * 4 + ["CU"] + ["C1"] * 5 + ["N1"] * 2 + ["CU"],
        ["C1"] * 7 + ["SP", "CU"] + ["C1"] * 5,
    ),
    (
        "C", 7800.0, "SOUTH",
        ["C1"] * 3 + ["CU"] + ["C1"] * 6 + ["GAP600"] * 2 + ["CU"],
        ["N1"] + ["C1"] * 4 + ["CU", "SP", "C1"] + ["GAP600"] * 2 + ["C1"] * 3,
    ),
    (
        "D", 10800.0, "NORTH",
        ["C1"] * 4 + ["CU"] + ["C1"] * 3 + ["N1"] * 2 + ["C1"] * 2 + ["CU"],
        ["C1"] * 7 + ["SP", "CU"] + ["C1"] * 5,
    ),
    (
        "E", 13200.0, "SOUTH",
        ["C1"] * 4 + ["CU"] + ["C1"] * 5 + ["N1", "C1", "CU"],
        ["C1"] * 6 + ["SP", "CU"] + ["C1"] * 5,
    ),
    (
        "F", 16200.0, "NORTH",
        ["C1"] * 4 + ["CU"] + ["C1"] * 5 + ["GAP600"] * 2 + ["CU"],
        ["N1"] * 2 + ["C1"] * 5 + ["SP", "GAP600", "CU"] + ["C1"] * 4,
    ),
]

# ---------------------------------------------------------------------------
# Perimeter CRAHs (mm) — Sheets A-101, A-601, M-101
# Tiles B01 (600), P01 (9000), AC01 (16800), AQ01 (25200); flush to south wall
# ---------------------------------------------------------------------------
PERIMETER_CRAH_W = 1200.0
PERIMETER_CRAH_D = 900.0
PERIMETER_CRAH_H = 2000.0
PERIMETER_CRAHS = [
    ("CRAH-01", "B01", 600.0),
    ("CRAH-02", "P01", 9000.0),
    ("CRAH-03", "AC01", 16800.0),
    ("CRAH-04", "AQ01", 25200.0),
]

# ---------------------------------------------------------------------------
# PDUs (mm) — Sheets A-101, A-601, E-101
# Each PDU sits 1800 mm east of its row's east end, front flush with row front.
# (tag, serves_row, tile, x_west, row_y_south, front_faces)
# ---------------------------------------------------------------------------
PDU_W = 762.0
PDU_D = 813.0
PDU_H = 1959.0
PDU_SPECS = [
    ("PDU-01", "A", "AJ05", 21000.0, 2400.0, "SOUTH"),
    ("PDU-02", "B", "AK10", 21600.0, 5400.0, "NORTH"),
    ("PDU-03", "C", "AJ14", 21200.0, 7800.0, "SOUTH"),
    ("PDU-04", "D", "AK19", 21600.0, 10800.0, "NORTH"),
    ("PDU-05", "E", "AJ23", 21000.0, 13200.0, "SOUTH"),
    ("PDU-06", "F", "AK28", 22000.0, 16200.0, "NORTH"),
]

# ---------------------------------------------------------------------------
# Cold-aisle containment (mm) — Sheets A-101, A-301, A-602
# ---------------------------------------------------------------------------
CAC_ROOF_W = 1400.0
CAC_ROOF_THK = 55.5
CAC_ROOF_UNDERSIDE_Z = 2000.0
CAC_DOOR_THK = 60.0
CAC_DOOR_H = 2055.5
CAC_AISLE_W = 1200.0
CAC_SPECS = [
    # (tag, contains_label, aisle_y_south, panel_x_ranges)
    ("CAC-BC", "ROWS B / C", 6600.0, [(1800.0, 10200.0), (11400.0, 19800.0)]),
    ("CAC-DE", "ROWS D / E", 12000.0, [(1800.0, 10200.0), (11400.0, 19800.0)]),
]

# ---------------------------------------------------------------------------
# Sprinklers (mm) — Sheets F-101, A-301
# 63 ceiling heads on 3000 mm grid (two nudged clear of grid-2 columns)
# 16 in-aisle heads under CAC-BC and CAC-DE roofs
# ---------------------------------------------------------------------------
SPRINKLER_RADIUS = 25.0
CEILING_SPK_XS = [1500.0 + 3000.0 * i for i in range(9)]  # 1500 .. 25500
CEILING_SPK_YS = [1500.0 + 3000.0 * j for j in range(7)]  # 1500 .. 19500
CEILING_SPK_RELOCATIONS = {
    (16500.0, 16500.0): (16420.0, 16500.0),  # clear of COL-B2 [16500,17100]^2
    (25500.0, 16500.0): (25500.0, 16420.0),  # clear of COL-C2 [24900,25500]x[16500,17100]
}
IN_AISLE_SPK_XS = [2300.0, 4766.7, 7233.3, 9700.0, 11900.0, 14366.7, 16833.3, 19300.0]

# ---------------------------------------------------------------------------
# MEP Pathway sizes & entries (mm) — Sheets A-602, M-101, E-101
# ---------------------------------------------------------------------------
ENTRY_XY = (0.0, 9900.0)

CT_W = 683.0
CT_H = 127.0
CT_LADDER_NOM_W = 610.0
CT_BOT_Z = -200.0  # top = -73.0 <= -55.0 (20 mm clear below access floor panel)
CT_CENTER_Z = CT_BOT_Z + CT_H / 2.0  # -136.5

BW_W = 128.0
BW_H = 147.0
BW_BOT_Z = 2950.0  # top = 3097.0 <= 3114.6 (460 mm clear below ceiling deflector)
BW_CENTER_Z = BW_BOT_Z + BW_H / 2.0  # 3023.5
BW_MAX_SUPPORT_SPACING = 1500.0

CHW_BARE_OD = 114.3
CHW_INS_THK = 25.4
CHW_INS_OD = 168.3  # ASTM C585 jacket OD per M-101 Note 4
CHW_INS_R = CHW_INS_OD / 2.0  # 84.15
CHW_CENTER_Z = 2730.0  # [2645.85, 2814.15], extra margin above 2600 & below BW 2950

# Axis-aligned straight segments, flush-trimmed at tees/corners (0.0 mm overlap).
# Each tuple: (name, axis, x0, x1, y0, y1, z_center)
#   For X-axis segments: x0..x1 is run length, y0==y1 is centerline Y.
#   For Y-axis segments: y0..y1 is run length, x0==x1 is centerline X.
CT_SEGMENTS = [
    ("CT-01", "Y", 341.5, 341.5, 4158.5, 15641.5, CT_CENTER_Z),
    ("CT-02", "X", 683.0, 19800.0, 4500.0, 4500.0, CT_CENTER_Z),
    ("CT-03", "X", 683.0, 19800.0, 9900.0, 9900.0, CT_CENTER_Z),
    ("CT-04", "X", 683.0, 20200.0, 15300.0, 15300.0, CT_CENTER_Z),
]

BW_SEGMENTS = [
    ("BW-01", "Y", 64.0, 64.0, 4436.0, 15364.0, BW_CENTER_Z),
    ("BW-02", "X", 128.0, 19800.0, 4500.0, 4500.0, BW_CENTER_Z),
    ("BW-03", "X", 128.0, 19800.0, 9900.0, 9900.0, BW_CENTER_Z),
    ("BW-04", "X", 128.0, 20200.0, 15300.0, 15300.0, BW_CENTER_Z),
]

CHW_SEGMENTS = [
    ("CHW-00", "X", 0.0, 500.0 - CHW_INS_R, 9900.0, 9900.0, CHW_CENTER_Z),
    ("CHW-01", "Y", 500.0, 500.0, 1800.0 - CHW_INS_R, 15000.0 + CHW_INS_R, CHW_CENTER_Z),
    ("CHW-02", "X", 500.0 + CHW_INS_R, 25800.0, 1800.0, 1800.0, CHW_CENTER_Z),
    ("CHW-03", "X", 500.0 + CHW_INS_R, 19800.0, 4200.0, 4200.0, CHW_CENTER_Z),
    ("CHW-04", "X", 500.0 + CHW_INS_R, 19800.0, 9600.0, 9600.0, CHW_CENTER_Z),
    ("CHW-05", "X", 500.0 + CHW_INS_R, 20200.0, 15000.0, 15000.0, CHW_CENTER_Z),
]


def tile_label(x_mm: float, y_mm: float) -> str:
    """Return A-601 tile address (A..Z, AA..AS; 01..35) for SW corner (x_mm, y_mm)."""
    col_idx = int(x_mm // TILE_SIZE)
    row_idx = int(y_mm // TILE_SIZE) + 1
    if col_idx < 26:
        col_str = chr(ord("A") + col_idx)
    else:
        col_str = "A" + chr(ord("A") + (col_idx - 26))
    return f"{col_str}{row_idx:02d}"


def make_matrix(x_mm: float, y_mm: float, z_mm: float,
                x_dir=(1.0, 0.0, 0.0), y_dir=(0.0, 1.0, 0.0), z_dir=(0.0, 0.0, 1.0)) -> np.ndarray:
    """Build 4x4 placement matrix with translation in SI METRES."""
    m = np.eye(4, dtype=float)
    m[:3, 0] = x_dir
    m[:3, 1] = y_dir
    m[:3, 2] = z_dir
    m[:3, 3] = [x_mm / 1000.0, y_mm / 1000.0, z_mm / 1000.0]
    return m


def facing_axes(front_faces: str):
    """Return (x_dir, y_dir, z_dir) rotating footprint-centred local front (-Y) to target."""
    if front_faces == "SOUTH":
        return (1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0)
    if front_faces == "NORTH":
        return (-1.0, 0.0, 0.0), (0.0, -1.0, 0.0), (0.0, 0.0, 1.0)
    raise ValueError(f"Unsupported facing: {front_faces}")


def make_rect_solid(f, body_ctx, x_dim: float, y_dim: float, depth: float):
    """Create a 2D-profile rectangle extruded along local +Z (values in mm)."""
    origin_2d = f.createIfcCartesianPoint((0.0, 0.0))
    pos_2d = f.createIfcAxis2Placement2D(origin_2d, None)
    profile = f.createIfcRectangleProfileDef("AREA", None, pos_2d, float(x_dim), float(y_dim))
    origin_3d = f.createIfcCartesianPoint((0.0, 0.0, 0.0))
    pos_3d = f.createIfcAxis2Placement3D(origin_3d, None, None)
    z_vec = f.createIfcDirection((0.0, 0.0, 1.0))
    solid = f.createIfcExtrudedAreaSolid(profile, pos_3d, z_vec, float(depth))
    rep = f.createIfcShapeRepresentation(body_ctx, "Body", "SweptSolid", [solid])
    return f.createIfcProductDefinitionShape(None, None, [rep])


def make_circle_solid(f, body_ctx, radius: float, depth: float):
    """Create a 2D-profile circle extruded along local +Z (values in mm)."""
    origin_2d = f.createIfcCartesianPoint((0.0, 0.0))
    pos_2d = f.createIfcAxis2Placement2D(origin_2d, None)
    profile = f.createIfcCircleProfileDef("AREA", None, pos_2d, float(radius))
    origin_3d = f.createIfcCartesianPoint((0.0, 0.0, 0.0))
    pos_3d = f.createIfcAxis2Placement3D(origin_3d, None, None)
    z_vec = f.createIfcDirection((0.0, 0.0, 1.0))
    solid = f.createIfcExtrudedAreaSolid(profile, pos_3d, z_vec, float(depth))
    rep = f.createIfcShapeRepresentation(body_ctx, "Body", "SweptSolid", [solid])
    return f.createIfcProductDefinitionShape(None, None, [rep])


def add_element(f, storey, ifc_class: str, name: str, predefined_type: str,
                matrix: np.ndarray, shape, pset_name: str, props: dict,
                object_type: str | None = None, extra_attrs: dict | None = None):
    """Create, place, assign geometry/properties, and return an IFC product."""
    kwargs = {"name": name, "predefined_type": predefined_type}
    el = ifcopenshell.api.root.create_entity(f, ifc_class=ifc_class, **kwargs)
    if object_type is not None:
        el.ObjectType = object_type
    el.Tag = name
    if extra_attrs:
        for k, v in extra_attrs.items():
            setattr(el, k, v)
    el.Representation = shape
    ifcopenshell.api.geometry.edit_object_placement(f, product=el, matrix=matrix, is_si=True)
    pset = ifcopenshell.api.pset.add_pset(f, product=el, name=pset_name)
    ifcopenshell.api.pset.edit_pset(f, pset=pset, properties=props)
    ifcopenshell.api.spatial.assign_container(f, relating_structure=storey, products=[el])
    return el


def add_route_segment(f, storey, ifc_class: str, predefined_type: str,
                      name: str, axis: str, x0: float, x1: float, y0: float, y1: float,
                      z_center: float, width: float, height: float,
                      body_ctx, props: dict, circular_radius: float | None = None):
    """Add one straight axis-aligned MEP route segment extruded along its run axis."""
    if axis == "X":
        length = x1 - x0
        assert length > 0.0
        # Local X -> +Y (width), Local Y -> +Z (height), Local Z -> +X (length); det = +1
        mat = make_matrix(x0, y0, z_center, (0.0, 1.0, 0.0), (0.0, 0.0, 1.0), (1.0, 0.0, 0.0))
    elif axis == "Y":
        length = y1 - y0
        assert length > 0.0
        # Local X -> -X (width), Local Y -> +Z (height), Local Z -> +Y (length); det = +1
        mat = make_matrix(x0, y0, z_center, (-1.0, 0.0, 0.0), (0.0, 0.0, 1.0), (0.0, 1.0, 0.0))
    else:
        raise ValueError(f"Unsupported axis: {axis}")

    if circular_radius is not None:
        shape = make_circle_solid(f, body_ctx, circular_radius, length)
    else:
        shape = make_rect_solid(f, body_ctx, width, height, length)

    seg_props = dict(props)
    seg_props.update({
        "Tag": name,
        "Axis": axis,
        "LengthMm": float(round(length, 3)),
        "CenterlineZMm": float(round(z_center, 3)),
        "BottomZMm": float(round(z_center - height / 2.0, 3)),
        "TopZMm": float(round(z_center + height / 2.0, 3)),
        "Zone": "PLENUM" if z_center < FF_Z else "OVERHEAD",
    })
    return add_element(f, storey, ifc_class, name, predefined_type, mat, shape,
                       "Pset_DCM_Pathway", seg_props)


def build_model(out_path: str) -> dict:
    f = ifcopenshell.api.project.create_file(version="IFC4")
    project = ifcopenshell.api.root.create_entity(
        f, ifc_class="IfcProject", name="Meridian Data Center - Phase 1"
    )
    ifcopenshell.api.unit.assign_unit(
        f, length={"is_metric": True, "raw": "MILLIMETRES"}
    )

    model_ctx = ifcopenshell.api.context.add_context(f, context_type="Model")
    body_ctx = ifcopenshell.api.context.add_context(
        f, context_type="Model", context_identifier="Body",
        target_view="MODEL_VIEW", parent=model_ctx
    )

    site = ifcopenshell.api.root.create_entity(f, ifc_class="IfcSite", name="Site")
    building = ifcopenshell.api.root.create_entity(
        f, ifc_class="IfcBuilding", name="Meridian Data Center"
    )
    storey = ifcopenshell.api.root.create_entity(
        f, ifc_class="IfcBuildingStorey", name="Data Hall 1"
    )
    storey.Elevation = 0.0

    ifcopenshell.api.aggregate.assign_object(f, relating_object=project, products=[site])
    ifcopenshell.api.aggregate.assign_object(f, relating_object=site, products=[building])
    ifcopenshell.api.aggregate.assign_object(f, relating_object=building, products=[storey])

    hall_pset = ifcopenshell.api.pset.add_pset(f, product=storey, name="Pset_DCM_Hall")
    ifcopenshell.api.pset.edit_pset(f, pset=hall_pset, properties={
        "ProjectNo": "MDC-2026-014",
        "HallName": "Data Hall 1",
        "WidthMm": ROOM_W,
        "DepthMm": ROOM_D,
        "FinishedFloorMm": FF_Z,
        "StructuralSlabTopMm": STRUCT_SLAB_TOP_Z,
        "AccessFloorThicknessMm": ACCESS_FLOOR_THK,
        "CeilingSoffitMm": SOFFIT_Z,
        "MinClearHeightMm": MIN_CLEAR_HEIGHT,
        "SprinklerDeflectorMm": CEILING_DEFLECTOR_Z,
        "SprinklerStandoffMm": SPRINKLER_STANDOFF,
        "UnderfloorMaxTopMm": UNDERFLOOR_MAX_TOP_Z,
        "ServiceEntryXMm": ENTRY_XY[0],
        "ServiceEntryYMm": ENTRY_XY[1],
    })

    # ------------------------------------------------------------------
    # Slabs: Access floor, structural floor slab, ceiling soffit slab
    # ------------------------------------------------------------------
    add_element(
        f, storey, "IfcSlab", "Access Floor", "FLOOR",
        make_matrix(ROOM_W / 2.0, ROOM_D / 2.0, ACCESS_FLOOR_BOT_Z),
        make_rect_solid(f, body_ctx, ROOM_W, ROOM_D, ACCESS_FLOOR_THK),
        "Pset_DCM_Slab",
        {
            "Tag": "AF-01",
            "TopElevationMm": FF_Z,
            "BottomElevationMm": ACCESS_FLOOR_BOT_Z,
            "ThicknessMm": ACCESS_FLOOR_THK,
            "PlenumClearHeightMm": ACCESS_FLOOR_BOT_Z - STRUCT_SLAB_TOP_Z,
            "TileSizeMm": TILE_SIZE,
        },
    )
    add_element(
        f, storey, "IfcSlab", "Structural Floor Slab", "BASESLAB",
        make_matrix(ROOM_W / 2.0, ROOM_D / 2.0, STRUCT_SLAB_TOP_Z - STRUCT_SLAB_THK),
        make_rect_solid(f, body_ctx, ROOM_W, ROOM_D, STRUCT_SLAB_THK),
        "Pset_DCM_Slab",
        {
            "Tag": "SLAB-FLOOR",
            "TopElevationMm": STRUCT_SLAB_TOP_Z,
            "BottomElevationMm": STRUCT_SLAB_TOP_Z - STRUCT_SLAB_THK,
            "ThicknessMm": STRUCT_SLAB_THK,
        },
    )
    add_element(
        f, storey, "IfcSlab", "Ceiling Slab", "ROOF",
        make_matrix(ROOM_W / 2.0, ROOM_D / 2.0, SOFFIT_Z),
        make_rect_solid(f, body_ctx, ROOM_W, ROOM_D, CEILING_SLAB_THK),
        "Pset_DCM_Slab",
        {
            "Tag": "SLAB-CEILING",
            "TopElevationMm": SOFFIT_Z + CEILING_SLAB_THK,
            "BottomElevationMm": SOFFIT_Z,
            "ThicknessMm": CEILING_SLAB_THK,
        },
    )

    # ------------------------------------------------------------------
    # Structural columns (6)
    # ------------------------------------------------------------------
    col_shape = make_rect_solid(f, body_ctx, COL_SIZE, COL_SIZE, SOFFIT_Z)
    for gx_label, cx in COL_GRID_X:
        for gy_label, cy in COL_GRID_Y:
            name = f"COL-{gx_label}{gy_label}"
            add_element(
                f, storey, "IfcColumn", name, "COLUMN",
                make_matrix(cx, cy, FF_Z), col_shape,
                "Pset_DCM_Column",
                {
                    "Tag": name,
                    "GridX": gx_label,
                    "GridY": gy_label,
                    "WidthMm": COL_SIZE,
                    "DepthMm": COL_SIZE,
                    "HeightMm": SOFFIT_Z,
                    "BottomElevationMm": FF_Z,
                    "TopElevationMm": SOFFIT_Z,
                },
            )

    # ------------------------------------------------------------------
    # Racks (128: 119 C1 + 9 N1) & in-row CRAHs (18)
    # ------------------------------------------------------------------
    cab_shapes = {
        ctype: make_rect_solid(f, body_ctx, w, CAB_DEPTH, CAB_HEIGHT)
        for ctype, w in CAB_W.items()
    }
    inrow_crah_shape = make_rect_solid(f, body_ctx, 600.0, CAB_DEPTH, CAB_HEIGHT)

    rack_count = 0
    inrow_crah_count = 0
    for row_letter, y_south, front_faces, west_tokens, east_tokens in ROW_SPECS:
        xd, yd, zd = facing_axes(front_faces)
        cy = y_south + CAB_DEPTH / 2.0
        rack_idx = 0
        crah_idx = 0

        for x_start, tokens in ((ROW_WEST_X, west_tokens), (CROSS_AISLE_EAST_X, east_tokens)):
            x_cur = x_start
            for tok in tokens:
                if tok in ("C1", "N1"):
                    w = CAB_W[tok]
                    rack_idx += 1
                    rack_count += 1
                    name = f"RACK-{row_letter}{rack_idx:02d}"
                    cx = x_cur + w / 2.0
                    add_element(
                        f, storey, "IfcFurniture", name, "USERDEFINED",
                        make_matrix(cx, cy, FF_Z, xd, yd, zd),
                        cab_shapes[tok],
                        "Pset_DCM_Rack",
                        {
                            "Tag": name,
                            "Row": row_letter,
                            "CabinetType": tok,
                            "Tile": tile_label(x_cur, y_south),
                            "WidthMm": w,
                            "DepthMm": CAB_DEPTH,
                            "HeightMm": CAB_HEIGHT,
                            "RackUnits": CAB_RU,
                            "FrontFaces": front_faces,
                            "PowerKw": CAB_KW,
                            "LoadKg": CAB_LOAD_KG,
                        },
                        object_type="Rack",
                    )
                    x_cur += w
                elif tok == "CU":
                    crah_idx += 1
                    inrow_crah_count += 1
                    name = f"CRAH-{row_letter}{crah_idx:02d}"
                    cx = x_cur + 300.0
                    add_element(
                        f, storey, "IfcUnitaryEquipment", name, "AIRCONDITIONINGUNIT",
                        make_matrix(cx, cy, FF_Z, xd, yd, zd),
                        inrow_crah_shape,
                        "Pset_DCM_CRAH",
                        {
                            "Tag": name,
                            "Placement": "IN-ROW",
                            "Row": row_letter,
                            "Tile": tile_label(x_cur, y_south),
                            "WidthMm": 600.0,
                            "DepthMm": CAB_DEPTH,
                            "HeightMm": CAB_HEIGHT,
                            "CapacityKw": 50.0,
                            "AirflowM3h": 9000.0,
                            "FrontFaces": front_faces,
                            "Service": "CHILLED WATER, DN50",
                        },
                    )
                    x_cur += 600.0
                elif tok in ("SP", "GAP600"):
                    x_cur += 600.0
                else:
                    raise ValueError(f"Unknown bay token: {tok}")

    # ------------------------------------------------------------------
    # Perimeter CRAHs (4)
    # ------------------------------------------------------------------
    perim_crah_shape = make_rect_solid(
        f, body_ctx, PERIMETER_CRAH_W, PERIMETER_CRAH_D, PERIMETER_CRAH_H
    )
    xd_n, yd_n, zd_n = facing_axes("NORTH")
    for name, tile, x_west in PERIMETER_CRAHS:
        cx = x_west + PERIMETER_CRAH_W / 2.0
        cy = PERIMETER_CRAH_D / 2.0
        add_element(
            f, storey, "IfcUnitaryEquipment", name, "AIRCONDITIONINGUNIT",
            make_matrix(cx, cy, FF_Z, xd_n, yd_n, zd_n),
            perim_crah_shape,
            "Pset_DCM_CRAH",
            {
                "Tag": name,
                "Placement": "PERIMETER",
                "Row": "",
                "Tile": tile,
                "WidthMm": PERIMETER_CRAH_W,
                "DepthMm": PERIMETER_CRAH_D,
                "HeightMm": PERIMETER_CRAH_H,
                "CapacityKw": 100.0,
                "AirflowM3h": 20000.0,
                "FrontFaces": "NORTH",
                "Service": "CHILLED WATER, DN100",
            },
        )

    # ------------------------------------------------------------------
    # PDUs (6)
    # ------------------------------------------------------------------
    pdu_shape = make_rect_solid(f, body_ctx, PDU_W, PDU_D, PDU_H)
    for name, serves_row, tile, x_west, row_y_south, front_faces in PDU_SPECS:
        xd, yd, zd = facing_axes(front_faces)
        cx = x_west + PDU_W / 2.0
        if front_faces == "SOUTH":
            cy = row_y_south + PDU_D / 2.0
        else:
            cy = (row_y_south + CAB_DEPTH) - PDU_D / 2.0
        add_element(
            f, storey, "IfcElectricDistributionBoard", name, "USERDEFINED",
            make_matrix(cx, cy, FF_Z, xd, yd, zd),
            pdu_shape,
            "Pset_DCM_PDU",
            {
                "Tag": name,
                "ServesRow": serves_row,
                "Tile": tile,
                "WidthMm": PDU_W,
                "DepthMm": PDU_D,
                "HeightMm": PDU_H,
                "RatingKva": 225.0,
                "FrontFaces": front_faces,
                "WorkingSpaceFrontMm": 900.0,
                "DedicatedSpaceAboveMm": 1800.0,
            },
            object_type="PDU",
        )

    # ------------------------------------------------------------------
    # Cold-aisle containment roofs (4) & end doors (8)
    # ------------------------------------------------------------------
    door_shape = make_rect_solid(f, body_ctx, CAC_DOOR_THK, CAC_AISLE_W, CAC_DOOR_H)
    for tag, contains_label, aisle_y_south, panel_ranges in CAC_SPECS:
        cy = aisle_y_south + CAC_AISLE_W / 2.0
        for side_label, (px0, px1) in zip(("W", "E"), panel_ranges):
            pw = px1 - px0
            rname = f"{tag}-ROOF-{side_label}"
            add_element(
                f, storey, "IfcBuildingElementProxy", rname, "USERDEFINED",
                make_matrix((px0 + px1) / 2.0, cy, CAC_ROOF_UNDERSIDE_Z),
                make_rect_solid(f, body_ctx, pw, CAC_ROOF_W, CAC_ROOF_THK),
                "Pset_DCM_Containment",
                {
                    "Tag": tag,
                    "ComponentName": rname,
                    "ContainsRows": contains_label,
                    "ComponentType": "ROOF",
                    "RoofWidthMm": CAC_ROOF_W,
                    "RoofThicknessMm": CAC_ROOF_THK,
                    "RoofUndersideMm": CAC_ROOF_UNDERSIDE_Z,
                    "LengthMm": pw,
                },
                object_type="ContainmentRoof",
            )
            # End doors sit flush outside the roof panels (zero overlap with roofs or racks)
            for end_label, dx0 in ((f"{side_label}1", px0 - CAC_DOOR_THK),
                                   (f"{side_label}2", px1)):
                dname = f"{tag}-DOOR-{end_label}"
                add_element(
                    f, storey, "IfcDoor", dname, "DOOR",
                    make_matrix(dx0 + CAC_DOOR_THK / 2.0, cy, FF_Z),
                    door_shape,
                    "Pset_DCM_Containment",
                    {
                        "Tag": tag,
                        "ComponentName": dname,
                        "ContainsRows": contains_label,
                        "ComponentType": "DOOR",
                        "DoorThicknessMm": CAC_DOOR_THK,
                        "DoorHeightMm": CAC_DOOR_H,
                        "DoorWidthMm": CAC_AISLE_W,
                    },
                    extra_attrs={"OverallHeight": CAC_DOOR_H, "OverallWidth": CAC_AISLE_W},
                )

    # ------------------------------------------------------------------
    # Sprinkler heads: 63 ceiling + 16 in-aisle
    # ------------------------------------------------------------------
    ceil_spk_shape = make_circle_solid(f, body_ctx, SPRINKLER_RADIUS, CEILING_DEFLECTOR_OFFSET)
    spk_idx = 0
    for gy in CEILING_SPK_YS:
        for gx in CEILING_SPK_XS:
            spk_idx += 1
            sx, sy = CEILING_SPK_RELOCATIONS.get((gx, gy), (gx, gy))
            name = f"SPK-C{spk_idx:02d}"
            add_element(
                f, storey, "IfcFireSuppressionTerminal", name, "SPRINKLER",
                make_matrix(sx, sy, CEILING_DEFLECTOR_Z),
                ceil_spk_shape,
                "Pset_DCM_Sprinkler",
                {
                    "Tag": name,
                    "Kind": "CEILING",
                    "DeflectorElevationMm": CEILING_DEFLECTOR_Z,
                    "StandoffMm": SPRINKLER_STANDOFF,
                    "MaxSpacingMm": 4600.0,
                    "MaxAreaM2": 20.9,
                    "RelocatedForColumn": (gx, gy) in CEILING_SPK_RELOCATIONS,
                },
            )

    in_aisle_h = CAC_ROOF_UNDERSIDE_Z - IN_AISLE_DEFLECTOR_Z  # 110.0 mm
    in_aisle_spk_shape = make_circle_solid(f, body_ctx, SPRINKLER_RADIUS, in_aisle_h)
    for cac_tag, _, aisle_y_south, _ in CAC_SPECS:
        sy = aisle_y_south + CAC_AISLE_W / 2.0
        short = cac_tag.replace("CAC-", "")
        for i, sx in enumerate(IN_AISLE_SPK_XS, start=1):
            name = f"SPK-IA-{short}-{i:02d}"
            add_element(
                f, storey, "IfcFireSuppressionTerminal", name, "SPRINKLER",
                make_matrix(sx, sy, IN_AISLE_DEFLECTOR_Z),
                in_aisle_spk_shape,
                "Pset_DCM_Sprinkler",
                {
                    "Tag": name,
                    "Kind": "IN-AISLE",
                    "Containment": cac_tag,
                    "DeflectorElevationMm": IN_AISLE_DEFLECTOR_Z,
                    "StandoffMm": SPRINKLER_STANDOFF,
                    "MaxSpacingMm": 4600.0,
                    "MaxAreaM2": 20.9,
                },
            )

    # ------------------------------------------------------------------
    # Routed MEP services: CT-1 (under-floor), BW-1 (overhead high), CHW-1 (overhead low)
    # ------------------------------------------------------------------
    ct_base_props = {
        "Service": "TELECOM",
        "ServiceTag": "CT-1",
        "Type": "CABLE TRAY, LADDER",
        "WidthMm": CT_W,
        "HeightMm": CT_H,
        "NominalLadderWidthMm": CT_LADDER_NOM_W,
        "MinPowerSeparationMm": 300.0,
    }
    ct_len = 0.0
    for name, axis, x0, x1, y0, y1, zc in CT_SEGMENTS:
        add_route_segment(
            f, storey, "IfcCableCarrierSegment", "CABLETRAYSEGMENT",
            name, axis, x0, x1, y0, y1, zc, CT_W, CT_H, body_ctx, ct_base_props,
        )
        ct_len += (x1 - x0) if axis == "X" else (y1 - y0)

    bw_base_props = {
        "Service": "POWER",
        "ServiceTag": "BW-1",
        "Type": "BUSWAY",
        "WidthMm": BW_W,
        "HeightMm": BW_H,
        "MaxSupportSpacingMm": BW_MAX_SUPPORT_SPACING,
    }
    bw_len = 0.0
    for name, axis, x0, x1, y0, y1, zc in BW_SEGMENTS:
        add_route_segment(
            f, storey, "IfcCableSegment", "BUSBARSEGMENT",
            name, axis, x0, x1, y0, y1, zc, BW_W, BW_H, body_ctx, bw_base_props,
        )
        bw_len += (x1 - x0) if axis == "X" else (y1 - y0)

    chw_base_props = {
        "Service": "CHILLED_WATER",
        "ServiceTag": "CHW-1",
        "Type": "STEEL PIPE, DN100",
        "NominalDiameter": "DN100",
        "BareOuterDiameterMm": CHW_BARE_OD,
        "InsulationThicknessMm": CHW_INS_THK,
        "InsulatedOuterDiameterMm": CHW_INS_OD,
        "WidthMm": CHW_INS_OD,
        "HeightMm": CHW_INS_OD,
    }
    chw_len = 0.0
    for name, axis, x0, x1, y0, y1, zc in CHW_SEGMENTS:
        add_route_segment(
            f, storey, "IfcPipeSegment", "RIGIDSEGMENT",
            name, axis, x0, x1, y0, y1, zc, CHW_INS_OD, CHW_INS_OD, body_ctx,
            chw_base_props, circular_radius=CHW_INS_R,
        )
        chw_len += (x1 - x0) if axis == "X" else (y1 - y0)

    # ------------------------------------------------------------------
    # Supports / hangers (diagnostic #4) — BW-1 <= 1500 mm per NFPA 70 Art. 368
    # Positioned clear horizontally of all ceiling sprinkler heads & other runs
    # ------------------------------------------------------------------
    hanger_top_z = BW_BOT_Z + BW_H  # 3097.0
    hanger_h = SOFFIT_Z - hanger_top_z  # 503.0
    hanger_shape = make_rect_solid(f, body_ctx, 20.0, 20.0, hanger_h)
    hanger_idx = 0
    # Y-spine BW-01 at X=64 (far from sprinkler col X=1500)
    for hy in [4500.0 + 1350.0 * k for k in range(1, 8)]:
        hanger_idx += 1
        hname = f"HGR-BW-{hanger_idx:02d}"
        add_element(
            f, storey, "IfcBuildingElementProxy", hname, "USERDEFINED",
            make_matrix(64.0, hy, hanger_top_z), hanger_shape,
            "Pset_DCM_Support",
            {"Tag": hname, "Service": "POWER", "ServiceTag": "BW-1",
             "HostSegment": "BW-01", "MaxSpacingMm": BW_MAX_SUPPORT_SPACING,
             "SpacingMm": 1350.0},
            object_type="BuswayHanger",
        )
    # X-branches BW-02..04: spacing <= 1500 mm, every rod >= 600 mm from ceiling heads
    branch_hanger_xs = [
        900.0, 2250.0, 3750.0, 5250.0, 6750.0, 8250.0, 9750.0,
        11250.0, 12750.0, 14250.0, 15750.0, 17250.0, 18750.0,
    ]
    for seg_name, seg_y, seg_x_end in (("BW-02", 4500.0, 19800.0),
                                       ("BW-03", 9900.0, 19800.0),
                                       ("BW-04", 15300.0, 20200.0)):
        xs = list(branch_hanger_xs) + ([20100.0] if seg_x_end > 20000.0 else [])
        for hx in xs:
            hanger_idx += 1
            hname = f"HGR-BW-{hanger_idx:02d}"
            add_element(
                f, storey, "IfcBuildingElementProxy", hname, "USERDEFINED",
                make_matrix(hx, seg_y, hanger_top_z), hanger_shape,
                "Pset_DCM_Support",
                {"Tag": hname, "Service": "POWER", "ServiceTag": "BW-1",
                 "HostSegment": seg_name, "MaxSpacingMm": BW_MAX_SUPPORT_SPACING,
                 "SpacingMm": 1500.0},
                object_type="BuswayHanger",
            )

    # Under-floor cable tray supports (CT-1), clear of slab (-900) and tray bottom (-200)
    ct_sup_h = CT_BOT_Z - STRUCT_SLAB_TOP_Z  # 700.0 mm
    ct_sup_shape = make_rect_solid(f, body_ctx, 40.0, 40.0, ct_sup_h)
    ct_sup_idx = 0
    for seg_name, sy in (("CT-02", 4500.0), ("CT-03", 9900.0), ("CT-04", 15300.0)):
        for sx in range(1800, 19801, 1800):
            ct_sup_idx += 1
            sname = f"SUP-CT-{ct_sup_idx:02d}"
            add_element(
                f, storey, "IfcBuildingElementProxy", sname, "USERDEFINED",
                make_matrix(float(sx), sy, STRUCT_SLAB_TOP_Z), ct_sup_shape,
                "Pset_DCM_Support",
                {"Tag": sname, "Service": "TELECOM", "ServiceTag": "CT-1",
                 "HostSegment": seg_name, "SpacingMm": 1800.0},
                object_type="TraySupport",
            )

    # ------------------------------------------------------------------
    # Busway tap-off boxes (diagnostic #5) — one per row, flush on BW side
    # Kept strictly within Z = [2950, 3097], zero overlap with BW-1 or CHW-1
    # ------------------------------------------------------------------
    tap_w, tap_d, tap_h = 200.0, 120.0, BW_H
    tap_shape = make_rect_solid(f, body_ctx, tap_w, tap_d, tap_h)
    tap_specs = [
        ("TAP-ROW-A", "A", "BW-02", 19100.0, 4500.0 - BW_W / 2.0 - tap_d / 2.0),
        ("TAP-ROW-B", "B", "BW-02", 19100.0, 4500.0 + BW_W / 2.0 + tap_d / 2.0),
        ("TAP-ROW-C", "C", "BW-03", 19100.0, 9900.0 - BW_W / 2.0 - tap_d / 2.0),
        ("TAP-ROW-D", "D", "BW-03", 19100.0, 9900.0 + BW_W / 2.0 + tap_d / 2.0),
        ("TAP-ROW-E", "E", "BW-04", 19100.0, 15300.0 - BW_W / 2.0 - tap_d / 2.0),
        ("TAP-ROW-F", "F", "BW-04", 19100.0, 15300.0 + BW_W / 2.0 + tap_d / 2.0),
    ]
    for tname, row_l, host, tx, ty in tap_specs:
        add_element(
            f, storey, "IfcBuildingElementProxy", tname, "USERDEFINED",
            make_matrix(tx, ty, BW_BOT_Z), tap_shape,
            "Pset_DCM_Tap",
            {"Tag": tname, "Service": "POWER", "ServesRow": row_l, "HostSegment": host},
            object_type="BuswayTap",
        )

    out_dir = os.path.dirname(os.path.abspath(out_path))
    if out_dir:
        os.makedirs(out_dir, exist_ok=True)
    f.write(out_path)

    return {
        "out_path": out_path,
        "racks": rack_count,
        "inrow_crahs": inrow_crah_count,
        "perimeter_crahs": len(PERIMETER_CRAHS),
        "pdus": len(PDU_SPECS),
        "columns": len(COL_GRID_X) * len(COL_GRID_Y),
        "ceiling_sprinklers": len(CEILING_SPK_XS) * len(CEILING_SPK_YS),
        "in_aisle_sprinklers": len(CAC_SPECS) * len(IN_AISLE_SPK_XS),
        "bw_hangers": hanger_idx,
        "ct_supports": ct_sup_idx,
        "taps": len(tap_specs),
        "ct_length_mm": ct_len,
        "bw_length_mm": bw_len,
        "chw_length_mm": chw_len,
        "total_length_mm": ct_len + bw_len + chw_len,
    }


if __name__ == "__main__":
    default_out = os.path.join(os.path.dirname(os.path.abspath(__file__)), "model.ifc")
    target = sys.argv[1] if len(sys.argv) > 1 else default_out
    stats = build_model(target)
    print(f"Wrote {stats['out_path']}")
    print(
        f"Equipment: racks={stats['racks']}, crahs={stats['inrow_crahs']}+{stats['perimeter_crahs']}, "
        f"pdus={stats['pdus']}, cols={stats['columns']}, "
        f"sprinklers={stats['ceiling_sprinklers']}+{stats['in_aisle_sprinklers']}, "
        f"hangers={stats['bw_hangers']}, ct_supports={stats['ct_supports']}, taps={stats['taps']}"
    )
    print(
        f"Route lengths (m): CT={stats['ct_length_mm']/1000:.3f}, "
        f"BW={stats['bw_length_mm']/1000:.3f}, CHW={stats['chw_length_mm']/1000:.3f}, "
        f"TOTAL={stats['total_length_mm']/1000:.3f}"
    )
