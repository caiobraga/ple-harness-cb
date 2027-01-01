#!/usr/bin/env python3
"""Names in the delivered tables that the project's documents write another way.

  python3 check_names.py output/submission.zip [--out /tmp/doc_index]
  python3 check_names.py FOLDER --since FILE        (only files newer than FILE)

It reads .xlsx, .csv and .json files, also in a .zip. It reports a value such as
SCREW when the documents only write SCREW-10, or PUMP_2 when they write PUMP-2:
a script that looks the item up by its name does not find it. A name that has no
near form in the documents is your own (a zone ID) and is not reported.
"""
from __future__ import annotations

import csv
import io
import json
import os
import re
import sys
import zipfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import doc_index  # noqa: E402

TOKEN = re.compile(r"[A-Za-z0-9][\w./+-]*[A-Za-z0-9]|[A-Za-z0-9]")
NAME = re.compile(r"[A-Za-z][\w./+-]*(?: [\w./+-]+){0,2}")
KINDS = (".xlsx", ".csv", ".json")
squash = lambda s: re.sub(r"[^a-z0-9]+", "", s.lower())


def tables(data: bytes, name: str):
  """(place, text) for each text value of a file."""
  ext = os.path.splitext(name)[1].lower()
  if ext == ".zip":
    with zipfile.ZipFile(io.BytesIO(data)) as z:
      for m in z.namelist():
        if m.lower().endswith(KINDS) and z.getinfo(m).file_size < 20_000_000:
          yield from tables(z.read(m), m)
  elif ext == ".xlsx":
    from openpyxl import load_workbook
    for ws in load_workbook(io.BytesIO(data), read_only=True, data_only=True).worksheets:
      head = None
      for row in ws.iter_rows(values_only=True):
        if head is None and sum(v not in (None, "") for v in row) > 1:
          head = row
          continue
        for h, v in zip(head or (), row):
          if isinstance(v, str):
            yield f"{os.path.basename(name)} {ws.title}, column {h}", v
  elif ext == ".csv":
    rows = list(csv.reader(io.StringIO(data.decode("utf-8", "replace"))))
    for row in rows[1:]:
      for h, v in zip(rows[0], row):
        yield f"{os.path.basename(name)}, column {h}", v
  elif ext == ".json":
    def walk(x, k):
      if isinstance(x, dict):
        for a, b in x.items():
          yield from walk(b, a)
      elif isinstance(x, list):
        for b in x:
          yield from walk(b, k)
      elif isinstance(x, str):
        yield f"{os.path.basename(name)}, key {k}", x
    yield from walk(json.loads(data), "")


def vocabulary(out: str) -> tuple[set[str], dict[str, set[str]]]:
  """The words of the documents, and their designations (a capital or a digit)
  by squashed form."""
  words, forms = set(), {}
  with open(os.path.join(out, "index.json")) as f:
    index = json.load(f)
  for f in index.get("files", []):
    try:
      with open(os.path.join(out, "text", f["key"] + ".txt")) as fh:
        text = fh.read()
    except OSError:
      continue
    for t in set(TOKEN.findall(text)):
      words.add(t)
      if re.search(r"\d", t) and re.search(r"[A-Za-z]", t) and len(t) <= 40:
        forms.setdefault(squash(t), set()).add(t)
  return words, forms


def near(value: str, words: set[str], forms: dict[str, set[str]]) -> set[str]:
  """The forms that the documents use for a value they never write."""
  v = value.strip().rstrip(".,;:")
  if not NAME.fullmatch(v) or len(v) < 3 or not re.search(r"[A-Z\d]", v):
    return set()
  parts = TOKEN.findall(v)
  if v in words or (len(parts) > 1 and all(p in words for p in parts)):
    return set()
  k = squash(v)
  if len(k) < 3:
    return set()
  same = {t for t in forms.get(k, ()) if t != v}
  if same:
    return same if re.search(r"\d", v) else set()
  if not re.fullmatch(r"[A-Z][A-Z\d_./-]{2,}", v):
    return set()
  # SCREW for SCREW-10: the whole value, a separator, and a short number or grade
  longer = {t for ts in forms.values() for t in ts
            if re.fullmatch(re.escape(v) + r"[-_./ ]\d{1,4}[A-Z]?", t)}
  return longer if 0 < len(longer) <= 6 else set()


def check(paths: list[str], out: str, since: float = 0) -> list[str]:
  words, forms = vocabulary(out)
  found: dict[tuple, list[str]] = {}
  for root in paths:
    files = [root] if os.path.isfile(root) else [
        os.path.join(d, n) for d, _, names in os.walk(root) for n in names]
    for path in files:
      if not path.lower().endswith(KINDS + (".zip",)) or os.path.getmtime(path) < since \
          or os.path.getsize(path) > 50_000_000:
        continue
      try:
        with open(path, "rb") as f:
          for place, text in tables(f.read(), path):
            key = (text, place)
            if key not in found:
              found[key] = sorted(near(text, words, forms))
      except Exception:  # an unreadable file is the business of another check
        continue
  return [f"- {text!r} in {place}: the documents write {', '.join(forms_[:6])}"
          for (text, place), forms_ in found.items() if forms_]


if __name__ == "__main__":
  args = sys.argv[1:]
  where, newer = doc_index.DEFAULT_OUT, 0.0
  if "--out" in args:
    i = args.index("--out")
    where = args[i + 1]
    del args[i:i + 2]
  if "--since" in args:
    i = args.index("--since")
    newer = os.path.getmtime(args[i + 1]) if os.path.exists(args[i + 1]) else 0
    del args[i:i + 2]
  if not args:
    print(__doc__)
    sys.exit(2)
  lines = check(args, where, newer)
  print("\n".join([f"OTHER NAME: {len(lines)} names that the documents write in "
                   "another way"] + lines[:30]) if lines else "OK names")
  sys.exit(1 if lines else 0)
