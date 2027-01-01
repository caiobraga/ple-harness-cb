"""Hard limits of a design, checked on the delivered files.

Write /tmp/check_limits.py. It reopens the delivered files, computes each value
again, and compares it with the limit of the governing document:

    import sys; sys.path.insert(0, "/tmp/ptools")
    from limits import Limits
    L = Limits()
    L.at_most("motor load, unit 2", rows["M-2"]["kW"], 45.0, "kW", "DC-02 cl. 3.1")
    L.at_least("clear width, aisle B", width, 1.20, "m", "plan Rev C note 7")
    L.true("one connected network", groups == 1, "brief, section Constraints")
    L.objective("life-cycle cost", 1.83e6, "min", tried=4200)
    L.finish()

    L.not_binding("IEDS 4.9", "poles: no overhead line is delivered")

`source` names the document and the clause. finish() also lists the limits that
the project's documents state and that no line compares (limit_cover.py). The
value that you compare and the value that the deliverable reports must be the
same quantity: a table that shows a value above the limit fails. A typed number
in the place of the value checks nothing: finish() names those lines.

The harness runs the script again before the end of the task. A limit that
fails comes back to you with its line.
"""
import math
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))


def typed_values(path):
  """Names of the lines of a check whose value is a number typed in the script."""
  import ast
  with open(path) as f:
    tree = ast.parse(f.read())
  out = []
  for n in ast.walk(tree):
    if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and \
        n.func.attr in ("at_most", "at_least") and len(n.args) > 1:
      v = n.args[1]
      if isinstance(v, ast.UnaryOp):
        v = v.operand
      if isinstance(v, ast.Constant):
        out.append(str(getattr(n.args[0], "value", f"line {n.lineno}")))
  return out


class Limits:

  def __init__(self):
    self.lines, self.failed, self.goals = [], 0, 0
    self.limits, self.sources, self.dismissed = [], [], []

  def _add(self, ok, name, text, source):
    self.sources.append(str(source or ""))
    if not str(source or "").strip():
      ok, text = False, text + " (no source document)"
    self.failed += not ok
    self.lines.append(f"{'pass' if ok else 'FAIL'} | {name} | {text} | {source}")

  def _compare(self, name, value, limit, unit, source, sign):
    try:
      value, limit = float(value), float(limit)
    except (TypeError, ValueError):
      return self._add(False, name, f"not a number: {value!r}, limit {limit!r}", source)
    if not math.isfinite(value) or not math.isfinite(limit):
      return self._add(False, name, f"not finite: {value}, limit {limit}", source)
    self.limits.append(abs(limit))
    margin = sign * (limit - value)
    word = "at most" if sign > 0 else "at least"
    # A binary rounding residue is not a violation
    ok = margin >= -1e-9 * max(1.0, abs(limit))
    self._add(ok, name, f"{value:.6g} {unit}, {word} {limit:.6g} {unit}, "
              f"margin {margin:.4g}", source)

  def at_most(self, name, value, limit, unit, source):
    self._compare(name, value, limit, unit, source, 1)

  def at_least(self, name, value, limit, unit, source):
    self._compare(name, value, limit, unit, source, -1)

  def true(self, name, ok, source):
    self._add(bool(ok), name, "met" if ok else "not met", source)

  def not_binding(self, source, why):
    """A stated limit that does not bind this work, with the reason. It is not a pass."""
    if len(str(why or "").split()) < 3:
      raise ValueError(f"{source}: give the reason why the clause does not bind")
    self.dismissed.append(f"not binding | {source} | {why}")
    self.sources.append(str(source))

  def objective(self, name, value, sense, tried):
    """The quantity to optimize, and how many designs the search compared."""
    if sense not in ("min", "max"):
      raise ValueError("sense is 'min' or 'max'")
    self.goals += 1
    self.lines.append(f"OBJECTIVE | {name} | {float(value):.8g} ({sense}) | "
                      f"{int(tried)} designs compared")

  def finish(self):
    checked = len(self.lines) - self.goals
    for line in sorted(self.lines, key=lambda l: not l.startswith("FAIL")):
      print(line)
    print(*self.dismissed, sep="\n", end="\n" if self.dismissed else "")
    try:  # while a line fails, that line is the work to do
      import limit_cover
      if not self.failed:
        lines = limit_cover.report(self.limits, self.sources)
        lines += limit_cover.register_report(self.sources)
        print(*lines, sep="\n")
    except Exception as e:  # the list of gaps never hides the result
      print(f"(limit_cover: {type(e).__name__})")
    try:
      typed = typed_values(sys.argv[0])
      if typed:
        print(f"TYPED: {len(typed)} lines compare a number typed in this script, not "
              f"read from a delivered file: {'; '.join(typed[:8])}")
    except (OSError, SyntaxError, IndexError):
      pass
    print(f"LIMITS: {checked} checked, {self.failed} failed")
    sys.exit(1 if self.failed or not checked else 0)
