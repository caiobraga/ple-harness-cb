#!/usr/bin/env python3
"""Work guides: the method, the tools and the usual errors of one kind of work.

  python3 guides.py                  the guides, one line each
  python3 guides.py NAME [NAME...]   a guide in full
  python3 guides.py select           the guides for the current task, with scores

The harness gives a task up to three guides, and each guide brings its tools
(catalog.py). The choice uses the kind of work that the task text asks for: its
verbs, objects and file types. It never uses the name of a task, a project or a
file, and a guide holds no value or answer. With no guide, the general method of
the harness stays. A guide that was not chosen can be opened by its name.
"""
from __future__ import annotations

import os
import re
import sys

TASK = "/tmp/.ple_task.md"
OFF = "/tmp/.ple_no_guides"   # the harness writes it for a run without guides
MOST = 3
ENOUGH = 4       # points for the first guide
LEAD = 3500      # characters: the kind of work is told at the start; a strong phrase
                 # that comes only later counts as a weak one
SHARE = 0.5      # a further guide has this share of the points of the first,
                 # and two different strong phrases or a file type


def guide(name, title, strong, weak, tools, steps, checks, errors, files=""):
  """strong and weak: regexes, 3 points and 1 point for each different phrase;
  files: extensions that the task asks for, 3 points."""
  return dict(name=name, title=title, strong=re.compile(strong, re.I),
              weak=re.compile(weak, re.I), tools=tools.split(), files=files.split(),
              steps=steps, checks=checks, errors=errors)


GUIDES = [
    guide(
        "route", "Routes and site layout",
        r"\b(?:rout(?:e|es|ing)\b|alignments?|site (?:plan|layout|engineer)|duct ?banks?|trench\w*|"
        r"directional (?:bore|drill)\w*|right[- ]of[- ]way|setbacks?|conveyance|parcel)\b",
        r"\b(?:crossings?|clearances?|separation|corridors?|manholes?|obstacles?|entry|"
        r"polylines?|coordinates|bends?|shortest|keep[- ]?out)\b",
        "site_check.py engineering.route rules.py engineering.compare_designs limits.Limits "
        "engineering.conduit_margins formulas.trench formulas.duct_bank",
        ["List the zones of the plan that change a rule: pavement, buildings, utilities, water, "
         "protected areas. Write the rule of each zone: method, cover, distance, angle.",
         "Draw the route in coordinates. Cut it into a new segment at each zone edge, so that each "
         "segment has one method and one cover.",
         "Put structures and bends where the rules on spacing, distance from paving and pull length "
         "all hold. Move the route before you ask for an exception.",
         "Compare several routes by script with the cost or length that the task ranks."],
        ["site_check.py on every segment and structure, each line compared with its clause",
         "start and end are the terminals of the plan, and the segments join with no gap",
         "the entry to a building or a wall has the angle and the side that the rules give",
         "the lengths in every table are those of the delivered coordinates"],
        ["one cover or method for a route that passes through several zones",
         "a structure in or beside pavement", "a route along a wall or through a building",
         "a crossing that no table lists"]),
    guide(
        "drawings", "Drawing sets, markups and revisions",
        r"\b(?:marked[- ]up|mark-?ups? (?:on|log|up)|(?:drawing|reviewers?'?) mark-?ups?|revision (?:block|marks?|cloud|package|history)|"
        r"re-?issue\w*|sheet index|title blocks?|drawing (?:set|package|index)|"
        r"re-?submittal|sheet revision|sheet set|redlines?|addend(?:um|a))\b",
        r"\b(?:mark-?ups?|sheets?|callouts?|revisions?|supersed\w+|transmittal|disposition|incorporat\w+|"
        r"non-?concur\w*|design review|review comments?|bubbles?|plan set)\b",
        "drawing_set.py rules.py cross_tables.py formulas.add_days formulas.days_between "
        "engineering.reconcile sheets.fill_template",
        ["Identify the current issue of each package. Work on one package and one issue at a time.",
         "List every markup with drawing_set.py. Compare it one by one with the log, the roster, the "
         "dates and the sheet that is current. Write the ground of each one that cannot direct a change.",
         "For each accepted change, find every sheet that refers to the changed view, also through "
         "other sheets. The sheets that name a new sheet, and the index, change too.",
         "Read in the standard, not from habit: revision marks, numbers of added sheets, order of the "
         "index, layers, seals, date format.",
         "Compute the plan of files, dates and costs for each package from the final list of sheets."],
        ["each markup has one row, valid or not, with its reason",
         "the sheet list is the same in the index, the revision log, the issue plan and the register",
         "each package has its own review window, durations, delay and cost",
         "counts and costs come from the delivered tables, not from an earlier list"],
        ["a markup by an author outside the roster or the field, with no date, or on an old print, "
         "taken as valid", "a sheet that refers to a changed sheet left out",
         "the number of an added sheet taken by habit",
         "one duration used for two packages with different issue states"]),
    guide(
        "cost", "Take-off, estimate and cost",
        r"\b(?:take-?offs?|bill of (?:materials|quantities)|estimat(?:e|es|or|ing)\b|"
        r"unit[- ]prices?|priced|price schedule|life[- ]cycle cost|present (?:value|worth)|"
        r"cost (?:estimate|roll-?up|breakdown|analysis))\b",
        r"\b(?:quantit(?:y|ies)|costs?|labou?r|markups? on|overhead and profit|contingency|"
        r"escalation|bond|subtotals?|crew|rates?|surety|usd|lowest|cheapest)\b",
        "formulas.cost_roll_up engineering.reconcile check_names.py cross_tables.py rules.py "
        "formulas.duct_bank formulas.trench formulas.rebar formulas.polygon formulas.grid_volume "
        "formulas.annual_present_value engineering.compare_designs",
        ["Read the measurement rules first: what each quantity includes, net or gross, waste, "
         "rounding, unit. Write them beside the item codes.",
         "Compute each quantity from the delivered geometry or from the count on the sheets, item by "
         "item, with the source sheet. Count each symbol type in two ways.",
         "Take each price and rate from the governing schedule: right code, size, region and date.",
         "Roll up in the order of the document. Each markup has its own base."],
        ["one complete item computed again by hand rules: quantity, labor hours, labor, material, "
         "equipment, markups",
         "each quantity against a rough size: weight for each foot, volume for each foot, hours for "
         "each unit", "every item of the plans is priced, and nothing is priced twice",
         "totals add up and the alternatives use the same rules"],
        ["a quantity in the unit of another item", "all bars or ties counted for each duct or face",
         "a markup on a base that already has it", "a rate from a superseded schedule or another region",
         "an error in one quantity that goes into hours, labor and total"]),
    guide(
        "design", "Sizing and choice of a design",
        r"\b(?:siz(?:e|ing) (?:the|each|every|of|for)|design (?:the|a|of) (?:roof|deck|shoring|system|"
        r"foundation|frame|cable|pipe|slab)|capacit(?:y|ies)|diaphragms?|shear walls?|ampacity|"
        r"load combinations?|wire schedule|foundations?|structural engineer|governing (?:case|load))\b",
        r"\b(?:minimi[sz]\w*|hard constraints?|factored|demand|utili[sz]ation|deflection|stress(?:es)?|"
        r"voltage drop|selection|select|optimi[sz]\w*|catalog\w*|loads?|strength|margin)\b",
        "limits.Limits engineering.compare_designs formulas.combinations formulas.beam "
        "formulas.section engineering.PlaneModel formulas.voltage_drop formulas.fault_current "
        "formulas.pipe_loss formulas.convert",
        ["Write the design basis: codes and their edition, loads, materials, factors, each with its "
         "clause. Then list every limit state and every case.",
         "Build one script that computes all demands and capacities for one candidate.",
         "Check the script against a case with a known result: an example of the standard, a table "
         "value, or equilibrium.",
         "Compare every allowed candidate for each item. Keep the best one that passes all limits, "
         "with some margin."],
        ["sum of the reactions or flows equals what goes in",
         "each limit state is a line of check_limits.py, also the ones that are met with ease",
         "the schedule, the drawing and the calculation give the same choice"],
        ["service values compared with strength values", "a factor applied twice or left out",
         "one size for all zones when the task ranks cost", "the table column of another condition"]),
    guide(
        "review", "Verification, memo and answer on a record",
        r"\b(?:memo(?:randum)?|letter|verif(?:y|ication)|disposition|determination|peer[- ]review|"
        r"reply|written response|sign(?:ed|ature)?|validat\w+|on the record)\b",
        r"\b(?:whether (?:we|it|the|a|any)|check(?:ed)? against|basis|record|findings?|stands?|correspondence|checklist|register|procedure|issue the|"
        r"dated|hold|acceptance|standards/)\b",
        "rules.py word_docs.check_doc make_docx.py formulas.days_between formulas.convert "
        "formulas.add_days word_docs.replace_text",
        ["Write the questions of the task, one by one, and who reads the answer.",
         "Read every document of the record that bears on them: letters, logs, data sheets and "
         "drawings. Note its revision, its date and what it states.",
         "Put the same fact from each document side by side: value, unit, date, name, revision. Each "
         "difference is a finding, or needs a rule that resolves it.",
         "Compute the controlling figures again from the source data.",
         "Decide. Give the answer first, then the basis, then what is open: who does what, by when."],
        ["each question of the task has a direct answer in the text",
         "each finding gives the document, the place, both values and the consequence",
         "names, dates, item numbers and the form's sections are exact",
         "each open item has an owner, an action and a condition to close it"],
        ["a summary value trusted when the source data differ",
         "a call left open when the record supports one", "a condition found but not in the letter",
         "a claim that the record does not support"], files="docx"),
    guide(
        "schedule", "Phases, sequence and dates",
        r"\b(?:phas(?:es?|ed|ing)|construction sequence|sequenc\w+|critical path|4D|"
        r"method statement|MOP|look-?ahead|pour(?:s| sequence| cycle)?|reshor\w+|"
        r"schedul(?:e|ing) (?:the|of) (?:work|crews?|tests?)|turnover)\b",
        r"\b(?:duration|days|crews?|milestones?|predecessors?|calendar|deadline|curing|cure|"
        r"strik(?:e|ing)|crane|shift|hold points?|step)\b",
        "formulas.critical_path engineering.calendar formulas.add_days formulas.days_between "
        "limits.Limits cross_tables.py",
        ["List the tasks with duration, crew, equipment and what must be done before, each from a "
         "document.",
         "Read how the contract counts: calendar or working days, holidays, whether the first day "
         "counts, whether the finish day is free.",
         "Compute the dates by script. Then compute the demand on each shared resource for each day.",
         "For each phase, check every limit with only what exists on that day."],
        ["each start is after every predecessor and its waiting time",
         "each phase works alone: access, support, power, protection",
         "no resource is above its cap on any day",
         "the dates in the text, the tables and the model are the same"],
        ["a waiting time (cure, lead time, review) left out", "a finish day counted twice",
         "a limit checked only for the final state", "a cost of delay for the wrong number of days"]),
    guide(
        "model", "3D model and coordination",
        r"\b(?:IFC4?|BIM|3D model|clash(?:es|[- ]free)?|coordinated model)\b",
        r"\b(?:plenum|ceiling|solids?|elevations?|clearance|trays?|ductwork|pipes?|"
        r"grid|sheets?|axis|extru\w+)\b",
        "ifc_model.Model clash.py engineering.network3d engineering.reconcile limits.Limits",
        ["Read all sizes and positions into one table: name, center, size, bottom and top level. Check "
         "it with the dimensions that close a string.",
         "Resolve each place where two sheets differ, and write how.",
         "Set a level for each service first. Then route with the clearance and the size of the "
         "service, not only its axis.",
         "Write the model by script with real solids, names, types, properties and systems."],
        ["clash.py reports 0 overlaps and one piece for each network",
         "the number of each element type equals the schedule",
         "every terminal is reached, and the required clearances hold in 3D"],
        ["unit of the file different from the numbers", "the axis is clear but the solid is not",
         "a tee or a bend that overlaps its own segments", "names or types unlike the schedule"],
        files="ifc"),
]
BY_NAME = {g["name"]: g for g in GUIDES}


def clean(task: str) -> str:
  """The task without paths and code: a folder name is not a kind of work."""
  task = re.sub(r"\S*/\S*/\S*", " ", task)
  task = re.sub(r"\b\w+(?:__?\w+){2,}\b", " ", task)
  return re.sub(r"\s+", " ", task)


def scores(task: str) -> list[tuple[int, dict, list[str]]]:
  asked = {e.lower() for e in re.findall(r"\.([A-Za-z]{2,5})\b", task)}
  asked |= {"docx"} if re.search(r"\bword (?:document|letter|memo)\b", task, re.I) else set()
  asked |= {"ifc"} if re.search(r"\bIFC4?\b", task) else set()
  text, out = clean(task), []
  for g in GUIDES:
    every = {m.lower() for m in g["strong"].findall(text)}
    strong = {m.lower() for m in g["strong"].findall(text[:LEAD])}
    weak = {m.lower() for m in g["weak"].findall(text)}
    ext = set(g["files"]) & asked
    # what is said once can be in passing; what is said often is the work
    often = min(3, len(g["strong"].findall(text)) // 4)
    points = 3 * min(4, len(strong)) + min(4, len(weak) + len(every - strong)) + 3 * bool(ext) + often
    if not strong and not ext:
      points = 0
    out.append((points, g, sorted(strong) + sorted(ext)))
  return sorted(out, key=lambda x: -x[0])


def select(task: str) -> list[tuple[dict, list[str]]]:
  """The guides for a task, the strongest first; [] keeps the general method."""
  if os.path.exists(OFF):
    return []
  ranked = scores(task)
  first = ranked[0][0]
  return [(g, why) for n, (p, g, why) in enumerate(ranked[:MOST])
          if p >= ENOUGH and (not n or p >= SHARE * first and len(why) > 1)]


def text(g: dict) -> str:
  lines = [f"## {g['title']}", "Method:"]
  lines += [f"{n}. {s}" for n, s in enumerate(g["steps"], 1)]
  lines += ["Before you deliver, check: " + "; ".join(g["checks"]) + ".",
            "Usual errors: " + "; ".join(g["errors"]) + "."]
  return "\n".join(lines)


def reminder(task: str) -> str:
  """The checks of the chosen guides, for a review turn."""
  return "\n".join(f"- {c}" for g, _ in select(task) for c in g["checks"])


def briefing(task: str) -> str:
  chosen = select(task)
  if not chosen:
    return ""
  rest = [g["name"] for g in GUIDES if g not in [c for c, _ in chosen]]
  return ("WORK GUIDES CHOSEN FOR THIS TASK. The task and its documents come first: where a guide "
          "differs from them, follow them.\n\n" + "\n\n".join(text(g) for g, _ in chosen)
          + "\n\nOther guides: " + ", ".join(rest)
          + " (`python3 /tmp/ptools/guides.py NAME` prints one with its tools).")


if __name__ == "__main__":
  a = sys.argv[1:]
  if not a:
    print("\n".join(f"{g['name']}: {g['title']}" for g in GUIDES))
  elif a[0] in ("-h", "--help"):
    print(__doc__)
  elif a[0] in ("select", "reminder"):
    try:
      with open(TASK) as f:
        words = f.read()
    except OSError:
      words = ""
    print(reminder(words) if a[0] == "reminder" else "\n".join(
        f"{p} {g['name']}{' *' if g in [c for c, _ in select(words)] else ''}: {', '.join(why[:6])}"
        for p, g, why in scores(words)))
  else:
    for name in a:
      hit = BY_NAME.get(name)
      print(text(hit) + "\nTools: " + ", ".join(hit["tools"]) if hit
            else f"no guide {name!r}: {', '.join(BY_NAME)}")
