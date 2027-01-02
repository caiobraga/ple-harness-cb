"""The order of steps: loops, and steps that wait for something that never comes.

  python3 /tmp/ptools/sequence.py steps.json

steps.json is a list: {"id": "S1", "step": "what is done", "needs": ["S2"],
"gives": ["what it makes available"], "source": "document and clause"}.
An item of `needs` is the id of a step, or words that another step `gives`.
A loop means that no step of it can be the first: a decision that depends on it
cannot be carried out as written. Standard library only.
"""
from __future__ import annotations

import json
import sys


def _key(text):
  return " ".join(str(text or "").casefold().split())


def _list(value):
  return [v for v in value if isinstance(v, (str, int))] if isinstance(value, list) else []


def read(rows):
  """Usable steps {id: {step, needs, source}} and the needs that no step meets."""
  steps, gives = {}, {}
  for row in rows if isinstance(rows, list) else []:
    if not isinstance(row, dict) or not _key(row.get("id")) or not _key(row.get("step")):
      continue
    i = str(row["id"]).strip()
    if i in steps:
      continue
    steps[i] = {"step": " ".join(str(row["step"]).split())[:240], "needs": [],
                "source": " ".join(str(row.get("source") or "").split())[:240],
                "raw": _list(row.get("needs"))}
    for g in _list(row.get("gives")):
      gives.setdefault(_key(g), []).append(i)
  ids, unmet = {_key(i): i for i in steps}, []
  for i, s in steps.items():
    for need in s.pop("raw"):
      k = _key(need)
      if not k:
        continue
      if k in ids:
        s["needs"].append(((ids[k],), str(need)))
      elif k in gives:  # one of the steps that give it is enough
        s["needs"].append((tuple(gives[k]), str(need)))
      else:
        unmet.append((i, " ".join(str(need).split())[:200]))
  return steps, unmet


def order(steps):
  """(ids that can be done, in order; ids that can never start)."""
  done, out, left = set(), [], list(steps)
  while True:
    ready = [i for i in left if all(any(a in done for a in any_of)
                                    for any_of, _ in steps[i]["needs"])]
    if not ready:
      return out, left
    out += ready
    done.update(ready)
    left = [i for i in left if i not in done]


def loops(steps):
  """One loop for each group of steps that wait for each other."""
  stuck, found, used = order(steps)[1], [], set()
  held = set(stuck)
  for first in stuck:
    path, at = [], first
    while at not in path:
      path.append(at)
      blocked = [any_of for any_of, _ in steps[at]["needs"] if set(any_of) <= held]
      at = blocked[0][0]
    ring = path[path.index(at):]
    if not used & set(ring):
      used |= set(ring)
      found.append(ring)
  return found


def report(rows):
  """Lines on loops and on needs with no step; [] when the order holds."""
  steps, unmet = read(rows)
  out = []
  for ring in loops(steps):
    chain = " -> ".join(f"{i} ({steps[i]['step']})" for i in [*ring, ring[0]])
    out.append(f"LOOP: each step needs the next one first: {chain}")
  out += [f"NO STEP GIVES: {i} ({steps[i]['step']}) needs: {need}" for i, need in unmet]
  return out


def main():
  try:
    with open(sys.argv[1], encoding="utf-8") as f:
      rows = json.load(f)
  except (IndexError, OSError, ValueError) as exc:
    print(f"not read: {exc}")
    return 2
  lines = report(rows)
  steps, _ = read(rows)
  print("\n".join(lines) or "The order holds.")
  print("Possible order:", ", ".join(order(steps)[0]) or "none")
  return 1 if lines else 0


if __name__ == "__main__":
  sys.exit(main())
