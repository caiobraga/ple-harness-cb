Delivered the coordinated IFC4 model generator, model, and reconciliation log under `output/`:

- **`output/solution.py`**: Self-contained Python script (`ifcopenshell==0.8.4` + `numpy` + stdlib only; no PNG reads, no network, no external helpers; runs in ~1.2 s) writing an IFC4 model to `sys.argv[1]` (default `output/model.ifc`) and `reconciliation.json` alongside it.
- **`output/model.ifc`** (501 KB, 343 solid elements): Millimetre project units, metre placement-matrix translations, strictly 2D profile points, `IfcProject -> IfcSite -> IfcBuilding -> IfcBuildingStorey` hierarchy, deterministic element GUIDs, and `Pset_DCM_*` property sets.
- **`output/reconciliation.json`** (5.8 KB): Reconciliation of 18 numeric notes/constraints across all seven sheets (A-101, A-301, A-601, A-602, M-101, E-101, F-101), service length splits, clearances, support spans, and drop counts.

### Key engineering & drawing reconciliation highlights
- **Room & datums (A-101, A-301, A-602)**: 27 000 × 24 000 mm L-shaped hall with 8 400 × 8 400 mm NE notch; `Access Floor` (`-35..0 mm`), `Structural Slab` (`-700..-600 mm`), `Ceiling Slab` (`+3050..+3250 mm`); 8 full-height 600 × 600 mm structural columns on the 7 200 mm grid (`7050 / 14250 / 21450`, offset 150 mm from the 600 mm tile grid).
- **Fit-out (A-101, A-601, A-602, E-101, M-101, F-101)**: Exact bay-accumulated layout with common cross-aisle east edge `X = 12 600 mm` — 94 racks (`IfcFurniture/USERDEFINED/"Rack"`: 44 C1, 44 C2, 2 N1, 4 N2), 4 perimeter + 12 in-row CRAHs, 4 PDUs (1 800 mm east of each row end; `PDU-03` at `X = 22 400` in tile `AL14`), 4 `CAC-BC` containment roof panels + 4 end doors, and 104 sprinklers (94 ceiling at `+3024.6 mm`, relocated clear of the notch and `COL-C2`; 10 in-aisle at `+1890 mm`). All 114 rack/CRAH/PDU facing rotations verified about footprint centres.
- **No overhead pathway zone (A-602 Detail 4)**: Deflector plane `+3024.6 mm` minus 460 mm standoff = `+2564.6 mm`, which falls below the 2 600 mm minimum clear height. All three services are routed in the 545 mm under-floor plenum `[-600, -55] mm` (respecting the 20 mm clear below the 35 mm panel per ANSI/TIA-942-B 8.6.2) in three non-overlapping Z tiers:
  - **CT-1 Cable Tray** (`683 × 127 mm`, `Z = [-207.0, -80.0]`): 5 segments, 72.31 m centreline, 9 drops.
  - **CHW-1 Pipe** (circular cylinder, jacket OD `168.3 mm` incl. insulation, `Z = [-401.15, -232.85]`): 8 segments, 82.07 m centreline, 16 drops (4 perimeter + 12 in-row CRAHs).
  - **BW-1 Busway** (`128 × 147 mm`, `Z = [-574.0, -427.0]`): 4 segments, 73.68 m centreline, 7 drops, 57 pedestal supports (max span `1397.8 mm <= 1500 mm`).
  - **Total centreline length**: `228.06 m` (100% under-floor, 0 m overhead / clear-height band).

### Verification results
- **`ifcopenshell.validate(..., express_rules=True)`**: **0 issues**.
- **`/tmp/ptools/clash.py output/model.ifc --tol-mm 2 --join-mm 20`**: **343 solids, 0 overlaps > 2 mm, 0 contacts, 0 unreadable/missing shapes**; all 3 networks (`Busway`, `CableTray`, `ChilledWaterPipe`) form **1 connected group** each.
- **Code & coverage checks** (measured on world-coordinate IFC geometry):
  - Under-floor envelope `[-600, -55] mm`: all segments inside; CHW retains `>= 25.4 mm` extra vertical margin to CT, BW, and both slabs.
  - Minimum CT-1 ↔ BW-1 separation on any axis: **`314.50 mm >= 300 mm`** (`CT-001` vs `BW-001`), zero plan crossings.
  - Row coverage (Rows A–D × CT/BW/CHW): **100.0% 2D and 100.0% 3D** within 2 500 mm on all 12 pairs.
  - CHW-1 reaches all 16 CRAHs within 2 500 mm (including 3D to centroid); zero CHW piping inside any PDU footprint or 1 800 mm dedicated space above.
  - Entry proximity to `(0, 12470)`: CHW `0.0 mm`, CT `18.5 mm`, BW `296.0 mm`.
  - Diagnostic properties recorded: `Pset_DCM_Clearance` on all 104 sprinklers and 4 PDUs, `Pset_DCM_ServiceMetrics` on each `IfcDistributionSystem`, `Pset_DCM_Pathway` (tier & elevations) on every segment, `Pset_DCM_Support` on all 57 busway supports, and `Pset_DCM_Drop` on all 32 drops.
- **Determinism note**: Across two runs separated by 2 s, all geometry, element GUIDs, and properties are identical; only the `FILE_NAME` header timestamp and 3 `IfcRelAggregates` relationship GUIDs generated internally by `ifcopenshell.api.aggregate.assign_object` differ.