"""Additions to the Pi harness, each one switchable by env.

- PT_DOCINDEX (default "1"): copy ptools/ into the task container, build the
  document index of the task's project folder, and show its inventory to the
  model with the task.
- PT_CHECKLIST (default "1"): before the run ends, check every file that the
  task names as a deliverable and every input file that changed, and give the
  model one review turn built on those results (never a bare "check your
  work": self-review with no external signal does not help, Huang et al.
  2023). Deliverables are backed up before that turn and restored if the
  turn breaks one that was valid.

Each switch exists so a dev-set ablation can turn it off. Nothing here names
or detects a specific task.
"""

from __future__ import annotations

import base64
import os
import pathlib
import json
import re
import shlex
from typing import Any

import memo

SRC = pathlib.Path(__file__).resolve().parent
REMOTE = "/tmp/ptools"
INVENTORY_CHARS = 12_000
# A file the task asks for: an absolute path with an extension.
# It must start at a boundary (not inside a relative path or a date such as
# 07/09/2025) and its first folder must hold a letter.
PATH_RE = re.compile(
    r"(?<![\w.\-/])(/[A-Za-z_][\w.\-]*(?:/[\w.\-]+)*\.[A-Za-z][A-Za-z0-9]{0,4})\b")
DIR_RE = re.compile(r"(?<![\w.\-/])(/[A-Za-z_][\w.\-]*(?:/[\w.\-]+)*)/?")
FALLBACK_ROOTS = ("/filesystem", "/app/files", "/app")
CHECK_EXT = {".zip", ".docx", ".xlsx", ".pptx", ".py", ".json", ".ifc",
             ".pdf", ".csv", ".md", ".txt", ".dxf", ".xml", ".yaml", ".yml"}


def on(name: str, default: str = "1") -> bool:
  return os.environ.get(name, default) not in ("0", "false", "no", "")


async def install_ptools(session: Any) -> bool:
  """Copies ptools/*.py into the task container. Returns True on success."""
  try:
    for path in sorted((SRC / "ptools").glob("*.py")):
      await session.write_file(f"{REMOTE}/{path.name}", path.read_bytes())
    return True
  except Exception as exc:  # the task still runs without the tools
    await session.log(f"ptools not installed: {exc}")
    return False


def project_roots(instruction: str, workdir: str) -> list[str]:
  """Candidate folders the task points at, most specific first."""
  dirs = []
  for m in DIR_RE.finditer(instruction):
    p = m.group(1).rstrip(".")
    if re.search(r"\.[A-Za-z0-9]{1,5}$", p):  # a file: use its folder
      p = p.rsplit("/", 1)[0]
      if p.endswith("/output"):
        p = p[: -len("/output")]
    if p.count("/") >= 1 and p not in dirs and not p.startswith(
        ("/tmp", "/dev", "/proc", "/usr", "/bin", "/etc")):
      dirs.append(p)
  for extra in (workdir, *FALLBACK_ROOTS):
    if extra and extra not in ("/", "/tmp") and extra not in dirs:
      dirs.append(extra)
  return dirs


async def build_index(session: Any, instruction: str,
                      budget: float = 600) -> tuple[str, str]:
  """Builds the index of the first existing project folder.

  Only that folder is tried: a failed build does not move on to a larger
  parent folder. `budget` bounds the time in seconds.

  Returns:
    A text block to add to the task message ("" when nothing was indexed),
    and the folder that exists ("" when none).
  """
  root = await first_root(session, instruction)
  if not root:
    return "", ""
  r = await session.exec(
      f"python3 {REMOTE}/doc_index.py build {shlex.quote(root)} "
      f"--out /tmp/doc_index --limit 250 --deadline {int(budget * 0.9)} "
      "2>/dev/null",
      timeout_sec=max(30, int(budget)),
  )
  out = (r.get("output") or "").strip()
  at = out.find("ROOT ")
  if r.get("exit_code") != 0 or at < 0:
    return "", root
  out = out[at:]
  if "(0 files," in out.splitlines()[0]:
    return "", root
  if len(out) > INVENTORY_CHARS:
    out = out[:INVENTORY_CHARS] + "\n... (run `inv` for the full list)"
  return (
      "\n\n---\nDocument index (built by the harness before you start; "
      "it is a map, not a substitute for reading the documents that "
      "govern):\n"
      f"{out}\n\n"
      f"Search it with `python3 {REMOTE}/doc_index.py search "
      "\"regex\" -C 2 [--path SUBSTR]` (results give file, page and line), "
      f"and print a file with `python3 {REMOTE}/doc_index.py show PATH "
      "[--pages A-B]`. DXF drawings are shown as their text callouts with "
      "layer and position. Cite the file and page of each value you use."
  ), root


async def first_root(session: Any, instruction: str) -> str:
  """The first candidate project folder that exists (one exec)."""
  roots = project_roots(instruction, session.workdir)
  cmd = "; ".join(f"test -d {shlex.quote(r)} && echo {shlex.quote(r)}"
                  for r in roots)
  r = await session.exec(cmd + "; true", timeout_sec=30)
  found = [l.strip() for l in (r.get("output") or "").splitlines()]
  return next((x for x in roots if x in found), "")


def from_task(root: str, instruction: str) -> bool:
  """True when the task text names the folder (not a fallback guess)."""
  return bool(root) and root in instruction


SNAP = "/tmp/.ple_snapshot"
BACKUP = "/tmp/.ple_backup"


async def save_inputs(session: Any, root: str, budget: float = 300) -> str:
  """Records the input files (and copies them if they fit)."""
  if not root:
    return ""
  r = await session.exec(
      f"python3 {REMOTE}/snapshot.py save {shlex.quote(root)} --out {SNAP} "
      "2>/dev/null", timeout_sec=max(30, int(budget)))
  return (r.get("output") or "").strip()[:200]


START = "/tmp/.ple_start"


async def mark_start(session: Any) -> bool:
  """Writes the start marker; True when it is there."""
  r = await session.exec(f"touch {START} && echo ok", timeout_sec=30)
  return "ok" in (r.get("output") or "")


async def new_files(session: Any, dirs: list[str]) -> int:
  """Files under dirs written after the start marker (at most 50 counted).

  Version-control and cache folders are not counted. An error gives 1, so
  that a failed check never starts a review.
  """
  roots = " ".join(shlex.quote(d) for d in dict.fromkeys(d for d in dirs if d))
  if not roots:
    return 1
  r = await session.exec(
      f"find {roots} -xdev -type f -newer {START} -not -path '*/.git/*' "
      "-not -path '*/__pycache__/*' -not -path '*/node_modules/*' "
      "2>/dev/null | head -50 | wc -l", timeout_sec=60)
  try:
    return int((r.get("output") or "").strip().splitlines()[-1])
  except (ValueError, IndexError):
    return 1


async def written_documents(session: Any, dirs: list[str]) -> list[str]:
  """The office documents under dirs written after the start marker, the newest first.

  A task that names its file with no full path gives no deliverable to check.
  """
  roots = " ".join(shlex.quote(d) for d in dict.fromkeys(d for d in dirs if d))
  if not roots:
    return []
  names = " -o ".join(f"-iname '*.{e}'" for e in ("docx", "xlsx", "pdf"))
  r = await session.exec(
      f"find {roots} -xdev -type f -newer {START} \\( {names} \\) -not -path '*/.*' "
      "-print0 2>/dev/null | xargs -r -0 ls -t 2>/dev/null | head -3", timeout_sec=60)
  return [l for l in (r.get("output") or "").splitlines() if l.startswith("/")]


async def uploaded_documents(session: Any, text: str) -> list[str]:
  """The local copies, in /tmp, of the documents that text names.

  An agent that files its document in an application makes it in /tmp first.
  Only a name that the task or the last message gives counts: /tmp also holds
  the copies of the inputs.
  """
  names = {n.lower() for n in re.findall(r"[\w.()-]+\.(?:docx|xlsx|pdf)\b", text, re.I)}
  if not names:
    return []
  r = await session.exec(
      f"find /tmp -maxdepth 3 -xdev -type f -newer {START} -not -path '*/.*' "
      "\\( -iname '*.docx' -o -iname '*.xlsx' -o -iname '*.pdf' \\) "
      "-print0 2>/dev/null | xargs -r -0 ls -t 2>/dev/null | head -60", timeout_sec=60)
  return [l for l in (r.get("output") or "").splitlines()
          if l.startswith("/") and l.rsplit("/", 1)[1].lower() in names][:3]


async def changed_inputs(session: Any, budget: float = 180) -> str:
  r = await session.exec(f"python3 {REMOTE}/snapshot.py compare --out {SNAP} "
                         "2>/dev/null", timeout_sec=max(30, int(budget)))
  return (r.get("output") or "").strip() if r.get("exit_code") == 0 else ""


async def backup(session: Any, paths: list[str]) -> bool:
  if paths:
    r = await session.exec(f"python3 {REMOTE}/snapshot.py backup {BACKUP} "
                       + " ".join(shlex.quote(p) for p in paths),
                       timeout_sec=300)
    lines = set((r.get("output") or "").splitlines())
    return r.get("exit_code") == 0 and all("BACKED UP " + p in lines for p in paths)
  return False


async def restore(session: Any, paths: list[str]) -> str:
  if not paths:
    return ""
  r = await session.exec(f"python3 {REMOTE}/snapshot.py restore {BACKUP} "
                         + " ".join(shlex.quote(p) for p in paths),
                         timeout_sec=300)
  return (r.get("output") or "").strip()


def failed_paths(report: str) -> list[str]:
  """Paths with a line that is not OK."""
  return [p for p, v in file_status(report).items() if v != "OK"]


def file_status(report: str) -> dict[str, str]:
  """Maps each checked path to OK or to the fault that was found."""
  status = {}
  for line in report.splitlines():
    word, _, rest = line.partition(" ")
    if word in ("OK", "MISSING", "EMPTY", "BROKEN", "PLACEHOLDER",
                "UNCHANGED", "INCOMPLETE") and rest:
      path = rest.split(" (")[0].split(": ")[0].strip()
      status[path] = word
  return status


def has_failure(report: str) -> bool:
  return any(v != "OK" for v in file_status(report).values())


# A path in an output folder, relative to the working folder. Five of the 29
# dev tasks name their deliverable only so ("a script at `output/x.py`").
OUT_NAMES = r"(?:outputs?|submissions?|deliverables?)"
REL_RE = re.compile(
    rf"(?<![\w./\-])(?:\./)?({OUT_NAMES}/(?:[\w.\-]+/)*[\w.\-]*)", re.I)
# "under `output/`": the folder is the deliverable
DIR_BEFORE = re.compile(r"(?i)\b(?:under|in|into|inside|to)\W+(?:the\W+)?"
                        r"(?:[\w-]+\W+){0,3}$")
# a name that the task gives as a default or as optional is not a deliverable
OPTIONAL_BEFORE = re.compile(
    r"(?i)(?:\bdefaults?\b|\boptional(?:ly)?\b|\bmay\b|\bnext to\b|\be\.g\.)"
    r"[^.;]{0,60}$")


def expected_files(instruction: str, workdir: str = "") -> list[str]:
  """File paths that the task names (a superset of the deliverables).

  Absolute paths first, then paths in an output folder that are relative to
  `workdir`. An output folder that the task names with no file in it is
  given with a slash at its end.
  """
  found = []
  for m in PATH_RE.finditer(instruction):
    p = m.group(1)
    if os.path.splitext(p)[1].lower() in CHECK_EXT and p not in found:
      found.append(p)
  if not workdir:
    return found
  folders = []
  for m in REL_RE.finditer(instruction):
    rel = m.group(1).rstrip(".")
    before = instruction[max(0, m.start() - 80):m.start()]
    if OPTIONAL_BEFORE.search(before) or any(
        f.endswith("/" + rel) for f in found):
      continue
    full = workdir.rstrip("/") + "/" + rel
    if rel.endswith("/"):
      if DIR_BEFORE.search(before) and full not in folders:
        folders.append(full)
    elif os.path.splitext(rel)[1].lower() in CHECK_EXT and full not in found:
      found.append(full)
  return found + [d for d in folders
                  if not any("/" + d.rstrip("/").rsplit("/", 1)[-1] + "/" in f
                             for f in found)]


OUT_DIR = re.compile(rf"/{OUT_NAMES}/", re.I)

# A file in an output folder that the final message names. A bare name does
# not count: in 14 of the 29 reference messages it is a member of a zip.
CLAIM_RE = re.compile(
    rf"(?<![\w./\-])((?:/(?:[\w.\-]+/)*|\./)?{OUT_NAMES}/(?:[\w.\-]+/)*"
    r"[\w\-][\w.\-]*\.[A-Za-z]\w{0,4})(?![\w/])", re.I)


def claimed_files(final_message: str, workdir: str) -> list[str]:
  """Full paths of the output files that the final message names."""
  found = []
  for m in CLAIM_RE.finditer(final_message or ""):
    path = m.group(1)
    if not path.startswith("/"):
      path = workdir.rstrip("/") + "/" + path.removeprefix("./")
    if path not in found:
      found.append(path)
  return found[:20]


async def absent(session: Any, paths: list[str]) -> list[str]:
  """The paths that do not exist. An error gives an empty list."""
  if not paths:
    return []
  r = await session.exec("; ".join(
      f"test -e {shlex.quote(p)} || echo A {shlex.quote(p)}" for p in paths)
                         + "; true", timeout_sec=60)
  gone = {l[2:].strip() for l in (r.get("output") or "").splitlines()
          if l.startswith("A ")}
  return [p for p in paths if p in gone]


async def missing_at_start(session: Any, paths: list[str]) -> list[str]:
  """The named paths that look like outputs (missing, or a starter file).

  A path counts when its folder exists or it is under an output folder; a
  missing input or an example path elsewhere does not.
  """
  if not paths:
    return []
  # an output folder counts in every state: it can exist and be empty
  folders = [p for p in paths if p.endswith("/")]
  paths = [p for p in paths if not p.endswith("/")]
  if not paths:
    return folders
  cmd = "; ".join(
      f"if test -e {q}; then echo E {q}; elif test -d "
      f"{shlex.quote(os.path.dirname(p))}; then echo M {q}; else echo N {q}; fi"
      for p in paths for q in [shlex.quote(p)])
  r = await session.exec(cmd, timeout_sec=60)
  state = {}
  for line in (r.get("output") or "").splitlines():
    tag, _, path = line.strip().partition(" ")
    state[path] = tag
  # A file that is already in an output folder is a starter file: the task
  # gives an empty or example version and the agent must replace it.
  return [p for p in paths if state.get(p) == "M" or (
      state.get(p) in ("N", "E") and OUT_DIR.search(p))] + folders


CHECK_SCRIPT = r'''
import sys, os, zipfile, json, re, ast, builtins, io, hashlib
START = "/tmp/.ple_start"
# "# ... (routing logic)": code that the model left out
ELIDED = re.compile(r"(?m)^\s*#\s*(?:\.{3}|\u2026)\s*(?:\(|\[|rest\b|"
                    r"existing\b|same\b|remaining\b|more\b|add\b|implement)")
def python_fault(src):
    """A name used and defined nowhere, or code left out; "" when fine."""
    tree = ast.parse(src)
    known = set(dir(builtins)) | {"__file__", "__name__", "__doc__"}
    used = {}
    for n in ast.walk(tree):
        if isinstance(n, ast.Name):
            if isinstance(n.ctx, ast.Load): used.setdefault(n.id, n.lineno)
            else: known.add(n.id)
        elif isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            known.add(n.name)
        elif isinstance(n, ast.arg): known.add(n.arg)
        elif isinstance(n, ast.alias):
            if n.name == "*": return ""
            known.add((n.asname or n.name).split(".")[0])
        elif isinstance(n, ast.ExceptHandler) and n.name: known.add(n.name)
        elif isinstance(n, (ast.Global, ast.Nonlocal)): known.update(n.names)
        elif type(n).__name__ in ("MatchAs", "MatchStar", "MatchMapping"):
            known.update(x for x in (getattr(n, "name", None),
                                     getattr(n, "rest", None)) if x)
    bad = sorted((l, n) for n, l in used.items() if n not in known)
    if bad and not {"exec", "globals", "vars"} & set(used):
        return f"line {bad[0][0]}: name {bad[0][1]!r} is not defined"
    m = ELIDED.search(src)
    if m:
        line = src.count("\n", 0, m.start(0) + len(m.group(0))
                         - len(m.group(0).lstrip())) + 1
        return f"line {line}: code is left out ({m.group(0).strip()!r})"
    return ""
# Elements that are objects with a body. A spatial element (site, building,
# storey, space) has a body only when the task asks for one (SHAPED).
PHYSICAL = re.compile(r"IFC(?:WALL|SLAB|COLUMN|BEAM|MEMBER|PLATE|FOOTING|PILE|"
                      r"COVERING|DOOR|WINDOW|ROOF|STAIR|RAMP|RAILING|PIPE|DUCT|"
                      r"CABLE|FLOW|FURNI|BUILDINGELEMENTPROXY|CIVILELEMENT)"
                      r"(?!\w*TYPE$)\w*$")
ENTITY = re.compile(r"#(\d+)\s*=\s*([A-Za-z0-9_]+)\s*\(", re.S)
def step_split(body):
    """The top-level arguments of one STEP entity."""
    out, depth, start, quote, i = [], 0, 0, False, 0
    while i < len(body):
        c = body[i]
        if quote:
            if c == "'":
                if body[i + 1:i + 2] == "'": i += 1
                else: quote = False
        elif c == "'": quote = True
        elif c == "(": depth += 1
        elif c == ")": depth -= 1
        elif c == "," and depth == 0:
            out.append(body[start:i].strip()); start = i + 1
        i += 1
    out.append(body[start:].strip())
    return out
def step_entities(text):
    """{id: (TYPE, arguments)} and the text that is no entity."""
    ents, rest, pos = {}, [], 0
    while True:
        m = ENTITY.search(text, pos)
        if not m:
            rest.append(text[pos:]); break
        rest.append(text[pos:m.start()])
        i, depth, quote = m.end(), 1, False
        while i < len(text) and depth:
            c = text[i]
            if quote:
                if c == "\\" and text[i + 1:i + 3] == "S\\": i += 3
                elif c == "'":
                    if text[i + 1:i + 2] == "'": i += 1
                    else: quote = False
            elif c == "'": quote = True
            elif c == "(": depth += 1
            elif c == ")": depth -= 1
            i += 1
        end = text.find(";", i)
        if depth or end < 0 or text[i:end].strip():
            rest.append(text[m.start():m.start() + 80]); pos = m.end(); continue
        ents.setdefault(int(m.group(1)), (m.group(2).upper(),
                                          step_split(text[m.end():i - 1])))
        pos = end + 1
    return ents, " ".join(" ".join(rest).split())
def ifc_elements_fault(raw):
    """A fault in the entities of an IFC file, with the place and a way out."""
    text = raw.decode("utf-8", "replace")
    a, b = text.find("DATA;"), text.rfind("ENDSEC;")
    if a < 0 or b < a:
        return "the file has no DATA; ... ENDSEC; section"
    data = re.sub(r"/\*.*?\*/", " ", text[a + 5:b], flags=re.S)
    ents, rest = step_entities(data)
    if rest:
        return (f"the DATA section holds text that is no entity: {rest[:70]!r}. "
                "Each line must be #N=IFCNAME(arguments); with every '(' "
                "closed and every string in single quotes")
    for n, (kind, args) in ents.items():
        for ref in re.findall(r"#(\d+)", " ".join(
                re.sub(r"'(?:[^']|'')*'", "''", x) for x in args)):
            if int(ref) not in ents:
                return (f"#{n} ({kind}) refers to #{ref}, and the file defines "
                        f"no #{ref}. Define it, or point to an entity that exists")
    def shaped(ref):
        m = re.fullmatch(r"#(\d+)", ref or "")
        d = ents.get(int(m.group(1))) if m else None
        if not d or d[0] != "IFCPRODUCTDEFINITIONSHAPE" or len(d[1]) < 3:
            return False
        return any(ents.get(int(r), ("",))[0] == "IFCSHAPEREPRESENTATION"
                   and len(ents[int(r)][1]) >= 4
                   and re.search(r"#\d+", ents[int(r)][1][3])
                   for r in re.findall(r"#(\d+)", d[1][2]))
    want = {t.upper() for t in SHAPED}
    bare, good = [], ""
    for n, (kind, args) in sorted(ents.items()):
        if not (PHYSICAL.match(kind) or kind in want) or len(args) < 7:
            continue
        if shaped(args[6]):
            good = good or f"#{n}"
        else:
            m = re.fullmatch(r"#(\d+)", args[6])
            what = ents.get(int(m.group(1)), ("",))[0] if m else ""
            bare.append((n, kind, args[2].strip("'")[:30],
                         args[6][:12] + (f" ({what})" if what else "")))
    if bare:
        n, kind, name, rep = bare[0]
        return (f"{len(bare)} element(s) have no geometry; the first is #{n} "
                f"({kind} {name!r}): its Representation (attribute 7) is {rep}. "
                "It must be the # of an IfcProductDefinitionShape whose "
                "IfcShapeRepresentation has at least one item"
                + (f", as {good} has" if good else
                   " (for a footprint solid: IfcExtrudedAreaSolid of an "
                   "IfcArbitraryClosedProfileDef)"))
    return ""
def xlsx_cells_fault(z, sheets):
    """Cells that hold an error value (#REF!, #DIV/0!, #NAME? ...)."""
    for n in sheets:
        xml = z.read(n).decode("utf-8", "replace")
        import xml.etree.ElementTree as ET
        bad = []
        try:
            for _,cell in ET.iterparse(io.StringIO(xml)):
                if cell.tag.split("}")[-1] != "c":
                    continue
                addr = cell.get("r", "?")
                if cell.get("t") == "e":
                    bad.append((addr,cell.findtext("{*}v") or "error"))
                else:
                    formula = cell.findtext("{*}f") or ""
                    expr = re.sub(r'"(?:[^"]|"")*"', '', formula)
                    if "#REF!" in expr.upper():
                        bad.append((addr,"#REF!"))
                cell.clear()
                if len(bad) >= 5:
                    break
        except ET.ParseError:
            return f"has malformed worksheet XML in {n}"
        if bad:
            cells = ", ".join(f"{c} {v}" for c, v in bad)
            return (f"has {len(bad)} cell(s) with an error value in "
                    f"{n.rsplit('/', 1)[-1]}: {cells}. Repair the underlying "
                    "inputs or references and retain required live formulas")
    return ""
def csv_fault(data):
    """Rows of a CSV file with another number of fields than its header."""
    import csv
    text = data[:5_000_000].decode("utf-8-sig", "replace")
    try:
        rows = [r for r in csv.reader(io.StringIO(text, newline=""))
                if r and not r[0].lstrip().startswith("#")]
    except csv.Error as e:
        return f"is not a CSV that parses ({e})"
    if len(rows) < 2:
        return ""
    width = len(rows[0])
    off = [i + 1 for i, r in enumerate(rows) if len(r) != width]
    # one odd row can be a title or a note; more is a broken table
    if width > 1 and len(off) > max(1, len(rows) // 20) and len(
            {len(r) for r in rows}) > 2:
        return (f"has rows with another number of fields than its header "
                f"({width}): rows {off[:5]}. Quote each field that holds a "
                "comma (csv.writer does it)")
    return ""
def dxf_fault(data):
    """A DXF file that a reader refuses: its structure, then ezdxf if there."""
    lines = data.decode("latin-1").replace("\r\n", "\n").split("\n")
    while lines and not lines[-1].strip(): lines.pop()
    codes = lines[0::2]
    for i, c in enumerate(codes[:200000]):
        if not re.fullmatch(r"\s*-?\d+\s*", c):
            return (f"line {2 * i + 1} must be a group code (a number) and is "
                    f"{c[:30]!r}: a DXF file is pairs of lines, code then value")
    values = [v.strip() for v in lines[1::2]]
    if values.count("SECTION") != values.count("ENDSEC"):
        return (f"has {values.count('SECTION')} SECTION and "
                f"{values.count('ENDSEC')} ENDSEC: close each section")
    try:
        at = next(i for i, v in enumerate(values) if v == "ENTITIES"
                  and codes[i].strip() == "2")
        if values[at + 1] == "ENDSEC":
            return "has an ENTITIES section with no entity in it"
    except (StopIteration, IndexError):
        pass
    try:
        import ezdxf
    except ImportError:
        return ""
    try:
        ezdxf.read(io.StringIO("\n".join(lines) + "\n"))
    except Exception as e:
        return f"is refused by a DXF reader ({type(e).__name__}: {e})"[:200]
    return ""
def ifc_fault(p):
    raw = open(p, "rb").read()
    if not raw.lstrip().startswith(b"ISO-10303-21"):
        return "not a STEP file: it does not start with ISO-10303-21", 0
    if not raw.rstrip().endswith(b"END-ISO-10303-21;"):
        return "the file is cut: it does not end with END-ISO-10303-21;", 0
    # an element with no shape is a name only: each of the 68 models of the
    # dev data and of earlier runs that has an element also has a shape
    up = raw.upper()
    if re.search(rb"=\s*IFC(?:BUILDING|WALL|SLAB|COLUMN|BEAM|PIPE|DUCT|CABLE|"
                 rb"FLOW|DISTRIBUTION|FURNI|SPACE|MEMBER)", up) and not (
            b"IFCSHAPEREPRESENTATION" in up or b"IFCPRODUCTDEFINITIONSHAPE" in up):
        return ("no element has geometry: the file has no "
                "IfcShapeRepresentation, so each Representation is empty"), 0
    gone = [t for t in TYPES if t.upper().encode() not in up]
    if gone:
        return ("the task names these entity types and the file has none: "
                + ", ".join(gone[:8])), 0
    if len(raw) < 20_000_000:
        bad = ifc_elements_fault(raw)
        if bad:
            return bad, 0
        try:
            import ifcopenshell
            try:
                ifcopenshell.open(p)
            except Exception as e:
                return f"an IFC reader refuses the file ({e})"[:200], 0
        except ImportError:
            pass
    return "", len(re.findall(rb"(?m)^\s*#\d+\s*=", raw))
def content_fault(name, data):
    """A fault in the bytes of one file of a known format; "" when fine."""
    ext = os.path.splitext(name)[1].lower()
    if not data:
        return "is empty"
    if ext == ".xlsx":
        try:
            with zipfile.ZipFile(io.BytesIO(data)) as z:
                sheets = [n for n in z.namelist()
                          if re.match(r"xl/worksheets/[^/]+\.xml$", n)]
                if "xl/workbook.xml" not in z.namelist() or not sheets:
                    return "is not a workbook that opens: it has no worksheet"
                if not any(re.search(rb"<(?:v|is|f)(?:\s|>)", z.read(n))
                           for n in sheets):
                    return "is a workbook with no value in any cell"
                bad = xlsx_cells_fault(z, sheets)
                if bad:
                    return bad
            try:
                import openpyxl
            except ImportError:
                return ""
            try:
                openpyxl.load_workbook(io.BytesIO(data), read_only=True).close()
            except Exception as e:
                return f"is not a workbook that opens ({e})"[:160]
        except zipfile.BadZipFile:
            return "is not a workbook that opens: write it with openpyxl"
    elif ext == ".docx":
        try:
            with zipfile.ZipFile(io.BytesIO(data)) as z:
                if "word/document.xml" not in z.namelist():
                    return "is not a document that opens"
        except zipfile.BadZipFile:
            return "is not a document that opens: write it with python-docx"
    elif ext == ".dxf":
        if b"ENTITIES" not in data or b"EOF" not in data[-200:]:
            return ("is not a DXF drawing: it has no ENTITIES section "
                    f"(it starts with {data[:40].decode('latin-1')!r})")
        bad = dxf_fault(data)
        if bad:
            return bad
    elif ext == ".csv":
        bad = csv_fault(data)
        if bad:
            return bad
    if ext in (".dxf", ".md", ".txt", ".csv", ".json"):
        m = MARK.search(data[:2_000_000].decode("utf-8", "replace"))
        if m:
            return f"holds a placeholder ({m.group(0)!r})"
    return ""
def copies(items):
    """Groups of files with different names and the same bytes."""
    seen = {}
    for name, data in items:
        ext = os.path.splitext(name)[1].lower()
        if len(data) >= 64 and ext in (".dxf", ".xlsx", ".docx", ".csv",
                                       ".json", ".ifc", ".idf"):
            seen.setdefault(hashlib.sha1(data).hexdigest(), []).append(
                name.rsplit("/", 1)[-1])
    return [sorted(v) for v in seen.values() if len(set(v)) > 1]
def zip_faults(p):
    with zipfile.ZipFile(p) as z:
        items = [(i.filename, z.read(i)) for i in z.infolist()
                 if not i.is_dir() and i.file_size < 50_000_000
                 and not i.filename.rsplit("/", 1)[-1].startswith(".")][:200]
    out = [f"{n.rsplit('/', 1)[-1]} {f}" for n, d in items
           for f in [content_fault(n, d)] if f]
    out += [" and ".join(g) + " are the same file, byte for byte: each "
            "must hold its own content" for g in copies(items)]
    return out
def not_in_zip(p, names, wanted):
    """Files that the task names and that are neither in the zip nor inputs."""
    have = {n.rsplit("/", 1)[-1].lower() for n in names}
    gone = [w for w in wanted if w.lower() not in have]
    if not gone:
        return []
    # an input has its name too: a file of the project that is older than the
    # run, outside the folder of the zip
    here, inputs = os.path.dirname(p), set()
    for r, ds, fs in os.walk(os.path.dirname(here)):
        if os.path.abspath(r) == os.path.abspath(here):
            ds[:] = []; continue
        inputs.update(f.lower() for f in fs if not os.path.exists(START) or
                      os.path.getmtime(os.path.join(r, f))
                      <= os.path.getmtime(START))
    return [w for w in gone if w.lower() not in inputs]
TYPES = []
if "--types" in sys.argv:
    at = sys.argv.index("--types")
    TYPES = [w for w in sys.argv[at + 1].split("|") if w]
    del sys.argv[at:at + 2]
SHAPED = []
if "--shaped" in sys.argv:
    at = sys.argv.index("--shaped")
    SHAPED = [w for w in sys.argv[at + 1].split("|") if w]
    del sys.argv[at:at + 2]
WANTED = []
if "--named" in sys.argv:
    at = sys.argv.index("--named")
    WANTED = [w for w in sys.argv[at + 1].split("|") if w]
    del sys.argv[at:at + 2]
# Only text that is never a real caveat: "to be confirmed" and "TBD" are
# normal engineering language (4 of the 16 reference memos use them).
MARK = re.compile(r"(?i)\b(?:placeholder|lorem ipsum|TODO|insert (?:value|"
                  r"name|date) here)\b"
                  r"|\[(?:name|date|value|insert[^\]]{0,30}|your [^\]]{0,20})\]"
                  r"|\[[a-z_ ]{0,20}(?:replace|insert|fill|value|number|amount|"
                  r"result)[a-z_ ]{0,20}\]|<(?:value|number|insert[^<>]{0,20}|"
                  r"replace[^<>]{0,20})>|\breplace[_ ]with\b|\bX{3,}\b")
def text_of(p, ext):
    if ext == ".docx":
        with zipfile.ZipFile(p) as z:
            return re.sub(r"<[^<>]{0,500}>", " ", z.read("word/document.xml")
                          .decode("utf-8", "replace"))
    if ext in (".md", ".txt", ".json", ".csv", ".html", ".tex", ".rst"):
        return open(p, encoding="utf-8", errors="replace").read(5_000_000)
    return ""
todo = []
for p in sys.argv[1:]:
    if not p.endswith("/"):
        todo.append((p, True)); continue
    # an output folder: each file that was written in it during the run
    new = [os.path.join(r, f) for r, _, fs in os.walk(p) for f in sorted(fs)
           if not f.startswith(".") and (not os.path.exists(START) or
               os.path.getmtime(os.path.join(r, f)) > os.path.getmtime(START))]
    if not new:
        print(f"MISSING {p} (no file was written in this folder)")
    todo += [(f, False) for f in new[:30]]
for p, named in todo:
    if not os.path.exists(p):
        print(f"MISSING {p}"); continue
    if named and os.path.exists(START) and (
            os.stat(p).st_mtime_ns < os.stat(START).st_mtime_ns
            and os.stat(p).st_ctime_ns < os.stat(START).st_ctime_ns):
        print(f"UNCHANGED {p}: this is the starter file; you did not "
              "write your version"); continue
    if os.path.getsize(p) == 0:
        print(f"EMPTY {p}"); continue
    ext = os.path.splitext(p)[1].lower()
    try:
        if ext in (".zip", ".docx", ".xlsx", ".pptx"):
            with zipfile.ZipFile(p) as z:
                bad = z.testzip()
                names = z.namelist()
            if bad:
                print(f"BROKEN {p}: bad member {bad}"); continue
            m = MARK.search(text_of(p, ext))
            if m:
                print(f"PLACEHOLDER {p}: {m.group(0)!r}"); continue
            # the shortest of 16 reference documents has 750 characters
            size = len(" ".join(text_of(p, ext).split()))
            if ext == ".docx" and size < 200 and not any(
                    "/media/" in n for n in names):
                print(f"EMPTY {p}: the document has only {size} characters "
                      "of text"); continue
            gone = not_in_zip(p, names, WANTED) if ext == ".zip" else []
            if gone:
                print(f"INCOMPLETE {p}: the task names these files and they "
                      f"are not in the zip: {', '.join(gone[:12])}"); continue
            bad = (zip_faults(p) if ext == ".zip" else
                   [f for f in [content_fault(p, open(p, "rb").read())] if f])
            if bad:
                print(f"BROKEN {p}: " + "; ".join(bad[:8])[:900]); continue
            print(f"OK {p} ({len(names)} entries)")
        elif ext == ".py":
            compile(open(p, "rb").read(), p, "exec")
            bad = python_fault(open(p, encoding="utf-8",
                                    errors="replace").read())
            print(f"BROKEN {p}: {bad}" if bad else f"OK {p} (compiles)")
        elif ext == ".ifc":
            bad, count = ifc_fault(p)
            print(f"BROKEN {p}: {bad}" if bad else
                  f"OK {p} ({count} entities)")
        else:
            if ext == ".json":
                raw = open(p, encoding="utf-8", errors="replace").read()
                try:
                    json.loads(raw)
                except ValueError as e:
                    hint = (" (the file has backslashes before its quotes: "
                            "write plain JSON such as {\"key\": 1})"
                            if '\\"' in raw[:2000] else "")
                    print(f"BROKEN {p}: not valid JSON: {e}{hint}; it starts "
                          f"with {raw[:80]!r}"[:400]); continue
            m = MARK.search(text_of(p, ext))
            if m:
                print(f"PLACEHOLDER {p}: {m.group(0)!r}"); continue
            if ext in (".dxf", ".csv"):
                bad = content_fault(p, open(p, "rb").read())
                if bad:
                    print(f"BROKEN {p}: {bad}"); continue
            print(f"OK {p} ({os.path.getsize(p)} bytes)")
    except Exception as e:
        print(f"BROKEN {p}: {type(e).__name__}: {e}"[:300])
'''


NAMED = re.compile(r"`([\w\-][\w\-. ]*\.(?:csv|xlsx|docx|pptx|pdf|dxf|json|md|"
                   r"txt|ifc|py|idf|html|xml))`")


def named_files(instruction: str) -> list[str]:
  """Bare file names that the task gives in code marks.

  A name with a part of one capital letter (`CALC_P.xlsx`) is a pattern, not
  a file.
  """
  return [n for n in dict.fromkeys(NAMED.findall(instruction))
          if not re.search(r"(?:^|[_\-])[A-Z](?:[_\-.])", n)][:60]


IFC_TYPE = re.compile(r"`(Ifc[A-Z][A-Za-z0-9]+)`")


SOLID = re.compile(r"(?i)\b(?:extru\w+|solid|geometry|body|shape)\b")


def shaped_types(instruction: str) -> list[str]:
  """Entity types that the task asks to model with a body.

  A type in code marks in the same sentence as a word for a solid: "Model
  each building as an `IfcBuilding` with an extruded-solid footprint".
  """
  out: list[str] = []
  for sentence in re.split(r"(?<=[.;:!?])\s+|\n", instruction or ""):
    if SOLID.search(sentence):
      out += IFC_TYPE.findall(sentence)
  return list(dict.fromkeys(out))[:20]


async def check_files(session: Any, paths: list[str]) -> str:
  """One line per path: OK, MISSING, EMPTY or BROKEN."""
  if not paths:
    return ""
  await session.write_file(f"{REMOTE}/check_deliverables.py", CHECK_SCRIPT)
  named = named_files(session.instruction) if any(
      p.lower().endswith(".zip") for p in paths) else []
  types = list(dict.fromkeys(IFC_TYPE.findall(session.instruction)))[:20] if any(
      p.lower().endswith(".ifc") for p in paths) else []
  r = await session.exec(
      f"python3 {REMOTE}/check_deliverables.py "
      + " ".join(shlex.quote(p) for p in paths)
      + (" --named " + shlex.quote("|".join(named)) if named else "")
      + (" --types " + shlex.quote("|".join(types)) if types else "")
      + (" --shaped " + shlex.quote("|".join(shaped_types(
          session.instruction))) if types else ""),
      timeout_sec=120,
  )
  return (r.get("output") or "").strip()


def _leaves(value: Any, key: str = "") -> list[tuple[str, float]]:
  if isinstance(value, bool):
    return []
  if isinstance(value, (int, float)):
    return [(key or "value", float(value))]
  if isinstance(value, dict):
    return [x for k, v in value.items()
            for x in _leaves(v, f"{key}.{k}" if key else str(k))]
  if isinstance(value, list):
    return [x for i, v in enumerate(value[:2000])
            for x in _leaves(v, f"{key}[{i}]")]
  if isinstance(value, str) and re.fullmatch(r"\s*-?\d+(?:\.\d+)?\s*", value):
    return [(key or "value", float(value))]
  return []


TEXT_DELIVERABLES = (".csv", ".tsv", ".txt", ".md", ".html", ".xml", ".yaml",
                     ".yml")
DOC_DELIVERABLES = (".docx", ".xlsx", ".xlsm", ".pdf", ".pptx")


async def deliverable_values(session: Any,
                             paths: list[str]) -> list[tuple[str, float]]:
  """(where, number) for the numbers in the deliverables.

  JSON: each numeric leaf with its key. Documents and text: each distinct
  number of the text (documents through doc_index extract).
  """
  import guards  # pylint: disable=import-outside-toplevel
  out: list[tuple[str, float]] = []
  for p in paths:
    low = p.lower()
    try:
      if low.endswith(".json"):
        raw = await session.read_file(p)
        if len(raw) <= 1_000_000:
          out += [(f"{p}: {k}", v) for k, v in _leaves(json.loads(raw))]
        continue
      if low.endswith(TEXT_DELIVERABLES):
        text = (await session.read_file(p))[:1_000_000]
      elif low.endswith(DOC_DELIVERABLES):
        r = await session.exec(
            f"python3 {REMOTE}/doc_index.py extract {shlex.quote(p)} "
            "--max-chars 400000", timeout_sec=120)
        if r.get("exit_code") != 0:
          continue
        text = r.get("output") or ""
      else:
        continue
      out += [(p, v) for v in dict.fromkeys(guards.numbers(text))]
    except Exception:  # missing or broken: check_files reports it
      continue
  return out


def unsourced_note(values: list[tuple[str, float]]) -> str:
  if not values:
    return ""
  shown = "\n".join(f"- {k}: {v:g}" for k, v in values[:12])
  return ("These values were typed by hand (in the write tool or in a "
          "command) and appear in no file, app reply or command output that "
          f"you read:\n{shown}\nFor each one: if it is a calculation, run "
          "it again in a script that reads the input files and prints the "
          "result, and write the printed value. If it came from a document, "
          "print the line that gives it. Keep a value that the script or the "
          "document confirms; never guess.")


def _rpc_messages(body: Any) -> list[dict]:
  """JSON-RPC messages from a JSON or SSE reply body."""
  text = body.decode("utf-8", "replace") if isinstance(body, bytes) else str(
      body or "")
  lines = [l[5:].strip() for l in text.splitlines() if l.startswith("data:")]
  out = []
  for chunk in lines or [text]:
    try:
      msg = json.loads(chunk)
    except ValueError:
      continue
    out += msg if isinstance(msg, list) else [msg]
  return [m for m in out if isinstance(m, dict)]


async def mcp_catalog(session: Any) -> list[tuple[str, str, str]]:
  """(server, tool, description) for every tool of the task's MCP servers.

  The harness lists the tools itself, with read-only protocol calls
  (initialize, tools/list). A model that is never told which app tools
  exist may not search for them: in a live test, a model wrote a reply
  and never sent it.
  """
  found = []
  for server in session.mcp_servers or []:
    url, name = str(server.get("url") or ""), str(server.get("name") or "")
    if not url or not name:
      continue
    headers = {"Content-Type": "application/json",
               "Accept": "application/json, text/event-stream"}

    async def call(msg: dict) -> list[dict]:
      r = await session.http(url, method="POST", headers=headers,
                             body=json.dumps(msg).encode(), timeout_sec=60)
      sid = {k.lower(): v for k, v in (r.get("headers") or {}).items()}.get(
          "mcp-session-id")
      if sid:
        headers["Mcp-Session-Id"] = sid
      return _rpc_messages(r.get("body"))

    await call({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {
        "protocolVersion": "2025-06-18", "capabilities": {},
        "clientInfo": {"name": "harness", "version": "1"}}})
    await call({"jsonrpc": "2.0", "method": "notifications/initialized"})
    cursor = None
    for page in range(20):
      params = {"cursor": cursor} if cursor else {}
      msgs = await call({"jsonrpc": "2.0", "id": 2 + page,
                         "method": "tools/list", "params": params})
      result = next((m.get("result") for m in msgs if m.get("result")), {})
      for t in result.get("tools") or []:
        desc = re.split(r"(?<=[.!?])\s", str(t.get("description") or "")
                        .strip(), maxsplit=1)[0][:110]
        found.append((name, str(t.get("name")), desc))
      cursor = result.get("nextCursor")
      if not cursor:
        break
  return found


def catalog_note(tools: list[tuple[str, str, str]], direct: bool) -> str:
  """The app tools for the task message, grouped by server."""
  if not tools:
    return ""
  how = ("Call them by these names." if direct else
         "See the arguments of the ones you need with app_tools (several "
         "names in one call), then call each one with app_call.")
  lines = [f"\n\n---\nApps of this task: {len(tools)} MCP tools. {how} Use "
           "them for every action in an app (read, send, create, update)."]
  size = 0
  for server, tool, desc in tools:
    line = f"- mcp__{server}__{tool}" + (f": {desc}" if desc else "")
    if size + len(line) > CATALOG_CHARS:
      line = f"- mcp__{server}__{tool}"
    if size + len(line) > 2 * CATALOG_CHARS:
      lines.append(f"... and {len(tools) - len(lines) + 1} more")
      break
    lines.append(line)
    size += len(line)
  return "\n".join(lines)


CATALOG_CHARS = 6000


MODULES = ("numpy scipy pandas shapely networkx openpyxl docx pypdf fitz "
           "pdfplumber reportlab matplotlib ezdxf ifcopenshell trimesh "
           "ortools pulp").split()


async def save_task(session: Any, instruction: str) -> None:
  """Puts the task text where limit_cover.py reads it."""
  data = base64.b64encode((instruction or "").encode()).decode()
  await session.exec(f"echo {data} | base64 -d > /tmp/.ple_task.md",
                     timeout_sec=30)


async def modules_note(session: Any) -> str:
  """One line with the Python libraries that the container has. In a dev run
  (30/12) the model wrote its own .xlsx reader, and it failed several times,
  before it tried openpyxl."""
  r = await session.exec(
      "python3 -c \"import importlib.util as u; print('HAVE', *[m for m in '"
      + " ".join(MODULES) + "'.split() if u.find_spec(m)])\" 2>/dev/null",
      timeout_sec=30)
  found = re.search(r"^HAVE ?(.*)$", r.get("output") or "", re.M)
  if not found:
    return ""
  have = found.group(1).split()
  return ("\n\nPython libraries in the container: "
          + (", ".join(have) or "none of the usual ones")
          + ". Missing: " + ", ".join(m for m in MODULES if m not in have) + ".")


def fallback_summary(file_report: str) -> str:
  """A final message from facts only, for a run that ended without one."""
  st = file_status(file_report)
  done = [p for p, v in st.items() if v == "OK"]
  rest = [f"{p} ({v.lower()})" for p, v in st.items() if v != "OK"]
  parts = ["The work stopped before a written summary (time limit or an "
           "error)."]
  if done:
    parts.append("Deliverables written: " + ", ".join(done) + ".")
  if rest:
    parts.append("Not complete: " + ", ".join(rest) + ".")
  return " ".join(parts)


# Only what the agent says about its own work. "cannot energize" or "it
# cannot close the gap" is an engineering finding, not a stop: the first
# version of this rule fired on 7 of the 29 reference final messages.
GAVE_UP = re.compile(
    r"(?i)\b(?:placeholder|dummy value|gave up|give up|"
    r"exhausted (?:all|every)|did not finish|"
    r"I (?:could ?n[o']t|can ?n[o']t|was (?:not able|unable) to|am unable to|"
    r"did not manage to)\b[^.\n]{0,40}\b(?:read|open|parse|extract|access|"
    r"find|load|install|import|run|complete|finish|create|write|generate|"
    r"compute|calculate|determine|get|process|handle|use)"
    r"|(?:unable|not able|impossible|not possible) to (?:read|open|parse|"
    r"extract|access|load|install|import|complete|finish|create|write|"
    r"generate)\b"
    r"|(?:can ?n[o']t|could ?n[o']t) be (?:parsed|read|opened|extracted|"
    r"loaded)|lacks? (?:the )?(?:librar|module|tool)"
    r"|no (?:library|libraries|module|tool) (?:to|for)|not (?:available|"
    r"installed) in (?:the|this) container|without (?:the|a) (?:library|tool)"
    r"|(?:assumed|approximate|guessed|estimated) (?:value|number|figure) "
    r"(?:of|for|because|since|as))")

TOOLS_HINT = (
    "If a library is missing, read the file another way: `python3 "
    f"{REMOTE}/doc_index.py show PATH` prints PDF, DOCX, XLSX, EML and DXF as "
    "text, and the standard library reads .docx and .xlsx (zipfile and "
    f"xml.etree). `python3 {REMOTE}/make_docx.py OUT.docx IN.md` writes a "
    ".docx from Markdown. Do the missing part now.")


# A final message that is a plan ("I'll use...", "Let's fix") or that ends
# in code or a colon: the model stopped before it did the work. None of the
# 29 reference final messages has this form.
PLAN_START = re.compile(r"(?is)^\W*(?:I'?ll|I will|I'm going to|Let me|"
                        r"Let's|Next,? I|Now,? I|I need to|I should)\b")
PLAN_END = re.compile(r"(?s)```\s*$|:\s*$")


# The same words at the start of the LAST sentence: "The search found a better
# design. Let me verify and integrate it." (dev run, 30/12). Of the 29 reference
# messages only one ends so, and that run scored 0.
PLAN_LAST = re.compile(r"(?i)^\W*(?:I'?ll|I will|I'm going to|Let me(?! know)|"
                       r"Let's|Next,? I|Now,? I|Now let|I need to)\b")


def unfinished(final_message: str) -> bool:
  t = (final_message or "").strip()
  last = re.split(r"(?<=[.!?:])\s+|\n+", t)[-1]
  return bool(t) and bool(PLAN_START.search(t) or PLAN_END.search(t)
                          or PLAN_LAST.search(last))


# "All placeholders resolved", "no placeholder is left": the fault is gone. In
# a dev run (15/12) such a message started a review with a false reason.
FIXED = re.compile(
    r"(?i)\b(?:no|zero|without(?: any)?)\s+(?:\w+\s+){0,2}placeholders?\b"
    r"|\bplaceholders?\b[^.\n]{0,30}\b(?:resolved|replaced|removed|filled|"
    r"fixed|corrected|completed)\b"
    r"|\b(?:resolved|replaced|removed|filled|fixed|corrected)\b[^.\n]{0,30}"
    r"\bplaceholders?\b")
NOT_FIXED = re.compile(r"(?i)\b(?:not|never|must|should|needs?|to be|still|"
                       r"yet|until|before|later)\b|n[o']t\b")


def gave_up(final_message: str) -> bool:
  """True when the final message says part of the work was not done."""
  text = FIXED.sub(lambda m: m.group(0) if NOT_FIXED.search(m.group(0))
                   else " ", final_message or "")
  return bool(GAVE_UP.search(text))


# A choice that the agent itself says can fail the check: "if it counts them,
# the clash gate would fail". In the reference run that wrote this sentence,
# the check did count them, and the score was 0.
JUDGE = (r"(?:graders?|checkers?|checks?|verifiers?|validators?|reviewers?|"
         r"scor(?:er|ing)|gates?|evaluators?|it|they)")
LOSS = (r"(?:(?:would|could|might|may|will|can) (?:then )?(?:fail|lose|be "
        r"rejected|break|cost (?:points|credit|marks|score))|"
        r"cost(?:s|ing)? (?:points|credit|marks|score)\b)")
RISK = re.compile(
    rf"(?i)\bif (?:the |a |that |any )?{JUDGE}\b[^.\n]{{0,160}}\b{LOSS}"
    rf"|\b{LOSS}\b[^.\n]{{0,120}}\bif (?:the |a |that )?(?:{JUDGE}\b|wrong\b|"
    r"read (?:differently|another way))"
    r"|\b(?:choices|calls|readings?|guess(?:es)?|assumptions?)\b[^.\n]{0,60}"
    rf"\b{LOSS}"
    r"|\bgraders? (?:that|which|who)\b[^.\n]{0,80}\b(?:would|could) fail"
    r"|\ba wrong (?:one|guess|reading|choice) (?:would|could) fail"
    r"|\b(?:choices|calls|readings?|points)\b[^.\n]{0,40}\bgraders?\b"
    r"[^.\n]{0,20}\b(?:would|could|might|may) (?:read|see|take|judge) "
    r"|\b(?:if|unless) the (?:graders?|checkers?|verifiers?|reference|"
    r"intended (?:rule|reading))\b|\bgraders? (?:may|might|could) (?:expect|"
    r"read)\b")
ITEM = re.compile(r"\s*(?:[-*\u2022]|\d+[.)])\s+")


def items_below(text: str, end: int) -> list[str]:
  """The list items under the line that holds position `end`."""
  found: list[str] = []
  for line in text[end:].split("\n")[1:]:
    if ITEM.match(line):
      item = ITEM.sub("", line, count=1).strip()
      if line[:1].isspace() and found:    # a sub-item belongs to its item
        found[-1] += " / " + item
      else:
        found.append(item)
    elif line.strip():
      break
  return found


def declared_risks(final_message: str) -> list[str]:
  """The lines in which the agent says that a choice can lose credit."""
  text = final_message or ""
  found: list[str] = []
  for m in RISK.finditer(text):
    start = text.rfind("\n", 0, m.start()) + 1
    stop = text.find("\n", m.end())
    line = text[start:stop if stop > 0 else len(text)]
    # "Choices that could cost credit:" is a heading: the choices are the
    # items of the list under it
    below = text[stop + 1:] if stop > 0 else ""
    indent = lambda l: len(l) - len(l.lstrip())
    items = [] if ITEM.match(line) and indent(below) <= indent(line) \
        else items_below(text, m.end())
    entries = items or [ITEM.sub("", line, count=1).strip()]
    for entry in entries:
      if entry and not any(entry[:60] in f for f in found):
        found.append(entry[:600])
  return found[:10]


# An imperative app verb (at a sentence start, or after "and" or a comma)
# with an app noun after it: "Reply to Dana by email", "Record the call on
# the case in the case tracking ... and close the case".
# Fewer joined rows than this are not reported.
REGISTER_ROWS = 5


async def register_report(session: Any, dirs: list[str]) -> str:
  """What check_register.py says of a register written during the run, or "".

  Three reference runs (graded 15/12) met most of the hard requirements and
  lost over half of the score: a row that joins several clauses or values was
  not matched, and some measured sizes and limits had no row.
  """
  where = " ".join(shlex.quote(d) for d in dict.fromkeys(dirs) if d)
  if not where:
    return ""
  result = await session.exec(
      f"for d in {where}; do python3 {REMOTE}/check_register.py \"$d\" "
      f"--since {START} 2>/dev/null | grep -v '^NO REGISTER' && break; done",
      timeout_sec=60)
  text = (result.get("output") or "").strip()
  found = re.search(r"REGISTER .*?: \d+ rows, (\d+) rows to split", text)
  if not found or (int(found.group(1)) < REGISTER_ROWS
                   and "NOT CITED" not in text
                   and "TOO MANY ROWS" not in text
                   and "DUTY WITH NO ROW" not in text):
    return ""
  return text[:9000]


# A task that sets hard limits for a design that the agent makes. The memo and
# reply tasks of the dev set do not match.
HARD_LIMITS = re.compile(
    r"(?i)\bhard (?:limits?|constraints?|requirements?|clash\w*)\b"
    r"|\bzero hard\b|\bfeasib(?:le|ility)\b"
    r"|\bmust (?:each |all )?(?:satisf\w+|meet|comply|not exceed)\b"
    r"|\bshall not exceed\b"
    r"|\bevery (?:hard )?(?:constraint|requirement|limit)\b")
GOAL = re.compile(
    r"(?i)\b(?:minimi[sz]\w*|maximi[sz]\w*|lowest|highest|least[- ]cost"
    r"|cheapest|shortest|as short as|optimi[sz]\w*)\b")
LIMITS = "/tmp/check_limits.py"
# a limits script that opens no delivered file only checks typed numbers
OPENS = re.compile(r"(?i)\b(?:open|read|load\w*|reader|ZipFile|readfile|fitz|"
                   r"Document|read_\w+)\s*\(")


async def names_report(session: Any, dirs: list[str]) -> str:
  """What check_names.py says of the files of the run, or "" if clean.

  A dev run (30/12) wrote SCREW for the catalogue's SCREW-10 in its schedule. The
  grader's cost share went from 0.70 to 0.
  """
  where = " ".join(shlex.quote(d) for d in dict.fromkeys(d for d in dirs if d))
  if not where:
    return ""
  r = await session.exec(f"python3 {REMOTE}/check_names.py {where} --since {START} "
                         "2>/dev/null | head -c 4000", timeout_sec=90)
  text = (r.get("output") or "").strip()
  return text if text.startswith("OTHER NAME:") else ""


async def tool_report(session: Any, script: str, first: str, dirs: list[str],
                      most: int = 7000) -> str:
  """What a script of ptools says of the files of the run, or "" if it is clean.

  A clean result does not start with one of the words in `first`.
  """
  where = " ".join(shlex.quote(d) for d in dict.fromkeys(d for d in dirs if d))
  if not where:
    return ""
  r = await session.exec(f"timeout 100 python3 {REMOTE}/{script} {where} --since {START} "
                         f"2>/dev/null | head -c {most}", timeout_sec=120)
  text = (r.get("output") or "").strip()
  return text if re.match(first, text) else ""


async def columns_report(session: Any, dirs: list[str]) -> str:
  """The task's words on each delivered column, next to the values, or "".

  A dev run (31/12) wrote the two bounds of a band in the reverse order of the
  task's definition and counted an area without the task's rule for openings.
  """
  where = " ".join(shlex.quote(d) for d in dict.fromkeys(d for d in dirs if d))
  if not where:
    return ""
  r = await session.exec(f"python3 {REMOTE}/check_columns.py {where} --since {START} "
                         "2>/dev/null | head -c 9000", timeout_sec=90)
  text = (r.get("output") or "").strip()
  return text if text.startswith("COLUMNS:") else ""


async def tools_note(session: Any) -> str:
  """The guides and tools chosen for the task, as a block of the message."""
  if not on("PT_GUIDES"):
    await session.exec("touch /tmp/.ple_no_guides", timeout_sec=30)
  r = await session.exec(f"python3 {REMOTE}/catalog.py select 2>/dev/null",
                         timeout_sec=60)
  text = (r.get("output") or "").strip()
  return f"\n\n---\n{text}" if text.startswith(("TOOLS CHOSEN", "WORK GUIDES")) else ""


async def work_kinds(session: Any) -> list[str]:
  """The names of the guides chosen for the task."""
  if not on("PT_GUIDES"):
    return []
  r = await session.exec(f"python3 {REMOTE}/guides.py select 2>/dev/null", timeout_sec=30)
  return re.findall(r"(?m)^\d+ (\w+) \*:", r.get("output") or "")


async def unproved(session: Any, points: list[dict[str, str]], files: list[str]) -> list[str]:
  """The points of a memo task with no proof in the delivered files."""
  if not points:
    return []
  if not files:
    return [f"- {p['id']} {p['ask'][:200]}: no delivered file was found" for p in points]
  await session.write_file(memo.ASKS, json.dumps(points))
  r = await session.exec(
      f"python3 {REMOTE}/ask_check.py {memo.ANSWERS} "
      + " ".join(shlex.quote(p) for p in files) + " 2>/dev/null", timeout_sec=120)
  return [l for l in (r.get("output") or "").splitlines() if re.match(r"- [AL]\d+ ", l)]


async def guides_reminder(session: Any) -> str:
  """The last checks of the guides chosen for the task, for a review turn."""
  r = await session.exec(f"python3 {REMOTE}/guides.py reminder 2>/dev/null", timeout_sec=30)
  text = (r.get("output") or "").strip()
  return ("Before you finish, do these checks of your work guides on the delivered files, with a "
          "script where one can do it:\n" + text) if text.startswith("- ") else ""


FEW_DESIGNS = 20  # a dev run (30/12) compared 8 and kept one type for a whole roof


async def limits_report(session: Any, instruction: str,
                        seconds: float = 240) -> tuple[str, str]:
  """Runs the agent's own limits script: (state, what it printed).

  State: "" (the task sets no hard limit, or the check could not run),
  "absent", "fail", "typed" (it reads no delivered file), "gap" (all limits
  pass, but limits of the documents have no line), "goal" (all limits
  pass, but the task has an objective and the script records no search), "ok".
  """
  r = await session.exec(f"test -s {LIMITS} && cat {LIMITS} || echo NO-LIMITS",
                         timeout_sec=30)
  source = (r.get("output") or "").strip()
  asked = bool(HARD_LIMITS.search(instruction or ""))
  if not source or source == "NO-LIMITS":
    return ("absent" if source and asked else ""), ""
  if not OPENS.search(source):
    return "typed", ""
  seconds = max(30, int(seconds))
  r = await session.exec(
      f"cd {shlex.quote(session.workdir)}; o=$(timeout {seconds} python3 "
      f"{LIMITS} 2>&1); c=$?; printf '%s' \"$o\" | grep -v '^pass ' | "
      "tail -c 12000; echo; echo \"EXIT $c\"", timeout_sec=seconds + 30)
  text = (r.get("output") or "").strip()
  code = re.search(r"EXIT (\d+)\s*$", text)
  if not code:
    return "", ""
  text = text[:code.start()].strip()
  if code.group(1) != "0" or "LIMITS:" not in text:
    return "fail", text or "it ended with no output"
  if "NOT COMPARED:" in text or "REGISTERED, NOT CHECKED:" in text:
    return "gap", text
  if GOAL.search(instruction or "") and asked:
    tried = [int(n) for n in re.findall(r"(\d+) designs compared", text)]
    if not tried or max(tried) < FEW_DESIGNS:
      return "goal", text
  return "ok", text


async def clash_report(session: Any, dirs: list[str]) -> str:
  """What clash.py says of the newest IFC model of the run, or "" if clean."""
  roots = " ".join(shlex.quote(d) for d in dict.fromkeys(d for d in dirs if d))
  if not roots:
    return ""
  r = await session.exec(
      f"f=$(find {roots} -xdev -type f -iname '*.ifc' -newer {START} "
      "-print0 2>/dev/null | xargs -0 -r ls -t 2>/dev/null | head -1); "
      f"[ -n \"$f\" ] && echo \"$f\" && timeout 240 python3 {REMOTE}/clash.py "
      "\"$f\"; echo \"EXIT $?\"", timeout_sec=280)
  text = (r.get("output") or "").strip()
  return re.sub(r"\s*EXIT 1$", "", text)[:5000] if (
      text.endswith("EXIT 1") and any(
          k in text for k in ("OVERLAP:", "CONTACT:", "NO SHAPE:", "cannot be read:"))) else ""


def clash_note(clash: str) -> str:
  """The message about solids of the IFC model that overlap, touch or do not exist."""
  parts = ["The harness read your IFC model back and found solids that overlap, "
           "touch or cannot be built:\n" + clash]
  if "NO SHAPE:" in clash or "cannot be read:" in clash:
    parts.append(
        "An element with no shape is absent for the reader of the model. Correct it in the "
        f"script that writes the file. {REMOTE}/ifc_model.py writes valid solids (box, run, "
        "prism), also when ifcopenshell is not installed.")
  if "OVERLAP:" in clash:
    parts.append(
        "Remove each overlap in the script that writes the model, also between "
        "two segments of one service: end one segment at the face of the other.")
  if "CONTACT:" in clash:
    parts.append(
        "For each item under CONTACT, leave a gap of a few millimetres: some "
        "clash tools count faces at the same place as a clash. Move the face "
        "that the documents do not fix, and keep each position that they give. Parts that "
        "must connect keep a gap above the clash tolerance and below the distance at which "
        "the task counts them as connected.")
  parts.append(f"Write the model again and run `python3 {REMOTE}/clash.py "
               "MODEL.ifc` until it reports neither, and check that each network "
               "is still in one piece.")
  return "\n".join(parts)


def limits_note(state: str, text: str, clash: str, names: str = "",
                columns: str = "", site: str = "", tables: str = "") -> str:
  """The part of the review turn about hard limits and overlaps."""
  parts = []
  if state == "fail":
    parts.append(
        f"The harness ran your {LIMITS} on the files as they are now, and it "
        f"does not pass:\n{text}\nA design that breaks one hard limit loses most "
        "of the credit. Change the design (its geometry, size, count, order or "
        "selection), not the limit, not the check and not the definition of the "
        "quantity. Search over alternatives "
        "with a script if one change breaks another limit. Export the files "
        "again and run the script until it passes. If you proved that no design "
        "can pass, say so in the deliverable with the numbers.")
  elif state == "absent":
    parts.append(
        f"The task sets hard limits and there is no {LIMITS}. Write it now with "
        f"{REMOTE}/limits.py (read its docstring): one line for each hard limit "
        "of the task and of the governing documents, with the value computed "
        "again from the delivered files. Run it and correct the design until "
        "each limit passes.")
  elif state == "typed":
    parts.append(
        f"{LIMITS} opens no delivered file, so it checks typed numbers. Make it "
        "read the values back from the delivered files, compute each quantity "
        "again, and run it.")
  elif state == "gap":
    at = min(i for i in (text.find("NOT COMPARED:"),
                         text.find("REGISTERED, NOT CHECKED:")) if i >= 0)
    parts.append(
        f"Each line of {LIMITS} passes, but the harness found limits in the "
        f"project's documents, or values in your register, that no line compares:\n{text[at:]}\n"
        "For each one that binds your work, add a line that reads the value from "
        "the delivered files and cites the document and the clause. The line and "
        "the deliverable must give the same quantity: a table that reports a value "
        "above the limit fails, also if another definition of it is below. If the "
        "clause limits another quantity (a part of a total), report that one in "
        "the table. If a new line fails, change the design, export the files again "
        "and run the script again. Leave out the clauses that the task does not "
        "concern and say so in the script: L.not_binding(\"document and clause\", "
        "\"the reason\"). A typed number against its own limit checks nothing.")
    if re.search(r"\| 1?\d designs compared", text):
      parts.append("After that, search over the alternatives with a script and "
                   "keep the best design that passes every line.")
  elif state == "goal":
    parts.append(
        "All your limits pass, and the task asks for the best design. "
        f"{LIMITS} records no search, or fewer than {FEW_DESIGNS} designs. If more "
        "are possible, compare the alternatives with a script "
        "(every catalog item, size, count and setting that the documents allow; "
        "it costs no model calls), keep the best one that passes every limit, "
        "and record it with L.objective(name, value, sense, tried). Change the "
        "deliverable only if the search finds a better design that passes.")
  if clash:
    parts.append(clash_note(clash))
  if names:
    parts.append(
        "The harness compared the names in your files with the project's documents:\n"
        + names + "\nA script that looks an item up by its name does not find a "
        "shortened or changed one. Write each designation exactly as the governing "
        "document writes it, in every file (tables, drawing, register, report). "
        "Keep a name only if it is your own ID and not an item of a document.")
  if site:
    parts.append(
        "The harness laid the routes and points of your tables on the project's plan:\n"
        + site + "\nThe script does not know the rules. For each line, open the clause "
        "that sets a distance, an angle at a wall, a cover, a depth or a method for that "
        "place (pavement, building, utility, protected zone) and compare. A constant value "
        "for a whole route is wrong if the ground changes along it: split the segment "
        "there. Correct what does not comply, then the quantities and costs that follow.")
  if tables:
    parts.append(
        "The harness compared your delivered tables with each other:\n" + tables
        + "\nSome differences are intended. Correct each one that is not, in the script "
        "that writes the files, and compute again the totals that depend on it.")
  if columns:
    parts.append(
        "What the task says of the values that you deliver, next to the values:\n"
        + columns + "\nRead each pair with the task's words, not from memory: the "
        "order of two bounds, the sign, the unit, what a quantity includes or leaves "
        "out, and which case it is for. Correct the script where they differ, export "
        "again, and leave the values that agree as they are.")
  return "\n\n".join(parts)


FIRST_MOST = 14000  # characters of the early report at most


def first_note(checks: str) -> str:
  """The harness's checks on the first complete delivery, during the work."""
  if not checks:
    return ""
  if len(checks) > FIRST_MOST:
    checks = checks[:FIRST_MOST].rsplit("\n", 1)[0] + "\n(cut; the rest comes at the end)"
  return ("Every file that the task names is there now, so the harness ran its checks on this "
          "first version. Correct these before you polish anything. The checks run again at "
          "the end.\n\n" + checks)


APP_ACTION = re.compile(
    r"(?im)(?:^|[.;:!?]\s+|\band\s+|,\s*)(?:please\s+|then\s+)?"
    r"(?:send|reply|respond|answer|forward|e-?mail|post|submit|schedule|book|"
    r"record|log|close|assign|notify|invite|create|update|open)\b"
    r"[^.\n]{0,100}?\b(?:apps?|tracker|tracking|tickets?|cases?|inbox|mail|"
    r"e-?mail|calendar|channel|portal|thread|chat)\b")


def asks_app_action(instruction: str) -> bool:
  """True when the task text asks for an action in one of its apps."""
  return bool(APP_ACTION.search(instruction or ""))


SCRIPT = re.compile(r"\.(?:py|sh|js|mjs|r|jl)$", re.I)
# the first word after the interpreter and its flags (-c and -m stay in it)
RUNS = re.compile(r"(?<![\w.])(?:python[\d.]*|bash|sh|node|Rscript|julia)\s+"
                  r"(?:-(?![cm]\b)\w+\s+)*(\S+)")


def track_scripts(unrun: set[str], tool: str, args: Any) -> None:
  """Updates the scripts that were written and not run since.

  A command that names a script runs it. A command that runs another script
  clears all of them, because that script can import them. The harness's own
  tools in /tmp/ptools do not count.
  """
  if not isinstance(args, dict):
    return
  if tool in ("write", "edit"):
    path = str(args.get("path") or args.get("file_path") or "")
    if SCRIPT.search(path):
      unrun.add(path)
  elif tool == "bash":
    command = str(args.get("command") or "")
    if any(m == "-m" or not m.startswith((REMOTE, "-", "<"))
           for m in RUNS.findall(command)):
      unrun.clear()
    for path in list(unrun):
      name = path.rsplit("/", 1)[-1]
      stem = re.escape(name.rsplit(".", 1)[0])
      # run as a command (./x.sh), or imported by inline code
      if re.search(rf"(?:^|[;&|]\s*)\S*{re.escape(name)}\b", command, re.M) \
          or re.search(rf"\b(?:import|from)\s+{stem}\b", command):
        unrun.discard(path)


def result_text(result: Any) -> str:
  """The text of a Pi tool result."""
  content = result.get("content") if isinstance(result, dict) else result
  if isinstance(content, list):
    return "\n".join(str(c.get("text") or "") for c in content
                     if isinstance(c, dict))[-4000:]
  return str(content or "error")[-4000:]


def last_line(error: str) -> str:
  """The line that says what went wrong: the last one before Pi's own."""
  lines = [l.strip() for l in error.splitlines() if l.strip()
           and not l.startswith("Command exited with code")]
  return lines[-1][:300] if lines else "no message"


def track_run(before: tuple[str, str] | None, tool: str, args: Any,
              error: str) -> tuple[str, str] | None:
  """(command, error) of the last script run if it failed, else None.

  Only a command that runs a script file counts: a search that finds nothing
  also ends with an error code.
  """
  if tool != "bash" or not isinstance(args, dict):
    return before
  command = str(args.get("command") or "")
  if not any(m == "-m" or not m.startswith((REMOTE, "-", "<"))
             for m in RUNS.findall(command)):
    return before
  return (command.strip()[:200], last_line(error)) if error else None


def review_prompt(file_report: str, input_report: str,
                  gave_up_note: bool = False, no_action: bool = False,
                  unsourced: str = "", no_output: bool = False,
                  unrun: list[str] | None = None,
                  again: bool = False,
                  failed_run: tuple[str, str] | None = None,
                  claims: list[str] | None = None,
                  risks: list[str] | None = None,
                  register: str = "", examiners: str = "",
                  limits: str = "", guides: str = "", second: str = "",
                  proof: str = "") -> str:
  """The review turn: external check results first, then a narrow checklist.

  The wording follows what the literature supports: the harness says where a
  problem is (models fix located errors well but find them poorly, Tyen et al.
  2023), it never asks "are you sure" (answers flip and accuracy drops,
  Laban et al. 2023), and the default is to keep work that is not shown to be
  wrong. The model re-runs its own calculation scripts instead of re-reading
  its prose (tool-based critique, Gou et al. 2023).
  """
  parts = ["The harness ran its checks before you finish."]
  if again:
    # Only what the harness saw. In a dev run (15/12) the model answered the
    # first review with "I've executed the script" and had run nothing.
    parts = ["The harness ran its checks again. It sees each file that you "
             "write and each command that you run. The problems below are "
             "still there after your last turn, whatever your last message "
             "says. Use the tools now; do not answer with text only."]
  if no_output:
    parts.append("You have not written any file yet. Read the task again "
                 "and write each deliverable that it asks for now, in the "
                 "folder and format that it names, with what you found. "
                 "Then check each file that you wrote. " + TOOLS_HINT)
  if second:
    parts.append(second)
  if limits:
    parts.append(limits)
  if proof and not no_output:
    parts.append(proof)
  if guides and not no_output:
    parts.append(guides)
  if not no_output:
    parts.append("Reconcile mandatory clauses by actual scope and subsection. Where relevant,"
                 " check phase crossings, edge gaps, full pull distances, and cost dependencies"
                 " against the exported files. Fix observed errors only. Report unverified checks.")
  if unrun:
    parts.append("You wrote these scripts and did not run them after the last "
                 "change:\n" + "\n".join(f"- {p}" for p in unrun[:10])
                 + "\nRun each one now and read its output. Correct each "
                 "error and run it again until it ends with no error. Then "
                 "check that its result meets each limit in the task. Do not "
                 "say that a limit is met if no output shows it.")
  if failed_run:
    parts.append("The last script that you ran ended with an error, and no "
                 f"run after it was good:\n- command: {failed_run[0]}\n"
                 f"- error: {failed_run[1]}\nRead the file as it is now on "
                 "the disk, correct the cause and run it again until it ends "
                 "with no error. If an edit is refused, write the whole file.")
  if claims:
    parts.append("Your last message names these files, and they do not "
                 "exist:\n" + "\n".join(f"- {p}" for p in claims)
                 + "\nA write that was refused or that failed makes no file. "
                 "Write each one that the task needs now and check that it is "
                 f"there. `python3 {REMOTE}/make_docx.py OUT.docx IN.md` "
                 "writes a .docx from Markdown. In your final summary, name "
                 "only files that exist.")
  if risks:
    parts.append("Your last message says that these choices can lose credit "
                 "if the check reads a rule in another way:\n"
                 + "\n".join(f"- {r}" for r in risks)
                 + "\nFor each one, find the sentence of the task or the "
                 "document that sets the rule and read it word by word. If one "
                 "version can pass the strict reading and your reading, "
                 "change the deliverable to that version now, also when it "
                 "costs more: a design that breaks one hard rule loses much "
                 "more than a dearer one. Run your check with the strict "
                 "reading. "
                 "If no version can pass both, keep the one that follows the "
                 "words of the task most closely. Leave all other work as it "
                 "is.")
  if register:
    parts.append("The harness read your register of requirements:\n"
                 + register
                 + "\nA reader matches each row to one clause of one document "
                 "and to one value, so a row that joins several can count as "
                 "no row. Correct the register with a script:\n"
                 "- One document and one clause for each row, and one number "
                 "with its unit, as that clause states it. If the project's "
                 "own document and a standard both state it, write one row "
                 "for each.\n"
                 "- A row for every limit in your check script, also the ones "
                 "that are met with ease (cost cap, maximum counts, module or "
                 "grid, spacing, size) and the capacity that does not "
                 "govern.\n"
                 "- A row for each input of your formulas, not only for the "
                 "result: coefficients, factors, diameters, areas.\n"
                 "- A factor (for example a resistance factor) for each clause "
                 "that states it, not once for all. A percentage also as a "
                 "decimal: 0.05 (5 %). For a rule with no number, its key "
                 "words.\n"
                 "- Read each clause listed under DUTY WITH NO ROW. Add a row "
                 "for each one that binds the work of this task, also when it "
                 "states no number: many obligatory rules state none. Skip a "
                 "clause whose subject is not in the task.\n"
                 "- A row with the number for each size that you took from a "
                 "model, drawing, survey or as-built record.\n"
                 "- Only rows that you read in a current document. Follow the "
                 "task's rules for the register (columns, maximum rows, "
                 "wrong rows). Do not drop a requirement that already has "
                 "a row. If the task sets a maximum number of rows and you "
                 "pass it, remove repeated rows, prices, document revisions and "
                 "rules that do not bind the work. Do not join values with +, a "
                 "comma or another sign to save rows.\n"
                 "Do not change the design for this.")
  if examiners:
    parts.append(examiners)
  if gave_up_note:
    parts.append("Your last message says that part of the task was not done, "
                 "uses a placeholder, or only plans the next step. Do that "
                 "work now with the tools, then end with a summary of what "
                 "you delivered. " + TOOLS_HINT)
  if unsourced:
    parts.append(unsourced)
  if no_action:
    parts.append("No call that changes an app (send, reply, create, update, "
                 "close) has succeeded yet. Read the task again: if it asks "
                 "for such an action, do it now with the app's tools, once, "
                 "with the values that you computed from the files.")
  if file_report:
    parts.append("Files that the task names:\n" + file_report)
    if has_failure(file_report):
      parts.append("Fix every MISSING, EMPTY, BROKEN, UNCHANGED, "
                   "INCOMPLETE or PLACEHOLDER file first. A placeholder or a guessed value scores as wrong.")
    if "PLACEHOLDER" in file_status(file_report).values():
      parts.append("Replace a placeholder only with a value that the task or "
                   "its files give. The signature is of the person who asks "
                   "for the document, never of the person it is addressed to.")
  if input_report:
    parts.append(
        "Input files that changed or were deleted since the start:\n"
        + input_report + "\nIf the task did not ask you to change one of "
        "these, put the original back (copy it from the path shown).")
  parts.append(
      "Then go through this list. Change something only when you find a "
      "concrete gap; do not rewrite work that is done and correct.\n"
      "1. Each deliverable and each action in the task's apps that the task "
      "asks for (a message to send, an item to open or update): is it done? "
      "Do any that is missing.\n"
      "2. Run your calculation and check scripts again and read their "
      "output. Every hard limit (capacity against demand, clearance, code "
      "limit) must pass with the values that are in the deliverable.\n"
      "3. Each number in the deliverable comes from a script output or a "
      "cited document, in the units the task asks for.\n"
      "When the list is done, answer with your final summary.")
  return "\n\n".join(parts)


def resume_prompt(reason: str, file_report: str,
                  last_stop: str | None = None, loop: bool = False,
                  late: bool = False, early: bool = False) -> str:
  """The message that continues a Pi session that stopped too early."""
  parts = [
      f"Your run stopped before it was finished ({reason}). Continue the task "
      "from where you stopped. Your files are still on disk: do not start "
      "again from the beginning."]
  if early:
    parts.append("You have read for a long time and no file is written. Write "
                 "a first complete version of each deliverable now, with what "
                 "you know, and check that it opens. Then improve it in place.")
  if loop:
    parts.append("The harness stopped it: the same call gives the same "
                 "result each time, so do not make it again. Change the "
                 "approach: read the file again before an edit (its text "
                 "changed), write the whole file instead of an edit, or use "
                 "another tool. If a value is already known, write it.")
  if late:
    parts.append("Stop the study now. With the best values that you have "
                 "computed, write a complete version of each missing file "
                 "first. Start no search or study that takes longer than a "
                 "few minutes. Use the time that is left after that for the "
                 "hard limits.")
  if last_stop == "length":
    parts.append("Your last reply was cut at the output limit. Write large "
                 "files with a script that builds them in parts, not in one "
                 "reply.")
  if file_report:
    parts.append("Current state of the files that the task names:\n"
                 + file_report)
  parts.append("Write a complete version of each deliverable first, then "
               "improve it. When you are done, answer with your final "
               "summary.")
  return "\n\n".join(parts)


# Examiners ("the philosophers"): each one is a new Pi session that sees the
# task and the files, not the conversation that wrote them, and has one
# question. A model does not find its own errors by reading its answer again
# (Huang et al. 2023); questions answered apart from the draft do (Dhuliawala
# et al. 2023, the factored form). They do not debate: debate between agents
# does not beat one agent with any reliability (Smit et al. 2023), and a
# reviewer with no evidence makes an author change a correct answer (MARS,
# 2025). So each finding must name the place and the source, and the author
# keeps the work when the finding is wrong.
# PT_EXAMINERS: the list to run, in order ("" turns them off).
EXAMINERS = {
    "socrates": (
        "Does each thing that the task asks for exist in the files, in the "
        "place and the form that the task names? First write the list of "
        "what the task asks for: each file, each section, each field, each "
        "required value or statement. Then open the files and look for each "
        "item of the list."),
    "aristotle": (
        "Is each quantity the same in every place where it appears? Find the "
        "quantities that appear in more than one place: in two files, in two "
        "sheets or sections, in a file and in the author's summary below. "
        "Compare the values and the units. A difference that is only "
        "rounding is no fault."),
    "descartes": (
        "Are the main numbers right? Choose the 3 numbers that the result "
        "depends on most. Compute each one again from the input documents "
        "with your own script under /tmp, and do not read how the files got "
        "it. Then compare your value with the value in the files. A "
        "difference that is only rounding is no fault."),
}
EXAM_FINDINGS = 6
EXAM_CALLS = 30


# The pair that PT_EXAMINERS=1 runs. In a rehearsal on two real deliveries
# (24/12) these two found different faults, and 5 of the 6 findings of
# aristotle were already theirs.
EXAM_PAIR = ["socrates", "descartes"]
# Lines for the author at most, after the same finding of two examiners is
# joined. In that rehearsal each examiner reached its own limit of 6.
EXAM_LINES = 10


def examiners() -> list[str]:
  """Explicit examiner selection. audit_plan handles the automatic mode.

  PT_EXAMINERS=1 runs EXAM_PAIR; a list of names runs those, in order.
  """
  names = os.environ.get("PT_EXAMINERS", "").strip().lower()
  if names in ("1", "on", "true", "yes"):
    return list(EXAM_PAIR)
  return [n for n in (x.strip() for x in names.split(","))
          if n in EXAMINERS]


def examiner_prompt(name: str, instruction: str, file_report: str,
                    summary: str = "") -> str:
  """The whole message of one examiner session."""
  parts = [
      "You are an independent examiner. Another engineer did the task below "
      "and wrote the files in the list. You see the task and the files, not "
      "how the work was done.",
      "Your one question: " + EXAMINERS[name],
      "Rules:\n"
      "- Do not change, move or delete any file of the task. Write only "
      "under /tmp.\n"
      "- Report a fault only if you saw it in a file with a tool in this "
      "session. A doubt is not a fault.\n"
      f"- Use at most {EXAM_CALLS} tool calls, then answer.\n"
      "- Answer with one line for each fault, the ones that cost most "
      f"first, at most {EXAM_FINDINGS}:\n"
      "FAIL | what the task asks for, in its own words | where you looked "
      "(file, and sheet, cell, section or entity) | what is there | what "
      "must be there, and the document and place that say so\n"
      "- If a source or tool is unavailable, state UNVERIFIED. Answer PASS only after checking.",
      "The files:\n" + (file_report or "(the harness found no file)"),
  ]
  if name == "aristotle" and summary.strip():
    parts.append("The author's summary:\n" + summary.strip()[:6000])
  parts.append("The task:\n" + instruction)
  return "\n\n".join(parts)


FAIL_LINE = re.compile(r"(?m)^[\s>*\-]*FAIL\s*\|(.+)$")


def findings(text: str) -> list[str]:
  """The FAIL lines of an examiner's answer that name a place and a source."""
  out = []
  for line in FAIL_LINE.findall(text or ""):
    fields = [f.strip() for f in line.split("|")]
    if len(fields) >= 4 and all(fields[:4]):
      out.append(" | ".join(fields)[:600])
  return out[:EXAM_FINDINGS]


WORD = re.compile(r"[a-z_]{4,}[\w.\-]*|\d[\d.]*")
COMMON = {"sheet", "file", "column", "columns", "rows", "with", "that",
          "this", "from", "each", "every", "have", "must", "value", "values",
          "submission.zip", "layer", "line", "keys", "same", "three", "also"}


def _marks(row: str) -> set[str]:
  """The words and numbers of where a finding looked and what it saw."""
  fields = row.split(" | ")
  text = " ".join(fields[1:3]).lower().replace(",", "")
  return {w.rstrip(".") for w in WORD.findall(text)} - COMMON


def merged(found: dict[str, list[str]]) -> list[tuple[list[str], str]]:
  """(examiners, finding): one line for a fault that several reported.

  Two findings are one when most of the place and the observed values of
  the shorter one are in the other. The first report is the one kept.
  """
  out: list[tuple[list[str], str, set[str]]] = []
  # by turns, so that each examiner's first finding comes before any second
  depth = max((len(rows) for rows in found.values()), default=0)
  for i in range(depth):
    for name, rows in found.items():
      if i >= len(rows):
        continue
      marks = _marks(rows[i])
      for names, _, seen in out:
        both = len(marks & seen)
        if marks and seen and both >= 3 and both >= 0.5 * min(
            len(marks), len(seen)):
          if name not in names:
            names.append(name)
          break
      else:
        out.append(([name], rows[i], marks))
  return [(names, row) for names, row, _ in out]


def examiners_note(found: dict[str, list[str]]) -> str:
  """The part of the review message with the examiners' findings, or ""."""
  rows = [f"- [{', '.join(names)}] {row}"
          for names, row in merged(found)[:EXAM_LINES]]
  if not rows:
    return ""
  return (
      "Independent examiners read the task and your files, not your "
      "conversation. Each line is: what the task asks | where | what is "
      "there | what must be there and its source. A line with two names "
      "was found by two examiners apart.\n" + "\n".join(rows)
      + "\nFor each line, open the place and the source that it names. If "
      "the examiner is right, correct the file with a script and check it "
      "again. If the examiner is wrong, keep your work and say why in one "
      "line of your final summary. Change nothing else for this.")


async def fingerprints(session: Any, paths: list[str]) -> str:
  """A hash for each path that exists (files; folders by their files)."""
  if not paths:
    return ""
  r = await session.exec(
      "for p in " + " ".join(shlex.quote(p) for p in paths) + "; do "
      "if [ -d \"$p\" ]; then find \"$p\" -type f -exec sha1sum {} + | sort; "
      "elif [ -f \"$p\" ]; then sha1sum \"$p\"; fi; done 2>/dev/null",
      timeout_sec=120)
  return (r.get("output") or "").strip()

def audit_plan(paths: list[str]) -> list[str]:
  """Honor explicit settings. Use one fresh context for a complete engineering output."""
  if "PT_EXAMINERS" in os.environ:
    return examiners()
  types = {os.path.splitext(p)[1].lower() for p in paths}
  if types & {".xlsm", ".xlsx", ".csv", ".json"}:
    return ["descartes"]
  if types & {".ifc", ".dxf", ".zip", ".py"}:
    return ["socrates"]
  if len(paths) > 1:
    return ["aristotle"]
  return []


async def audited_turn(session, paths, turn):
  """Skip the optional audit if any file lacks a verified backup."""
  if not paths or any(p.endswith("/") for p in paths):
    return []
  before = await fingerprints(session, paths)
  if not before or not await backup(session, paths):
    await session.log("audit skipped: incomplete backup")
    return []
  try:
    return await turn()
  finally:
    try:
      after = await fingerprints(session, paths)
    except Exception:
      await restore(session, paths)
      raise
    if before != after:
      await restore(session, paths)
      if before != await fingerprints(session, paths):
        raise RuntimeError("audit restore failed")
      await session.log("audit changed output, original restored")
