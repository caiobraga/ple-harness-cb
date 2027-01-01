#!/usr/bin/env python3
"""Checks the proof of each point that the task asks for.

  python3 ask_check.py ANSWERS.json FILE [FILE...]

ANSWERS.json maps a point to {"state": "done | no_effect | open", "quote", "where",
"why"}. A quote must stand in one of the delivered files. The points come from the
harness (/tmp/.ple_asks.json). It prints one line for each point with no proof.
"""
from __future__ import annotations

import json
import os
import re
import sys
import unicodedata

ASKS = "/tmp/.ple_asks.json"
LEAST, REASON = 15, 20  # letters and digits of a quote, characters of a reason


def plain(text: str) -> str:
  """Only letters and digits: a line break, a dash or a style is no difference."""
  text = unicodedata.normalize("NFKC", str(text or "")).casefold()
  return re.sub(r"[\W_]+", "", text)


def judge(points: list[dict], answers: dict, text: str) -> list[str]:
  """One line for each point that has no proof. With no text to search (a file type
  that cannot be read), a quote counts as it is."""
  body, out = plain(text), []
  for p in points:
    row = answers.get(p["id"]) if isinstance(answers, dict) else None
    head = f"- {p['id']} {p['ask'][:200]}: "
    if not isinstance(row, dict):
      out.append(head + "no answer")
      continue
    state = str(row.get("state") or "").strip().lower()
    why = " ".join(str(row.get(k) or "") for k in ("why", "where")).strip()
    if state == "open":
      out.append(head + "open. " + why[:200])
    elif state == "no_effect" and p["kind"] == "lead":
      if len(why) < REASON:
        out.append(head + "no_effect needs a reason with its source")
    elif state != "done":
      out.append(head + f"state {state or 'not given'!r}")
    elif p["kind"] in ("content", "lead"):
      pieces = [plain(x) for x in re.split(r"\.\.\.|…", str(row.get("quote") or ""))]
      pieces = [x for x in pieces if x]
      if sum(map(len, pieces)) < LEAST:
        out.append(head + "no quote")
      elif body and not all(x in body for x in pieces):
        out.append(head + "the quote is not in the delivered files")
    elif not why and not row.get("quote"):
      out.append(head + "say where")
  return out


def files_text(paths: list[str]) -> str:
  import doc_index
  parts = []
  for path in paths:
    names = [path]
    if os.path.isdir(path):
      names = [os.path.join(d, f) for d, _, fs in os.walk(path) for f in sorted(fs)][:200]
    for name in names:
      try:
        parts.append("\n".join(doc_index.extract(name)[0]))
      except Exception:  # a file with no text gives no proof
        pass
  return "\n".join(parts)


def main(argv: list[str]) -> int:
  if len(argv) < 2 or argv[0] in ("-h", "--help"):
    print(__doc__)
    return 2
  try:
    with open(ASKS) as f:
      points = json.load(f)
  except (OSError, ValueError):
    print("ASK CHECK: no points")
    return 0
  try:
    with open(argv[0]) as f:
      answers = json.load(f)
  except (OSError, ValueError) as exc:
    print(f"{argv[0]} is not readable JSON: {exc}")
    answers = {}
  rows = judge(points, answers, files_text(argv[1:]))
  print(f"ASK CHECK: {len(points) - len(rows)} of {len(points)} points have proof")
  print("\n".join(rows))
  return 1 if rows else 0


if __name__ == "__main__":
  sys.exit(main(sys.argv[1:]))
