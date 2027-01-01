#!/usr/bin/env python3
"""Checks the form of a requirements register (.xlsx or .csv, or in a .zip).

  python3 check_register.py output/submission.zip
  python3 check_register.py output/constraint_register.xlsx [--out /tmp/doc_index]
  python3 check_register.py FOLDER --since FILE     (only files newer than FILE)

It reports the rows that a reader cannot match to one clause of one document,
and the current project documents that no row cites. It does not know which
requirements govern: that stays your work. Standard library only.
"""
from __future__ import annotations

import csv
import io
import json
import os
import re
import sys
import tempfile
import time
import zipfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import doc_index  # noqa: E402

NAME = re.compile(r"(?i)(?:constraint|requirement|criteria)s?[_ -]*register"
                  r"[^/]*\.(?:xlsx|csv)$")
# a document number: capitals with a digit after them (SDC-02, UFC 3-301-01)
CODE = re.compile(r"\b[A-Z][A-Z0-9]*(?:[-/. ]?[A-Z0-9]+)*[-/. ]?\d[\w.\-]*")
MONTH = re.compile(r"(?i)\b(?:rev|revision|change|chapter|ch|part|vol|issue|"
                   r"jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?"
                   r"\s*[\dA-Z]{1,4}\b")
NUMBER = re.compile(r"(?<![\w.])[-+]?\d[\d,]*\.?\d*")
# digits that name a thing and give no value: S310, WA-2, 3-301-01, 7-22,
# 12.10.3, a year
LABEL = re.compile(r"\b[A-Za-z]+[-/]?\d[\w.\-/]*|\b\d+(?:-\d+)+\b|"
                   r"\b\d+(?:\.\d+){2,}|\b(?:19|20)\d\d\b")
FEET = re.compile(r"\d\s*'\s*-?\s*\d+(?:\s*\d+/\d+)?\s*(?:\"|''|in\b|$|[;,)])")
SHOWN = 25
# A longer list of documents without a row says only that the register names
# its documents in another way than the file names do.
MAX_UNCITED = 12


def table(name: str, data: bytes) -> list[list[str]]:
  if name.lower().endswith(".csv"):
    text = data.decode("utf-8-sig", "replace")
    return [r for r in csv.reader(io.StringIO(text)) if any(r)]
  with tempfile.NamedTemporaryFile(suffix=".xlsx") as f:
    f.write(data)
    f.flush()
    pages = doc_index.xlsx_pages_stdlib(f.name)
  return [l.split("\t") for p in pages[:1] for l in p.splitlines()
          if l.strip() and not l.startswith("## sheet")]


SHEET = re.compile(r"(?i)register|requirements|constraints")


def register_sheet(data: bytes) -> list[list[str]]:
  """The register in a workbook that holds it as one of its sheets, or []."""
  with tempfile.NamedTemporaryFile(suffix=".xlsx") as f:
    f.write(data)
    f.flush()
    pages = doc_index.xlsx_pages_stdlib(f.name)
  for p in pages:
    title, _, body = p.partition("\n")
    rows = [l.split("\t") for l in body.splitlines() if l.strip()]
    if SHEET.search(title) and any(
        column(r, "document", "source") is not None and
        column(r, "clause", "section") is not None for r in rows[:10]):
      return rows
  return []


def find(path: str, since: float = 0) -> tuple[str, list[list[str]]]:
  """The register in path (a file, a zip or a folder), the newest one."""
  if os.path.isdir(path):
    files = []
    for d, ds, fs in os.walk(path):
      ds[:] = [x for x in ds if not x.startswith(".") and x != "node_modules"]
      for f in fs:
        p = os.path.join(d, f)
        if (NAME.search(f) or f.lower().endswith(".zip")) and \
            "template" not in f.lower() and os.path.isfile(p) and \
            os.path.getmtime(p) > since:
          # the package is what is delivered: it comes first
          files.append((not f.lower().endswith(".zip"), -os.path.getmtime(p),
                        p))
    for _, _, p in sorted(files):
      try:
        name, rows = find(p)
      except (OSError, ValueError, KeyError, zipfile.BadZipFile):
        continue
      if rows:
        return name, rows
    for d, ds, fs in os.walk(path):
      ds[:] = [x for x in ds if not x.startswith(".") and x != "node_modules"]
      for f in sorted(fs):
        p = os.path.join(d, f)
        if f.lower().endswith(".xlsx") and "template" not in f.lower() and \
            os.path.isfile(p) and os.path.getmtime(p) > since:
          try:
            with open(p, "rb") as fh:
              rows = register_sheet(fh.read())
          except Exception:  # an odd workbook never hides the others
            continue
          if rows:
            return p, rows
    return "", []
  if path.lower().endswith(".zip"):
    with zipfile.ZipFile(path) as z:
      for n in z.namelist():
        if NAME.search(n):
          return f"{path}:{n}", table(n, z.read(n))
      for n in z.namelist():
        if n.lower().endswith(".xlsx") and "template" not in n.lower():
          rows = register_sheet(z.read(n))
          if rows:
            return f"{path}:{n}", rows
    return "", []
  with open(path, "rb") as f:
    return path, table(path, f.read())


def column(head: list[str], *words: str) -> int | None:
  for w in words:
    for i, h in enumerate(head):
      if w in h.lower():
        return i
  return None


def documents(cell: str) -> list[str]:
  """The document numbers that a cell joins ("ASCE 7-22 / SDC-02")."""
  parts = re.split(r"\s+/\s+|;|\s\+\s|\((?:via|per|with)\s|"
                   r"\s(?:and|with|via|per)\s", cell)
  found = []
  for p in parts:
    m = CODE.search(MONTH.sub(" ", p))
    if m and m.group(0) not in found:
      found.append(m.group(0))
  return found


# a value that sends the reader to another place
POINTER = re.compile(r"(?i)^\s*(?:see|per|refer to|as per|as noted|as shown|varies|"
                     r"various|tbd)\b(?!.*[<>=\u2264\u2265])|^\s*(?:dates?|values?|limits?)\s*$")


def faults(doc: str, clause: str, value: str) -> list[str]:
  out = []
  if POINTER.search(value):
    out.append("the value sends the reader elsewhere: write the value itself")
  docs = documents(doc)
  if len(docs) > 1:
    out.append(f"{len(docs)} documents in one row ({', '.join(docs[:3])})")
  clauses = [c for c in re.split(r"[;,]|\s(?:and|to)\s", clause)
             if re.search(r"\d", c)]
  if len(clauses) > 1:
    out.append(f"{len(clauses)} clauses in one row")
  values = [v for v in re.split(r";|,(?!\d{3}\b)|\s(?:and)\s", value)
            if NUMBER.search(LABEL.sub(" ", v))]
  # "2 gages + 3 patterns" and "Ce = 0.9 + Ct = 1" join rules; "0.13 pg + 14 =
  # 22.19" is one formula and "0.9D + 1.0W" is one combination
  if len(values) < 2:
    parts = [v for v in re.split(r"\s\+\s", re.sub(r"\([^()]*\)", " ", value))
             if NUMBER.search(LABEL.sub(" ", v))]
    named = [v for v in parts if re.search(r"[A-Za-z][^=]*=", v)]
    plain = [v for v in parts if not re.fullmatch(r"[\d.]*\s*[A-Z][A-Za-z]?", v.strip())]
    values = named if "=" in value else plain
  if len(values) > 1:
    out.append(f"{len(values)} values in one row")
  if FEET.search(value):
    out.append("feet and inches: write a decimal number")
  if doc.strip() and not clause.strip():
    out.append("no clause")
  return out


def row_limit(task: str) -> int:
  """The number of rows that the task reads, or 0."""
  m = re.search(r"(?i)\b(?:first|at most|maximum(?: of)?|no more than|not more than|up to)"
                r"\s+(\d{2,4})\s+(?:data )?rows\b", task)
  return int(m.group(1)) if m else 0


def uncited(index: dict, cells: list[str]) -> list[str]:
  """Current documents of the index that no row names."""
  squash = lambda s: re.sub(r"[^a-z0-9]+", "", s.lower())
  text = squash(" ".join(cells))
  out = []
  for f in index.get("files", []):
    if f.get("older_than") or "NAME/FOLDER SAYS STALE" in f["flags"] or \
        f["ext"] not in (".pdf", ".docx", ".xlsx", ".ifc", ".json") or \
        re.search(r"(?i)template", f["path"]):
      continue
    stem = os.path.splitext(os.path.basename(f["path"]))[0]
    words = [w for w in re.split(r"[^A-Za-z0-9]+", stem) if w]
    keys = [squash("".join(words[:n])) for n in (2, 3)] + [
        squash(w) for w in words if re.search(r"\d", w) and len(w) >= 5]
    if not any(len(k) >= 4 and k in text for k in keys):
      out.append(f["path"])
  return out


# A sentence that sets a duty, and the labels that start a clause: 6.1,
# 12.10.3, 3-2.1, (a), (b)(1)
DUTY = re.compile(r"(?i)\b(?:shall|must|may not|is prohibited|are prohibited|"
                  r"not permitted|not negotiable|is required|are required)\b")
# a clause of the project's own standard also binds when it only gives a value:
# "Maximum span: 300 ft. Guy every pole."
QUANTITY = re.compile(r"(?i)\b\d[\d,.]*\s?(?:%|(?:ft|in|mm|cm|m|kv|kva|kw|a|psi|ksi|lb|"
                      r"degrees?|percent|days?|hours?|hr|years?|minutes?)\b)")
LONG = 40           # pages: a longer document is a published standard
SECTION = re.compile(r"^[\s#*§]*(\d+(?:[.-]\d+){1,5})\.?[\s*]+(?=[*A-Z])")
PARAGRAPH = re.compile(r"^[\s*]*((?:\([A-Za-z0-9]{1,4}\)\s?)+)")
INNER = re.compile(r"^[^.()]{0,90}\.\s+((?:\([A-Za-z0-9]{1,4}\)\s?)+)")
DUTIES_SHOWN = 40
PER_DOCUMENT = 8
PER_SHORT = 14
READ_SEC = 20


def level(mark: str, stack: list[str]) -> int:
  """The depth of (a), (1), (i) in the usual order letter, number, roman."""
  if mark.isdigit():
    return 1
  if re.fullmatch(r"[ivx]+", mark) and len(stack) >= 2 and not (
      len(mark) == 1 and mark != "i" and len(stack) == 2):
    return 2
  return 0 if mark.islower() else 3


def clauses(text: str, values: bool = False) -> list[tuple[str, str]]:
  """(label, words) of each clause whose words set a duty (or, with values,
  that gives a quantity)."""
  # many PDFs put the clause number on a line of its own
  text = re.sub(r"(?m)^(\d+(?:[.-]\d+){1,5})\.?[ \t]*\n(?=[*A-Z])", r"\1 ", text)
  out: list[tuple[str, list[str]]] = [("", [])]
  stack: list[str] = []
  lines = text.splitlines()
  # in a document with numbered sections, "(i)" at a line start is a list item
  # or a wrapped line of the section
  numbered = sum(bool(SECTION.match(x)) for x in lines) >= 5
  for line in lines:
    m = SECTION.match(line)
    if m:
      stack = []
      out.append((m.group(1), [line[m.end():]]))
      continue
    m, rest = None if numbered else PARAGRAPH.match(line), line
    if m:
      while m:
        for mark in re.findall(r"\((\w+)\)", m.group(1)):
          stack = stack[:level(mark, stack)] + [mark]
        rest = rest[m.end():]
        m = INNER.match(rest)
      out.append(("".join(f"({x})" for x in stack), [rest]))
    else:
      out[-1][1].append(line)
  joined = [(a, " ".join(" ".join(b).split())) for a, b in out if a]
  return [(a, b) for a, b in joined
          if DUTY.search(b) or values and QUANTITY.search(b)]


def without_row(index: dict, rows: list[tuple[str, str]],
                out: str = doc_index.DEFAULT_OUT) -> list[str]:
  """Clauses with a duty, in the documents that the register cites, that no
  row names. A row for a part of the clause, or for the whole, counts. The
  clauses that another cited document quotes come first, then a few of each
  document: a long standard holds many that do not concern the task."""
  squash = lambda s: re.sub(r"[^a-z0-9]+", "", s.lower())
  key = lambda s: re.findall(r"[a-z0-9]+", s.lower())
  end, docs = time.time() + READ_SEC, []
  for f in index.get("files", []):
    if f.get("older_than") or "NAME/FOLDER SAYS STALE" in f["flags"] or \
        f["ext"] not in (".md", ".txt", ".pdf", ".docx") or \
        re.search(r"(?i)supersed|template", f["path"]) or time.time() > end:
      continue
    words = [w for w in re.split(r"[^A-Za-z0-9]+", os.path.splitext(
        os.path.basename(f["path"]))[0]) if w]
    names = [squash("".join(words[:n])) for n in (4, 3, 2)
             if re.search(r"\d", "".join(words[:n])) or
             n == 4 and len("".join(words[:n])) >= 16]
    name = next((k for k in names if len(k) >= 4 and any(
        k in squash(d) for d, _ in rows)), "")
    if not name:
      continue
    path = f["path"] if os.path.isabs(f["path"]) else os.path.join(
        index.get("root", ""), f["path"])
    try:
      pages, _ = doc_index.extract(path)
    except Exception:  # an unreadable file has no clause to report
      continue
    docs.append((f["path"], name, "\n".join(pages),
                 (f.get("pages") or len(pages)) > LONG))
  quoted, others = [], []
  # the project's own documents say which clauses of a long standard bind it
  own = []
  for f in index.get("files", []):
    if (f.get("pages") or 1) <= LONG and not f.get("older_than") and f.get("key"):
      try:
        with open(os.path.join(out, "text", f["key"] + ".txt")) as fh:
          own.append(fh.read())
      except OSError:
        continue
  for path, name, text, long in docs:
    cited = [key(c) for d, c in rows if name in squash(d) and key(c)]
    # "(a)(1)" after this document's number, in another document
    refs = set()
    number = r"[^A-Za-z0-9]{0,3}".join(name)
    for other, _, words, _ in docs:
      if other != path:
        refs |= {tuple(key(m)) for m in re.findall(
            r"(?i)" + number + r"\s?((?:\([a-z0-9]{1,4}\))+)", words)}
    wanted = None
    if long and own:
      import limit_cover
      wanted = limit_cover.cited_clauses(os.path.basename(path), own)
    seen, rest = set(), []
    for label, body in clauses(text, values=not long):
      k = key(label)
      if tuple(k) in seen or any(
          c[:len(k)] == k or k[:len(c)] == c for c in cited):
        continue
      seen.add(tuple(k))
      if wanted and tuple(k) not in refs and not any(
          label == w or label.startswith(w + ".") for w in wanted):
        continue
      at = max(0, (DUTY.search(body) or QUANTITY.search(body)).start() - 70)
      line = (f"{os.path.basename(path)} {label}: "
              f"{body[at:at + 150].strip()}")
      (quoted if tuple(k) in refs else rest).append(line)
    others.append((long, len(rest), rest[:PER_DOCUMENT if long else PER_SHORT]))
  # the project's own documents first; one with few such clauses is mostly
  # covered: each one counts more
  return quoted + [x for _, _, rest in sorted(others) for x in rest]


def check(path: str, out: str, since: float = 0) -> str:
  name, rows = find(path, since)
  if not rows:
    return f"NO REGISTER in {path}"
  # the header is the first row that names a document column
  at = next((i for i, r in enumerate(rows[:10])
             if column(r, "document", "source") is not None
             and column(r, "clause", "section") is not None), None)
  if at is None:
    return f"REGISTER {name}: no header row with a document and a clause column"
  head, body = rows[at], [r for r in rows[at + 1:] if any(c.strip() for c in r)]
  d, c = column(head, "document", "source"), column(head, "clause", "section")
  v = column(head, "value")
  get = lambda r, i: r[i] if i is not None and i < len(r) else ""
  bad = [(n, f, get(r, d), get(r, c), get(r, v)) for n, r in enumerate(body, 1)
         for f in [faults(get(r, d), get(r, c), get(r, v))] if f]
  words = [n for n, r in enumerate(body, 1)
           if not NUMBER.search(LABEL.sub(" ", get(r, v)))]
  lines = [f"REGISTER {name}: {len(body)} rows, {len(bad)} rows to split or "
           f"rewrite, {len(words)} rows with no number in the value (right for a rule that states none)"]
  try:
    with open("/tmp/.ple_task.md") as f:
      most = row_limit(f.read())
  except OSError:
    most = 0
  if most and len(body) > most:
    lines.append(f"TOO MANY ROWS: the task reads {most} rows and the register has "
                 f"{len(body)}. Remove {len(body) - most} rows: repeated ones, prices, "
                 "document revisions and rules that do not bind the work. Do not join rows.")
  for n, f, dd, cc, vv in bad[:SHOWN]:
    lines.append(f"row {n}: {'; '.join(f)} | {dd[:50]} | {cc[:40]} | {vv[:60]}")
  if len(bad) > SHOWN:
    lines.append(f"... and {len(bad) - SHOWN} more rows")
  try:
    with open(os.path.join(out, "index.json")) as f:
      index = json.load(f)
    miss = uncited(index, [get(r, d) for r in body])
  except (OSError, ValueError):
    index, miss = {}, []
  try:
    duties = without_row(index, [(get(r, d), get(r, c)) for r in body], out)
  except Exception:  # an odd document never hides the rest of the report
    duties = []
  if 0 < len(miss) <= MAX_UNCITED:
    lines.append(f"NOT CITED: {len(miss)} current documents have no row. Open "
                 "each one that gives a limit, a coefficient, a capacity, a "
                 "measured size or a cost that you used: "
                 + "; ".join(miss))
  if duties:
    lines.append(f"DUTY WITH NO ROW: {len(duties)} clauses of the cited "
                 "documents set a duty and no row names them (up to "
                 f"{PER_SHORT} for each document; the project's own documents "
                 "first):")
    lines += [f"- {x}" for x in duties[:DUTIES_SHOWN]]
    if len(duties) > DUTIES_SHOWN:
      lines.append(f"... and {len(duties) - DUTIES_SHOWN} more clauses")
  return "\n".join(lines)


if __name__ == "__main__":
  args = sys.argv[1:]
  where = doc_index.DEFAULT_OUT
  if "--out" in args:
    i = args.index("--out")
    where = args[i + 1]
    del args[i:i + 2]
  newer = 0.0
  if "--since" in args:
    i = args.index("--since")
    newer = os.path.getmtime(args[i + 1]) if os.path.exists(args[i + 1]) else 0
    del args[i:i + 2]
  if not args:
    print(__doc__)
    sys.exit(2)
  print(check(args[0], where, newer))
