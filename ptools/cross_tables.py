#!/usr/bin/env python3
"""The delivered tables and texts compared with each other.

  python3 cross_tables.py output/submission.zip [--since FILE]
  python3 cross_tables.py FOLDER --since FILE

It reports, for the tables (.xlsx, .csv) of one delivery:
  DIFFERENT VALUE   one ID has two values under the same column name
  NOT IN BOTH       tables that use one ID column, and the IDs that only one has
  LISTED            a cell that lists IDs of another table: IDs that are not there,
                    and the IDs there that no cell lists
  TOTAL             a row called total that is not the sum of the rows above it
It does not know which side is correct, or if a difference is intended.
Standard library, and openpyxl for .xlsx.
"""
from __future__ import annotations

import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import check_columns as cc  # noqa: E402

ID = re.compile(r"(?i)(?:^|_|\b)(?:id|number|no|tag|mark|item|sheet|code|designation)$")
SHOWN = 24
norm = lambda s: re.sub(r"[^a-z0-9]+", "_", str(s or "").lower()).strip("_")


def value(v):
  s = str(v if v is not None else "").strip()
  try:
    return round(float(s.replace(",", "")), 6)
  except ValueError:
    return s.lower()


def same(a, b) -> bool:
  if isinstance(a, float) and isinstance(b, float):
    return abs(a - b) <= 0.005 * max(abs(a), abs(b), 1e-9)
  return a == b


def load(paths, since=0.0):
  out = []
  for p in paths:
    files = [p] if os.path.isfile(p) else [
        os.path.join(d, f) for d, _, fs in os.walk(p) for f in fs if f.lower().endswith(cc.KINDS)]
    for f in files:
      if os.path.getmtime(f) > since:
        with open(f, "rb") as fh:
          out += [(place, [norm(h) for h in head], rows)
                  for place, head, rows in cc.sheets(fh.read(), f)]
  return out


def keyed(head, rows):
  """(key columns, {key: row}) with the ID columns that name one row, or None."""
  ids = [i for i, h in enumerate(head) if h and ID.search(h)]
  first = [i for i, h in enumerate(head) if h in ("package", "phase", "case", "scenario")]
  for cols in [first + [i] for i in ids] + ([first + ids[:2]] if len(ids) > 1 else []):
    table = {}
    for r in rows:
      if max(cols) < len(r) and str(r[cols[-1]] or "").strip():
        table.setdefault(tuple(str(value(r[c])) for c in cols), []).append(r)
    if len(table) > 1 and all(len(x) == 1 for x in table.values()):
      return cols, {k: x[0] for k, x in table.items()}
  return None


def listed(tables, known) -> list[str]:
  """Cells such as "S-101; S-102" against the table that has these IDs."""
  out = []
  for place, head, rows in tables:
    group = head.index("package") if "package" in head else None
    for p2, h2, c2, t2 in known:
      if p2 == place:
        continue
      grouped = group is not None and len(c2) > 1 and h2[c2[0]] == "package"
      if len(c2) > 1 and not grouped:
        continue
      cells, columns = {}, []
      for i, h in enumerate(head):
        if not h or i == group:
          continue
        got = {}
        for r in rows:
          g = str(value(r[group])) if grouped and group < len(r) else ""
          for t in re.split(r"[;,|\n]+", str(r[i] if i < len(r) and r[i] is not None else "")):
            if t.strip():
              k = (g, str(value(t))) if grouped else (str(value(t)),)
              got.setdefault(k, r)
        several = any(re.search(r"[;,|]", str(r[i])) for r in rows if i < len(r) and r[i])
        if several and len(got) > 2 and sum(k in t2 for k in got) >= 0.6 * len(got):
          columns.append(h)
          cells.update(got)
      if not columns:
        continue
      absent = sorted(k for k in cells if k not in t2)
      unlisted = sorted(k for k in t2 if k not in cells)
      say = lambda ks: ", ".join(" ".join(k).strip() for k in ks[:8]) + (
          f" and {len(ks) - 8} more" if len(ks) > 8 else "")
      name = f"{place} {'+'.join(columns)}"
      if absent:
        out.append(f"LISTED: {name} lists IDs that {p2} does not have: {say(absent)}")
      if unlisted and len(unlisted) <= 0.2 * len(t2):
        out.append(f"LISTED: {p2} has IDs that no cell of {name} lists: {say(unlisted)}")
  return out


def report(tables) -> list[str]:
  known = [(place, head, *k) for place, head, rows in tables if (k := keyed(head, rows))]
  diffs, sets = [], []
  for i, (p1, h1, c1, t1) in enumerate(known):
    for p2, h2, c2, t2 in known[i + 1:]:
      if [h1[c] for c in c1] != [h2[c] for c in c2]:
        continue
      both = set(t1) & set(t2)
      if len(both) < 2:
        continue
      for h in dict.fromkeys(h1):
        if not h or h not in h2 or h1.index(h) in c1:
          continue
        a, b = h1.index(h), h2.index(h)
        bad = [k for k in sorted(both) if a < len(t1[k]) and b < len(t2[k])
               and not same(value(t1[k][a]), value(t2[k][b]))]
        if bad:
          k = bad[0]
          diffs.append(f"DIFFERENT VALUE: {h}, {len(bad)} of {len(both)} IDs, {p1} against {p2}: "
                       f"{' '.join(k)} has {str(t1[k][a])[:50]!r} and {str(t2[k][b])[:50]!r}")
      only1, only2 = sorted(set(t1) - both), sorted(set(t2) - both)
      # one table that holds a part of the other is a usual, intended form
      if only1 and only2 or 0 < len(only1 or only2) <= 0.2 * len(both):
        say = lambda ks: ", ".join(" ".join(k) for k in ks[:8]) + (
            f" and {len(ks) - 8} more" if len(ks) > 8 else "")
        sets.append(f"NOT IN BOTH: {h1[c1[-1]]}: "
                    + "; ".join(f"only in {p}: {say(o)}" for p, o in ((p1, only1), (p2, only2)) if o))
  totals = []
  for place, head, rows in tables:
    for n, r in enumerate(rows):
      if n < 2 or not re.match(r"(?i)\s*(?:grand )?total\b", str(next((x for x in r if x), ""))):
        continue
      above = [x for x in rows[:n] if not re.match(r"(?i)\s*(?:sub-?|grand )?total", str(next((y for y in x if y), "")))]
      for c, h in enumerate(head):
        v = value(r[c]) if c < len(r) else ""
        xs = [value(x[c]) for x in above if c < len(x)]
        xs = [x for x in xs if isinstance(x, float)]
        if isinstance(v, float) and len(xs) > 1 and not same(v, float(sum(xs))):
          totals.append(f"TOTAL: {place} {h}: the row says {v:g}, the rows above it add to {sum(xs):g}")
  return diffs[:SHOWN] + totals[:8] + listed(tables, known)[:12] + sets[:8]


if __name__ == "__main__":
  a, newer = sys.argv[1:], 0.0
  if "--since" in a:
    n = a.index("--since")
    newer = os.path.getmtime(a[n + 1]) if os.path.exists(a[n + 1]) else 0.0
    del a[n:n + 2]
  if not a or a[0] in ("-h", "--help"):
    print(__doc__)
  else:
    print("\n".join(report(load(a, newer))) or "the tables agree")
