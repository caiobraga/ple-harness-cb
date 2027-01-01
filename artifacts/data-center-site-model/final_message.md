Delivered `submission/model.ifc` — an ISO-10303-21 IFC4 BIM model (141 entities, 43 unique IFC4 GUIDs, 10,202 bytes, pure ASCII/LF) containing the phased `p6_002` data-center campus design and embedded `DCD_Networks` JSON payload.

### Campus Layout (`submission/model.ifc`)

All 7 program buildings are modeled as `IfcBuilding` entities aggregated under `IfcSite` (`SITE_p6_002`), each with a CCW rectangular `'Body'/'SweptSolid'` `IfcExtrudedAreaSolid` (`IfcCartesianPointList2D` + `IfcIndexedPolyCurve` + `IfcArbitraryClosedProfileDef`), identity `IfcLocalPlacement`, aggregated `IfcBuildingStorey` entities, and a complete `DCD_Layout` property set (`LayoutId`, `LayoutType`, `Phase`, `HeightM`, `GrossFloorAreaM2`).

| ID | Type | Phase | Footprint `[x0, y0, x1, y1]` (m) | Area (m²) | Aspect | Z range (m) | Storeys (m) | GFA (m²) |
|---|---|---:|---|---:|---:|---|---|---:|
| `DH_P1` | `data_hall` | 1 | `[154, 187, 230, 247]` | 4,560 | 1.27 | `[0, 8]` | `0, 4` | 9,120 |
| `DH_P2` | `data_hall` | 2 | `[54, 194, 130, 254]` | 4,560 | 1.27 | `[0, 8]` | `0, 4` | 9,120 |
| `SUB` | `substation` | 1 | `[258, 168, 300, 193]` | 1,050 | 1.68 | `[0, 7.5]` | `0` | 1,050 |
| `CTP` | `cooling_plant` | 1 | `[258, 196, 300, 216]` | 840 | 2.10 | `[0, 4]` | `0` | 840 |
| `BRM` | `berm` | 1 | `[246, 222, 302, 234]` | 672 | 4.67 | `[0, 11]` | `0` | 672 |
| `GEN` | `generator_yard` | 1 | `[262, 245, 300, 261]` | 608 | 2.38 | `[0, 3]` | `0` | 608 |
| `RET` | `stormwater_retention` | 1 | `[90, 25, 140, 70]` | 2,250 | 1.11 | `[-0.3, 0]` | `0` | 2,250 |

### Networks (`DCD_Networks` on `IfcSite`)

- **Roads (`width_m = 6.0`)**: Single south-frontage entrance at `[180.0, 0.0]` running north through the upland corridor between `WET1` and `WET2`.
  - `RD_P1` (phase 1, 312.0 m): `[[180, 0], [180, 179], [242, 179], [242, 246], [246, 246]]`
  - `RD_P2` (phase 2, 59.0 m): `[[180, 179], [180, 183], [140, 183], [140, 198]]`
- **MV power (`width_m = 0.0`)**: Connected directly at `[257.5, 190.0]` (`0.5 m` west of `SUB`, disjoint from all building footprints and outside wetland buffers).
  - `MV_UTIL_SUB` (phase 1, 117.5 m): `[[320, 195], [302, 195], [302, 165], [257.5, 165], [257.5, 190]]`
  - `MV_SUB_DH1` (phase 1, 27.0 m): `[[257.5, 190], [230.5, 190]]`
  - `MV_SUB_DH2` (phase 2, 139.51 m): `[[257.5, 190], [250, 185], [130.5, 185], [130.5, 196]]`
- **Graph**: 9 nodes (`DH_P1`, `DH_P2`, `SUB`, `GEN`, `CTP`, `BRM`, `RET`, `GATE`, `UTIL`), 8 edges (`utility_feed` `UTIL–SUB`, `power_feed` `SUB–DH_P1` and `SUB–DH_P2`, and `vehicle_access` edges).

### Verification Summary (standalone round-trip parse of `submission/model.ifc`)

No `ifcopenshell` or oracle server is available in this blind environment, so `submission/model.ifc` was parsed back from raw STEP text and checked end-to-end with custom Python scripts in `/tmp/` (0 errors, 0 warnings; workspace left clean):

- **IFC4 gates & semantics**: sequential `#1..#141`, exact entity arities, zero dangling references, valid unique 22-char GUIDs, SI `METRE`/`SQUARE_METRE`/`CUBIC_METRE` units, `FILE_SCHEMA(('IFC4'))`, no `BoundingBox`, exact `GrossFloorAreaM2` and `HeightM` match, valid unique storey elevations inside solid Z-ranges, valid `DCD_Networks` JSON (1,382 chars in `IFCTEXT`).
- **Setbacks & coverage**: non-exempt buildings `≥ 19.0 m` from lot lines (`BRM` `18.0 m`, `RET` `25.0 m`); coverage `11,618 m²` = `12.97%` (`13.72%` incl. `BRM`, limit `15.1%`).
- **Wetlands (`WET1`, `WET2`)**: all buildings `≥ 12.6 m` (`≥ 8 m`); road centerlines `≥ 11.49 m` (road edges `≥ 8.49 m`, outside the 8 m buffer); MV lines `≥ 9.53 m`.
- **Hazard separation (Class H-1)**: `GEN` gaps `DH_P1 = 32.0 m`, `DH_P2 = 132.0 m`, `SUB = 52.0 m`, `CTP = 29.0 m` (limit `28 m`).
- **Stormwater retention**: `2,250 m²` vs `1,633.6 m²` required (`1,712.9 m²` incl. `BRM`).
- **Access & connectivity**: single entrance at `[180, 0]`; Phase 1 access `≤ 16.0 m`, full build-out `≤ 16.0 m` (limit `18 m`); all segments `≥ 4.0 m` (limit `0.5 m`); all MV lines connected at `0.0 m` and `0.5 m` from served buildings with no cross-phase or same-phase footprint crossings.
- **Noise (limit `42.35 dB(A)`)**: Phase 1 `R1 = 36.16`, `R2 = 36.78 dB(A)`; full build-out `R1 = 36.70`, `R2 = 37.01 dB(A)` (`DH_P1` blocks `GEN`/`CTP` to `R1`; `BRM` blocks `GEN` and `SUB` blocks `CTP` to `R2`).
- **Visual screening (`1.7 m` eye height)**: `0/257` sampled `GEN` perimeter/corner/centroid points (base to roof) unblocked in Phase 1 and full build-out from both `R1` (`DH_P1`) and `R2` (`BRM`).
- **MV length & costs**:
  - Phase 1: MV `144.50 m` (`≥ 94.35 m` max straight-line), road `312.00 m`, weighted cost `238.10` (cap `314`).
  - Full build-out: MV `284.01 m` (`≥ 191.99 m` max straight-line), road `371.00 m`, weighted cost `395.31` (cap `473`, reference `454.7`).
- **Heights & GFA (Addendum A)**: all structures `≤ 11.0 m` (incl. `BRM`, limit `13.8 m`); `DH_P1`/`DH_P2` 2 storeys at `4.0 m` floor-to-floor (`[3.2, 5.5] m`), `GFA = 9,120 m²` (`≥ 7,200 m²`).