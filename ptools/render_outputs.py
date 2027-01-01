"""Render authored spreadsheet data and report text into task deliverables."""

import json
import math
import os
from pathlib import Path
import tempfile
from xml.sax.saxutils import escape


def workbook_from_json(source, target):
    from openpyxl import Workbook
    import os, sys
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    from sheets import style

    sheets = json.loads(source.read_text(encoding="utf-8"))
    if not isinstance(sheets, dict) or not 1 <= len(sheets) <= 50:
        raise ValueError("expected an object mapping sheet names to rows")
    book = Workbook()
    book.remove(book.active)
    seen = set()
    for name, rows in sheets.items():
        if not name.strip() or len(name) > 31 or name.casefold() in seen:
            raise ValueError(f"invalid or repeated sheet name {name!r}")
        seen.add(name.casefold())
        if not isinstance(rows, list) or len(rows) < 2 or not isinstance(rows[0], list):
            raise ValueError(f"{name}: provide headers followed by at least one data row")
        if not rows[0] or not all(isinstance(item, str) and item.strip() for item in rows[0]):
            raise ValueError(f"{name}: headers must be nonempty strings")
        table = book.create_sheet(name)
        for number, row in enumerate(rows, 1):
            if not isinstance(row, list) or len(row) != len(rows[0]):
                raise ValueError(f"{name}: row {number} does not match the header width")
            if all(value is None or value == "" for value in row):
                raise ValueError(f"{name}: row {number} is empty")
            for column, value in enumerate(row, 1):
                if value is not None and not isinstance(value, (str, int, float, bool)):
                    raise ValueError(f"{name}: expected a scalar cell value")
                if isinstance(value, float) and not math.isfinite(value):
                    raise ValueError(f"{name}: non-finite number in row {number}")
                cell = table.cell(number, column, value)
                if isinstance(value, str):
                    cell.data_type = "s"
        style(table)
    book.save(target)


def pdf_from_markdown(source, target):
    from reportlab.lib.styles import getSampleStyleSheet
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer

    text = source.read_text(encoding="utf-8").strip()
    if not any(line.strip() and not line.lstrip().startswith("#") for line in text.splitlines()):
        raise ValueError("report has headings but no calculation text")
    styles = getSampleStyleSheet()
    story = []
    for line in text.splitlines():
        line = line.strip()
        if line.startswith("# "):
            story.append(Paragraph(escape(line[2:]), styles["Title"]))
        elif line.startswith("## "):
            story.append(Paragraph(escape(line[3:]), styles["Heading2"]))
        elif line:
            story.append(Paragraph(escape(line), styles["BodyText"]))
        else:
            story.append(Spacer(1, 6))
    SimpleDocTemplate(str(target)).build(story)


def materialize(target):
    """Render a supported deliverable only from a corresponding authored file."""
    converters = {
        ".xlsx": (".json", workbook_from_json),
        ".pdf": (".md", pdf_from_markdown),
    }
    specification = converters.get(target.suffix.lower())
    if specification is None:
        return
    suffix, convert = specification
    source = target.with_name(target.name + suffix)
    if not source.is_file() or source.is_symlink():
        return
    if target.is_file() and source.stat().st_mtime_ns <= target.stat().st_mtime_ns:
        return
    if source.stat().st_size > 5_000_000:
        raise ValueError(f"conversion input exceeds 5 MB: {source.name}")
    fd, name = tempfile.mkstemp(dir=target.parent, suffix=target.suffix)
    os.close(fd)
    temporary = Path(name)
    try:
        convert(source, temporary)
        os.replace(temporary, target)
    except (ImportError, OSError, ValueError) as error:
        raise ValueError(f"{source.name}: {error}") from error
    finally:
        temporary.unlink(missing_ok=True)
