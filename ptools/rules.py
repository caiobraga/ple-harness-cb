#!/usr/bin/env python3
"""The sentences that decide between documents, values and records.

  python3 rules.py [--path PART] [--max N]

It prints, by document, each sentence that sets an order of precedence, replaces
or withdraws something, gives an exception, a condition of validity or a date of
effect. A conflict between two documents is resolved by one of these, and not by
the newest date or by judgment alone. A long published standard is left out. It
does not say which sentence applies. Standard library only.
"""
from __future__ import annotations

import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import doc_index  # noqa: E402

MAX_PAGES = 40
PER_DOCUMENT = 8
STRONG = re.compile(
    r"(?i)\b(?:order of precedence|takes? precedence|prevails?|supersed(?:es?|ed by)|"
    r"governs?\b|(?:shall|will|must) control\b|controls? over|"
    r"in (?:the )?(?:event|case) of (?:a |any )?(?:conflict|discrepanc\w+)|in lieu of|"
    r"withdrawn|rescinded|cancell?ed|void(?:ed)?|null and void|no longer (?:valid|applies|in effect)|"
    r"not (?:be )?(?:valid|accepted|considered|relied)|is replaced by|replaces|"
    r"stricter|more stringent|notwithstanding|expires?|valid (?:until|for|only)|"
    r"effective (?:date|on|as of|from))\b")
END = re.compile(r"(?<=[a-z\d)%\"])[.;]\s+(?=[A-Z*(\d])|\n\s*\n|\n\s*[-*|]\s+")


def report(index: dict, out: str, part: str = "", most: int = 60) -> list[str]:
  lines, seen = [], set()
  for f in index.get("files", []):
    if part.lower() not in f["path"].lower() or (f.get("pages") or 1) > MAX_PAGES or \
        f.get("ext") in (".dxf", ".ifc", ".xml", ".json"):
      continue
    try:
      with open(os.path.join(out, "text", f["key"] + ".txt")) as fh:
        text = fh.read().replace(doc_index.PAGE_SEP, "\n")
    except OSError:
      continue
    n = 0
    for s in END.split(text):
      s = " ".join(s.split())
      m = STRONG.search(s)
      if not m or len(s) < 25 or s.lower() in seen:
        continue
      seen.add(s.lower())
      n += 1
      if n <= PER_DOCUMENT:
        at = max(0, m.start() - 130)
        old = " [older or stale]" if f.get("older_than") or (
            "NAME/FOLDER SAYS STALE" in f.get("flags", ())) else ""
        lines.append(f"- {f['path'].split('/')[-1]}{old}: {s[at:m.end() + 130]}")
    if n > PER_DOCUMENT:
      lines.append(f"  ... and {n - PER_DOCUMENT} more in this document: use --path")
  extra = len(lines) - most
  return lines[:most] + ([f"... and {extra} more: use --path"] if extra > 0 else [])


if __name__ == "__main__":
  a = sys.argv[1:]
  if a and a[0] in ("-h", "--help"):
    print(__doc__)
    sys.exit()
  get = lambda k, d: a[a.index(k) + 1] if k in a else d
  where = get("--out", doc_index.DEFAULT_OUT)
  print("\n".join(report(doc_index.load(where), where, get("--path", ""), int(get("--max", 60))))
        or "no such sentence")
