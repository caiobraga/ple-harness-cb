"""The memo mode: work whose result is a decision on a record, told in a document.

It adds three things to such a task. Before the work, the second reader (second.py)
lists what the task asks for and where the documents of the record disagree. The
author gets both with the rules for a memo. Before the end, the author proves each
point with the words of the delivered file, and a script looks for those words.

The mode starts when the work guides choose the kind "review" and no design, route
or model guide (guides.py). It reads no task name and holds no value or answer.

The reader also lists the steps that the work needs, with what each one waits for.
A script (ptools/sequence.py) looks for a loop and for a need that no step meets.

PT_MEMO=0 turns the mode off. PT_MEMO_LEADS=0, PT_MEMO_CHECK=0 and PT_MEMO_ORDER=0
turn off its parts.
"""

from __future__ import annotations

import json
from typing import Any

from guards import READER_FOLDER as FOLDER
from ptools import sequence

BRIEF = f"{FOLDER}/brief.json"
ASKS, ANSWERS = "/tmp/.ple_asks.json", "/tmp/ask_check.json"
ASK_KINDS = ("file", "content", "action", "message")
LEAD_KINDS = ("superseded", "disagree", "duty", "premise", "missing")
MOST_ASKS, MOST_LEADS, MOST_ORDER, MOST_STEPS = 30, 14, 4, 40
CALLS = 25
MIN_SEC = 1500  # least time left for the turn
OTHER_WORK = {"design", "route", "model"}


def fits(kinds: list[str]) -> bool:
  """True when the chosen guides say that the result is a decision on a record."""
  return "review" in kinds and not OTHER_WORK & set(kinds)


RULES = """

---
THIS TASK ENDS IN A DECISION ON A RECORD. Rules for the document:
- Answer each question of the task one way or the other, as the record stands on the date that \
the task gives. If the record decides it, do not give the question back to the reader. Use an \
outcome with conditions only if the governing procedure has that outcome.
- If a needed fact is not in the record, say which one, who holds it and what it changes. Never \
fill it with an assumed value. Decide the rest.
- If the request itself has a wrong premise, value or name, say so at the start, with the source.
- Where two documents disagree, name both, give both values, say which one governs and why, and \
what changes in the result.
- Do not decide what the task or the record leaves to another person. Say whose decision it is.
- Show each controlling calculation: inputs with their source, the equation, the result, the \
limit and the margin, so that a reader can repeat it.
- State only what a document or a calculation supports. Say which statements are your judgment.
- Put the decision and its numbers in the first paragraph, then the basis, then the open items: \
who, what, by when. Use a table when several items get the same questions.
- Each open item needs an owner and the evidence that closes it.
- In the apps, the record must say the same as the document: outcome, numbers, dates. Read each \
item again after you change it. Do the last step (close, send) after the document is final.
- Your last message is read too. Give the decision, its main numbers, what is open, the file and \
the actions that you did."""


STEPS = (
    "steps: only if the decision lets work start, continue or finish in an order (a permit, a "
    "test, a start-up, a shutdown, a transfer, an acceptance). Else give []. List each step that "
    "the record or the request names, at most 25, also the steps of other parties, and what must "
    "be true before it. Write what the documents say, step by step. Do not correct an order that "
    "looks impossible: a script compares the steps.\n"
    '{"id": "S1", "step": "who does what", "needs": ["S4", "a state or a thing"], "gives": '
    '["the state or thing that it makes available"], "source": "document and clause"}\n'
    "Name a state with the same words in needs and in gives. Think of what each step uses: "
    "power, communication, access, water, a signature, a result. Put in needs only what is not "
    "available today. If something else can supply it, add that as a step that gives it.")


def brief_prompt(order: bool = True) -> str:
  """The reader's turn on the requests and the conflicts, before any work exists."""
  return "\n\n".join([
      "Your list of facts is closed. Now prepare a brief for the engineer, who will see it. "
      f"Write it to {BRIEF}. Do not do the task and do not give its answer.",
      'It is one JSON object: {"asks": [...], "leads": [...]' + (
          ', "steps": [...]}.' if order else "}."),
      "asks: every separate thing that the task text above asks for, 5 to 30 items, in its order. "
      "Read the task sentence by sentence. A sentence with three requests gives three items. "
      "Include restrictions (what must stay as it is, what is not the engineer's to decide).\n"
      '{"id": "A1", "kind": "file | content | action | message", "ask": "one request, with its '
      'names, dates and numbers"}\n'
      "file: a file, its name, folder and format. content: what the document must say. action: a "
      "change in an app. message: what the final answer must say.",
      "leads: what in the record can make a careful answer wrong, at most 14 items, the most "
      "important first. Look through all the documents that bear on the task, and through the "
      "apps, for:\n"
      "- superseded: a document, value or decision that a later one replaces;\n"
      "- disagree: the same quantity, name, date or status with two values;\n"
      "- duty: a step, notice, form, signature or limit that a governing document makes "
      "obligatory for this work, and that the task text does not mention;\n"
      "- premise: something that the request takes for granted and the record does not support;\n"
      "- missing: evidence that the decision needs and the record does not have.\n"
      '{"id": "L1", "kind": "superseded | disagree | duty | premise | missing", "topic": "...", '
      '"sources": [{"doc": "file or app item", "place": "page, sheet or clause", "says": "its '
      'exact words or value"}], "matters": "which part of the work it changes"}\n'
      "Open every source that you name. superseded and disagree need two sources. Leave out a "
      "lead that you did not confirm, and small differences that change nothing.",
      *([STEPS] if order else []),
      f"Use at most {CALLS} tool calls. In the apps you can only read. Answer with one line when "
      "the file is written."])


WRITE_NOW = (f"Stop reading. Write {BRIEF} now as one valid JSON object with asks and leads, with "
             "what you confirmed, then answer with one line.")


def _text(value: Any, most: int = 400) -> str:
  return " ".join(str(value or "").split())[:most]


def load(text: str) -> tuple[list[dict[str, str]], list[dict[str, Any]]]:
  """The usable asks and leads of brief.json, numbered again by the harness."""
  try:
    data = json.loads(text)
  except (TypeError, ValueError):
    return [], []
  if not isinstance(data, dict):
    return [], []

  def rows(name: str) -> list[dict[str, Any]]:
    value = data.get(name)
    return [r for r in value if isinstance(r, dict)] if isinstance(value, list) else []

  asks, seen = [], set()
  for row in rows("asks"):
    ask, kind = _text(row.get("ask")), _text(row.get("kind")).lower()
    if not ask or ask.casefold() in seen:
      continue
    seen.add(ask.casefold())
    asks.append({"id": f"A{len(asks) + 1}", "ask": ask,
                 "kind": kind if kind in ASK_KINDS else "content"})
  leads = []
  for row in rows("leads"):
    kind, topic = _text(row.get("kind")).lower(), _text(row.get("topic"))
    given = row.get("sources") if isinstance(row.get("sources"), list) else []
    sources = [{k: _text(s.get(k), 300) for k in ("doc", "place", "says")}
               for s in given if isinstance(s, dict) and s.get("doc") and s.get("says")]
    least = {"superseded": 2, "disagree": 2, "missing": 0}.get(kind, 1)
    if kind in LEAD_KINDS and topic and len(sources) >= least:
      leads.append({"id": f"L{len(leads) + 1}", "kind": kind, "topic": topic,
                    "sources": sources[:5], "matters": _text(row.get("matters"))})
  return asks[:MOST_ASKS], leads[:MOST_LEADS]


def order_leads(text: str, first: int = 1) -> list[dict[str, Any]]:
  """Leads from the steps of brief.json: a loop, then a need that no step meets."""
  try:
    data = json.loads(text)
  except (TypeError, ValueError):
    return []
  rows = data.get("steps") if isinstance(data, dict) else None
  if not isinstance(rows, list):
    return []
  rows = rows[:MOST_STEPS]
  steps, _ = sequence.read(rows)
  out = []
  for line in sequence.report(rows)[:MOST_ORDER]:
    names = [i for i in steps if f"{i} ({steps[i]['step']})" in line]
    out.append({
        "id": f"L{first + len(out)}", "kind": "order", "topic": _text(line, 900),
        "sources": [{"doc": steps[i]["source"] or "no source given", "place": "",
                     "says": steps[i]["step"]} for i in names][:5],
        "matters": ("if the documents confirm it, this order cannot be carried out as written: "
                    "say what breaks the loop, who decides it, and what stays on hold"
                    if line.startswith("LOOP") else
                    "if nothing supplies it, the step cannot start: say who supplies it and when")})
  return out


def _lead(row: dict[str, Any]) -> str:
  out = [f"- {row['id']} ({row['kind']}) {row['topic']}"]
  out += [f"    {s['doc']}{', ' + s['place'] if s['place'] else ''}: {s['says']}"
          for s in row["sources"]]
  if row["matters"]:
    out.append(f"    it can change: {row['matters']}")
  return "\n".join(out)


def note(asks: list[dict[str, str]], leads: list[dict[str, Any]]) -> str:
  """The part of the author's first message."""
  parts = [RULES]
  if asks:
    parts.append("WHAT THE TASK ASKS FOR, as another reader listed it. The task text governs: add "
                 "what the list does not have. You will show each point before the end.\n"
                 + "\n".join(f"- {a['id']} ({a['kind']}) {a['ask']}" for a in asks))
  if leads:
    parts.append("LEADS IN THE RECORD. Another reader found these before you started. They can be "
                 "wrong or not complete. Open the sources of each one and decide yourself. Tell "
                 "the reader of the document about those that change the decision, a number or a "
                 "next step. Look for others.\n" + "\n".join(_lead(r) for r in leads))
  return "\n\n".join(parts)


def check_prompt(asks: list[dict[str, str]], leads: list[dict[str, Any]]) -> str:
  """The author's proof of each point, asked for in the review turn."""
  if not asks and not leads:
    return ""
  points = [f"- {a['id']} ({a['kind']}) {a['ask']}" for a in asks]
  points += [f"- {r['id']} ({r['kind']}) {r['topic']}" for r in leads]
  return (
      "Read the delivered document again from its file, as the person who gets it. Then prove "
      f"each point below in {ANSWERS}, a JSON object:\n"
      '{"A1": {"state": "done", "quote": "8 to 40 words copied from the delivered file"}, '
      '"A2": {"state": "done", "where": "the app item that you read again"}, '
      '"L1": {"state": "no_effect", "why": "the reason, with the source"}}\n'
      "- For content and for a lead that matters: done, with the exact words of the file that "
      "answer the whole point. If no sentence does, complete the document first.\n"
      "- For a file, an action or the message: done, with where.\n"
      "- no_effect: a lead that is wrong or changes nothing, with the reason.\n"
      "- open: only what you cannot do, with why.\n"
      "Do not add a sentence only to have a quote: the document must read well for its reader. "
      f"The harness looks for each quote in the files. `python3 /tmp/ptools/ask_check.py {ANSWERS} "
      "FILE` shows what it does not find. The points:\n" + "\n".join(points))


def open_note(rows: list[str]) -> str:
  """The points that still have no proof."""
  if not rows:
    return ""
  return ("These points of the task have no proof yet:\n" + "\n".join(rows)
          + f"\nFor each one, complete the work if it is not done. Then correct {ANSWERS}. A quote "
            "is copied from the delivered file, word for word.")
