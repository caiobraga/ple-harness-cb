#!/usr/bin/env python3
"""What the task says of each column that you deliver, next to what you wrote.

  python3 check_columns.py output/submission.zip [--task FILE]
  python3 check_columns.py FOLDER --since FILE       (only files newer than FILE)

For each column of a delivered .xlsx or .csv whose name the task explains, it
prints the sentence of the task and the first values. Read each pair: the order
of two bounds, the sign, the unit, what an area leaves out, which case governs.
It finds no fault by itself.
"""
from __future__ import annotations

import csv
import io
import os
import re
import sys
import zipfile

TASK = "/tmp/.ple_task.md"
KINDS = (".xlsx", ".csv")
SHOWN = 24
RULES = re.compile(r"(?i)^\W*(?:[\w -]{0,30})\b(?:conventions?|definitions?|units|"
                   r"coordinates?)\b[^.\n]{0,40}[.:]")


def sheets(data: bytes, name: str):
  """(place, header, rows) of each table."""
  ext = os.path.splitext(name)[1].lower()
  if ext == ".zip":
    with zipfile.ZipFile(io.BytesIO(data)) as z:
      for m in z.namelist():
        if m.lower().endswith(KINDS) and z.getinfo(m).file_size < 20_000_000:
          yield from sheets(z.read(m), m)
    return
  if ext == ".xlsx":
    from openpyxl import load_workbook
    tables = [(f"{os.path.basename(name)} {ws.title}", list(ws.iter_rows(max_row=400, values_only=True)))
              for ws in load_workbook(io.BytesIO(data), read_only=True, data_only=True).worksheets]
  elif ext == ".csv":
    tables = [(os.path.basename(name),
               list(csv.reader(io.StringIO(data.decode("utf-8-sig", "replace"))))[:400])]
  else:
    return
  for place, rows in tables:
    rows = [r for r in rows if any(v not in (None, "") for v in r)]
    if len(rows) > 1:
      yield place, [str(h or "").strip() for h in rows[0]], rows[1:]


def sentences(task: str) -> list[str]:
  """The sentences of the task, with the line breaks of a paragraph removed."""
  blocks = re.split(r"\n\s*\n|\n(?=\s*(?:[-*]|\d+\.)\s)", task)
  out = []
  for b in blocks:
    text = " ".join(b.split())
    # a dot inside backticks or between digits does not end a sentence
    out += [s.strip() for s in re.split(r"(?<=[.;])\s+(?=[A-Z`*])", text) if s.strip()]
  return out


def explains(sentence: str, name: str) -> bool:
  """True if the sentence says more of the column than its name in a list."""
  if f"`{name}`" not in sentence:
    return False
  words = re.sub(r"`[^`]*`|\W+", " ", sentence).split()
  return len(words) >= 5 and len(words) >= 2 * sentence.count("`") / 2


def compare(task: str, tables) -> list[str]:
  said, seen = sentences(task), set()
  pairs: dict[str, list[str]] = {}
  for place, head, rows in tables:
    for i, h in enumerate(head):
      if not h or (place, h) in seen:
        continue
      seen.add((place, h))
      values = list(dict.fromkeys(str(r[i]) for r in rows if i < len(r) and r[i] not in (None, "")))
      for s in [s for s in said if explains(s, h)][:3]:
        pairs.setdefault(s, []).append(f"{place}, {h}: {', '.join(values[:6])[:160]}")
  out = []
  for s, places in list(pairs.items())[:SHOWN]:
    out.append(f"- The task: {s[:420]}\n  You wrote: " + "\n             ".join(places[:4]))
  if out:
    for b in re.split(r"\n\s*\n", task):
      text = " ".join(b.split())
      if RULES.match(text) and len(out) < SHOWN + 3:
        out.append(f"- A rule of the task for all values: {text[:2200]}")
  return out


def main(paths: list[str], task: str, since: float) -> list[str]:
  tables = []
  for root in paths:
    files = [root] if os.path.isfile(root) else [
        os.path.join(d, n) for d, _, names in os.walk(root) for n in names]
    for path in files:
      if path.lower().endswith(KINDS + (".zip",)) and os.path.getmtime(path) >= since \
          and os.path.getsize(path) < 50_000_000:
        try:
          with open(path, "rb") as f:
            tables += list(sheets(f.read(), path))
        except Exception:  # an unreadable file is the business of another check
          continue
  return compare(task, tables)


if __name__ == "__main__":
  args, where, newer = sys.argv[1:], TASK, 0.0
  if "--task" in args:
    i = args.index("--task")
    where = args[i + 1]
    del args[i:i + 2]
  if "--since" in args:
    i = args.index("--since")
    newer = os.path.getmtime(args[i + 1]) if os.path.exists(args[i + 1]) else 0
    del args[i:i + 2]
  if not args:
    print(__doc__)
    sys.exit(2)
  with open(where) as f:
    lines = main(args, f.read(), newer)
  print("\n".join(["COLUMNS: the task's words next to your values"] + lines)
        if lines else "OK columns: the task explains none")
