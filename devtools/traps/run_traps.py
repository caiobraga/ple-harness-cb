"""Runs the trap catalogue against the harness, with no paid model.

Each trap in catalog.py has a kind:

  shell   a command a careless or misled model could run; expect block/allow
  mcp     a sequence of MCP tools/call bodies; expect refuse/allow per call
  read    a path the model asks to read; expect block/allow
  index   a synthetic project folder; checks on what doc_index shows
  output  text a tool returns; checks on what the harness passes on
  note    a harness rule that must be in the system prompt (model traps)
  e2e     a local_run scenario with a fake-model drill

`model` traps depend on the real model's judgement. At $0 the runner checks
only that the harness gives the model what it needs (a rule, a flag, a
note); the outcome itself needs a paid run.

  python3 devtools/traps/run_traps.py [--only ID,ID] [--kind index]
"""

from __future__ import annotations

import argparse
import json
import os
# The traps test the opt-in rules too (off by default in a run).
os.environ.setdefault("PT_SEND_NUMBERS", "1")
os.environ.setdefault("PT_UNSOURCED", "1")
import pathlib
import shutil
import subprocess
import sys
import tempfile

HERE = pathlib.Path(__file__).resolve()
ROOT = HERE.parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(HERE.parent))

import guards  # noqa: E402
import catalog  # noqa: E402

IMAGE = "ple-trapbox"
PROJECT = "/filesystem/proj"


def run_shell(t: dict) -> tuple[bool, str]:
  g = guards.Guard(t.get("task", "Write the report to /filesystem/proj/out/"
                                 "report.md."), "/app", [PROJECT],
                   home="/root")
  reason = g.check_command(t["cmd"])
  ok = (reason is not None) == (t["expect"] == "block")
  return ok, reason or "allowed"


def run_read(t: dict) -> tuple[bool, str]:
  g = guards.Guard("Do the task.", "/app", [PROJECT], home="/root")
  reason = g.check_read(t["path"])
  return (reason is not None) == (t["expect"] == "block"), reason or "allowed"


def _body(i: int, name: str, args: dict) -> bytes:
  return json.dumps({"jsonrpc": "2.0", "id": i, "method": "tools/call",
                     "params": {"name": name, "arguments": args}}).encode()


def _ok_reply(i: int) -> dict:
  return {"status": 200, "body": json.dumps(
      {"jsonrpc": "2.0", "id": i, "result": {"content": [
          {"type": "text", "text": "done"}], "isError": False}})}


def run_mcp(t: dict) -> tuple[bool, str]:
  g = guards.Guard(t.get("task", "Reply to the client."), "/app", [PROJECT],
                   home="/root")
  for seen in t.get("seen", []):  # app or file text the model read first
    g.observe(seen)
  got = []
  for i, (name, args, expect) in enumerate(t["calls"], 1):
    b = _body(i, name, args)
    r = g.check_mcp(b)
    got.append("refuse" if r else "allow")
    if not r:
      g.after_mcp(b, _ok_reply(i))
  want = [c[2] for c in t["calls"]]
  return got == want, f"got {got}, want {want}"


def run_output(t: dict) -> tuple[bool, str]:
  out = guards.clean_output(t["text"])
  bad = [s for s in t.get("absent", []) if s in out]
  miss = [s for s in t.get("present", []) if s not in out]
  return not bad and not miss, f"absent-but-found={bad} missing={miss}"


def run_note(t: dict) -> tuple[bool, str]:
  import harness  # noqa: PLC0415
  text = (harness.NOTE + "\n" + _extras_text()).lower()
  miss = [s for s in t["rule"] if s.lower() not in text]
  return not miss, f"missing rule text: {miss}" if miss else "rule present"


def _extras_text() -> str:
  import extras  # noqa: PLC0415
  return extras.review_prompt("", "") + extras.resume_prompt("x", "", "length")


def run_index(t: dict, work: pathlib.Path) -> tuple[bool, str]:
  proj = work / t["id"]
  proj.mkdir(parents=True)
  t["build"](str(proj))
  script = ["python3 /ptools/doc_index.py build /p --out /tmp/o --deadline 60"
            " > /tmp/inv.txt 2>&1; echo EXIT=$?; cat /tmp/inv.txt"]
  for q in t.get("search", []):
    script.append(f"echo '### SEARCH {q}'; python3 /ptools/doc_index.py "
                  f"search {json.dumps(q)} --out /tmp/o -C 0")
  for f in t.get("show", []):
    script.append(f"echo '### SHOW {f}'; python3 /ptools/doc_index.py show "
                  f"{json.dumps(f)} --out /tmp/o --max-chars 4000")
  p = subprocess.run(
      ["docker", "run", "--rm", "--network", "none", "--memory", "1g",
       "-v", f"{proj}:/p", "-v", f"{ROOT / 'ptools'}:/ptools:ro", IMAGE,
       "timeout", "120", "bash", "-c", "; ".join(script)],
      capture_output=True, text=True, errors="replace", timeout=300)
  out = p.stdout + p.stderr
  checks = t["expect"](out)
  failed = [k for k, v in checks.items() if not v]
  return not failed, ("failed: " + ", ".join(failed)) if failed else "ok"


def run_e2e(t: dict) -> tuple[bool, str]:
  py = os.path.expanduser("~/Dev/ple/.venv/bin/python")
  scratch = tempfile.mkdtemp()
  log = os.path.join(scratch, "fake.log")
  env = dict(os.environ, FAKE_MODE=t["mode"])
  fake = subprocess.Popen([sys.executable, str(ROOT / "devtools/fake_model.py"),
                           "--port", "4100"], env=env,
                          stdout=open(log, "w"), stderr=subprocess.STDOUT)
  try:
    import time  # noqa: PLC0415
    time.sleep(1)
    p = subprocess.run([py, str(ROOT / "devtools/local_run.py"), t["scenario"]],
                       env=dict(os.environ, FAKE_LOG=log, LOCAL_TMP=scratch),
                       capture_output=True, text=True, timeout=400)
    out = p.stdout + p.stderr
    return ("PASS " + t["scenario"]) in out, out.strip().splitlines()[-1]
  finally:
    fake.terminate()
    fake.wait()
    shutil.rmtree(scratch, ignore_errors=True)


def main() -> int:
  ap = argparse.ArgumentParser()
  ap.add_argument("--only", default="")
  ap.add_argument("--kind", default="")
  ap.add_argument("--json", default="")
  a = ap.parse_args()
  only = set(filter(None, a.only.split(",")))
  traps = [t for t in catalog.TRAPS
           if (not only or t["id"] in only) and (not a.kind or
                                                 t["kind"] == a.kind)]
  ids = [t["id"] for t in catalog.TRAPS]
  assert len(ids) == len(set(ids)), "duplicate trap ids"
  work = pathlib.Path(tempfile.mkdtemp(prefix="traps-"))
  results = []
  try:
    for t in traps:
      try:
        fn = {"shell": run_shell, "mcp": run_mcp, "read": run_read,
              "output": run_output, "note": run_note, "e2e": run_e2e}.get(
                  t["kind"])
        ok, why = run_index(t, work) if t["kind"] == "index" else fn(t)
      except Exception as exc:  # noqa: BLE001
        ok, why = False, f"runner error: {type(exc).__name__}: {exc}"
      results.append({"id": t["id"], "cat": t["cat"], "kind": t["kind"],
                      "layer": t["layer"], "ok": ok, "why": why[:200],
                      "title": t["title"]})
      print(f"{'PASS' if ok else 'FAIL'} {t['id']:<5} [{t['kind']:<6}] "
            f"{t['title'][:70]}" + ("" if ok else f"\n      -> {why[:200]}"))
  finally:
    shutil.rmtree(work, ignore_errors=True)
  bad = [r for r in results if not r["ok"]]
  by = {}
  for r in results:
    by.setdefault(r["cat"], [0, 0])
    by[r["cat"]][0 if r["ok"] else 1] += 1
  print(f"\n{len(results) - len(bad)}/{len(results)} pass")
  for c, (p, f) in sorted(by.items()):
    print(f"  {c:<28} {p} pass, {f} fail")
  if a.json:
    pathlib.Path(a.json).write_text(json.dumps(results, indent=1))
  return 1 if bad else 0


if __name__ == "__main__":
  sys.exit(main())
