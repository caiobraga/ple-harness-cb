#!/usr/bin/env python3
"""Writes a .docx file from simple Markdown, with the standard library only.

Usage:
  python3 make_docx.py OUT.docx [IN.md | "markdown text"]   (none: stdin)

Markdown that it knows: "# ", "## ", "### " headings; "- " or "* " bullets;
"1. " numbered items; "| a | b |" tables (a "|---|" line is skipped);
**bold** and *italic* inside a line; a blank line ends a paragraph. Everything else is a
plain paragraph. The file opens in Word and LibreOffice, and python-docx
reads it (paragraphs, tables, heading styles).
"""

from __future__ import annotations

import os
import re
import sys
import zipfile
from xml.sax.saxutils import escape

W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"

CONTENT_TYPES = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">
<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>
<Default Extension="xml" ContentType="application/xml"/>
<Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>
<Override PartName="/word/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.styles+xml"/>
<Override PartName="/word/footer1.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.footer+xml"/>
<Override PartName="/docProps/core.xml" ContentType="application/vnd.openxmlformats-package.core-properties+xml"/>
</Types>"""

RELS = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/>
<Relationship Id="rId2" Type="http://schemas.openxmlformats.org/package/2006/relationships/metadata/core-properties" Target="docProps/core.xml"/>
</Relationships>"""

DOC_RELS = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/>
<Relationship Id="rId2" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/footer" Target="footer1.xml"/>
</Relationships>"""


R = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
FOOTER = (f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?><w:ftr xmlns:w="{W}">'
          '<w:p><w:pPr><w:jc w:val="center"/></w:pPr><w:r><w:t xml:space="preserve">'
          'Page </w:t></w:r><w:fldSimple w:instr=" PAGE "><w:r><w:t>1</w:t></w:r>'
          '</w:fldSimple></w:p></w:ftr>')


def _style(sid: str, name: str, size: int, bold: bool, based: str = "") -> str:
  b = "<w:b/>" if bold else ""
  base = f'<w:basedOn w:val="{based}"/>' if based else ""
  return (f'<w:style w:type="paragraph" w:styleId="{sid}"><w:name w:val="{name}"/>'
          f'{base}<w:qFormat/><w:pPr><w:spacing w:before="120" w:after="80"/></w:pPr>'
          f'<w:rPr>{b}<w:sz w:val="{size}"/></w:rPr></w:style>')


STYLES = (f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
          f'<w:styles xmlns:w="{W}">'
          '<w:docDefaults><w:rPrDefault><w:rPr><w:rFonts w:ascii="Calibri" '
          'w:hAnsi="Calibri"/><w:sz w:val="22"/></w:rPr></w:rPrDefault>'
          '</w:docDefaults>'
          + _style("Normal", "Normal", 22, False).replace(
              '<w:style w:type="paragraph"', '<w:style w:type="paragraph" w:default="1"', 1)
          + _style("Title", "Title", 36, True, "Normal")
          + _style("Heading1", "heading 1", 32, True, "Normal")
          + _style("Heading2", "heading 2", 28, True, "Normal")
          + _style("Heading3", "heading 3", 24, True, "Normal")
          + _style("ListBullet", "List Bullet", 22, False, "Normal")
          + _style("ListNumber", "List Number", 22, False, "Normal")
          + '<w:style w:type="table" w:styleId="TableGrid"><w:name w:val="Table Grid"/>'
          '<w:tblPr><w:tblBorders>'
          + "".join(f'<w:{e} w:val="single" w:sz="4" w:space="0" w:color="000000"/>'
                    for e in ("top", "left", "bottom", "right", "insideH", "insideV"))
          + '</w:tblBorders></w:tblPr></w:style></w:styles>')


def _runs(text: str) -> str:
  out = []
  for i, part in enumerate(re.split(r"\*\*(.+?)\*\*", text)):
    # *italic* starts and ends at a letter or digit: "2 * 3 * 4" is not italic
    for j, bit in enumerate(re.split(r"(?<![\w*])\*(\w(?:[^*]*\w)?)\*(?![\w*])", part)):
      if bit:
        look = ("<w:b/>" if i % 2 else "") + ("<w:i/>" if j % 2 else "")
        out.append(f'<w:r>{f"<w:rPr>{look}</w:rPr>" if look else ""}'
                   f'<w:t xml:space="preserve">{escape(bit)}</w:t></w:r>')
  return "".join(out)


def _para(text: str, style: str = "", prefix: str = "") -> str:
  ppr = f'<w:pPr><w:pStyle w:val="{style}"/></w:pPr>' if style else ""
  return f"<w:p>{ppr}{_runs(prefix + text)}</w:p>"


def _table(rows: list[list[str]]) -> str:
  width = max(len(r) for r in rows)
  # 9360 twips is the text width of the page: share it by the text lengths
  size = [min(40, max(6, *(len(r[c]) for r in rows if c < len(r))))
          for c in range(width)]
  size = [max(500, 9360 * n // sum(size)) for n in size]
  grid = "".join(f'<w:gridCol w:w="{n}"/>' for n in size)
  body = []
  for n, row in enumerate(rows):
    cells = []
    for k, c in enumerate(row + [""] * (width - len(row))):
      text = f"**{c}**" if n == 0 and c and "**" not in c else c
      shade = '<w:shd w:val="clear" w:color="auto" w:fill="D9E2F3"/>' if n == 0 else ""
      cells.append(f'<w:tc><w:tcPr><w:tcW w:w="{size[k]}" w:type="dxa"/>{shade}</w:tcPr>'
                   f"{_para(text)}</w:tc>")
    head = "<w:tblHeader/>" if n == 0 else ""
    body.append(f"<w:tr><w:trPr><w:cantSplit/>{head}</w:trPr>" + "".join(cells) + "</w:tr>")
  return (f'<w:tbl><w:tblPr><w:tblStyle w:val="TableGrid"/><w:tblW w:w="{sum(size)}" '
          f'w:type="dxa"/></w:tblPr><w:tblGrid>{grid}</w:tblGrid>'
          + "".join(body) + "</w:tbl>")


def body_xml(md: str) -> tuple[str, str]:
  """The <w:body> content and the title (first heading) of the Markdown."""
  parts, para, table, title = [], [], [], ""

  def flush():
    if para:
      parts.append(_para(" ".join(para)))
      para.clear()
    if table:
      parts.append(_table(table))
      table.clear()

  for raw in md.splitlines():
    line = raw.rstrip()
    s = line.strip()
    if s.startswith("|") and s.endswith("|") and len(s) > 1:
      if para:
        parts.append(_para(" ".join(para)))
        para.clear()
      cells = [c.strip() for c in s[1:-1].split("|")]
      if not all(re.fullmatch(r":?-{2,}:?", c) for c in cells if c):
        table.append(cells)
      continue
    if table:
      flush()
    m = re.match(r"(#{1,3})\s+(.*)", s)
    if m:
      flush()
      title = title or m.group(2)
      parts.append(_para(m.group(2), f"Heading{len(m.group(1))}"))
    elif re.match(r"[-*]\s+", s):
      flush()
      parts.append(_para(re.sub(r"^[-*]\s+", "", s), "ListBullet", "• "))
    elif re.match(r"\d+[.)]\s+", s):
      flush()
      n = re.match(r"(\d+)[.)]\s+", s).group(1)
      parts.append(_para(re.sub(r"^\d+[.)]\s+", "", s), "ListNumber", f"{n}. "))
    elif not s:
      flush()
    else:
      para.append(s)
  flush()
  return "".join(parts), title


def make(md: str, out: str) -> None:
  body, title = body_xml(md)
  doc = (f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
         f'<w:document xmlns:w="{W}" xmlns:r="{R}"><w:body>{body}'
         '<w:sectPr><w:footerReference w:type="default" r:id="rId2"/><w:pgSz w:w="12240" w:h="15840"/><w:pgMar w:top="1440" '
         'w:right="1440" w:bottom="1440" w:left="1440" w:header="720" '
         'w:footer="720" w:gutter="0"/></w:sectPr></w:body></w:document>')
  core = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
          '<cp:coreProperties xmlns:cp="http://schemas.openxmlformats.org/'
          'package/2006/metadata/core-properties" xmlns:dc="http://purl.org/'
          f'dc/elements/1.1/"><dc:title>{escape(title)}</dc:title>'
          '</cp:coreProperties>')
  with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
    z.writestr("[Content_Types].xml", CONTENT_TYPES)
    z.writestr("_rels/.rels", RELS)
    z.writestr("word/_rels/document.xml.rels", DOC_RELS)
    z.writestr("word/document.xml", doc)
    z.writestr("word/styles.xml", STYLES)
    z.writestr("word/footer1.xml", FOOTER)
    z.writestr("docProps/core.xml", core)


def main(argv: list[str]) -> int:
  if not argv or argv[0] in ("-h", "--help") or not argv[0].endswith(".docx"):
    print(__doc__)
    return 2
  if len(argv) > 1 and os.path.isfile(argv[1]):
    md = open(argv[1], encoding="utf-8").read()
  elif len(argv) == 2 and re.fullmatch(
      r"\S+\.(?:md|markdown|txt)", argv[1].strip(), re.I):
    # In a dev run the path itself became the whole text of the memo.
    print(f"no such file: {argv[1]}. Nothing was written. Write the Markdown "
          "text to that file first, then run this command again.",
          file=sys.stderr)
    return 1
  elif len(argv) > 1:  # the Markdown itself, given as the argument
    md = "\n".join(argv[1:])
  else:
    md = sys.stdin.read()
  os.makedirs(os.path.dirname(os.path.abspath(argv[0])), exist_ok=True)
  if not md.strip():
    print("no text: give a Markdown file or text on stdin", file=sys.stderr)
    return 1
  make(md, argv[0])
  body, _ = body_xml(md)
  print(f"wrote {argv[0]}: {body.count('<w:p>')} "
        f"paragraphs, {body.count('<w:tbl>')} tables")
  return 0


if __name__ == "__main__":
  sys.exit(main(sys.argv[1:]))
