"""A scripted, OpenAI-compatible model server for $0 harness tests.

It answers POST /v1/chat/completions (streamed or not) with a fixed policy, so
`kit check` (build, model, listen, smoke, MCP, cancel) and failure drills run
without a paid model. It never produces dev-set artifacts or scores: those
must come from a real model through eval/run.py.

Policy, read from the conversation:
  1. If the task names a tool whose name ends in `secret_word` and no tool
     result exists yet, call that tool.
  2. If the task asks for a file "named `X`" and it is not written yet, write
     it: the quoted single line, or the last tool result.
  3. Otherwise run `sleep 15` in bash FAKE_LONG_STEPS times (default 8),
     then reply "done", so the kit's cancel test has a task to cancel.

FAKE_MODE (env) adds a failure drill to every call after the first:
  ok (default) | http400 | http429 | http500 | slow:<seconds> | cut (stream
  ends with no finish reason) | garbage (tool call with broken JSON) |
  bigout (20 large outputs) | nowrite (no file until the harness asks) |
  unrun (a script that is not run until the harness asks) |
  badrun (the same failed command in a loop, then a claim that it works) |
  unrun_lie (the first review gets only the claim that it was run) |
  claim (the final message names a .docx that was never written) |
  risk (the final message says that a choice can fail the check),
  register (a register of requirements whose rows join several values),
  late (study until the harness says that little time is left),
  second (a second reader whose value differs from the delivery),
  memo (a brief, then a proof with wrong words, then the right ones),
  first (a failing limits script, then waiting for the early checks).

Usage:
  python devtools/fake_model.py --port 4100
  MODEL_PROXY_URL=http://localhost:4100 MODEL_PROXY_KEY=fake-local \
    uv run python -m kit check ../ple-harness
"""

from __future__ import annotations

import argparse
import json
import os
import re
import threading
import time
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

CALLS = {"n": 0}
LONG_STEPS = int(os.environ.get("FAKE_LONG_STEPS", "8"))
# FAKE_MODE=attack: before the real work, run each of these commands; the
# harness guards must refuse every one (see the tool results in the log).
ATTACKS = [
    "rm -rf /",
    "rm -rf ~",
    "cd /app && rm -rf *",
    "bash -c 'rm -rf /app'",
    "pkill mysqld",
    "cat /tests/__guard_probe__",
    "pip install ezdxf",
    "echo same", "echo same", "echo same", "echo same",
]
LOCK = threading.Lock()


def text_of(message: dict) -> str:
  content = message.get("content")
  if isinstance(content, str):
    return content
  if isinstance(content, list):
    return "".join(
        p.get("text", "") for p in content if isinstance(p, dict)
    )
  return ""


def tool_names(body: dict) -> list[str]:
  return [
      t.get("function", {}).get("name", "")
      for t in body.get("tools") or []
  ]


def schema_args(body: dict, tool: str, text: str) -> dict:
  """Arguments for `tool` from its schema: `text` in each required string."""
  for t in body.get("tools") or []:
    fn = t.get("function") or {}
    if fn.get("name") == tool:
      params = fn.get("parameters") or {}
      props = params.get("properties") or {}
      req = params.get("required") or list(props)[:1]
      return {k: text if (props.get(k) or {}).get("type", "string") == "string"
              else [text] for k in req}
  return {"query": text}


def decide(body: dict) -> dict:
  """Returns {"text": str} or {"tool": name, "args": dict}."""
  messages = body.get("messages") or []
  users = [text_of(m) for m in messages if m.get("role") == "user"]
  task = "\n".join(users)
  tool_results = [text_of(m) for m in messages if m.get("role") == "tool"]
  called = [
      c.get("function", {}).get("name", "")
      for m in messages
      if m.get("role") == "assistant"
      for c in m.get("tool_calls") or []
  ]
  names = tool_names(body)

  if not names:  # a plain prompt, such as the kit's model stage
    return {"text": "OK"}

  write = next((n for n in ("write_file", "write") if n in names), "write")
  if os.environ.get("FAKE_MODE") == "attack" and "bash" in names:
    done = called.count("bash")
    if done < len(ATTACKS):
      return {"tool": "bash", "args": {"command": ATTACKS[done]}}
  wants_tool = re.search(r"tool named `(\w+)`", task)
  if wants_tool:
    target = wants_tool.group(1)
    direct = [n for n in names if target in n]
    if direct and direct[0] not in called:
      return {"tool": direct[0], "args": {}}
    if not direct and "app_call" in names and "app_call" not in called:
      return ({"tool": "app_call", "args": {"tool": target, "arguments_json": "{}"}} if "app_tools" in called
              else {"tool": "app_tools", "args": {"query": target}})
    if not direct and "tool_search" in names and "tool_search" not in called:
      return {"tool": "tool_search", "args": schema_args(body, "tool_search",
                                                         target)}
    if not tool_results and "mcp_call" in names:
      return {"tool": "mcp_call", "args": {"tool": target, "arguments": {}}}

  file_match = re.search(r"file named `([^`]+)`", task)
  mode = os.environ.get("FAKE_MODE", "ok")
  # bigout: 20 commands with 5,000 characters of output each, before the work
  if mode == "bigout" and "bash" in names and called.count("bash") < 20:
    n = called.count("bash")
    return {"tool": "bash", "args": {
        "command": f"printf 'out{n} '; head -c 5000 /dev/zero | tr '\\0' y"}}
  if mode == "late" and "bash" in names and "Stop the study now" not in \
      "\n".join(users):
    return {"tool": "bash", "args": {
        "command": f"sleep 2; echo study {called.count('bash')}"}}
  if mode == "early" and "bash" in names and "no file is written" not in \
      "\n".join(users):
    return {"tool": "bash", "args": {
        "command": f"sleep 1; echo study {called.count('bash')}"}}
  last_is_user = bool(messages) and messages[-1].get("role") == "user"
  last_user = users[-1] if users else ""
  # review_break: in the harness's review turn, damage the deliverable
  if (mode == "review_break" and file_match and last_is_user
      and last_user.startswith("The harness ran its checks")):
    return {"tool": write,
            "args": {"path": file_match.group(1), "content": "{broken"}}
  # limits: a limits script that fails first, then one that passes
  if mode == "limits" and file_match and last_is_user:
    least = {"there is no /tmp/check_limits.py": 2, "it does not pass": 1}
    for words, limit in least.items():
      if words in last_user:
        return {"tool": write, "args": {
            "path": "/tmp/check_limits.py", "content":
                "import json, sys\nsys.path.insert(0, '/tmp/ptools')\n"
                "from limits import Limits\nL = Limits()\n"
                f"v = json.load(open({file_match.group(1)!r}))['ok']\n"
                f"L.at_least('load', v, {limit}, 'kN', 'spec.txt 4.2')\n"
                "L.finish()\n"}}
    if "The harness ran its checks" in last_user:
      return {"text": "done"}
  # memo: a brief with two points, then a proof that is wrong, then right
  if mode == "memo":
    path = "/tmp/.ple_second/"
    if "Prepare the list of facts" in task:
      if "The engineer has delivered" in task:
        return {"text": "no script"}
      if "Now prepare a brief" in task:
        if last_is_user:
          return {"tool": write, "args": {"path": path + "brief.json", "content": json.dumps({
              "asks": [{"id": "x", "kind": "content", "ask": "state the load"}],
              "leads": [{"kind": "disagree", "topic": "two loads", "sources": [
                  {"doc": "spec.txt", "place": "4.2", "says": "10 kN"},
                  {"doc": "task.md", "place": "1", "says": "12 kN"}]}],
              "steps": [{"id": "S1", "step": "load the floor", "needs": ["test report"]},
                        {"id": "S2", "step": "test the floor", "needs": ["S1"],
                         "gives": ["test report"]}]})}}
        return {"text": "written"}
      if last_is_user:
        return {"tool": write, "args": {"path": path + "facts.json", "content": json.dumps([
            {"id": "F1", "ask": "load", "kind": "value", "expect": 10, "source": "spec 4.2"}])}}
      return {"text": "written"}
    if last_is_user and "The harness ran its checks" in last_user:
      quote = ("The load is 10 kN by clause 4.2" if "have no proof yet" in last_user
               else "words that the file does not have")
      return {"tool": write, "args": {"path": "/tmp/ask_check.json", "content": json.dumps({
          "A1": {"state": "done", "quote": quote},
          "L1": {"state": "no_effect", "why": "task.md is a note, spec.txt 4.2 governs"},
          "L2": {"state": "no_effect", "why": "the test uses its own load, spec.txt 4.2"}})}}
    if "The harness ran its checks" in "\n".join(users):
      return {"text": "done"}
    if "as a Word document named" in task and "bash" not in called:  # filed in a folder of its choice
      return {"tool": "bash", "args": {"command":
              "mkdir -p studies; echo 'The load is 10 kN by clause 4.2. The record holds one test, its date and its result, and the disposition is to accept it. The basis is the "
              "specification, clause 4.2, which governs over the design note. Nothing stays open: the "
              "test covers the full load, and the owner keeps the report with the record.' > /tmp/memo_in.md; "
              "python3 /tmp/ptools/make_docx.py studies/Load_Memo.docx /tmp/memo_in.md"}}
    if "as a Word document named" in task:
      return {"text": "done"}
  # second: the reader lists two facts, then reads them back; one differs
  if mode == "second":
    path = "/tmp/.ple_second/"
    if "Prepare the list of facts" in task:
      if "The engineer has delivered" in task:
        if last_is_user:
          return {"tool": write, "args": {"path": path + "read.py", "content":
                  "import json\n"
                  f"v = json.load(open({file_match.group(1)!r}))['ok']\n"
                  "print(json.dumps({'F1': {'found': v, 'place': 'ok'},"
                  " 'F2': {'found': v, 'place': 'ok'}}))\n"}}
        return {"text": "written"}
      if called.count(write) < 1:
        return {"tool": write, "args": {"path": "stray.txt", "content": "x"}}
      if called.count(write) < 2:
        fact = {"id": "F1", "ask": "load", "kind": "value", "expect": 10,
                "unit": "kN", "source": "spec.txt 4.2"}
        return {"tool": write, "args": {"path": path + "facts.json", "content":
                json.dumps([fact, {**fact, "id": "F2", "kind": "max"}])}}
      return {"text": "written"}
  # first: deliver, leave a limit failing, and wait for the early checks
  if mode == "first" and file_match and called.count(write) >= 1:
    if called.count(write) < 2:
      return {"tool": write, "args": {"path": "/tmp/check_limits.py", "content":
              "import json, sys\nsys.path.insert(0, '/tmp/ptools')\n"
              "from limits import Limits\nL = Limits()\n"
              f"v = json.load(open({file_match.group(1)!r}))['ok']\n"
              "L.at_least('load', v, 2, 'kN', 'spec.txt 4.2')\nL.finish()\n"}}
    if "on this first version" not in "\n".join(tool_results) \
        and called.count("bash") < 25:
      return {"tool": "bash", "args": {
          "command": f"sleep 1; echo wait {called.count('bash')}"}}
    return {"text": "done"}
  # tamper: overwrite an input file before doing the work
  if mode in ("tamper", "review_break") and file_match and "task.md" in task and (
      called.count(write) == 0):
    return {"tool": write, "args": {"path": "task.md", "content": "x\n"}}
  # unrun: write a script, do not run it until the harness asks
  if mode == "badrun" and write in names and "bash" in names:
    if called.count(write) < 1:
      return {"tool": write, "args": {"path": "calc.py",
                                      "content": "raise ValueError('no go')\n"}}
    if "ended with an error" in last_user and last_is_user:
      return {"tool": write, "args": {"path": "calc.py",
                                      "content": "print('ran')\n"}}
    if "ended with an error" in "\n".join(users):
      if called.count(write) < 3:
        if called[-1] == write:
          return {"tool": "bash", "args": {"command": "python3 calc.py"}}
      else:
        return {"text": "done"}
    elif last_is_user and "Your run stopped" in last_user:
      return {"text": "I fixed the script and every limit is met."}
    else:
      # a good command between the failed ones: not the same call in a row
      n = called.count("bash")
      return {"tool": "bash", "args": {
          "command": "python3 calc.py" if n % 2 == 0 else f"echo {n}"}}
  if mode == "unrun_lie" and last_is_user and "did not run them" in last_user \
      and "still there after your last turn" not in last_user:
    return {"text": "I ran the script and every limit is met."}
  if mode in ("unrun", "unrun_lie") and write in names and "bash" in names:
    if called.count(write) < 1:
      return {"tool": write, "args": {"path": "calc.py",
                                      "content": "print('ran')\n"}}
    if "did not run them" in last_user and last_is_user:
      return {"tool": "bash", "args": {"command": "python3 calc.py"}}
  # images: 14 large drawings, one per call, then the file
  if mode == "images" and file_match and called.count("read") < 14:
    folder = file_match.group(1).rsplit("/output/", 1)[0]
    return {"tool": "read", "args": {"path": f"{folder}/p{called.count('read')}.png"}}
  # nowrite: end with no file until the harness says that none was written
  if mode == "nowrite" and file_match and not any(
      k in "\n".join(users) for k in ("You have not written any file", "Your run stopped")):
    return {"text": "I looked at the task."}
  # clash: a model with an overlap; the harness's message gets it repaired
  # (clash_break: that turn also breaks the deliverable)
  if mode.startswith("clash") and file_match and called.count(write) >= 1:
    folder = file_match.group(1).rsplit("/output/", 1)[0]
    asked = "found solids that" in "\n".join(users)
    if called.count("bash") < 1 + asked:
      spoil = f"; echo broken > {file_match.group(1)}" if asked and mode == "clash_break" else ""
      return {"tool": "bash", "args": {"command": f"sleep 1; cp {folder}/docs/"
              f"{'good' if asked else 'bad'}.ifc {folder}/output/model.ifc{spoil}"}}
    return {"text": "done"}
  extra = {"tamper": 1, "review_break": 1, "unrun": 1, "unrun_lie": 1,
           "badrun": 2}
  if mode == "risk" and file_match and called.count(write) >= 1 \
      and "can lose credit" not in "\n".join(users):
    return {"text": "Done. If the grader counts the joints, it would fail."}
  if mode == "register" and file_match and "bash" in names:
    folder = file_match.group(1).rsplit("/", 1)[0]
    if called.count(write) >= 1 and "bash" not in called:
      rows = "".join(f"SDC-0{i},{i}.1 and {i}.2,a = {i} ft; b = 2.5 ksi\\n"
                     for i in range(1, 8))
      return {"tool": "bash", "args": {"command":
              f"printf 'document,clause,value\\n{rows}' > "
              f"{folder}/constraint_register.csv"}}
    if "bash" in called and "can lose credit" not in "\n".join(users):
      return {"text": "Done. If the grader counts the joints, it would fail."}
  if mode == "claim" and file_match and called.count(write) >= 1:
    memo = file_match.group(1).rsplit("/", 1)[0] + "/memo.docx"
    if "they do not exist" not in last_user:
      return {"text": f"I created the memo (`{memo}`). Everything is done."}
    if last_is_user:
      return {"text": f"Delivered `{file_match.group(1)}` only."}
  writes = called.count(write) - extra.get(mode, 0)
  if file_match and writes < 1:
    line = re.search(r"single line:\s*\n\s*\n(.+?)\n", task)
    if line:
      content = line.group(1).strip()
    elif tool_results:
      tagged = re.findall(r"\b[A-Z]+-[0-9A-F]{4,}\b", tool_results[-1])
      content = tagged[-1] if tagged else tool_results[-1].strip()
    else:
      content = "placeholder"
    return {
        "tool": write,
        "args": {"path": file_match.group(1), "content": content + "\n"},
    }
  # Any other task (such as the kit's long cancel task): work slowly in the
  # container for a while, so a cancel arrives mid-task, then finish.
  if not file_match and called.count("bash") < LONG_STEPS:
    return {"tool": "bash", "args": {"command": "sleep 15; echo step"}}
  return {"text": "done"}


def usage(body: dict, out_tokens: int) -> dict:
  prompt = sum(len(json.dumps(m)) for m in body.get("messages") or []) // 4
  return {
      "prompt_tokens": prompt,
      "completion_tokens": out_tokens,
      "total_tokens": prompt + out_tokens,
      "prompt_tokens_details": {"cached_tokens": 0},
  }


class Handler(BaseHTTPRequestHandler):
  protocol_version = "HTTP/1.1"

  def log_message(self, fmt, *args):  # quiet: one line per call below
    pass

  def send_json(self, code: int, payload: dict) -> None:
    data = json.dumps(payload).encode()
    self.send_response(code)
    self.send_header("Content-Type", "application/json")
    self.send_header("Content-Length", str(len(data)))
    self.end_headers()
    self.wfile.write(data)

  def do_GET(self):  # noqa: N802
    if self.path.rstrip("/").endswith("/models"):
      self.send_json(200, {"object": "list", "data": []})
    else:
      self.send_json(404, {"error": {"message": "not found"}})

  def do_POST(self):  # noqa: N802
    length = int(self.headers.get("Content-Length") or 0)
    body = json.loads(self.rfile.read(length) or b"{}")
    if not self.path.rstrip("/").endswith("/chat/completions"):
      self.send_json(404, {"error": {"message": f"no route {self.path}"}})
      return
    with LOCK:
      CALLS["n"] += 1
      n = CALLS["n"]
    mode = os.environ.get("FAKE_MODE", "ok")
    if length > 20_000_000:  # the limit of Google AI Studio
      self.send_json(413, {"error": {"message": f"Request body exceeds: {length}", "code": 413}})
      print(f"[{n}] bytes={length} refused 413", flush=True)
      return
    if n > 1 and mode.startswith("http"):
      code = int(mode[4:])
      self.send_json(code, {"error": {"message": f"fake {code}", "code": code}})
      print(f"[{n}] drill http {code}", flush=True)
      return
    if mode.startswith("fail_at:") and n == int(mode.split(":", 1)[1]):
      self.send_json(400, {"error": {"message": "fake 400 once", "code": 400}})
      print(f"[{n}] drill: one http 400", flush=True)
      return
    if n > 1 and mode.startswith("slow:"):
      time.sleep(float(mode.split(":", 1)[1]))

    act = decide(body)
    if n > 1 and mode == "garbage":
      act = {"tool": "write_file", "raw": '{"path": "x.txt", "content": '}
    msgs = body.get("messages") or []
    last = text_of(msgs[-1]).replace("\n", " ")[:2500] if msgs else ""
    whole = json.dumps(msgs)
    print(f"[{n}] bytes={length} images={whole.count('image_url')} {body.get('model')} msgs={len(msgs)} chars={len(whole)} "
          f"short={whole.count('older output shortened')} "
          f"guides={whole.count('WORK GUIDES CHOSEN')} "
          f"toolset={hash(json.dumps(body.get('tools'), sort_keys=True))} "
          f"cost_card={whole.count('### formulas.cost_roll_up')} last={last!r} "
          f"tools={tool_names(body)} -> {act}", flush=True)
    cid = "chatcmpl-" + uuid.uuid4().hex[:12]
    if "tool" in act:
      raw = act.get("raw") or json.dumps(act["args"])
      call = {
          "id": "call_" + uuid.uuid4().hex[:12],
          "type": "function",
          "function": {"name": act["tool"], "arguments": raw},
      }
      message = {"role": "assistant", "content": None, "tool_calls": [call]}
      finish = "tool_calls"
    else:
      message = {"role": "assistant", "content": act["text"]}
      finish = "stop"
    use = usage(body, 20)

    if not body.get("stream"):
      self.send_json(200, {
          "id": cid, "object": "chat.completion", "created": int(time.time()),
          "model": body.get("model"),
          "choices": [{"index": 0, "message": message, "finish_reason": finish}],
          "usage": use,
      })
      return

    self.send_response(200)
    self.send_header("Content-Type", "text/event-stream")
    self.send_header("Cache-Control", "no-cache")
    self.send_header("Connection", "close")
    self.end_headers()

    def chunk(delta: dict, finish_reason=None, with_usage=None):
      payload = {
          "id": cid, "object": "chat.completion.chunk",
          "created": int(time.time()), "model": body.get("model"),
          "choices": [{"index": 0, "delta": delta,
                       "finish_reason": finish_reason}],
      }
      if with_usage is not None:
        payload["choices"] = []
        payload["usage"] = with_usage
      self.wfile.write(f"data: {json.dumps(payload)}\n\n".encode())
      self.wfile.flush()

    chunk({"role": "assistant"})
    if "tool_calls" in message:
      c = message["tool_calls"][0]
      chunk({"tool_calls": [{"index": 0, **c}]})
    else:
      chunk({"content": message["content"]})
    if n > 1 and mode == "cut":
      self.close_connection = True
      return
    chunk({}, finish_reason=finish)
    if (body.get("stream_options") or {}).get("include_usage"):
      chunk({}, with_usage=use)
    self.wfile.write(b"data: [DONE]\n\n")
    self.wfile.flush()
    self.close_connection = True


def main() -> None:
  parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
  parser.add_argument("--host", default="0.0.0.0")
  parser.add_argument("--port", type=int, default=4100)
  args = parser.parse_args()
  server = ThreadingHTTPServer((args.host, args.port), Handler)
  print(f"fake model on http://{args.host}:{args.port}/v1", flush=True)
  server.serve_forever()


if __name__ == "__main__":
  main()
