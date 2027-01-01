#!/usr/bin/env python3
"""Spreadsheets: write formatted, fill a template, read by header, check.

  python3 sheets.py show FILE.xlsx                      sheets, headers, rows
  python3 sheets.py check FILE.xlsx [--template T.xlsx] what a reader cannot use

It needs openpyxl. Headers stay in row 1, so that a script can read the file.
"""
from __future__ import annotations

import copy
import math
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ERRORS = re.compile(r"^#(?:REF!|DIV/0!|VALUE!|NAME\?|N/A|NUM!|NULL!)")
TEXT_NUMBER = re.compile(r"^\s*-?\d[\d,]*(?:\.\d+)?\s*$")
key = lambda s: re.sub(r"[^a-z0-9]+", "", str(s if s is not None else "").lower())


def _number_format(values: list) -> str | None:
  """Enough decimals to show the values, at most 4. Whole numbers: General."""
  floats = [v for v in values if isinstance(v, float)]
  if not floats:
    return None
  for d in range(5):
    if all(abs(round(v, d) - v) <= 1e-9 * max(1.0, abs(v)) for v in floats):
      break
  return "#,##0" + ("." + "0" * d if d else "")


def style(ws, formats: dict | None = None) -> None:
  """Header band, borders, widths, wrap, frozen header, filter, print setup."""
  from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
  from openpyxl.utils import get_column_letter as letter
  thin = Side(style="thin", color="BFBFBF")
  formats = {key(k): v for k, v in (formats or {}).items()}
  for c, column in enumerate(ws.iter_cols(1, ws.max_column), 1):
    values = [x.value for x in column[1:]]
    form = formats.get(key(column[0].value)) or _number_format(values)
    longest = max((len(str(v)) for v in values if v is not None and not (
        isinstance(v, str) and v.startswith("="))), default=0)
    head = max((len(w) for w in str(column[0].value or "").split()), default=0)
    ws.column_dimensions[letter(c)].width = min(60, max(9, head + 3, longest + 2))
    for cell in column:
      cell.border = Border(left=thin, right=thin, top=thin, bottom=thin)
      cell.alignment = Alignment(vertical="top", wrap_text=(
          cell.row == 1 or isinstance(cell.value, str) and len(cell.value) > 45))
      if cell.row > 1 and form and (isinstance(cell.value, (int, float)) or
                                    str(cell.value or "").startswith("=")):
        cell.number_format = form
    column[0].font = Font(bold=True, color="FFFFFF")
    column[0].fill = PatternFill("solid", fgColor="1F3864")
  ws.freeze_panes = "A2"
  ws.auto_filter.ref = ws.dimensions
  ws.page_setup.orientation = "landscape"
  ws.page_setup.fitToWidth, ws.page_setup.fitToHeight = 1, 0
  ws.sheet_properties.pageSetUpPr.fitToPage = True
  ws.print_title_rows = "1:1"


def _grid(name: str, rows) -> list[list]:
  rows = list(rows)
  if not rows:
    raise ValueError(f"{name}: no rows")
  if isinstance(rows[0], dict):
    head = list(rows[0])
    for n, r in enumerate(rows, 1):
      if set(r) != set(head):
        raise ValueError(f"{name}: row {n} has other keys: {set(r) ^ set(head)}")
    rows = [head] + [[r[h] for h in head] for r in rows]
  width = len(rows[0])
  if len({key(h) for h in rows[0]}) != width:
    raise ValueError(f"{name}: a header is empty or repeated")
  for n, r in enumerate(rows, 1):
    if len(r) != width:
      raise ValueError(f"{name}: row {n} has {len(r)} cells, the header has {width}")
    for v in r:
      if isinstance(v, float) and not math.isfinite(v):
        raise ValueError(f"{name}: row {n} has {v}")
  return [[v.item() if hasattr(v, "item") else v for v in r] for r in rows]


def write_book(path: str, sheets: dict, formats: dict | None = None) -> str:
  """Writes a formatted workbook and returns what check_book says of it.

  sheets: {"Zones": [["zone_id", "area_sf"], ["Z1", 120.5]], ...}, the first row
  is the header, or a list of dicts with the same keys. A text that starts with
  "=" is a formula. formats: {"area_sf": "#,##0.0"} for some columns; the others
  get the decimals that their values need. Sheet and column names are written
  exactly as given.
  """
  from openpyxl import Workbook
  book = Workbook()
  book.remove(book.active)
  for name, rows in sheets.items():
    if not 0 < len(name) <= 31:
      raise ValueError(f"sheet name of {len(name)} characters: {name!r}")
    ws = book.create_sheet(name)
    for row in _grid(name, rows):
      ws.append(row)
    style(ws, formats)
  Path(path).parent.mkdir(parents=True, exist_ok=True)
  book.save(path)
  return "\n".join(check_book(path)) or f"OK {path}: {', '.join(sheets)}"


def _header(ws, wanted: set[str]) -> tuple[int, dict[str, int]]:
  """The row that holds the wanted headers: (row, {key: column})."""
  best = (0, 0, {})
  for r in range(1, min(ws.max_row, 40) + 1):
    cols = {}
    for c in range(1, ws.max_column + 1):
      k = key(ws.cell(r, c).value)
      if k:
        cols.setdefault(k, c)
    hit = len(wanted & set(cols)) if wanted else len(cols)
    if hit > best[0]:
      best = (hit, r, cols)
  return best[1], best[2]


def fill_template(template: str, out: str, rows: dict | None = None,
                  cells: dict | None = None) -> str:
  """Fills a template workbook and keeps its styles, widths and other sheets.

  rows: {"Zones": [{"zone_id": "Z1", "area_sf": 120.5}, ...]}. The header row is
  found by the names, wherever it is. Rows under it are replaced, up to the
  first empty row, and take the style of the first of them. cells: {"Cover!B4":
  "Rev 2"} for single cells. An unknown sheet or column is an error.
  """
  from openpyxl import load_workbook
  book = load_workbook(template)
  for name, data in (rows or {}).items():
    if name not in book.sheetnames:
      raise ValueError(f"no sheet {name!r}; the template has {book.sheetnames}")
    ws, data = book[name], list(data)
    wanted = {key(k) for r in data for k in r}
    at, cols = _header(ws, wanted)
    if wanted - set(cols):
      raise ValueError(f"{name}: no column for {sorted(wanted - set(cols))}; "
                       f"the header has {[ws.cell(at, c).value for c in cols.values()]}")
    width = ws.max_column
    old = 0
    while any(ws.cell(at + 1 + old, c).value not in (None, "") for c in range(1, width + 1)):
      old += 1
    below = at + 1 + old
    if len(data) > old and any(
        ws.cell(r, c).value not in (None, "")
        for r in range(below, at + len(data) + 2) for c in range(1, width + 1)):
      ws.insert_rows(below, len(data) - old)  # keep the notes under the table
    looks = [copy.copy(ws.cell(at + 1, c)._style) for c in range(1, width + 1)]
    for r in range(at + 1, at + 1 + max(old, len(data))):
      for c in range(1, width + 1):
        ws.cell(r, c).value = None
        if r <= at + len(data):
          ws.cell(r, c)._style = copy.copy(looks[c - 1])
    for n, row in enumerate(data, at + 1):
      for k, v in row.items():
        ws.cell(n, cols[key(k)]).value = v
  for where, value in (cells or {}).items():
    name, _, ref = where.rpartition("!")
    if name not in book.sheetnames:
      raise ValueError(f"no sheet {name!r}; the template has {book.sheetnames}")
    book[name][ref] = value
  book.save(out)
  return "\n".join(check_book(out, template)) or f"OK {out}"


def read_rows(path: str, sheet: str | None = None, columns: list | None = None,
              values: bool = True) -> list[dict]:
  """The rows of a sheet as dicts. It finds the header row itself: the row with
  the given column names, or the row with the most cells. values=False gives
  the formulas and not their stored results."""
  from openpyxl import load_workbook
  book = load_workbook(path, data_only=values)
  ws = book[sheet] if sheet else book.worksheets[0]
  at, cols = _header(ws, {key(c) for c in columns or []})
  names = {c: str(ws.cell(at, c).value).strip() for c in cols.values()}
  out = []
  for r in range(at + 1, ws.max_row + 1):
    row = {n: ws.cell(r, c).value for c, n in names.items()}
    if any(v not in (None, "") for v in row.values()):
      out.append(row)
  return out


def recalculate(path: str) -> bool:
  """Stores the results of the formulas with LibreOffice. False if absent."""
  office = shutil.which("soffice") or shutil.which("libreoffice")
  if not office:
    return False
  with tempfile.TemporaryDirectory() as d:
    subprocess.run([office, "--headless", "--convert-to", "xlsx", "--outdir", d, path],
                   capture_output=True, timeout=180)
    made = Path(d) / (Path(path).stem + ".xlsx")
    if not made.is_file():
      return False
    shutil.move(str(made), path)
  return True


def check_book(path: str, template: str | None = None) -> list[str]:
  """What a script cannot read: error values, formulas with no stored result,
  numbers stored as text, empty sheets, and what the template has and the file
  has not (sheets, headers)."""
  from openpyxl import load_workbook
  book, stored = load_workbook(path), load_workbook(path, data_only=True)
  out = []
  for ws in book.worksheets:
    if ws.sheet_state != "visible":
      continue
    bad, bare, text, filled = [], [], [], 0
    for row in ws.iter_rows():
      for c in row:
        v = c.value
        if v in (None, ""):
          continue
        filled += 1
        if isinstance(v, str) and v.startswith("="):
          got = stored[ws.title][c.coordinate].value
          if got is None:
            bare.append(c.coordinate)
          elif ERRORS.match(str(got)):
            bad.append(c.coordinate)
        elif isinstance(v, str) and ERRORS.match(v):
          bad.append(c.coordinate)
        elif isinstance(v, str) and TEXT_NUMBER.match(v) and c.row > 1:
          text.append(c.coordinate)
    if not filled:
      out.append(f"{ws.title}: the sheet is empty")
    if bad:
      out.append(f"{ws.title}: error values in {', '.join(bad[:8])}")
    if bare:
      out.append(f"{ws.title}: {len(bare)} formulas have no stored result "
                 f"({', '.join(bare[:5])}): a script reads them as empty. Run "
                 "sheets.recalculate(path), or write the numbers and keep the "
                 "formula in a note column")
    if text:
      out.append(f"{ws.title}: {len(text)} numbers are stored as text "
                 f"({', '.join(text[:5])}): right only for IDs")
  if template:
    base = load_workbook(template)
    for ws in base.worksheets:
      if ws.title not in book.sheetnames:
        out.append(f"the template's sheet {ws.title!r} is missing")
        continue
      _, cols = _header(ws, set())
      _, have = _header(book[ws.title], set(cols))
      if set(cols) - set(have):
        out.append(f"{ws.title}: the template's columns {sorted(set(cols) - set(have))} are missing")
  return out


if __name__ == "__main__":
  a = sys.argv[1:]
  if len(a) < 2 or a[0] not in ("show", "check"):
    print(__doc__)
    sys.exit(2)
  if a[0] == "check":
    found = check_book(a[1], a[a.index("--template") + 1] if "--template" in a else None)
    print("\n".join(found) or f"OK {a[1]}")
    sys.exit(1 if found else 0)
  from openpyxl import load_workbook
  for sheet in load_workbook(a[1], read_only=False).worksheets:
    rows = read_rows(a[1], sheet.title)
    print(f"## {sheet.title}: {len(rows)} rows | " + " | ".join(rows[0] if rows else []))
    for row in rows[:5]:
      print("  " + " | ".join(str(v) for v in row.values()))
