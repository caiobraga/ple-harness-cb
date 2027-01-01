Built and verified the coordinated IFC4 data-hall model for `hall_seed000_d000` (`MDC-2026-014`) from all seven drawing sheets (`A-101`, `A-301`, `A-601`, `A-602`, `M-101`, `E-101`, `F-101`).

### Deliverables
- `output/solution.py` — Self-contained generator (`ifcopenshell==0.8.4` + `numpy` only, no runtime image reading, deterministic, ~2.4 s) writing IFC4 to `sys.argv[1]` (default `output/model.ifc`).
- `output/model.ifc` — Generated IFC4 model (`MILLIMETRES` project units, SI-metre placement matrices, 2D profile points only, `IfcProject → IfcSite → IfcBuilding → IfcBuildingStorey`, `Pset_DCM_*` property sets).
- `output/reconciliation.json` — Drawing-note reconciliation log covering 13 numeric clearance, size, elevation, and spacing constraints from the seven sheets.

### Modelled Hall & Equipment
- **Slabs**: Access floor `Z=[-35, 0]`, structural floor slab `Z=[-1100, -900]`, ceiling slab `Z=[3600, 3800]` (27000 × 21000 mm).
- **Columns**: 6 `IfcColumn`/`COLUMN` (`COL-A1..C2`, 600 × 600 × 3600 mm) at X = 8400, 16800, 25200 and Y = 8400, 16800.
- **Racks**: 128 `IfcFurniture`/`USERDEFINED`/`"Rack"` (119 `C1` 600×1200×2000 + 9 `N1` 800×1200×2000) across Rows A–F with accumulated bay sequences, omitted structure bays, spare positions, common west edge X=1800, common cross-aisle east edge X=11400, and footprint-centred facing rotations (A/C/E `SOUTH`, B/D/F `NORTH`).
- **CRAHs**: 22 `IfcUnitaryEquipment`/`AIRCONDITIONINGUNIT` — 4 perimeter (`CRAH-01..04` at tiles `B01`, `P01`, `AC01`, `AQ01`, facing `NORTH`) and 18 in-row (`CRAH-A01..F03`, facing per row).
- **PDUs**: 6 `IfcElectricDistributionBoard`/`USERDEFINED`/`"PDU"` (`PDU-01..06`, 762 × 813 × 1959 mm), positioned 1800 mm east of each row's east end (X = 21000, 21600, 21200, 21600, 21000, 22000) with front flush to the served row.
- **Containment**: `CAC-BC` and `CAC-DE` — 4 roof panels (`IfcBuildingElementProxy`/`USERDEFINED`/`"ContainmentRoof"`, 1400 × 55.5 mm, `Z=[2000, 2055.5]`, X=`[1800, 10200]` & `[11400, 19800]`) and 8 flush exterior end doors (`IfcDoor`/`DOOR`, 60 × 1200 × 2055.5 mm).
- **Sprinklers**: 79 `IfcFireSuppressionTerminal`/`SPRINKLER` — 63 ceiling heads on 3000 mm grid from `(1500, 1500)` at deflector `Z=3574.6` (relocated clear of `COL-B2`/`COL-C2` to `(16420, 16500)` and `(25500, 16420)`) and 16 in-aisle heads under `CAC-BC`/`CAC-DE` at `Z=1890`.
- **Diagnostics**: 47 `BuswayHanger` rods (≤ 1500 mm spacing, ≥ 565 mm horizontally clear of ceiling heads), 33 under-floor `TraySupport` pedestals, and 6 `BuswayTap` boxes (one per row within `Z=[2950, 3097]`).

### Routed Services (total length `236.626 m`)
All three services enter cleanly at `(0, 9900)` with zero overhang west of X=0, flush-trimmed straight axis-aligned segments extruded along their run axis, zero crossings, and zero risers through the clear-height band:
- **Telecom cable tray `CT-1`** (`IfcCableCarrierSegment`/`CABLETRAYSEGMENT`, 683 × 127 mm): **69.234 m**, 4 segments in under-floor plenum `Z=[-200, -73]` (38 mm below panel underside, 700 mm above slab).
- **Power busway `BW-1`** (`IfcCableSegment`/`BUSBARSEGMENT`, 128 × 147 mm): **70.344 m**, 4 segments overhead high tier `Z=[2950, 3097]` (477.6 mm clear below ceiling deflectors, 17.6 mm below the 460 mm standoff plane).
- **Chilled-water pipe `CHW-1`** (`IfcPipeSegment`/`RIGIDSEGMENT`, DN100 bare OD 114.3, modeled at full ASTM C585 insulated OD 168.3 mm): **97.048 m**, 6 segments overhead low tier `Z=[2645.97, 2814.03]` (centerline `Z=2730`), serving all 6 rows via hot aisles (Y=4200, 9600, 15000) and all 4 perimeter CRAHs via south gallery (Y=1800 to X=25800).

### Verification Results
- `ifcopenshell.validate(..., express_rules=True)`: **0 issues** (`IFC4`, length scale `0.001`, `0` non-2D profile points).
- **All-pairs AABB clashes (> 2.0 mm)** across all 356 extracted `ifcopenshell.geom` solids: **0**.
- **Facing rotations**: **0 errors** across all racks, CRAHs, and PDUs.
- **Connectivity**: `CT-1` 4/4, `BW-1` 4/4, `CHW-1` 6/6 connected (`0.00 mm` solid gap to `(0, 9900)`); MST centerline junction gaps: `CT=341.50 mm` (`W/2`), `BW=64.00 mm` (`W/2`), `CHW=84.40 mm` (`R_ins`).
- **Coverage & reach**: **100.0%** of every row A–F covered within 2500 mm (in 2D XY, 3D to rack top, and 3D to rack midpoint) by all three services; worst `CHW-1` distance to any of the 22 CRAHs is `1715.9 mm` 2D / `2377.7 mm` 3D midpoint.
- **Code margins**: `CT–BW` max-axis separation `3023.0 mm` (≥ 300), `CHW–BW` min 3D gap `135.97 mm`, `CHW` clear above 2600 by `45.97 mm`, `BW` below ceiling deflector standoff by `17.60 mm`, `CHW` PDU dedicated-space violations `0` (min XY gap `515.85 mm`), `BW` max hanger spacing `1500.0 mm`.
- **Determinism & CLI**: verified custom output paths `/tmp/m1.ifc` and `/tmp/m2.ifc` produce matching models (`6267` entities). Temporary diagnostic files in `/tmp/` were removed.