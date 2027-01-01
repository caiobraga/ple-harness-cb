#!/usr/bin/env python3
"""A set of drawing sheets: the markups, and which sheet refers to which.

  python3 drawing_set.py markups [--path PART]
        every comment on the PDF sheets in one table, the fields that are empty,
        and the IDs that only the sheets or only the logs have
  python3 drawing_set.py refs [--path PART]
        the sheets that each sheet refers to
  python3 drawing_set.py affected S-101 M-201 [--path PART]
        every sheet that refers to these, directly or through other sheets

--path keeps the files whose path contains PART: a folder with one package and
one issue. Without it, two sheets with one number are mixed. It reads the index
of doc_index.py. It does not know which markup is valid or which sheet must be
issued again: the project's rules say that. Standard library only.
"""
from __future__ import annotations

import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import doc_index  # noqa: E402

SHEET = re.compile(r"(?<![A-Z0-9])([A-Z]{1,3}-?\d{1,3}(?:\.\d{1,2})?[A-Z]?)(?![A-Z0-9]|-\d)")
FIELD = re.compile(r"(\w+): (.*?)(?= \| \w+: |$)")
INDEX_SHARE = 0.6  # a sheet that names more than this share of the set is its index


def texts(index: dict, out: str, part: str = "", old: bool = False):
  """(path, text) of each current document."""
  for f in index.get("files", []):
    if part.lower() not in f["path"].lower() or not old and (
        f.get("older_than") or "NAME/FOLDER SAYS STALE" in f.get("flags", ())):
      continue
    try:
      with open(os.path.join(out, "text", f["key"] + ".txt")) as fh:
        yield f["path"], fh.read()
    except OSError:
      continue


def sheet_of(path: str) -> str:
  """The sheet number in a file name: the last group with that form."""
  found = SHEET.findall(os.path.splitext(os.path.basename(path))[0].replace("_", " ").upper())
  return found[-1] if found else ""


def markups(docs) -> list[dict]:
  rows = []
  for path, text in docs:
    for line in text.splitlines():
      if line.startswith("[markup] "):
        row = {"file": path, "sheet": sheet_of(path) or os.path.basename(path),
               "kind": line[9:].split(" | ")[0]}
        row.update({k: v.strip() for k, v in FIELD.findall(line.partition(" | ")[2])})
        rows.append(row)
  return rows


def compare_ids(rows, docs) -> tuple[list[str], list[str]]:
  """(IDs on the sheets that no other document names, IDs of that form that
  only another document names)."""
  ids = {r["id"] for r in rows if re.search(r"[A-Za-z].*\d", r.get("id", ""))
         and not r["id"].startswith("fitz-")}
  forms = {re.sub(r"\d+", r"\\d+", re.escape(i).replace(r"\-", "-")) for i in ids}
  if not ids:
    return [], []
  other = " ".join("\n".join(l for l in t.splitlines() if not l.startswith("[markup] "))
                   for _, t in docs)
  named = set(re.findall(r"(?<![\w-])(?:" + "|".join(sorted(forms)) + r")(?![\w-])", other))
  return sorted(ids - named), sorted(named - ids)


def references(docs) -> dict[str, list[str]]:
  """{sheet: the other sheets of the set that its text names}."""
  own = {}
  for path, text in docs:
    if path.lower().endswith((".pdf", ".dxf")) and sheet_of(path):
      own.setdefault(sheet_of(path), []).append(text)
  out = {}
  for s, parts in own.items():
    named = {n for t in parts for n in SHEET.findall(t)} & set(own) - {s}
    out[s] = sorted(named)
  return out


def affected(refs: dict[str, list[str]], changed) -> dict[str, list[str]]:
  """{sheet: a chain from it to a changed sheet}, without the changed ones."""
  most = INDEX_SHARE * max(1, len(refs) - 1)
  users = {}
  for s, named in refs.items():
    if len(refs) > 5 and len(named) > most:
      continue
    for n in named:
      users.setdefault(n, []).append(s)
  chain, todo = {c: [c] for c in changed}, list(changed)
  while todo:
    n = todo.pop(0)
    for u in users.get(n, []):
      if u not in chain:
        chain[u] = [u] + chain[n]
        todo.append(u)
  return {s: c for s, c in chain.items() if s not in set(changed)}


def main(a: list[str]) -> str:
  part, out = "", doc_index.DEFAULT_OUT
  for flag in ("--path", "--out"):
    if flag in a:
      i = a.index(flag)
      value = a[i + 1]
      del a[i:i + 2]
      part, out = (value, out) if flag == "--path" else (part, value)
  if not a or a[0] not in ("markups", "refs", "affected"):
    return __doc__
  index = doc_index.load(out)
  docs = list(texts(index, out, part))
  if a[0] == "markups":
    rows = markups(docs)
    names = ["sheet", "kind", "id", "author", "created", "modified", "subject", "color", "at", "text"]
    lines = [" | ".join(names)] + [" | ".join(r.get(n, "") for n in names) for r in rows]
    empty = [f"{r['sheet']} {r.get('id', '')}: no {', '.join(k for k in names if r.get(k) == '(none)')}"
             for r in rows if "(none)" in r.values()]
    alone, absent = compare_ids(rows, list(texts(index, out)))
    lines += [f"{len(rows)} markups on {len({r['file'] for r in rows})} files"]
    lines += ["EMPTY FIELD: " + "; ".join(empty)] if empty else []
    lines += ["ON A SHEET, IN NO OTHER DOCUMENT: " + ", ".join(alone)] if alone else []
    lines += ["IN A DOCUMENT, ON NONE OF THESE SHEETS: " + ", ".join(absent)] if absent else []
    return "\n".join(lines)
  refs = references(docs)
  if not refs:
    return "no sheet number in the file names; read the title blocks"
  twice = len([p for p, _ in docs if sheet_of(p) and p.lower().endswith(".pdf")]) - len(refs)
  note = [f"CAUTION: {twice} files share a sheet number: use --path"] if twice > 0 else []
  if a[0] == "refs":
    return "\n".join(note + [f"{s}: {', '.join(n) or '-'}" for s, n in sorted(refs.items())])
  unknown = [s for s in a[1:] if s not in refs]
  found = affected(refs, [s for s in a[1:] if s in refs])
  return "\n".join(note + ([f"not in the set: {', '.join(unknown)}"] if unknown else []) + [
      f"{s}: {' refers to '.join(c)}" for s, c in sorted(found.items())]
      + [f"{len(found)} more sheets are affected"])


if __name__ == "__main__":
  print(main(sys.argv[1:]))
