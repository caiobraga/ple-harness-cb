"""No part of the harness may detect one task, and reasoning tags are not an answer."""
import pathlib
import re
import sys
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))


class General(unittest.TestCase):

  def test_no_task_signals(self):
    """Names that belong to single dev tasks must not appear in harness code."""
    signals = re.compile(r"agent_view\.json|DCD_|DCM_|A-101|p6_\d{3}|cabinets")
    files = [*ROOT.glob("*.py"), *ROOT.glob("*.ts"), *(ROOT / "ptools").glob("*.py")]
    self.assertTrue(files)
    hits = [f"{f.name}: {m.group()}" for f in files for m in signals.finditer(f.read_text())]
    self.assertEqual(hits, [])

  def test_visible_text(self):
    source = (ROOT / "harness.py").read_text()
    code = re.search(r"^def visible_text.*?(?=^class Run)", source, re.S | re.M).group()
    scope = {"re": re}
    exec("from __future__ import annotations\n" + code, scope)  # harness.py itself needs the websockets package
    f = scope["visible_text"]
    self.assertEqual(f("</think>"), "")
    self.assertEqual(f("<think>plan</think>\nDone."), "Done.")
    self.assertEqual(f("plan</think> Done."), "Done.")
    self.assertEqual(f("The memo is in out/memo.docx."), "The memo is in out/memo.docx.")

  def test_transient_wait(self):
    source = (ROOT / "harness.py").read_text()
    names = re.search(r"^TRANSIENT = .*?(?=^# PT_TURN_GAP)", source, re.S | re.M).group()
    code = re.search(r"^def transient_wait.*?(?=^class Paced)", source, re.S | re.M).group()
    scope = {"re": re}
    exec("from __future__ import annotations\n" + names + code, scope)
    f = scope["transient_wait"]
    self.assertEqual(f('{"code": 503, "status": "UNAVAILABLE"}', 0), 15)
    self.assertEqual(f("429 per minute limit exceeded. Please retry in 28.77s.", 0), 30.77)
    self.assertEqual(f("Incomplete JSON segment at the end", 20), 300)
    self.assertIsNone(f("429 RESOURCE_EXHAUSTED requests per day", 0))
    self.assertIsNone(f("400 INVALID_ARGUMENT: bad tool schema", 0))


  def test_register_duties(self):
    import json, subprocess, sys, tempfile
    with tempfile.TemporaryDirectory() as d:
      d = pathlib.Path(d)
      (d / "p").mkdir()
      (d / "p/QA-07_plan.md").write_text(
          "# QA-07\n" + "".join(f"{i}.1 Text {i}.\n" for i in range(1, 6))
          + "6.1 The log is issued and is not negotiable.\n"
          "6.2 The weld shall be 5 mm. See 10 CFR 50.12(a)(1).\n"
          "6.3 This is a note.\n")
      (d / "p/10_CFR_50_12.md").write_text(
          "(a) General. (1) Work shall be braced.\n(2) Tools shall be clean.\n"
          "(b) Scope. Notes only.\n")
      (d / "constraint_register.csv").write_text(
          "requirement,document,clause,value,unit\nweld,QA-07,6.2,5,mm\n"
          "scope,10 CFR 50.12,(b),x,\n")
      tool = str(ROOT / "ptools")
      subprocess.run([sys.executable, f"{tool}/doc_index.py", "build",
                      str(d / "p"), "--out", str(d / "ix")], check=True,
                     capture_output=True)
      out = subprocess.run(
          [sys.executable, f"{tool}/check_register.py",
           str(d / "constraint_register.csv"), "--out", str(d / "ix")],
          capture_output=True, text=True, check=True).stdout
    self.assertIn("3 clauses", out)
    lines = [l for l in out.splitlines() if l.startswith("- ")]
    self.assertTrue(lines[0].startswith("- 10_CFR_50_12.md (a)(1):"), out)
    self.assertIn("QA-07_plan.md 6.1:", out)
    self.assertNotIn(" 6.2:", out)
    self.assertNotIn(" 6.3:", out)


  def test_context_trim(self):
    import shutil, subprocess
    if not shutil.which("node"):
      self.skipTest("node is not installed")
    code = """
import {trim, toCut} from './context-trim.ts';
const call = (n, size) => [
  {role: 'assistant', content: [{type: 'text', text: 'call ' + n}]},
  {role: 'toolResult', content: [{type: 'text', text: String(n % 10).repeat(size)}]}];
const all = Array.from({length: 60}, (_, n) => call(n, 16000)).flat();
let cuts = 0, last = 0, max = 0;
for (let n = 2; n <= all.length; n += 2) {
  const size = toCut(all.slice(0, n), 100000).size;
  if (size < last) throw new Error('the cut point went back');
  if (size > last) cuts++;
  last = size;
  const sent = trim(all.slice(0, n), 100000) ?? all.slice(0, n);
  max = Math.max(max, JSON.stringify(sent).length / 3);
  for (const m of sent.slice(-20)) if (m.role === 'toolResult' && m.content[0].text.length !== 16000) throw new Error('a recent result was cut');
}
const small = Array.from({length: 60}, (_, n) => call(n, 1000)).flat();
if (trim(small, 100000)) throw new Error('a small context was cut');
console.log(cuts, Math.round(max));
"""
    r = subprocess.run(["node", "--experimental-strip-types", "--input-type=module",
                        "-e", code], cwd=ROOT, capture_output=True, text=True)
    self.assertEqual(r.returncode, 0, r.stderr)
    cuts, largest = map(int, r.stdout.split())
    self.assertLessEqual(cuts, 5)
    self.assertLess(largest, 110000)


if __name__ == "__main__":
  unittest.main()
