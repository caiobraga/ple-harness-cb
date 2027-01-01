#!/usr/bin/env python3
"""Snapshot of the task's input files, and backups of deliverables.

Stdlib only; runs inside the task container.

  snapshot.py save ROOT [--out DIR] [--max-mb N]
      Records size and SHA-1 of every file under ROOT (output folders are
      skipped). If the files fit in --max-mb, it also copies them to DIR, so
      that a changed or deleted input can be restored.
  snapshot.py compare [--out DIR]
      Prints one line for each input that changed or was deleted since save.
  snapshot.py backup DIR PATH...
      Copies each existing PATH into DIR (for a rollback).
  snapshot.py restore DIR PATH...
      Copies each PATH back from DIR.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import sys

SKIP_DIRS = {"output", "outputs", ".git", "__pycache__", "node_modules"}


def sha1(path: str) -> str:
  h = hashlib.sha1()
  with open(path, "rb") as f:
    for block in iter(lambda: f.read(1 << 20), b""):
      h.update(block)
  return h.hexdigest()


def walk(root: str, out: str):
  """Regular files under root; unreadable entries are skipped."""
  out = os.path.abspath(out)
  for d, dirs, files in os.walk(root):
    dirs[:] = sorted(x for x in dirs if x not in SKIP_DIRS
                     and os.path.abspath(os.path.join(d, x)) != out)
    for name in sorted(files):
      p = os.path.join(d, name)
      if os.path.isfile(p) and not os.path.islink(p):
        yield p


def save(root: str, out: str, max_mb: float) -> None:
  os.makedirs(out, exist_ok=True)
  entries, total = {}, 0
  for p in walk(root, out):
    try:
      size = os.path.getsize(p)
      entries[p] = {"size": size, "sha1": sha1(p)}
      total += size
    except OSError:
      continue
  copied = total <= max_mb * 1e6
  if copied:
    for p in entries:
      dst = os.path.join(out, "files", p.lstrip("/"))
      os.makedirs(os.path.dirname(dst), exist_ok=True)
      try:
        shutil.copy2(p, dst)
      except OSError:
        entries[p]["nocopy"] = True
  with open(os.path.join(out, "manifest.json"), "w") as f:
    json.dump({"root": root, "copied": copied, "files": entries}, f)
  print(f"snapshot: {len(entries)} files, {total / 1e6:.1f} MB, "
        f"{'copied' if copied else 'hashes only'}")


def compare(out: str) -> None:
  try:
    with open(os.path.join(out, "manifest.json")) as f:
      man = json.load(f)
  except (OSError, ValueError):
    return
  for p, e in man["files"].items():
    can = man["copied"] and not e.get("nocopy")
    copy = os.path.join(out, "files", p.lstrip("/"))
    hint = f" (original copy: {copy})" if can else ""
    if not os.path.exists(p):
      print(f"DELETED {p}{hint}")
      continue
    try:
      if os.path.getsize(p) != e["size"] or sha1(p) != e["sha1"]:
        print(f"CHANGED {p}{hint}")
    except OSError:
      continue


def backup(out: str, paths: list[str]) -> None:
  for p in paths:
    if os.path.isfile(p) and os.path.getsize(p) > 0:
      dst = os.path.join(out, p.lstrip("/"))
      os.makedirs(os.path.dirname(dst), exist_ok=True)
      shutil.copy2(p, dst)
      print(f"BACKED UP {p}")


def restore(out: str, paths: list[str]) -> None:
  for p in paths:
    src = os.path.join(out, p.lstrip("/"))
    if os.path.isfile(src):
      os.makedirs(os.path.dirname(p) or "/", exist_ok=True)
      tmp = p + ".ple-restore"
      shutil.copy2(src, tmp)
      os.replace(tmp, p)  # atomic: a cut restore never leaves half a file
      print(f"RESTORED {p}")


def main() -> int:
  # file names that are not UTF-8 must not stop the run
  sys.stdout.reconfigure(errors="backslashreplace")
  ap = argparse.ArgumentParser()
  sub = ap.add_subparsers(dest="cmd", required=True)
  s = sub.add_parser("save")
  s.add_argument("root")
  s.add_argument("--out", default="/tmp/.ple_snapshot")
  s.add_argument("--max-mb", type=float, default=200)
  c = sub.add_parser("compare")
  c.add_argument("--out", default="/tmp/.ple_snapshot")
  for name in ("backup", "restore"):
    b = sub.add_parser(name)
    b.add_argument("dir")
    b.add_argument("paths", nargs="+")
  a = ap.parse_args()
  if a.cmd == "save":
    save(a.root, a.out, a.max_mb)
  elif a.cmd == "compare":
    compare(a.out)
  elif a.cmd == "backup":
    backup(a.dir, a.paths)
  else:
    restore(a.dir, a.paths)
  return 0


if __name__ == "__main__":
  sys.exit(main())
