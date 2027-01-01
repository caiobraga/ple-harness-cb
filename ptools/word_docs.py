#!/usr/bin/env python3
"""Word documents: check a .docx, and change text in one and keep its format.

  python3 word_docs.py outline FILE.docx                       headings and word counts
  python3 word_docs.py check FILE.docx ["Section A|Section B"]  what is not finished

Write a new document as Markdown with make_docx.py. outline and check use the
standard library only; replace_text needs python-docx.
"""
from __future__ import annotations

import re
import sys
import zipfile
from xml.etree import ElementTree

W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
OPEN_END = re.compile(
    r"\b(?:TBD|TBC|TODO|XXX+|lorem ipsum|to be (?:determined|confirmed|completed))\b"
    r"|\[(?:insert|name|date|value|your|project|company|tbd)[^\]]{0,60}\]"
    r"|\{\{[^}]*\}\}|<(?:insert|name|date|value)[^>]{0,40}>", re.I)
MARKDOWN = re.compile(r"\*\*\S|^#{1,4} |^\|.*\|$|```")
squash = lambda s: re.sub(r"[^a-z0-9]+", "", s.lower())


def _blocks(path: str) -> list[tuple[str, str]]:
  """(kind, text) for each paragraph: kind is "h1".."h9", "p" or "cell"."""
  with zipfile.ZipFile(path) as z:
    body = ElementTree.fromstring(z.read("word/document.xml")).find(W + "body")
    names = {}
    if "word/styles.xml" in z.namelist():
      for s in ElementTree.fromstring(z.read("word/styles.xml")).iter(W + "style"):
        n = s.find(W + "name")
        names[s.get(W + "styleId")] = n.get(W + "val", "") if n is not None else ""
  cells = {id(p) for c in body.iter(W + "tc") for p in c.iter(W + "p")}
  out = []
  for p in body.iter(W + "p"):
    text = "".join(t.text or "" for t in p.iter(W + "t"))
    s = p.find(f"{W}pPr/{W}pStyle")
    sid = s.get(W + "val", "") if s is not None else ""
    m = re.match(r"(?i)heading ?(\d)", names.get(sid, sid))
    title = names.get(sid, sid).lower() == "title"
    out.append(("cell" if id(p) in cells else f"h{m.group(1)}" if m else
                "h1" if title else "p", text.strip()))
  return out


def outline(path: str) -> list[tuple[int, str, int]]:
  """(level, heading, words under it up to the next heading). Level 0 is the
  text before the first heading."""
  out = [[0, "", 0]]
  for kind, text in _blocks(path):
    if kind[0] == "h" and text:
      out.append([int(kind[1]), text, 0])
    else:
      out[-1][2] += len(text.split())
  return [tuple(x) for x in out if x[1] or x[2]]


def check_doc(path: str, sections: list[str] | tuple = ()) -> list[str]:
  """What is not finished: requested sections with no heading, headings with no
  text, placeholders, Markdown marks left in the text."""
  heads, out = outline(path), []
  for want in sections:
    if not any(squash(want) in squash(h) for _, h, _ in heads if h):
      out.append(f"no heading for the section {want!r}")
  for i, (level, head, words) in enumerate(heads):
    if head and not words and not (i + 1 < len(heads) and heads[i + 1][0] > level):
      out.append(f"no text under the heading {head!r}")
  for _, text in _blocks(path):
    m = OPEN_END.search(text)
    if m:
      out.append(f"placeholder {m.group(0)!r} in: {text[:90]}")
    elif MARKDOWN.search(text):
      out.append(f"Markdown marks in: {text[:90]}")
  if sum(w for *_, w in heads) < 20:
    out.append("almost no text in the document")
  return out


def replace_text(path: str, out: str, changes: dict[str, str]) -> dict[str, int]:
  """Replaces text in paragraphs, tables, headers and footers and keeps the
  format, also when Word split the text in several runs. Returns the number of
  replacements of each text. A text that is not found is an error, and nothing
  is written."""
  import docx
  doc = docx.Document(path)

  def paragraphs(part):
    yield from part.paragraphs
    for t in part.tables:
      seen = set()
      for row in t.rows:
        for cell in row.cells:
          if id(cell._tc) not in seen:
            seen.add(id(cell._tc))
            yield from paragraphs(cell)

  parts = [doc]
  for s in doc.sections:
    parts += [s.header, s.footer]
  count, done = dict.fromkeys(changes, 0), set()
  for part in parts:
    for p in paragraphs(part):
      if id(p._p) in done:
        continue
      done.add(id(p._p))
      for old, new in changes.items():
        start = 0
        while old:
          runs, text = p.runs, "".join(r.text for r in p.runs)
          at = text.find(old, start)
          if at < 0:
            break
          count[old] += 1
          pos, end, put = 0, at + len(old), False
          for r in runs:
            a, b = pos, pos + len(r.text)
            pos = b
            if b <= at or a >= end:
              continue
            keep = r.text[:max(0, at - a)], r.text[max(0, end - a):]
            r.text = keep[0] + ("" if put else new) + keep[1]
            put = True
          start = at + len(new)
  missing = [k for k, n in count.items() if not n]
  if missing:
    raise ValueError(f"not found, nothing written: {missing}")
  doc.save(out)
  return count


if __name__ == "__main__":
  a = sys.argv[1:]
  if len(a) < 2 or a[0] not in ("outline", "check"):
    print(__doc__)
    sys.exit(2)
  if a[0] == "outline":
    for lev, title, n in outline(a[1]):
      print(f"{'  ' * max(0, lev - 1)}{title or '(before the first heading)'} [{n} words]")
    sys.exit(0)
  found = check_doc(a[1], [s for s in (a[2].split("|") if len(a) > 2 else []) if s.strip()])
  print("\n".join(found) or f"OK {a[1]}")
  sys.exit(1 if found else 0)
