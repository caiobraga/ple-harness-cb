# ptools

Deterministic helper tools that the harness copies into the task container
(under `/tmp/ptools/`) and that the model runs with the container's own
`python3`. They make no model calls and need no network.

| Tool | What it does |
| --- | --- |
| `doc_index.py` | Turns a project folder into a searchable text index: PDF (PyMuPDF, pdfplumber or `pdftotext`, whichever the container has), DOCX, XLSX (openpyxl or a standard-library reader), EML, DXF (text, callouts and layers with their positions), IFC (header and entity counts) and plain text. Prints an inventory with the revision, dates and stale flags of each file, and marks older revisions of the same document. `search` returns matches with `file p.N L.M` references; `show` prints one file by page range. |
| `make_docx.py` | Writes a .docx from simple Markdown (headings, bullets, numbered items, tables, bold) with the standard library only, for an image without python-docx. Word, LibreOffice, python-docx and macOS textutil read the result. |
| `ask_check.py` | Memo mode: looks in the delivered files for the words that prove each point that the task asks for, and lists the points with no proof. |
| `check_register.py` | Reads a register of requirements (.xlsx or .csv, also in a .zip) and reports the rows that join several documents, clauses or values, the rows with no number, and the current documents that no row cites. It does not say which requirements govern. |
| `limits.py` | Records each hard limit with its value, limit, unit and source, prints the margins, and ends with an error if one fails, is not finite or has no source. |
| `catalog.py` | The catalogue: one card for each tool (use, pitfall, tested example, signature), a search, and the selection for a task. |
| `sheets.py` | Formatted workbooks from rows, templates filled by column name, tables read by header, and a check for what a script cannot read. |
| `word_docs.py` | Outline and completeness check of a .docx, and text changes that keep the format. |
| `dxf_draw.py` | DXF plans: layers, closed zones with a label inside, grids, dimensions, tables, and a check of the file. |
| `ifc_model.py` | IFC4 models with solids, properties and systems. Runs meet at their faces and do not overlap. |
| `formulas.py` | Units, rounding, load combinations, sections, beams, pipes, channels, pumps, voltage drop, fault current, soil stress and settlement, volumes, present value, critical path, grid convergence. |
| `check_names.py` | Names in the delivered tables that the documents write in another way (SCREW for SCREW-10). |
| `check_columns.py` | What the task says of each delivered column, next to the first values. |
| `site_check.py` | Lays a route or a point on a DXF plan: what it crosses, angles, clear distances. |
| `cross_tables.py` | Compares the delivered tables with each other. |
| `guides.py` | The work guides and the choice for a task. |
| `drawing_set.py` | Markups of a drawing set, references between sheets, sheets that a change affects. |
| `rules.py` | The sentences that decide between documents: precedence, withdrawn, void, exceptions. |
| `limit_cover.py` | The limits that the project's documents state ("must not exceed", "not less than") and that no line of `/tmp/check_limits.py` compares. `limits.py` calls it. |
| `clash.py` | Overlaps between the solids of an IFC model (separating axes on convex parts), equipment and runs that touch a wall, a column or another service side by side with no gap, elements with no usable shape, and the separate groups of each network. It needs numpy, and reads extruded solids without ifcopenshell. |
| `ifc_plain.py` | Writes IFC4 for `ifc_model.py` and reads extruded solids with the standard library only. It says why a solid cannot be built (crossed outline, no depth, a REAL written as an integer, a missing reference). |
| `hydraulics.py` | Weirs, orifices, pond routing, runoff and unit hydrographs (SCS), culverts, hydraulic jump. Each function states its equation and units. |
| `sequence.py` | The order of steps: finds loops (each step waits for the next) and needs that no step meets. |
| `snapshot.py` | Records the size and SHA-1 of each input file at the start (and copies them if they fit in 200 MB), reports inputs that changed or were deleted, and backs up and restores deliverables around the review turn (the restore is atomic). |

## doc_index usage

```bash
python3 /tmp/ptools/doc_index.py build <project folder>   # inventory; index in /tmp/doc_index
python3 /tmp/ptools/doc_index.py search "design wind speed|exposure" -C 2
python3 /tmp/ptools/doc_index.py show A-100_Site_Plan_RevB.dxf
python3 /tmp/ptools/doc_index.py show Criteria_Rev2.pdf --pages 3-4
```

## Measured on the dev set (local, no model)

- 36-file structural package: 2.4 s, all 4 older revisions found.
- 98-file office package: 5 s under amd64 emulation, with
  `pdftotext` only; the inventory is about 9 KB (about 2,500 tokens).
- In a bare `python:3.11-slim` image, DOCX, XLSX, DXF and text still work; PDF
  needs one of the three extractors. Every dev task with PDFs has at least one.

The tools are general: nothing in them names or detects a specific task.

## Design review helpers

Read the docstrings in engineering.py for signatures and conventions. Supply the project's own limits and units. A positive margin is spare capacity. Check the sign convention separately for sight_clearance, where a negative value means an obstruction.

- Pass explicit pairs to phase_margins for every active phase. Derive nodes from actual geometry before checking reachability. Use sight_clearance on opaque crossings only.
- Screen uniform grids with shoring_options. Check edge panels and concentrated loads separately. Combine all shore_blocks before calling calendar.
- Check each change of material with conduit_margins. Source fill and jamming limits from applicable documents. Thermal and pulling limits need independent checks.
- Give progressive_charge cumulative thresholds and rates as fractions. Apply waste, escalation and tax only to costs covered by their own clauses.

## Comparing and reopening outputs

Use `compare_designs(candidates, margins, cost, limit=1000)` when an early design fails. It returns the least costly feasible result seen, counts by violated constraint, and the number checked. A candidate can violate several constraints. Keep the names and units of constraints constant. A missing best result only means that this sample failed.

Use `reconcile(expected, exported)` on keys read back from the finished deliverable. Compound keys such as (phase, tag) can distinguish legitimate repeated labels. Both the missing and excess maps must be empty for exact coverage.

## V13 independent checks

Use review.py with the governing project inputs. Call coverage with mandatory
requirement and scope pairs extracted independently from the brief. Use separate
records for a trigger and its implementation. For geometry call phase_conflicts
on the exported routes and footprints. Use cumulative route distances for pulls.
Check other obligations such as tension, sight lines, anchorage and end connections
independently. Use sensitivity on a disposable copy with a real formula engine.
A cache only preserves the last computed values. See devtools/test_v13.py.
