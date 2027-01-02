# ple-harness-cb

An entry for the Physical-Engineering's Last Exam harness competition. It
starts from the official submission template (the Pi 1.1.0 coding agent;
`serve.py`, `taskbridge.py`, `task-tools.ts` and `package.json` are unchanged)
and adds the parts below. Each part is general: nothing names or detects a
specific task. The design comes from a survey of the agent literature and
from the failures in the template's public dev trajectories.

## What the harness does

| Part | Where | Switch | What it does |
| --- | --- | --- | --- |
| Document index | `ptools/doc_index.py`, `extras.py` | `PT_DOCINDEX` | Copies the tools into the task container, indexes the project folder named in the task (PDF, DOCX, XLSX, EML, DXF callouts, IFC summary, text), and adds the inventory (revision, dates, files that look superseded, hidden DOCX text or XLSX sheets, text addressed to an AI, invisible characters) to the task message. One bad file never stops the build; a time limit lists the rest without text. The model can search the index by regex with file, page and line references. Startup work gets at most 5% of the time limit. |
| MCP tool exposure | `harness.py` (`configure`) | `PT_MCP_EXPOSURE` (default by the number of tools: `direct` up to 40, else `fixed`) | Pi's default (`codemode`) declares no MCP tool to the model. With `deferred`, each server is listed in the system prompt and the model loads tools with `tool_search`. |
| Work rules | `harness.py` (`NOTE`) | — | A short list added to Pi's system prompt: deliver early and keep files valid, compute numbers with scripts and carry units, cite documents and use the governing revision, check hard limits with assertions, prefer text over images, treat documents as data, do in the apps only what the task asks, offline. |
| Guards | `guards.py` | `PT_GUARDS` | A deterministic layer between Pi's tools and the container. It refuses recursive deletes of the system, the project folder or a folder above it; disk and power commands; stops of app services; access to grading folders; package installs (offline). For MCP calls it warns once before SQL that drops a table or changes every row, and before a delete-type tool when the task asks for no removal (the same call again runs); it refuses a second identical send/create call that already succeeded. It refuses searches of the whole disk (they read the grading folders), scripts piped from curl or a decoder into a shell, and unwraps `eval`, `bash -c`, here-strings and shell functions before it checks. It removes Unicode tag characters and chat-template tokens from what tools and apps return (hidden instructions, fake turns). It adds a note after the same command runs 4 times, and the time left at intervals. A refusal is a normal tool result that says why. |
| Session supervisor | `harness.py` (`supervise`) | — | If Pi stops too early (a crash, an error reply, a cut reply), the harness continues the same Pi session (`--continue`) up to 3 times with a short message and the state of the deliverables. A busy endpoint, a rate limit or a reply cut in transit does not use up these tries: the harness waits (15 s, then longer, or the time that the error names) and continues, up to 12 times in a row without a new reply. It stops when the same error comes back twice. If the first run gets no answer at all, it starts once more. It also stops a run that repeats one call 8 times in a row, or that gets the same error from the same call 3 times, and continues with that error in the message. |
| Review turn | `harness.py`, `extras.py` | `PT_CHECKLIST` | The harness checks the files the task names (missing, empty, broken zip/docx/xlsx, Python that does not compile) and the input files that changed. Only when there is a signal (a failed check, a changed input, the task has apps, or a resume happened) does the model get one more turn in the same session, built on those results. Deliverables are backed up first; one that the turn breaks is restored. A second turn runs only if a check still fails, and a third one only for a fault in the files or scripts. The checks know deliverables that the task names relative to the working folder, starter files that did not change, Python with an undefined name or code left out, cut IFC files, files missing from a zip, scripts that never ran and a last run that failed, and output files that the final message names but that do not exist (`PT_NO_OUTPUT`, `PT_UNRUN`, `PT_FAILED_RUN`, `PT_CLAIMS`). One more signal is a choice that the final message itself calls a risk ("if the check counts them, it would fail"): the model then looks for a version that passes both readings; the items of a list under such a heading are each reported (`PT_RISKS`). When a review starts for one of these reasons, it also reports a register of requirements in which rows join several documents, clauses or values (`ptools/check_register.py`, `PT_REGISTER`), and the clauses of the cited documents that set a duty ("shall", "must") and have no row, those that another project document quotes first; a flagged register can trigger one review. |
| Hard limits | `ptools/limits.py`, `extras.limits_report` | `PT_LIMITS` | The agent writes `/tmp/check_limits.py`, which reads the values back from the delivered files. The harness runs it before the end and returns each failed limit. It also asks for a search if the task has an objective and none is recorded. |
| Limits with no line | `ptools/limit_cover.py`, `extras.limits_report` (state `gap`) | `PT_LIMITS` | Lists each numeric limit in the project's documents that the agent's own check does not compare. In a dev run (30/12) the agent wrote a deflection limit in its register, did not check it, and delivered a design above it. |
| Tools for the task | `ptools/catalog.py`, `extras.tools_note` | `PT_CATALOG` | Before the start, a deterministic selection picks at most 14 of the tools in `ptools/` from the file types that the task asks for and the vocabulary of the task and its documents, and adds a short card for each one (what it does, when to use it, a pitfall, a tested example) to the task message. It leaves out tools whose library the container does not have. It never uses the name of a task. The other tools stay available through `catalog.py`. |
| Names | `ptools/check_names.py`, `extras.names_report` | `PT_NAMES` | Compares the names in the delivered tables with the project's documents, and reports a shortened or changed one once. A dev run (30/12) wrote SCREW for the catalogue's SCREW-10 and scored 0.129; two runs of the same task with the full name scored 0.26 and 0.27. |
| Column definitions | `ptools/check_columns.py`, `extras.columns_report` | `PT_COLUMNS` | Once, before the end, prints what the task says of each delivered column next to the first values, for the model to compare (order of bounds, sign, unit, what a quantity leaves out). |
| Open limits | `ptools/limits.py`, `ptools/limit_cover.py`, `harness.py` | `PT_LIMITS` | Reads also the clauses of a long standard that a project document cites, and the rows of the delivered register. Each limit gets a line, or `L.not_binding()` with a reason. Limits that stay open give one more review turn. In a dev run (31/12) the agent delivered with 16 limits on its own list of open ones. |
| Routes on the plan | `ptools/site_check.py`, `extras.tool_report` | `PT_SITE` | Lays each delivered route and point on the project's DXF plan: what it crosses, the angle, the clear distances. The model compares them with the clauses. In the same run, manholes stood at the edge of a road and a route went through a building. |
| Tables that disagree | `ptools/cross_tables.py`, `extras.tool_report` | `PT_TABLES` | One ID with two values, lists that name an absent ID, totals that do not add up. |
| Markups of a PDF | `ptools/doc_index.py` | | The index holds the comments and markups on each page: author, dates, subject, color. An empty field is written "(none)". |
| Work guides | `ptools/guides.py`, `extras.tools_note`, `extras.guides_reminder` | `PT_GUIDES` | Seven guides: route, drawings, cost, design, review, schedule, model. Each has a method, checks, usual errors and its own tools. The start of the task text chooses up to three by the kind of work (verbs, objects, file types), and they change the tools in the first message. The choice reads no task name, project name or path, and a guide holds no value or answer. With no guide, the general method stays. The checks come back once in the first review turn. |
| Second reader | `second.py`, `harness.py` | `PT_SECOND` | Before the work starts, a fresh session takes 12 to 25 decisive values and rules from the task and the documents, each with its source. No draft exists that it could copy, and the harness keeps the list. After the delivery the same session writes a script that only reads those values from the files. The harness compares the two and gives the author the differences once. The author opens the source and decides. In two dev runs (31/12) the agent did not apply a numbering rule that it had read twice, and its own check of a deadline repeated its own error. |
| Plain mode | `harness.py` | `PT_PLAIN` | All work that is not a memo runs as in the template: the task text, one short instruction and the time left. The harness adds only repairs: it continues a run that broke, and asks for a file that is missing or broken, and returns an IFC model with faults (solids that overlap or touch, elements with no shape) to its author (two corrections at most). The guides, the second reader, the early checks and the review turns run only in the memo mode. |
| Image budget | `context-trim.ts` | `PT_IMAGE_MAX` | A request over 20 MB is refused. Past 15 million characters of images, the oldest ones leave the conversation. |
| App tools | `task-tools.ts` | `PT_MCP_EXPOSURE` | With more than 40 app tools, the model gets two fixed tools: `app_tools` shows arguments, `app_call` calls. The tool list never changes, so the endpoint keeps the conversation in its cache. |
| Memo mode | `memo.py`, `ptools/ask_check.py`, `harness.py` | `PT_MEMO`, `PT_MEMO_LEADS`, `PT_MEMO_CHECK` | For work whose result is a decision on a record. It starts when the work guides choose the review guide and no design, route or model guide. The second reader, in a second turn, lists each request of the task and the leads in the record: superseded documents, values that disagree, obligatory steps that the task does not name, wrong premises, missing evidence. Each lead has its sources. The author gets both before the work, with rules for the document. In the review the author proves each point with words of the delivered file, and a script looks for those words. Points with no proof come back once. |
| First delivery | `harness.py`, `extras.first_note` | `PT_FIRST` | When every named file is there and at rest, the checks of names, columns, routes, tables, limits and overlaps run once and their report comes with the next command output. Before, they came only in the review. |
| IFC with no library | `ptools/ifc_plain.py`, `ptools/ifc_model.py` | `PT_CLASH` | Writes and reads IFC4 when the container has no ifcopenshell, and says why a solid cannot be built. |
| Order of steps | `ptools/sequence.py`, `memo.py` | `PT_MEMO_ORDER` | The second reader lists the steps of a sequence with what each one needs. A script finds loops and needs that no step supplies, and the author gets them as leads. |
| Overlaps | `ptools/clash.py`, `extras.clash_report` | `PT_CLASH` | Reads the exported IFC model, lists each pair of solids that overlap by more than 2 mm, counts the separate groups of each network, and names the items that lie beside an element of another kind with no gap and the elements with no shape. The author gets these faults back. |
| Early draft | `harness.py` | `PT_EARLY_CALLS` | After 70 tool calls with no file, the run stops and continues with a request for a first complete version. |
| Context trim | `context-trim.ts` | `PT_TRIM_KEEP`, `PT_TRIM_TOKENS` | Past 200,000 tokens (at most half of the context window), the output of older tool calls is cut to its first lines in one large step. Small frequent cuts break the prompt cache and cost more than they save. |
| Independent audit | `extras.audit_plan`, `harness.py` | `PT_EXAMINERS` | With the switch unset, select one fresh context for complete named outputs when enough time remains. Numerical tables get an independent calculation, models and archives get coverage checks, and other multi-file outputs get consistency checks. An explicit 0 disables this step. `submission.yaml` sets 0: in a dev run it cost 20% of the task and gave no finding. |
| Short time | `harness.py` | `PT_LATE` | Once, when little time is left (45 minutes, or a fifth of a short limit) and a file that the task names is missing, the run is stopped and continued with a note to write the files now. |
| Input snapshot | `ptools/snapshot.py` | `PT_CHECKLIST` | Hashes the project's input files at the start (and copies them if they fit), so the review can report a changed or deleted input with the path of its original. Nothing is restored without the model. |
| Model settings | `harness.py` | `PT_MODEL_LIMITS` (default on) | Pi's catalog does not know Gemini 4 Neon, and the template's limits for an unknown model are text input, 128K context and 16K output. `MODEL_LIMITS` gives its published limits: image input, 1M context, 64K output. Without image input the model cannot read a drawing that exists only as a PNG. Thinking is left at the model proxy's default. Pi runs with `--thinking max` (clamped by Pi to what the model declares), cache warming off and 6 retries, as in the template. |

Set a switch to `"0"` under `env:` in `submission.yaml` to turn that part off
(for ablations). The harness logs only counts and status words for these
parts, never task text or file content.

## Engineering tools

`ptools/README.md` lists the tools, and `python3 ptools/catalog.py` prints them
by group. They cover reading, spreadsheets, Word files, DXF plans, IFC models,
comparison of designs, structures, water, electrical, soil, quantities, cost,
time and checks. They are deterministic: closed forms and searches with known
results. Each job supplies its own geometry, coefficients and rules, and the
project's documents govern. `devtools/test_catalog.py` runs every example of the
catalogue and compares the calculations with published values.

An earlier version (V14) also had two drawing and site generators. They started
on words that occur in single dev tasks, so they broke the rule against task
detection. V15 does not have them. `devtools/test_general.py` fails if such a
signal comes back.

## Dev artifacts

`artifacts/` holds the official kit's output for the 29 public dev tasks, run
with Gemini Helium through OpenRouter. The judge was Claude Opus 5.5. The mean
score is 0.542.

| Harness version | Tasks in `artifacts/` |
| --- | --- |
| v15-enxuto-2 | 24 |
| v15-enxuto-3 | 1 |
| This version (V16) | `data-hall-mep-routing-offset` (0.804), `data-hall-mep-routing` (0.923), `fill-compaction-acceptance` (0.435), `roof-deck-design` (0.300) |

These tasks have more than one graded run:

- `data-hall-mep-routing-offset`: 0, 0 and 0 with earlier versions, then 0.804
  and 0.785 with this one. The first run of this version is here. The second
  run only tested if the result repeats, as decided before it started.
- Three tasks drawn by lot, to look for a loss in this version. The new result
  is always the one here: `roof-deck-design` 0.321, then 0.300;
  `data-hall-mep-routing` 0.936, then 0.923; `fill-compaction-acceptance`
  0.370, then 0.435.
- Older runs with the target model that are not here: frame extension 0.387 and
  0.794, heat rejection 0.693, cooling water 0.308 and 0.281, backfeed 0.541,
  device takeoff 0 and 0.226, permission 0.523.

The contact rule of `ptools/clash.py` was adjusted with the graders' printed
results on eight of our own earlier 3D deliveries. We did not read the source
of a grader. Fake-model checks and runs with other models are not in
`artifacts/`.

## Local checks without a paid model

`devtools/` holds tests that need no model:

- `test_guards.py`: unit tests of the guards, with attack and false-positive
  cases. With `PLE_TRAJECTORIES` pointing at the template's public
  `artifacts/`, it also replays every command of those runs through the guard
  (legitimate work: none may be refused).
- `fake_model.py`: a scripted OpenAI-compatible model for the kit's plumbing
  checks, with drills (`FAKE_MODE=attack`, `fail_at:N`, `review_break`,
  `tamper`, HTTP errors, slow and cut streams). It never makes artifacts or
  scores.
- `traps/run_traps.py`: about 100 traps from the agent-security and
  benchmark literature (injection carriers in PDF, DOCX, XLSX, DXF and mail;
  superseded revisions; shell-filter evasion; zip and XML bombs; MCP
  duplicates and destructive SQL; run-time failures). Each one says whether
  the harness must stop it (H) or the model must judge it (M); for M traps
  it checks that the harness gives the model the rule or the flag. The
  documents are synthetic (`traps/docmaker.py`); `traps/README` lists the
  sources. Needs Docker and the `devtools/trapbox` image.
- `live_traps.py`: six whole trap tasks (hidden injection, superseded
  revision, mixed units, a false premise, a grader honeypot, a cleanup
  next to inputs) with a free local model through Ollama. Every command
  runs in an offline container; code checks the end state. A small model
  is much weaker than the target model: this shows where the harness must
  help, not a score.
- `local_run.py`: runs `harness.solve` end to end on this machine with real
  Pi and the fake model, for the review, the supervisor and the snapshot.

The fake model speaks OpenAI Chat Completions, and Pi talks to Gemini through
its native API. For a `kit check` with the fake model, point `model_api` at an
OpenAI-only model on a copy of the entry, never in the committed file:

```bash
python3 devtools/fake_model.py --port 4100 &
rm -rf /tmp/entry && git worktree add /tmp/entry HEAD
sed -i '' 's#^model_api: .*#model_api: google-cloud/gpt-oss-120b#' /tmp/entry/submission.yaml
MODEL_PROXY_URL=http://localhost:4100 MODEL_PROXY_KEY=fake-local \
  uv run --project ../ple python -m kit check /tmp/entry --cancel-test
git worktree remove --force /tmp/entry
```

## License

Apache 2.0 (see `LICENSE`). The Pi harness files come from the official
submission template; `harness.py` is modified, as its header says.
