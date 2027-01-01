Updated `output/solution.py` and regenerated `output/model.ifc` (and `output/reconciliation.json`) to eliminate all 13 same-service corner/tee overlaps and all 7 wall contact items while preserving every document-fixed position.

### Changes in `output/solution.py`
- **Butt-jointed same-service segments (`JOINT_GAP_MM = 1.0`)**: trimmed intersecting tray, busway, and pipe segments to end `1.0 mm` shy of the adjacent segment's face (no overlap, well within the `20 mm` network-joining threshold):
  - `CT-1`: `CT-1-01` ends at `x = 257.5` (`1 mm` west of `CT-1-02`); `CT-1-02` and `CT-1-03` stop `1 mm` outside `CT-1-04`/`CT-1-05`, which extend to `x = 258.5` (`50,104.5 mm` total).
  - `BW-1`: `BW-1-01`, `BW-1-04`, and `BW-1-05` span to `x = 22364.0`; `BW-1-02` and `BW-1-03` stop `1 mm` inside their faces (`74,102.0 mm` total).
  - `CHW-1`: `CHW-1-01` ends at `x = 1114.85`, `CHW-1-02` starts at `x = 1285.15`, `CHW-1-03` spans `y = 12554.15..7635.15`, `CHW-1-04` spans `y = 7464.85..1485.15`, and `CHW-1-05`/`CHW-1-06` start at `x = 1115.85` (`77,496.7 mm` total).
  - Combined centerline length: **`201,703.2 mm`** (`201.70 m`).
- **Wall clearance (`wall_gap = 5.0 mm`)**: shifted the six perimeter walls outward by `5 mm` (leaving `WALL-W` at `x = -205..-5` and `WALL-S` at `y = -205..-5`, keeping `WALL-N2` at `x = 18805..27205, y = 15605..15805` and `WALL-E2` at `x = 18605..18805, y = 15600..24000`) so the document-fixed entry faces (`x = 0.0`) and perimeter CRAHs (`y = 0.0..900.0`) stay exact with a `5 mm` gap to the walls.

### Verification Results
- `python3 /tmp/ptools/clash.py output/model.ifc` (exit `0`):
  - `CLASH: 613 solids, 0 overlaps deeper than 2 mm, 2 to look at, 0 with no shape`
  - `0` `CONTACT` items.
  - `NETWORK`: `CableTray_CT1` (`5` elements, **`1` group**), `Busway_BW1` (`5` elements, **`1` group**), `CHW_Pipe_DN100` (`6` elements, **`1` group**).
  - The 2 `LOOK AT` notices are the non-convex L-shaped `Access Floor` bbox against `WALL-E2` (`x = 18605..18805, y = 15600..24000`) and `WALL-N2` (`x = 18805..27205, y = 15605..15805`), both verified strictly `>= 5 mm` outside the L-shape interior.
- `ifcopenshell.validate(..., express_rules=True)`: **`0` issues**.
- `100.0%` centerline row coverage on all 4 rows for all 3 services; `CHW-1` max CRAH center distance = `1615.0 mm` (≤ `2500 mm`); `min CT-1/BW-1 separation = 464.5 mm`; `BW-1` max support span = `1379.0 mm`.