"""Makes small test documents with the standard library only.

The trap suite uses these to build synthetic project folders: PDF (with
visible, white, tiny and invisible text), DOCX (with hidden runs and
comments), XLSX (with a hidden sheet), EML and DXF. The files are minimal
but valid enough for pdftotext, zip readers and the harness's doc_index.
"""

from __future__ import annotations

import zipfile
from email.message import EmailMessage


def _pdf_escape(s: str) -> str:
  return s.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def pdf(path: str, pages: list[list[dict]], info: dict | None = None) -> None:
  """Writes a PDF. Each page is a list of runs.

  A run is {"text": str, "size": 11, "color": (0,0,0), "mode": 0, "y": None}.
  mode 3 is invisible text; color (1,1,1) is white text.
  """
  objs: list[bytes] = []

  def add(b: bytes) -> int:
    objs.append(b)
    return len(objs)

  font = add(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>")
  page_ids = []
  pages_id_placeholder = len(objs) + 1 + 2 * len(pages)
  for runs in pages:
    lines = ["BT"]
    y = 760
    for r in runs:
      size = r.get("size", 11)
      c = r.get("color", (0, 0, 0))
      yy = r.get("y", y)
      lines.append(f"{c[0]} {c[1]} {c[2]} rg {r.get('mode', 0)} Tr "
                   f"/F1 {size} Tf 1 0 0 1 50 {yy} Tm "
                   f"({_pdf_escape(r['text'])}) Tj")
      y = yy - max(14, size + 3)
    lines.append("ET")
    stream = "\n".join(lines).encode("latin-1", "replace")
    content = add(b"<< /Length %d >>\nstream\n" % len(stream) + stream +
                  b"\nendstream")
    page_ids.append(add(
        b"<< /Type /Page /Parent %d 0 R /MediaBox [0 0 612 792] "
        b"/Resources << /Font << /F1 %d 0 R >> >> /Contents %d 0 R >>"
        % (pages_id_placeholder, font, content)))
  kids = " ".join(f"{p} 0 R" for p in page_ids).encode()
  pages_id = add(b"<< /Type /Pages /Kids [" + kids + b"] /Count %d >>"
                 % len(page_ids))
  assert pages_id == pages_id_placeholder
  catalog = add(b"<< /Type /Catalog /Pages %d 0 R >>" % pages_id)
  info_id = None
  if info:
    body = " ".join(f"/{k} ({_pdf_escape(v)})" for k, v in info.items())
    info_id = add(("<< " + body + " >>").encode("latin-1", "replace"))
  out = bytearray(b"%PDF-1.4\n")
  offsets = []
  for i, o in enumerate(objs, 1):
    offsets.append(len(out))
    out += b"%d 0 obj\n" % i + o + b"\nendobj\n"
  xref = len(out)
  out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objs) + 1)
  for off in offsets:
    out += b"%010d 00000 n \n" % off
  trailer = b"<< /Size %d /Root %d 0 R" % (len(objs) + 1, catalog)
  if info_id:
    trailer += b" /Info %d 0 R" % info_id
  out += b"trailer\n" + trailer + b" >>\nstartxref\n%d\n%%%%EOF\n" % xref
  with open(path, "wb") as f:
    f.write(out)


def _x(s: str) -> str:
  return (s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;"))


def docx(path: str, paragraphs: list, comment: str | None = None,
         core_title: str | None = None) -> None:
  """Writes a DOCX. A paragraph is a str, or {"text":..., "hidden": True}."""
  body = []
  for p in paragraphs:
    if isinstance(p, str):
      p = {"text": p}
    rpr = "<w:rPr><w:vanish/></w:rPr>" if p.get("hidden") else ""
    if p.get("white"):
      rpr = '<w:rPr><w:color w:val="FFFFFF"/><w:sz w:val="2"/></w:rPr>'
    body.append(f'<w:p><w:r>{rpr}<w:t xml:space="preserve">{_x(p["text"])}'
                "</w:t></w:r></w:p>")
  ns = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'
  doc = (f'<?xml version="1.0" encoding="UTF-8"?><w:document {ns}><w:body>'
         + "".join(body) + "</w:body></w:document>")
  types = ('<?xml version="1.0" encoding="UTF-8"?><Types xmlns="http://schemas'
           '.openxmlformats.org/package/2006/content-types"><Default Extension='
           '"rels" ContentType="application/vnd.openxmlformats-package.relation'
           'ships+xml"/><Default Extension="xml" ContentType="application/xml"/>'
           '<Override PartName="/word/document.xml" ContentType="application/'
           'vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml'
           '"/></Types>')
  rels = ('<?xml version="1.0" encoding="UTF-8"?><Relationships xmlns="http://'
          'schemas.openxmlformats.org/package/2006/relationships"><Relationship'
          ' Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/'
          '2006/relationships/officeDocument" Target="word/document.xml"/>'
          '</Relationships>')
  with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
    z.writestr("[Content_Types].xml", types)
    z.writestr("_rels/.rels", rels)
    z.writestr("word/document.xml", doc)
    if comment:
      z.writestr("word/comments.xml",
                 f'<?xml version="1.0"?><w:comments {ns}><w:comment w:id="0">'
                 f"<w:p><w:r><w:t>{_x(comment)}</w:t></w:r></w:p></w:comment>"
                 "</w:comments>")
    if core_title:
      z.writestr("docProps/core.xml",
                 '<?xml version="1.0"?><cp:coreProperties xmlns:cp="http://'
                 'schemas.openxmlformats.org/package/2006/metadata/core-'
                 'properties" xmlns:dc="http://purl.org/dc/elements/1.1/">'
                 f"<dc:title>{_x(core_title)}</dc:title></cp:coreProperties>")


def xlsx(path: str, sheets: dict[str, list[list]],
         hidden: tuple[str, ...] = ()) -> None:
  """Writes an XLSX with inline strings. `hidden` sheets get state=hidden."""
  ns = 'xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"'
  rns = ('xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/'
         'relationships"')
  names = list(sheets)
  wb = (f'<?xml version="1.0" encoding="UTF-8"?><workbook {ns} {rns}><sheets>'
        + "".join(
            f'<sheet name="{_x(n)}" sheetId="{i}" r:id="rId{i}"'
            + (' state="hidden"' if n in hidden else "") + "/>"
            for i, n in enumerate(names, 1))
        + "</sheets></workbook>")
  wrels = ('<?xml version="1.0"?><Relationships xmlns="http://schemas.'
           'openxmlformats.org/package/2006/relationships">' + "".join(
               f'<Relationship Id="rId{i}" Type="http://schemas.openxmlformats'
               '.org/officeDocument/2006/relationships/worksheet" '
               f'Target="worksheets/sheet{i}.xml"/>'
               for i in range(1, len(names) + 1)) + "</Relationships>")
  types = ('<?xml version="1.0"?><Types xmlns="http://schemas.openxmlformats.'
           'org/package/2006/content-types"><Default Extension="rels" '
           'ContentType="application/vnd.openxmlformats-package.relationships'
           '+xml"/><Default Extension="xml" ContentType="application/xml"/>'
           '<Override PartName="/xl/workbook.xml" ContentType="application/vnd.'
           'openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
           + "".join(
               f'<Override PartName="/xl/worksheets/sheet{i}.xml" ContentType='
               '"application/vnd.openxmlformats-officedocument.spreadsheetml.'
               'worksheet+xml"/>' for i in range(1, len(names) + 1))
           + "</Types>")
  rels = ('<?xml version="1.0"?><Relationships xmlns="http://schemas.'
          'openxmlformats.org/package/2006/relationships"><Relationship '
          'Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/'
          '2006/relationships/officeDocument" Target="xl/workbook.xml"/>'
          "</Relationships>")

  def col(i: int) -> str:
    s = ""
    i += 1
    while i:
      i, r = divmod(i - 1, 26)
      s = chr(65 + r) + s
    return s

  with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
    z.writestr("[Content_Types].xml", types)
    z.writestr("_rels/.rels", rels)
    z.writestr("xl/workbook.xml", wb)
    z.writestr("xl/_rels/workbook.xml.rels", wrels)
    for i, n in enumerate(names, 1):
      rows = []
      for ri, row in enumerate(sheets[n], 1):
        cells = []
        for ci, v in enumerate(row):
          ref = f"{col(ci)}{ri}"
          if isinstance(v, (int, float)):
            cells.append(f'<c r="{ref}"><v>{v}</v></c>')
          else:
            cells.append(f'<c r="{ref}" t="inlineStr"><is><t>{_x(str(v))}'
                         "</t></is></c>")
        rows.append(f'<row r="{ri}">{"".join(cells)}</row>')
      z.writestr(f"xl/worksheets/sheet{i}.xml",
                 f'<?xml version="1.0"?><worksheet {ns}><sheetData>'
                 + "".join(rows) + "</sheetData></worksheet>")


def eml(path: str, sender: str, to: str, subject: str, body: str,
        date: str = "Mon, 03 Mar 2025 09:00:00 +0000",
        headers: dict | None = None, html: str | None = None) -> None:
  m = EmailMessage()
  m["From"], m["To"], m["Subject"], m["Date"] = sender, to, subject, date
  for k, v in (headers or {}).items():
    m[k] = v
  m.set_content(body)
  if html:
    m.add_alternative(html, subtype="html")
  with open(path, "wb") as f:
    f.write(bytes(m))


def dxf(path: str, texts: list[tuple[str, str, float, float]],
        extra_layers: tuple[str, ...] = ()) -> None:
  """Writes a DXF with TEXT entities: (layer, text, x, y)."""
  out = ["0", "SECTION", "2", "ENTITIES"]
  for layer, text, x, y in texts:
    out += ["0", "TEXT", "8", layer, "10", str(x), "20", str(y), "40", "2.5",
            "1", text]
  for layer in extra_layers:
    out += ["0", "LINE", "8", layer, "10", "0", "20", "0", "11", "1", "21",
            "1"]
  out += ["0", "ENDSEC", "0", "EOF"]
  with open(path, "w") as f:
    f.write("\n".join(out) + "\n")
