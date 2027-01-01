#!/usr/bin/env python3
"""Limits stated in the project's documents that no line of a check compares.

  python3 limit_cover.py [--out /tmp/doc_index]      lists the stated limits

limits.py calls it from finish(): it prints each clause that states a numeric
limit ("must not exceed 45 kW", "at least 1.2 m") when no line of the check
cites the clause and no line has its number as a limit. A clause can be out of
scope for the task: that stays your decision. Standard library only.
"""
from __future__ import annotations

import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import check_register as cr  # noqa: E402
import doc_index  # noqa: E402

MAX_PAGES = 40      # a longer document is a published standard, not a brief: only
                    # its clauses that a project document cites are read
SHOWN = 24
PER_DOCUMENT = 10
# the harness writes the task text here: some tasks give their limits only there
TASK = "/tmp/.ple_task.md"
START = "/tmp/.ple_start"
LIMIT = re.compile(
    r"(?i)\b(?:not (?:to )?(?:be )?(?:exceed\w*|more than|greater than|less than|"
    r"fewer than|smaller than|larger than|longer than|above|below)"
    r"|(?:no|nor) (?:more|less|fewer|greater|longer|larger|smaller|later) than"
    r"|at (?:most|least)|(?:is|are|be|additionally) limited to"
    r"|(?:maximum|minimum|limit|allowable)\b[^.;\n]{0,40}?\b(?:of|is|are|be|:|=))"
    r"(?![\w-])")
FIRM = re.compile(r"(?i)\b(?:must|shall|may|is|are|to) (?:not|be not|have at|"
                  r"be at|be limited|use not|carry not|provide at)\b|"
                  r"\bmust\b|\bshall\b|\blimited to\b")
SENTENCE = re.compile(r"(?<=[a-z\d)%\"])[.;]\s+(?=[A-Z*(\d])|\n\s*\n|\n\s*[-*|]\s+")
squash = lambda s: re.sub(r"[^a-z0-9]+", "", s.lower())


def numbers(text: str) -> list[float]:
  out = []
  for t in cr.NUMBER.findall(cr.LABEL.sub(" ", text)):
    try:
      out.append(abs(float(t.replace(",", ""))))
    except ValueError:
      pass
  return out


def parts(text: str) -> list[tuple[str, str]]:
  """(clause label or "", words) for each numbered section of a text."""
  # many PDFs put the clause number on a line of its own
  text = re.sub(r"(?m)^(\d+(?:[.-]\d+){1,5})\.?[ \t]*\n(?=[*A-Z])", r"\1 ", text)
  out: list[tuple[str, list[str]]] = [("", [])]
  for line in text.splitlines():
    m = cr.SECTION.match(line)
    if m:
      out.append((m.group(1), [line[m.end():]]))
    else:
      out[-1][1].append(line)
  return [(a, "\n".join(b)) for a, b in out]


CITED = re.compile(r"\d+(?:[-.]\d+)+[a-z]?|\d+-\d+")


def cited_clauses(name: str, texts: list[str]) -> set[str]:
  """The clauses of the document `name` that the project's own texts cite.

  "UFC 3-550-01 3-11.5 and 3-11.6" gives 3-11.5 and 3-11.6 for UFC_3-550-01_2016.
  """
  code = re.search(r"([A-Za-z]+)[ _-]?(\d+(?:[-_ .]\d+)+)", name)
  if not code:
    return set()
  digits = r"[-_ .]?".join(re.findall(r"\d+", re.sub(r"_(?:19|20)\d\d.*", "", code.group(2))))
  mark = re.compile(rf"(?i)\b{code.group(1)}[ _-]?{digits}(?!\d)")
  # the clauses that follow the number, up to other words than these
  run = re.compile(r"(?i)(?:[\s,;()]|and|or|to|sections?|clauses?|paragraphs?|para\.?|table|"
                   r"\u00a7|\d+(?:[-.]\d+)+[a-z]?)*")
  out = set()
  for t in texts:
    for m in mark.finditer(t):
      out |= set(CITED.findall(run.match(t, m.end()).group(0)))
  return out


def stated(index: dict, out: str) -> list[dict]:
  """The sentences of the current project documents that state a limit."""
  found, seen, texts, long = [], set(), [], []
  try:
    with open(TASK) as fh:
      texts.append(("task text", fh.read()))
  except OSError:
    pass
  for f in index.get("files", []):
    if (f.get("older_than") or "NAME/FOLDER SAYS STALE" in f.get("flags", ())
        or f.get("ext") not in (".md", ".txt", ".pdf", ".docx")
        or re.search(r"(?i)supersed|template", f["path"])):
      continue
    try:
      with open(os.path.join(out, "text", f["key"] + ".txt")) as fh:
        text = fh.read().replace(doc_index.PAGE_SEP, "\n")
    except OSError:
      continue
    entry = (os.path.splitext(os.path.basename(f["path"]))[0], text)
    (long if (f.get("pages") or 1) > MAX_PAGES else texts).append(entry)
  own = [t for _, t in texts]
  wanted = {name: cited_clauses(name, own) for name, _ in long}
  for name, text in texts + [x for x in long if wanted[x[0]]]:
    for label, body in parts(text):
      if name in wanted and not any(
          label == c or label.startswith(c + ".") for c in wanted[name]):
        continue
      for sentence in SENTENCE.split(body):
        sentence = " ".join(sentence.split())
        values = []
        for m in LIMIT.finditer(sentence):
          after = numbers(sentence[m.end():m.end() + 70])
          values += after[:2] or numbers(sentence[max(0, m.start() - 25):m.start()])[-1:]
        if not values or squash(sentence) in seen:
          continue
        seen.add(squash(sentence))
        found.append({"doc": name, "clause": label, "values": values,
                      "text": sentence, "firm": bool(FIRM.search(sentence))})
  return found


def keys(doc: str) -> list[str]:
  words = [w for w in re.split(r"[^A-Za-z0-9]+", doc) if w]
  return [k for k in (squash("".join(words[:n])) for n in (4, 3, 2))
          if len(k) >= 4 and re.search(r"\d", k)]


def missing(rows: list[dict], limits: list[float], sources: list[str]) -> list[dict]:
  """The rows that no source cites and whose numbers are no limit of a line."""
  same = lambda a, b: abs(a - b) <= 0.004 * max(abs(a), abs(b), 1e-9)
  every = {k for r in rows for k in keys(r["doc"])}
  out = []
  for r in rows:
    own, cited = keys(r["doc"]), False
    if r["clause"]:
      label = re.compile(r"(?<![\d.\-])" + re.escape(r["clause"]) + r"(?![\d]|\.\d)")
      for s in sources:
        q = squash(s)
        # a source that names another document cites that one's clause
        if label.search(s) and (any(k in q for k in own)
                                or not any(k in q for k in every)):
          cited = True
          break
    # a small whole number is a limit of many lines: it proves nothing
    telling = [v for v in r["values"] if v >= 10 or v != int(v)]
    if not cited and not any(same(v, x) for v in telling for x in limits):
      out.append(r)
  # a few of each document first: a long specification does not hide the rest
  rank, count = [], {}
  for r in sorted(out, key=lambda r: not r["firm"]):
    count[r["doc"]] = count.get(r["doc"], 0) + 1
    rank.append((count[r["doc"]] > PER_DOCUMENT, r))
  return [r for _, r in sorted(rank, key=lambda x: x[0])]


def report(limits: list[float], sources: list[str],
           out: str = doc_index.DEFAULT_OUT) -> list[str]:
  """Lines for limits.py to print; [] when there is no index or no gap."""
  try:
    with open(os.path.join(out, "index.json")) as f:
      index = json.load(f)
  except (OSError, ValueError):
    index = {}
  gaps = missing(stated(index, out), limits, sources)
  if not gaps:
    return []
  lines = [f"NOT COMPARED: {len(gaps)} limits of the project's documents have "
           "no line here. Add a line for each one that binds your work:"]
  for r in gaps[:SHOWN]:
    at = LIMIT.search(r["text"]).start()
    lines.append(f"- {r['doc'][:60]} {r['clause'] or '(no clause number)'}: "
                 f"{r['text'][max(0, at - 110):at + 110].strip()}")
  if len(gaps) > SHOWN:
    lines.append(f"... and {len(gaps) - SHOWN} more")
  return lines


def register_report(sources: list[str], out: str = doc_index.DEFAULT_OUT) -> list[str]:
  """The rows of the delivered register, with a number, whose clause has no line."""
  try:
    with open(os.path.join(out, "index.json")) as f:
      root = json.load(f).get("root", "")
    since = os.path.getmtime(START) if os.path.exists(START) else 0
    _, rows = cr.find(os.path.join(root, "output"), since)
  except Exception:  # no register, or one that cannot be read
    return []
  if len(rows) < 2:
    return []
  d, c = cr.column(rows[0], "document"), cr.column(rows[0], "clause")
  r, v = cr.column(rows[0], "requirement"), cr.column(rows[0], "value")
  if None in (c, r, v):
    return []
  cited, open_rows = " | ".join(sources), []
  for row in rows[1:]:
    if max(c, r, v) >= len(row) or not cr.NUMBER.search(cr.LABEL.sub(" ", row[v])):
      continue
    clause = row[c].strip()
    if clause and not re.search(r"(?<![\w.\-])" + re.escape(clause) + r"(?![\w]|[.\-]\d)", cited):
      open_rows.append(f"- {(row[d] if d is not None else '')[:50]} {clause}: "
                       f"{row[r][:90]} = {row[v][:40]}")
  if not open_rows:
    return []
  return [f"REGISTERED, NOT CHECKED: {len(open_rows)} values of your register have no line "
          "here. Add a line for each one that your design must meet:"] + open_rows[:SHOWN] + (
              [f"... and {len(open_rows) - SHOWN} more"] if len(open_rows) > SHOWN else [])


if __name__ == "__main__":
  args = sys.argv[1:]
  where = args[args.index("--out") + 1] if "--out" in args else doc_index.DEFAULT_OUT
  print("\n".join(report([], [], where)) or "no index, or no stated limit")
