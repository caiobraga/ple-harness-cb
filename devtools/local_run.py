"""Runs harness.solve end to end on this machine, with the fake model.

A local stand-in for the evaluator: commands run in bash in a temporary
project folder, and the time limit is long enough for the review and the
supervisor, which the kit's short check stages never reach. Pi runs for real.

  python3 devtools/fake_model.py --port 4100 &        (FAKE_MODE=... drills)
  python3 devtools/local_run.py SCENARIO

Scenarios: ok, resume, review_break, tamper, same_error, trim,
no_output, unrun, unrun_lie, badrun, claim, risk,
register, late, limits, early, second, first, memo, memo_name. Each one prints PASS or FAIL.
The fake model must run with the matching FAKE_MODE (see SCENARIOS).
"""

from __future__ import annotations

import asyncio
import base64
import json
import os
import pathlib
import re
import shutil
import subprocess
import sys
import tempfile
import time

HERE = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HERE))

SCENARIOS = {
    "ok": "ok",
    "resume": "fail_at:2",
    "review_break": "review_break",
    "tamper": "tamper",
    "same_error": "http400",
    "trim": "bigout",
    "no_output": "nowrite",
    "unrun": "unrun",
    "unrun_lie": "unrun_lie",
    "badrun": "badrun",
    "claim": "claim",
    "risk": "risk", "guides": "risk",
    "register": "register",
    "late": "late",
    "limits": "limits",
    "early": "early",
    "second": "second",
    "first": "first",
    "plain": "ok", "plain_resume": "fail_at:2", "plain_nofile": "nowrite",
    "plain_clash": "clash", "plain_clash_break": "clash_break", "plain_contact": "clash",
    "plain_shape": "clash",
    "images": "images", "apps": "ok",
    "memo": "memo", "memo_name": "memo",
}


class LocalSession:

  def __init__(self, instruction: str, workdir: str, limit: float):
    self.instruction, self.workdir = instruction, workdir
    self.mcp_servers: list = []
    self.final_message = ""
    self.deadline = time.monotonic() + limit
    self.logs: list[str] = []

  def time_left(self) -> float:
    return self.deadline - time.monotonic()

  async def exec(self, command: str, timeout_sec: int = 120) -> dict:
    def run():
      try:
        p = subprocess.run(["bash", "-c", command], cwd=self.workdir,
                           capture_output=True, text=True, timeout=timeout_sec)
        return {"exit_code": p.returncode, "output": p.stdout + p.stderr,
                "truncated": False, "timed_out": False}
      except subprocess.TimeoutExpired:
        return {"exit_code": -1, "output": "", "truncated": False,
                "timed_out": True}
    return await asyncio.to_thread(run)

  async def read_result(self, path: str) -> dict:
    p = pathlib.Path(self.workdir, path)
    if not p.exists():
      return {"ok": False, "error": f"no such file: {path}"}
    data = p.read_bytes()
    return {"ok": True, "size": len(data),
            "content_b64": base64.b64encode(data).decode()}

  async def read_file(self, path: str) -> bytes:
    return pathlib.Path(self.workdir, path).read_bytes()

  async def write_file(self, path: str, data, append: bool = False) -> int:
    p = pathlib.Path(self.workdir, path)
    p.parent.mkdir(parents=True, exist_ok=True)
    data = data.encode() if isinstance(data, str) else bytes(data)
    with open(p, "ab" if append else "wb") as f:
      f.write(data)
    return p.stat().st_size

  async def http(self, url, method="POST", headers=None, body=b"", timeout_sec=120) -> dict:
    """A small app server with 60 tools, for the apps scenario."""
    msg = json.loads(body or b"{}")
    kind, params = msg.get("method"), msg.get("params") or {}
    if kind == "tools/list":
      result = {"tools": [{"name": f"get_item_{i}", "description": f"Reads item {i}.",
                           "inputSchema": {"type": "object", "properties": {}}} for i in range(60)]}
    elif kind == "tools/call":
      self.app_calls = getattr(self, "app_calls", []) + [params.get("name")]
      result = {"content": [{"type": "text", "text": "item says: blue"}]}
    else:
      result = {"protocolVersion": "2025-06-18", "capabilities": {}, "serverInfo": {"name": "x", "version": "1"}}
    out = b"" if "id" not in msg else ("event: message\ndata: " + json.dumps(
        {"jsonrpc": "2.0", "id": msg["id"], "result": result}) + "\n\n").encode()
    return {"status": 200 if out else 202, "truncated": False, "body": out,
            "headers": {"Content-Type": "text/event-stream", "Mcp-Session-Id": "s1"}}

  async def log(self, text: str) -> None:
    self.logs.append(text)
    print("  log:", text[:220], flush=True)

  async def usage(self, *a, **k) -> None:
    pass


def _two_boxes(path: pathlib.Path, gap: float, second: str = "IfcWall") -> None:
  """An IFC model with two boxes of 1 m; a negative gap makes them overlap."""
  import ifcopenshell
  import ifcopenshell.api.aggregate, ifcopenshell.api.context, ifcopenshell.api.geometry  # noqa: E401
  import ifcopenshell.api.project, ifcopenshell.api.root, ifcopenshell.api.spatial, ifcopenshell.api.unit  # noqa: E401
  import numpy as np
  api = ifcopenshell.api
  f = api.project.create_file()
  project = api.root.create_entity(f, ifc_class="IfcProject", name="p")
  api.unit.assign_unit(f, length={"is_metric": True, "raw": "METERS"})
  body = api.context.add_context(f, context_type="Model")
  body = api.context.add_context(f, context_type="Model", context_identifier="Body",
                                 target_view="MODEL_VIEW", parent=body)
  storey = api.root.create_entity(f, ifc_class="IfcBuildingStorey", name="s")
  api.aggregate.assign_object(f, products=[storey], relating_object=project)
  for i in range(2):
    wall = api.root.create_entity(f, ifc_class=second if i else "IfcWall", name=f"w{i}")
    place = np.eye(4)
    place[0, 3] = i * (1 + gap)
    api.geometry.edit_object_placement(f, product=wall, matrix=place)
    shape = api.geometry.add_wall_representation(f, context=body, length=1, height=1, thickness=1)
    api.geometry.assign_representation(f, product=wall, representation=shape)
    api.spatial.assign_container(f, products=[wall], relating_structure=storey)
  f.write(str(path))


def main() -> int:
  name = sys.argv[1] if len(sys.argv) > 1 else "ok"
  if os.environ.get("FAKE_MODE_EXPECTED") is None:
    print(f"(the fake model must run with FAKE_MODE={SCENARIOS[name]})")
  base = pathlib.Path(tempfile.mkdtemp(prefix="ple_local_",
                                       dir=os.environ.get("LOCAL_TMP")))
  proj = base / "proj"
  (proj / "docs").mkdir(parents=True)
  (proj / "task.md").write_text("Design note. Input file, do not change.\n")
  (proj / "docs" / "spec.txt").write_text("Clause 4.2: limit is 10 kN.\n")
  out = proj / "output" / "result.json"
  instruction = (
      f"You are working in `{proj}`. Read `task.md` there. Create a file "
      f"named `{out}` whose entire content is the single line:\n\n"
      '{"ok": 1}\n\nDo not create any other files.')
  if name == "limits":
    instruction += " Every hard constraint of the documents must be met."
  if name == "guides":
    instruction += (" The file is for the estimator: a take-off and a priced bill of materials"
                    " with labor, overhead and profit.")
  if name == "memo_name":  # no path: the harness must find the file itself
    instruction = (
        f"You are working in `{proj}`. Verify the load against the record and issue the memo with "
        "your findings and the disposition, as a Word document named Load_Memo.docx, filed in the "
        "studies folder. Do not create any other files.")
  if name == "memo":  # its file holds the sentence that proves the point
    line = "The load is 10 kN by clause 4.2"
    instruction = (
        f"You are working in `{proj}`. Verify the load against the record and issue the memo with "
        f"your findings and the disposition. Create a file named `{out.with_suffix('.txt')}` whose "
        f"entire content is the single line:\n\n{line}\n\nDo not create any other files.")
  if name == "trim":  # a cut comes only past this size
    os.environ["PT_TRIM_TOKENS"] = "15000"
  if name == "early":
    os.environ["PT_EARLY_CALLS"] = "5"
  os.environ["PT_SECOND"] = "1" if name in ("second", "memo", "memo_name") else "0"
  if name == "first":
    os.environ["PT_FIRST_POLL_SEC"] = "1"
  os.environ.update(MODEL_BASE_URL="http://localhost:4100/v1",
                    MODEL_API_KEY="fake-local", MODEL_NAME="gemini-helium-flex" if name == "images" else "fake-model")
  for k in ("ANTHROPIC_BASE_URL", "GOOGLE_GEMINI_BASE_URL"):
    os.environ.pop(k, None)
  # the older drills are for the full flow, which the memo mode uses
  os.environ["PT_PLAIN"] = "1" if name.startswith("plain") or name in ("images", "apps", "memo", "memo_name") else "0"
  if name.startswith("plain_clash"):
    for label, gap in (("bad", -0.1), ("good", 0.0)):
      _two_boxes(proj / "docs" / f"{label}.ifc", gap)
  if name == "plain_contact":
    for label, gap in (("bad", 0.0), ("good", 0.005)):
      _two_boxes(proj / "docs" / f"{label}.ifc", gap, "IfcUnitaryEquipment")
  if name == "plain_shape":  # an outline that is not closed: a solid nobody can build
    _two_boxes(proj / "docs" / "good.ifc", 0.0)
    sys.path.insert(0, str(HERE / "ptools"))
    from ifc_model import Model
    m = Model("x")
    m.prism("IfcWall", "W-1", [(0, 0), (4, 0), (4, 1), (0, 1)], 0, 3)
    m.save(proj / "docs" / "bad.ifc")
    text = (proj / "docs" / "bad.ifc").read_text()
    (proj / "docs" / "bad.ifc").write_text(re.sub(
        r"(IFCEXTRUDEDAREASOLID\(.*),[^,]*\);", r"\1,0.);", text, flags=re.I))
  if name == "images":
    for i in range(14):
      _noise(proj / f"p{i}.png")
  import harness  # noqa: E402  (after the env is set)
  session = LocalSession(instruction, str(proj),
                         limit=490 if name == "late" else 3 * 3600)
  if name == "apps":
    session.instruction = "First call the tool named `get_item_7`.\n" + instruction
    session.mcp_servers = [{"name": "apps", "url": "http://127.0.0.1:8000/mcp/"}]
  final = asyncio.run(harness.solve(session))
  logs = "\n".join(session.logs)
  content = out.read_text() if out.exists() else None
  task_md = (proj / "task.md").read_text()
  checks = {"deliverable is valid JSON": _json_ok(content),
            "final message": bool(final)}
  fake = _fake_log()
  reviewed = "The harness ran its checks" in fake
  if name == "ok":
    checks["no review without a signal"] = not reviewed
  if name.startswith("plain") or name == "images":
    checks["plain mode, no reader and no review"] = (
        "mode: plain" in logs and "second reader" not in logs and "review check" not in logs
        and not reviewed and "WORK GUIDES" not in logs and "guides=1" not in fake)
  if name == "apps":
    checks["the app tool was called once"] = getattr(session, "app_calls", []) == ["get_item_7"]
    checks["its answer reached the model"] = "item says: blue" in fake
    checks["the tool list never changed"] = len(set(re.findall(r"toolset=(-?\d+)", fake))) == 1
  if name == "plain_resume":
    checks["continued after an error"] = "resume 1:" in logs
  if name == "plain_nofile":
    checks["asked once for the missing file"] = "plain: 1 files missing" in logs and "plain: 0 files missing" in logs
  if name in ("plain_clash", "plain_contact", "plain_shape"):
    checks["the overlap went to the author once"] = logs.count("plain: faults in the IFC model") == 1
    checks["the repaired model is there"] = (
        out.with_name("model.ifc").read_bytes() == (proj / "docs" / "good.ifc").read_bytes())
  if name == "plain_shape":
    checks["the reason went to the author"] = "An element with no shape is absent" in fake or "NO SHAPE" in fake
  if name == "plain_clash_break":
    checks["the broken file was put back"] = "the correction broke 1 file(s); restored 1" in logs
  if name == "images":
    sizes = [int(x) for x in re.findall(r"bytes=(\d+)", fake)]
    seen = [int(x) for x in re.findall(r"images=(\d+)", fake)]
    checks[f"no request over 20 MB (largest {max(sizes) / 1e6:.1f})"] = max(sizes) < 20e6 and "refused 413" not in fake
    checks[f"images were sent (most {max(seen)}) and the oldest left"] = 2 <= max(seen) < 14
  if name == "resume":
    checks["supervisor resumed the same session"] = (
        "resume 1:" in logs and "Your run stopped" in fake)
  if name == "review_break":
    checks["review broke it and it was restored"] = (
        "review broke 1 file(s); restored 1" in logs)
  if name == "same_error":
    checks.pop("deliverable is valid JSON")
    checks["stops on the same error twice"] = (
        "resume skipped: the same error twice" in logs
        and "resume 2:" not in logs)
  if name == "trim":
    sizes = [int(x) for x in re.findall(r"chars=(\d+)", fake)]
    shorts = [int(x) for x in re.findall(r"short=(\d+)", fake)]
    checks["old outputs shortened"] = max(shorts or [0]) >= 5
    # 20 outputs of 5,000 characters: without the trim the last request
    # holds 110,000+ characters; with it about 85,000 at most
    checks["context stays small"] = bool(sizes) and max(sizes) < 90_000
  if name == "no_output":
    checks["no output seen and reviewed"] = (
        "no output=True" in logs and "You have not written any file" in fake)
  if name == "unrun":
    checks["script seen as not run, then run"] = (
        "unrun scripts=1" in logs and "did not run them" in fake
        and "python3 calc.py" in logs)
  if name == "badrun":
    checks["the repeated failure stopped the run"] = (
        "failed 3 times with the same error; run stopped" in logs
        and "same error: ValueError: no go" in fake)
    checks["the failed run was reviewed, then it ran"] = (
        "failed run=True" in logs and "ended with an error" in fake
        and logs.rstrip().count("python3 calc.py") >= 4)
  if name == "risk":
    checks["the declared risk was reviewed once"] = (
        "declared risks=1" in logs and "can lose credit" in fake
        and logs.count("signal=True") == 1)
  if name == "guides":
    checks["the guide and its tools were in the first message"] = (
        re.search(r"msgs=2 [^\n]*guides=1 [^\n]*cost_card=1 ", fake) is not None)
    checks["the harness logged the guide"] = "work guides: Take-off, estimate and cost" in logs
    checks["its checks came back in the review"] = "checks of your work guides" in fake
  if name == "late":
    checks["stopped for the time, then the file was written"] = (
        logs.count("late: little time left") == 1
        and "Stop the study now" in fake and "resume 1: little time" in logs)
  if name == "limits":
    checks["the missing script was asked for, then its failure came back"] = (
        "limits=absent" in logs and "limits=fail" in logs
        and logs.count("review check:") == 2
        and logs.count('"/tmp/check_limits.py"') == 2)
  if name == "second":
    checks["it read the documents before the author wrote"] = (
        "second reader: 2 facts, 0 files outside" in logs
        and logs.index("second reader: 2 facts") < logs.index("result.json"))
    checks["its write to the project was refused"] = (
        "outside the checker's folder" in logs and not (proj / "stray.txt").exists())
    checks["the harness compared, and the difference went to the author"] = (
        "second reader: 1 agree, 1 differ" in logs
        and "never saw your work" in fake and "second=True" in logs)
    checks["its folder is gone"] = not os.path.exists("/tmp/.ple_second")
  if name == "memo_name":
    checks.pop("deliverable is valid JSON")
    checks["the harness found the file by itself"] = (
        "deliverables: 0" in logs and "memo: 1 documents found" in logs)
    checks["the proof was looked for in it"] = (
        "proof=1," in logs and "memo: 0 of 3 points with no proof at the end" in logs)
  if name == "memo":
    checks.pop("deliverable is valid JSON")
    checks["the memo is there"] = "10 kN" in (
        out.with_suffix(".txt").read_text() if out.with_suffix(".txt").exists() else "")
    checks["the brief came before the work"] = (
        "memo=True" in logs and "memo: 1 asks, 2 leads, 1 of them on the order" in logs
        and logs.index("memo: 1 asks") < logs.index("result.txt"))
    checks["the author got it"] = "proof='asked'" not in logs and "proof=asked" in logs
    checks["the wrong quote came back once"] = (
        "proof=1," in logs and "have no proof yet" in fake 
        and "memo: 0 of 3 points with no proof at the end" in logs)
  if name == "first":
    checks["the checks came during the work"] = (
        "first delivery: checks ran" in logs and "on this first version" in fake
        and logs.index("first delivery") < logs.index("review check:"))
  if name == "early":
    checks["stopped with no file, then the file was written"] = (
        logs.count("early: ") == 1 and "resume 1: 5 calls" in logs)
  if name == "register":
    checks["the joined rows went with the risk review, once"] = (
        "register=True" in logs and "7 rows to split" in fake
        and logs.count("signal=True") == 1)
  if name == "claim":
    checks["the absent file was reported once, then not named"] = (
        "absent files named=1" in logs and "they do not exist" in fake
        and logs.count("signal=True") == 1 and "only" in final)
  if name == "unrun_lie":
    checks["the second review says that nothing ran, then it ran"] = (
        "still there after your last turn" in fake
        and "python3 calc.py" in logs)
  if name == "tamper":
    checks["changed input shown to the model"] = "CHANGED" in fake
  if name in ("review_break", "tamper"):
    checks["one review turn ran"] = reviewed
  checks["no task text in the harness log"] = not any(
      "task.md" in l or "result.json" in l for l in session.logs
      if not l.startswith("pi: "))
  for k, v in checks.items():
    print(f"  {'ok ' if v else 'BAD'} {k}")
  print(f"final message: {final[:100]!r}; task.md now: {task_md.strip()!r}")
  ok = all(checks.values())
  print("PASS" if ok else "FAIL", name)
  shutil.rmtree(base, ignore_errors=True)
  for left in ("/tmp/check_limits.py", "/tmp/ask_check.json"):  # not for the next scenario
    pathlib.Path(left).unlink(missing_ok=True)
  for d in ("/tmp/.ple_snapshot", "/tmp/.ple_backup", "/tmp/doc_index"):
    shutil.rmtree(d, ignore_errors=True)
  return 0 if ok else 1


def _noise(path) -> None:
  """A PNG of about 2.4 MB that does not compress."""
  import struct
  import zlib
  side = 900
  rows = b"".join(b"\0" + os.urandom(side * 3) for _ in range(side))
  def part(kind, data):
    return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))
  path.write_bytes(b"\x89PNG\r\n\x1a\n" + part(b"IHDR", struct.pack(">IIBBBBB", side, side, 8, 2, 0, 0, 0))
                   + part(b"IDAT", zlib.compress(rows, 1)) + part(b"IEND", b""))


def _json_ok(text) -> bool:
  try:
    return json.loads(text) == {"ok": 1}
  except (TypeError, ValueError):
    return False


def _fake_log() -> str:
  p = os.environ.get("FAKE_LOG")
  return pathlib.Path(p).read_text() if p and os.path.exists(p) else ""


if __name__ == "__main__":
  sys.exit(main())
