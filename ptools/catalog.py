#!/usr/bin/env python3
"""The catalogue of the tools in /tmp/ptools, and the choice for one task.

  python3 catalog.py                 every tool, by group, in one line each
  python3 catalog.py NAME [NAME...]  the full card: when, example, signature
  python3 catalog.py find "words"    the cards that fit some words
  python3 catalog.py select          the tools for the current task (the harness
                                     runs it before the start)

The choice starts from the work guides of the task (guides.py): each one brings
its tools. The file types that the task asks for and the vocabulary of the task
text add others. A tool that belongs only to guides that were not chosen needs
the words of the task itself, not only those of a document. It never uses the name of a task. A tool that is
not chosen stays available.
"""
from __future__ import annotations

import importlib
import importlib.util
import inspect
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import guides  # noqa: E402

TASK, INDEX = "/tmp/.ple_task.md", "/tmp/doc_index"
MOST = 15
CORE = 5   # the first tools of a guide get a full card; the others one line
FROM_DOCUMENTS = 3


def tool(name, group, what, when, example, avoid="", needs="", files="", words="",
         always=False):
  """files: extensions that the task asks for; words: a regex of vocabulary."""
  return dict(name=name, group=group, what=what, when=when, example=example.strip("\n"),
              avoid=avoid, needs=needs.split(), files=files.split(),
              words=re.compile(words, re.I) if words else None, always=always)


TOOLS = [
    # ---- documents
    tool("doc_index.py", "read", "Search and print the project's documents as text.",
         "Find a clause, a value or a drawing note; print a PDF, DOCX, XLSX, DXF or "
         "e-mail by page; see which revision is older.",
         'python3 /tmp/ptools/doc_index.py search "not exceed|minimum" -C 1\n'
         "python3 /tmp/ptools/doc_index.py show Criteria_Rev2.pdf --pages 3-4",
         "Read the whole governing document once and do not print it again.", always=True),
    tool("sheets.read_rows", "read", "Read a table of a workbook as dicts, by its header.",
         "Load a schedule, a price list or a template without looking for the header row.",
         "import sheets\n"
         "sheets.write_book('/tmp/ex_in.xlsx', {'Rates': [['item', 'usd'], ['deck', 4.42]]})\n"
         "rates = {r['item']: r['usd'] for r in sheets.read_rows('/tmp/ex_in.xlsx', 'Rates')}",
         needs="openpyxl", files="xlsx csv", words=r"\bschedule\b|workbook|spreadsheet|\.xlsx"),
    # ---- write
    tool("sheets.write_book", "write",
         "Write a formatted workbook from rows: header band, widths, borders, number "
         "formats, frozen header, filter, print setup. It checks the file after.",
         "Any .xlsx that you make: schedules, calculations, registers, bills of materials.",
         "import sheets\nprint(sheets.write_book('/tmp/ex_out.xlsx', {\n"
         "    'Zones': [['zone_id', 'area_sf'], ['Z1', 120.5], ['Z2', 88.0]],\n"
         "    'BOM': [{'item': 'deck area', 'quantity': 208.5, 'unit': 'sf'}]}))",
         "Give the sheet names and headers exactly as the task writes them. A formula has "
         "no stored result until LibreOffice opens the file: write numbers where a script "
         "reads them.", needs="openpyxl", files="xlsx"),
    tool("sheets.fill_template", "write",
         "Fill a template workbook by sheet and column name, and keep its style.",
         "The project gives a blank template (.xlsx) for a deliverable.",
         "import sheets\n"
         "sheets.write_book('/tmp/ex_t.xlsx', {'Register': [['document', 'value'], ['x', 'y']]})\n"
         "print(sheets.fill_template('/tmp/ex_t.xlsx', '/tmp/ex_f.xlsx',\n"
         "    {'Register': [{'document': 'DC-02', 'value': '45 kW'}]}))",
         "An unknown sheet or column is an error: it does not add columns.",
         needs="openpyxl", files="xlsx", words=r"templates?/|\btemplate\b"),
    tool("sheets.check_book", "write",
         "Find what a script cannot read in a workbook: error values, formulas with no "
         "result, numbers as text, missing template columns.",
         "After you write or change any .xlsx.",
         "import sheets\nsheets.write_book('/tmp/ex_c.xlsx', {'A': [['n'], [1]]})\n"
         "print(sheets.check_book('/tmp/ex_c.xlsx') or 'OK')",
         needs="openpyxl", files="xlsx"),
    tool("make_docx.py", "write",
         "Make a Word document from Markdown: headings, shaded full-width tables, bullets, "
         "bold, italic, page numbers.",
         "A memo, a report, a letter or a specification that you write from nothing.",
         "python3 /tmp/ptools/make_docx.py output/memo.docx /tmp/memo.md",
         "Put numbers that belong together in a table. Start with the answer. Do not use it "
         "to change a document that exists: it loses the format.", files="docx"),
    tool("word_docs.replace_text", "write",
         "Change text in an existing .docx and keep the format, also in tables and headers.",
         "Correct a specification, a letter or a form that the project gives.",
         "import docx, word_docs\nd = docx.Document(); d.add_paragraph('Rating: 40 kW'); "
         "d.save('/tmp/ex.docx')\n"
         "print(word_docs.replace_text('/tmp/ex.docx', '/tmp/ex2.docx', {'40 kW': '45 kW'}))",
         "Give enough words around the value: each occurrence changes.",
         needs="docx", files="docx", words=r"\b(?:redline|mark[- ]?up|revise the|edit the|"
         r"correct the|update the|corrected)\b"),
    tool("word_docs.check_doc", "write",
         "Find unfinished parts of a .docx: missing sections, empty headings, placeholders, "
         "Markdown marks.", "After you write or change any .docx.",
         "python3 /tmp/ptools/word_docs.py check output/memo.docx \"Findings|Recommendation\"",
         files="docx"),
    # ---- draw
    tool("dxf_draw.Plan", "draw",
         "Draw a DXF plan: layers, closed zones with a label inside, grid bubbles, "
         "dimensions, tables.",
         "A plan or a layout in DXF: zones, equipment, framing, routes, openings.",
         "from dxf_draw import Plan, check_plan\np = Plan('ft', text=1.5)\n"
         "p.zone('S-ZONE', [(0, 0), (60, 0), (60, 30), (0, 30)], 'Z1', text_layer='S-TEXT')\n"
         "p.grid({'1': 0, '2': 60}, {'A': 0, 'B': 30})\np.dim((0, 0), (60, 0), offset=-6)\n"
         "print(p.save('/tmp/ex.dxf'))\n"
         "print(check_plan('/tmp/ex.dxf', zones='S-ZONE', labels='S-TEXT')[1] or 'OK')",
         "Draw from the same variables that fill your schedule, never from typed copies. Use "
         "the layer names of the task.", needs="ezdxf", files="dxf"),
    tool("ifc_model.Model", "draw",
         "Write an IFC4 model: boxes, pipes, ducts and trays with solids, properties and "
         "systems. A run ends at the face of the next one, so nothing overlaps.",
         "An .ifc deliverable: layout of racks and equipment, routed services.",
         "from ifc_model import Model\nm = Model('Hall', unit='m')\n"
         "m.box('IfcFurniture', 'RACK-01', (0, 0, 0), (0.6, 1.2, 2.2), {'Load_kW': 12})\n"
         "m.run('IfcPipeSegment', 'CHWS', [[(0, 3, 3), (6, 3, 3), (6, 9, 3)]], 0.2, "
         "system='CHWS')\nprint(m.save('/tmp/ex.ifc'))",
         "If the task gives a model to complete, open that one with ifcopenshell and add to "
         "it. m.prism() makes a footprint with many sides.", files="ifc"),
    tool("site_check.py", "check",
         "Lay a route or a point on a DXF plan: what it passes through, for how long, the angle "
         "at each edge, and the clear distances.",
         "Duct banks, pipes, cables, roads, fences, manholes, poles, borings: the rules on "
         "crossings, separation, setback, cover and entry to a building.",
         'python3 /tmp/ptools/site_check.py plan.dxf "0,0; 50,0; 50,80" "20,35"',
         "It does not know the rules: compare its lines with the clauses.", needs="ezdxf",
         words=r"\b(?:routes?|routing|alignments?|site plan|duct ?banks?|trench\w*|manholes?|"
         r"setbacks?|right.of.way)\b"),
    tool("cross_tables.py", "check",
         "Compare the delivered tables with each other: one ID with two values, lists that "
         "name an absent ID, totals that do not add up.",
         "A package of several tables: schedules, registers, indexes, logs, cost sheets.",
         "python3 /tmp/ptools/cross_tables.py output/submission.zip",
         "A difference can be intended.", needs="openpyxl",
         words=r"\b(?:register|index|log|ledger|schedule)s?\b.{0,80}\.(?:csv|xlsx)"),
    tool("drawing_set.py", "read",
         "Markups of a drawing set in one table with the empty fields; the sheets that each sheet "
         "refers to; every sheet that a change affects, also through others.",
         "Review comments on sheets, revisions, sheets to issue again, a log against the sheets.",
         "python3 /tmp/ptools/drawing_set.py markups --path current\n"
         "python3 /tmp/ptools/drawing_set.py affected S-101 --path current",
         "Give --path for one package and one issue. The project's rules say which markup is valid."),
    tool("rules.py", "read",
         "The sentences of the project that decide between documents: precedence, replaced or "
         "withdrawn values, exceptions, validity, dates of effect.",
         "Two documents give two values; a record that can be void or expired; findings.",
         "python3 /tmp/ptools/rules.py",
         "It does not say which sentence applies.",
         words=r"\b(?:discrepanc\w+|conflict\w*|precedence|supersed\w+|governs?)\b"),
    tool("clash.py", "draw",
         "List solids that overlap, touch or cannot be built in an IFC model, and networks "
         "that are in pieces.",
         "After each export of an .ifc file.",
         "python3 /tmp/ptools/clash.py output/model.ifc", needs="numpy",
         files="ifc"),
    tool("engineering.network3d", "draw",
         "Short axis-aligned route in 3D that joins several points around obstacles.",
         "Pipes, trays, busways and ducts from a source to equipment.",
         "from engineering import network3d, total_length\n"
         "paths = network3d([(1, 1, 1), (9, 1, 1), (9, 8, 1)], (0, 0, 0, 10, 10, 4),\n"
         "                  [(4, 0, 0, 5, 3, 4)], clearance=0.25)\nprint(total_length(paths))",
         "Add each finished run to the obstacles before the next service. Give the paths to "
         "ifc_model.Model.run.", needs="numpy", files="ifc",
         words=r"\brout(?:e|ing)\b.{0,80}\b(?:pipe|tray|busway|duct|conduit)s?\b"),
    tool("engineering.route", "draw", "Shortest route on a plan around rectangles, with a "
         "cost for each bend.", "Trenches, duct banks, conduits and cables on a site plan.",
         "from engineering import route\nprint(route((0, 0), (9, 9), (0, 0, 10, 10), "
         "[(3, 0, 5, 7)], clearance=1))",
         "Integer coordinates: scale the plan first.", words=r"\b(?:duct ?bank|trench|"
         r"site plan|alignment|right[- ]of[- ]way)\b"),
    # ---- decide
    tool("limits.Limits", "check",
         "Record each hard limit against the value in the delivered files. finish() also "
         "lists the limits of the documents that you did not compare.",
         "Any design with capacities, clearances or code limits. Start it when you know the "
         "limits, before the design.",
         "from limits import Limits\nL = Limits()\nload = 41.2   # read it from the file\n"
         "L.at_most('motor load, unit 2', load, 45.0, 'kW', 'DC-02 cl. 3.1')\n"
         "L.objective('cost', 1.83e6, 'min', tried=420)",
         "Save it as /tmp/check_limits.py: the harness runs it. Leave out a clause that does "
         "not bind your work; a typed number against itself checks nothing.", always=True),
    tool("engineering.compare_designs", "decide",
         "Compare every candidate against all limits, keep the cheapest that passes and "
         "count why the others fail.",
         "The task asks for the best, cheapest or smallest design from a catalogue.",
         "from engineering import compare_designs\nimport itertools\n"
         "c = [dict(size=s, n=n) for s, n in itertools.product([100, 150, 200], [2, 3, 4])]\n"
         "print(compare_designs(c, lambda d: {'capacity': d['size'] * d['n'] - 420},\n"
         "                      lambda d: d['size'] * d['n'] * 1.2 + 90 * d['n']))",
         "Put each limit in margins() with a positive number for spare capacity.",
         words=r"\b(?:minimi[sz]\w*|lowest|cheapest|least[- ]cost|optimi[sz]\w*|"
         r"life[- ]cycle cost|alternatives?)\b"),
    tool("check_register.py", "check",
         "Check a register of requirements: rows to split, current documents with no row, "
         "duties with no row.", "The task asks for a constraint or requirements register.",
         "python3 /tmp/ptools/check_register.py output/constraint_register.xlsx",
         "One row is one document, one clause and one value.",
         words=r"\b(?:constraint|requirements?|criteria)[ _-]*register\b"),
    tool("check_names.py", "check",
         "Find names in your tables that the documents write in another way (SCREW for "
         "SCREW-10).", "Before you deliver any .xlsx, .csv or .json with item types, tags or "
         "catalogue numbers.", "python3 /tmp/ptools/check_names.py output",
         "Copy each designation from the document. Do not shorten it.",
         files="xlsx csv json zip"),
    tool("check_columns.py", "check",
         "Print what the task says of each column that you deliver, next to your values.",
         "After the first complete version of a table whose columns the task defines.",
         "python3 /tmp/ptools/check_columns.py output",
         "Compare the order of two bounds, the sign, the unit and what a quantity leaves "
         "out.", files="xlsx csv zip"),
    tool("engineering.reconcile", "check", "Compare two lists of IDs: missing, extra and "
         "repeated ones.", "Every item of an input schedule must be in your output.",
         "from engineering import reconcile\nprint(reconcile(['P-1', 'P-2'], ['P-1', 'P-3']))",
         files="csv", words=r"\btake[- ]?off\b|\bquantit(?:y|ies)\b|\bbill of materials\b"),
    # ---- structures
    tool("formulas.beam", "structures",
         "Reactions, moments, shear and deflection of a beam, also continuous and with "
         "overhangs.", "Check a joist, a lintel, a shore, a stringer or a pipe between "
         "supports; get coefficients for unequal spans.",
         "from formulas import beam\nr = beam(20, [(0, 'pin'), (10, 'pin'), (20, 'pin')], "
         "lines=[(0, 20, 2.0)], EI=3.0e4)\nprint(r['M_min'], r['reactions'], r['y_max'])",
         "One set of units for all. EI is needed only for the deflection.",
         words=r"\b(?:beam|joist|girder|purlin|stringer|lintel|shor(?:e|es|ing)|formwork|"
         r"deflection|bending)\b"),
    tool("formulas.section", "structures", "Area, I, S and r of a rectangle, pipe, rod, box "
         "or I shape.", "Section properties of a made shape, or a check of a table value.",
         "from formulas import section\nprint(section('pipe', 6.625, 0.280))",
         "A rolled shape has fillets: use the published table.",
         words=r"\b(?:section modulus|moment of inertia|section propert(?:y|ies))\b"),
    tool("formulas.combinations", "structures", "Factored load combinations and the "
         "governing ones.", "Strength and service checks with several load types.",
         "from formulas import combinations\nprint(combinations({'D': 10, 'L': 20}, "
         "{'1.4D': {'D': 1.4}, '1.2D+1.6L': {'D': 1.2, 'L': 1.6}}))",
         "Take the factors from the governing document.",
         words=r"\bload combinations?\b|\b(?:LRFD|ASD)\b"),
    tool("engineering.PlaneModel", "structures",
         "In-plane analysis with axial bars, shear panels and springs.",
         "Roof and floor diaphragms on braced frames or walls, chord and collector forces, "
         "plane trusses.",
         "from engineering import PlaneModel\n"
         "xs, ys = [0, 30, 60, 90, 120], [0, 20, 40, 60]\n"
         "for case in ('wind x', 'seismic x'):\n"
         "  m = PlaneModel.grid(xs, ys, Gt=300, EAx=2e5, EAy=9e4, EA_edge=7e4, "
         "holes=[(30, 20, 60, 40)])\n"
         "  for n, axis in (((30, 0), 'x'), ((30, 60), 'x'), ((0, 20), 'y'), "
         "((120, 20), 'y')):\n    m.spring(n, axis, 600)\n"
         "  m.wind('x', 100) if case == 'wind x' else m.area_load('x', 180)\n"
         "  m.couple(180 * 0.05 * 60 if case != 'wind x' else 0)\n  r = m.solve()\n"
         "  print(case, max(abs(q) for _, _, q in r['panels']), r['ground'], r['notes'])",
         "Use grid(), wind(), area_load() and couple(): loads that you place by hand go "
         "wrong. Correct each fault in r['notes']. Convert k and G to the length unit of "
         "xs, ys.", needs="numpy",
         words=r"\b(?:diaphragms?|braced frames?|shear walls?|collectors?|truss(?:es)?)\b"),
    # ---- water and heat
    tool("formulas.pipe_loss", "water", "Head loss in a full pipe (Darcy, Colebrook).",
         "Pipe sizing, pump head, flushing velocity. hazen_williams gives psi in US units.",
         "from formulas import pipe_loss, hazen_williams, pump_power\n"
         "h = pipe_loss(0.020, 0.1023, 120, fittings=6.5)\n"
         "print(h, pump_power(0.020, h['head'], 0.72), hazen_williams(500, 6.065, 100, 120))",
         "Use the real inside diameter and the viscosity at the design temperature.",
         words=r"\b(?:pump(?:s|ing)?|head loss|friction loss|pipe sizing|flushing|"
         r"sprinkler|gpm|L/s)\b"),
    tool("formulas.open_channel", "water",
         "Normal and critical depth, velocity and Froude number (Manning).",
         "Channels, spillway chutes, ditches and swales.",
         "from formulas import open_channel\nprint(open_channel(20, 0.013, 0.001, 5, side=2))",
         "For a crest use hydraulics.weir, with the coefficient of the documents.",
         words=r"\b(?:spillway|open channel|manning|culvert|swale|ditch|freeboard)\b"),
    tool("hydraulics.route_pond", "water",
         "Level-pool routing of a flood through a pond or a dam, with any outlets.",
         "Peak stage and outflow, freeboard, emergency spillway size. The module also has "
         "weir, weir_head, orifice, riser, storage, scs_hydrograph, culvert_outlet_control.",
         "import hydraulics as h\n"
         "volume = h.storage([(100, 20000), (104, 30000), (108, 42000)])\n"
         "out = lambda z: h.orifice(z - 101, 3.1) + h.weir(z - 105, 20, 2.8)\n"
         "r = h.route_pond([0, 40, 90, 60, 30, 10, 0, 0, 0], 600, volume, out, 100, substeps=4)\n"
         "print(r['peak_stage'], r['peak_out'], h.freeboard(108, r['peak_stage'], 1.0))",
         "Take the weir coefficient, the start level and the blocked outlets from the criteria. "
         "Check volume_error and peak_at_end.",
         words=r"\b(?:spillway|detention|retention|pond|reservoir|freeboard|runoff|"
         r"hydrograph|storm ?water|weir|dam|basin)\b"),
    tool("formulas.convert", "general", "Convert units: length, force, pressure, flow, "
         "power, energy, temperature.", "Documents in US units and a result in SI, or the "
         "reverse.", "from formulas import convert\nprint(convert(100, 'psf', 'kPa'), "
         "convert(1500, 'tonR', 'kW'))",
         "Calculate in the units of the governing equation and convert at the end.",
         words=r"\b(?:psf|kPa|kip|gpm|tons? of refrigeration)\b"),
    # ---- electrical
    tool("formulas.voltage_drop", "electrical",
         "Voltage drop of a feeder, 1 or 3 phases, with parallel sets.",
         "Cable sizing by drop, long feeders, motor starting.",
         "from formulas import voltage_drop, three_phase_current\n"
         "i = three_phase_current(500, 480)\n"
         "print(voltage_drop(480, i, r=0.029, x=0.048, length=0.35, pf=0.9, sets=2))",
         "r and x per length unit at the conductor temperature; length one way.",
         words=r"\bvoltage drop\b|\bfeeders?\b|\bampacity\b"),
    tool("formulas.fault_current", "electrical",
         "Three-phase bolted fault from impedances in series.",
         "Interrupting ratings, available fault current at a panel or switchboard.",
         "from formulas import fault_current, transformer_impedance\n"
         "z = [(0.0, 480**2 / 500e6), transformer_impedance(1500, 480, 5.75, 6)]\n"
         "print(fault_current(480, z))",
         "Refer each impedance to the same voltage. Add the motor contribution.",
         words=r"\b(?:fault current|short[- ]circuit|interrupting rating|switchgear|AIC)\b"),
    tool("engineering.conduit_margins", "electrical", "Conduit fill and jam ratio.",
         "Duct banks and conduits with equal round cables.",
         "from engineering import conduit_margins\nprint(conduit_margins([(50, 4.0)], 1.0, 3, "
         "40, (2.8, 3.2)))", "Use the actual inside diameter of the conduit.",
         words=r"\b(?:conduit fill|duct ?bank|jam ratio|cable pull\w*|pulling tension)\b"),
    # ---- soil
    tool("formulas.consolidation", "soil", "Primary settlement of clay layers.",
         "Footings and fills on clay, with the preconsolidation stress.",
         "from formulas import consolidation, stress_2to1, stress_under_corner\n"
         "ds = stress_2to1(150, 3, 3, 4)\nprint(4 * stress_under_corner(150, 1.5, 1.5, 4), "
         "consolidation([dict(H=2.0, e0=0.9, Cc=0.30, Cr=0.05, s0=80, ds=ds, pc=110)]))",
         "Split a thick layer. Use effective stresses at the middle of each layer.",
         words=r"\b(?:settlement|consolidation|bearing capacity|geotechnical|"
         r"preconsolidation)\b"),
    # ---- quantities, cost, time
    tool("formulas.polygon", "quantities", "Area, centroid, perimeter and second moments of "
         "a polygon.", "Areas from drawing coordinates, irregular footings and zones.",
         "from formulas import polygon\nprint(polygon([(0, 0), (40, 0), (40, 25), (0, 25)]))",
         words=r"\b(?:take[- ]?off|floor area|plan area|irregular)\b"),
    tool("formulas.grid_volume", "quantities", "Cut and fill from grids of levels; "
         "end_area_volume for stations.", "Earthwork, embankments and trenches.",
         "from formulas import grid_volume, end_area_volume\n"
         "print(grid_volume([[1, 1], [1, 1]], [[2, 2], [2, 2]], 100), "
         "end_area_volume([(0, 10), (50, 14)]))", "Apply swell or shrink factors after.",
         words=r"\b(?:earthwork|cut and fill|excavation|embankment|grading|borrow)\b"),
    tool("formulas.duct_bank", "quantities", "Concrete envelope of a duct bank: width, height, "
         "volume without the ducts.", "Encased conduits: concrete quantity, trench width.",
         "from formulas import duct_bank\n"
         "print(duct_bank(2, 3, .46, .25, .25, 100)['volume'] / 27, 'yd3')",
         "One unit for all sizes. net=False if the document measures gross.",
         words=r"\bduct ?banks?\b|\bconcrete encase\w+\b"),
    tool("formulas.trench", "quantities", "Volume of a trench with vertical or sloped sides.",
         "Excavation and backfill of pipes, conduits and footings.",
         "from formulas import trench\nprint(trench(100, 3, 5, side=1.0))",
         "Bank volume: no swell. side is horizontal per 1 vertical.",
         words=r"\btrench\w*\b"),
    tool("formulas.rebar", "quantities", "Weight of bars and ties for a length, US bar sizes.",
         "Reinforcement of footings, walls, slabs and encasements.",
         "from formulas import rebar\nprint(rebar({4: 4}, 100, ties=3, spacing=3, tie_length=8))",
         "Read the number of bars from the clause for the whole section, not for each duct.",
         words=r"\b(?:rebar|reinforc\w+|bar bending)\b"),
    tool("formulas.cost_roll_up", "cost", "Direct cost to price through markups, each on its own "
         "base.", "Overhead, profit, bond, contingency, escalation, supervision.",
         "from formulas import cost_roll_up\nprint(cost_roll_up(1000, [('overhead', .10, 'direct'), "
         "('profit', .08, 'running'), ('bond', .01, ['direct', 'overhead'])]))",
         "Take the order and the base of each markup from the document.",
         words=r"\b(?:overhead and profit|overhead rate|profit|contingency|mark-?ups? on|bond)\b"),
    tool("formulas.add_days", "time", "The date some calendar or working days after another; "
         "negative goes back.", "Review windows, deadlines, lead times, cure times.",
         "from formulas import add_days\n"
         "print(add_days('2026-07-01', 5, working=True, holidays=['2026-07-03']))",
         "Read if the contract counts calendar days, and if the first day counts.",
         words=r"\b(?:calendar|working|business) days?\b|\bdeadline\b"),
    tool("formulas.days_between", "time", "Calendar or working days between two dates.",
         "Age of a test or a record, elapsed review time, delay.",
         "from formulas import days_between\nprint(days_between('2026-07-01', '2026-07-10'))",
         "The end day counts, the start day does not.",
         words=r"\b(?:calendar|working|business) days?\b|\bdeadline\b"),
    tool("formulas.annual_present_value", "cost", "Present value of yearly amounts, with "
         "price growth; present_value for single years.",
         "Life-cycle cost, replacements, energy cost over a study period.",
         "from formulas import annual_present_value, present_value\n"
         "print(1.2e6 + annual_present_value(0.03, 20, 85000, 0.01) + "
         "present_value(0.03, {12: 240000}))",
         "Use the discount rate, the base date and the timing rule of the documents.",
         words=r"\b(?:life[- ]cycle|present (?:value|worth)|discount rate|net savings|"
         r"payback|escalation)\b"),
    tool("formulas.critical_path", "time", "Early and late dates, float and critical tasks.",
         "Construction phases, outages, lead times.",
         "from formulas import critical_path\nprint(critical_path({'pour': (2, []), "
         "'cure': (7, ['pour']), 'strike': (1, ['cure'])}))",
         "Finish to start with no lag: add a lag as its own task.",
         words=r"\b(?:critical path|lead times?|milestones?|predecessors?)\b"),
    tool("engineering.calendar", "time", "Demand of each day against caps, from blocks of "
         "days.", "Shores, crews, cranes or load that several phases share.",
         "from engineering import calendar\nprint(calendar([(0, 5, {'props': 40}), "
         "(3, 8, {'props': 30})], {'props': 60}))", "The finish day is exclusive.",
         words=r"\b(?:phas(?:e|es|ing)|pours?|strik(?:e|ing)|reshor\w+|sequence of work)\b"),
    tool("formulas.grid_convergence", "general", "Observed order, extrapolated value and "
         "convergence index of three grids.", "Mesh studies of CFD, fire or finite element "
         "models.", "from formulas import grid_convergence\n"
         "print(grid_convergence(6.063, 5.972, 5.863, 1.5, 1.333))",
         "It has no meaning if the results go up and down: read `monotonic`.",
         words=r"\b(?:mesh|grid) (?:resolution|convergence|refinement|independence|"
         r"sensitivity|size)\b|\bLES\b"),
]
BY_NAME = {t["name"]: t for t in TOOLS}


def target(t):
  """The Python object behind a card, or None for a script."""
  if t["name"].endswith(".py"):
    return None
  module, _, name = t["name"].partition(".")
  return getattr(importlib.import_module(module), name)


def card(t, full=True) -> str:
  lines = [f"### {t['name']}: {t['what']}", f"Use it for: {t['when']}"]
  if t["avoid"]:
    lines.append(f"Take care: {t['avoid']}")
  lines.append("Example:\n" + "\n".join("    " + x for x in t["example"].split("\n")))
  obj = target(t) if full else None
  if obj is not None:
    sig = inspect.signature(obj)
    lines.append(f"Signature: {t['name']}{sig}\n{inspect.getdoc(obj) or ''}")
  return "\n".join(lines)


def missing(t) -> list[str]:
  return [m for m in t["needs"] if importlib.util.find_spec(m) is None]


def documents_text(out: str) -> str:
  """The start of each current document: enough for the vocabulary."""
  parts = []
  try:
    with open(os.path.join(out, "index.json")) as f:
      files = json.load(f).get("files", [])
  except (OSError, ValueError):
    return ""
  for f in files[:120]:
    if f.get("older_than") or "NAME/FOLDER SAYS STALE" in f.get("flags", ()) or \
        (f.get("pages") or 1) > 60:
      continue  # a long published standard names every subject
    try:
      with open(os.path.join(out, "text", f["key"] + ".txt")) as fh:
        parts.append(fh.read(12_000))
    except OSError:
      continue
  return "\n".join(parts)


def select(task: str, documents: str = "", most: int = MOST) -> list[tuple[dict, str]]:
  """The tools for a task, the strongest first, each with the reason."""
  asked = {e.lower() for e in re.findall(r"\.([A-Za-z]{2,5})\b", task)}
  asked |= {e for e, w in (("docx", r"\bword document\b"), ("dxf", r"\bDXF\b"),
                           ("ifc", r"\bIFC\b"), ("xlsx", r"\b(?:workbook|spreadsheet)\b"))
            if re.search(w, task, re.I)}
  work = [g for g, _ in guides.select(task)]
  special = {n for g in guides.GUIDES for n in g["tools"]}
  found, spoken = [], []
  for n, t in enumerate(TOOLS):
    if missing(t):
      continue
    ext = sorted(set(t["files"]) & asked)
    here = {m.lower() for m in t["words"].findall(task)} if t["words"] else set()
    hits = len(t["words"].findall(documents)) if t["words"] else 0
    mine = [(k, g["tools"].index(t["name"])) for k, g in enumerate(work) if t["name"] in g["tools"]]
    # What the task text says counts most. The documents alone choose only a few
    # tools: a standard in the library names every subject.
    score = (8 if t["group"] in ("write", "draw") else 4) * bool(ext) + 3 * min(2, len(here)) + (1 if hits >= 5 else 0)
    if here and t["group"] == "check":
      score += 6
    if t["name"] in ("sheets.fill_template", "word_docs.replace_text") and not here:
      score, mine = 0, []
    core = min((2 * k + place for k, place in mine if place < CORE), default=None)
    if core is not None:
      score += 12 - core
    if t["always"]:
      score += 100
    if score >= 3:
      why = ([f"guide {work[mine[0][0]]['name']}"] if mine else []) + (
          [f"the task asks for .{', .'.join(ext)}"] if ext else []) + (
          [f"the task says {', '.join(sorted(here)[:2])}"] if here else [])
      found.append((-score, n, t, "; ".join(why)))
    elif hits >= 12 and not (work and t["name"] in special):
      spoken.append((-hits, n, t, f"{hits} mentions in the documents"))
  chosen = sorted(found, key=lambda x: x[:2]) + sorted(spoken, key=lambda x: x[:2])[:FROM_DOCUMENTS]
  return [(t, why) for _, _, t, why in chosen[:most]]


def listing() -> str:
  groups = {}
  for t in TOOLS:
    groups.setdefault(t["group"], []).append(t)
  return "\n".join(f"[{g}]\n" + "\n".join(
      f"  {t['name']}: {t['what']}" + (f" (not here: no {', '.join(missing(t))})"
                                       if missing(t) else "") for t in ts)
      for g, ts in groups.items())


def briefing(task: str, documents: str = "") -> str:
  """The block that the harness adds to the task message: guides, then tools."""
  chosen = [t for t, _ in select(task, documents)]
  work = [g for g, _ in guides.select(task)]
  usable = [t for t in TOOLS if t not in chosen and not missing(t)]
  # the other tools of the chosen guides, in one line each; then only names
  own = [t for t in usable if any(t["name"] in g["tools"] for g in work)]
  special = {n for g in guides.GUIDES for n in g["tools"]}
  rest = [t["name"] for t in usable if t not in own and not (work and t["name"] in special)]
  head = guides.briefing(task)
  return ((head + "\n\n" if head else "")
          + "TOOLS CHOSEN FOR THIS TASK. They are tested and are in /tmp/ptools (in Python: "
          "import sys; sys.path.insert(0, '/tmp/ptools')). Use them and do not write your "
          "own version. Print the signature and the details with `python3 "
          "/tmp/ptools/catalog.py NAME`.\n\n"
          + "\n\n".join(card(t, full=False) for t in chosen)
          + ("\n\nMore tools of these guides:\n" + "\n".join(
              f"- {t['name']}: {t['what']}" for t in own) if own else "")
          + ("\n\nAlso available: " + ", ".join(rest) + "." if rest else "")
          + ("\nFor another kind of calculation: `python3 /tmp/ptools/catalog.py find \"words\"`."
             if work else ""))


if __name__ == "__main__":
  a = sys.argv[1:]
  if not a:
    print(listing())
  elif a[0] in ("-h", "--help"):
    print(__doc__)
  elif a[0] in ("select", "why"):
    try:
      with open(TASK) as f:
        text = f.read()
    except OSError:
      text = ""
    docs_ = documents_text(INDEX)
    print(briefing(text, docs_) if a[0] == "select" else "\n".join(
        f"{t['name']}: {why or 'always'}" for t, why in select(text, docs_)))
  elif a[0] == "find":
    q = {w for w in re.findall(r"[a-z0-9]{3,}", " ".join(a[1:]).lower())}
    ranked = sorted(TOOLS, key=lambda t: -sum(
        w in (t["name"] + t["what"] + t["when"] + t["group"]).lower() for w in q))
    good = [t for t in ranked[:3] if any(
        w in (t["name"] + t["what"] + t["when"] + t["group"]).lower() for w in q)]
    print("\n\n".join(card(t) for t in good) or "nothing fits; the list:\n" + listing())
  else:
    for name in a:
      hit = BY_NAME.get(name) or next((t for t in TOOLS if name.lower() in t["name"].lower()), None)
      print(card(hit) if hit else f"no tool {name!r}; run catalog.py for the list")
      print()
