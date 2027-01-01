"""Assemble authored deliverables and check archive structure in the task."""

import argparse
import os
from pathlib import Path, PurePosixPath
import stat
import tempfile
import zipfile

if __package__:
    from .render_outputs import materialize
else:
    from render_outputs import materialize

STAGING = Path("/tmp/ple-zip-draft")
MAX_BYTES = 95 * 1024 * 1024


def verify(path, required):
    if path.is_symlink() or not path.is_file():
        raise ValueError("archive missing or not a regular file")
    if path.stat().st_size > MAX_BYTES:
        raise ValueError("archive exceeds the artifact size limit")
    with zipfile.ZipFile(path) as archive:
        entries = archive.infolist()
        names = [entry.filename for entry in entries if not entry.is_dir()]
        if not names or len(names) != len(set(names)):
            raise ValueError("archive contains no files or duplicate file names")
        for entry in entries:
            path = PurePosixPath(entry.filename)
            if (path.is_absolute() or ".." in path.parts or "\\" in entry.filename
                    or stat.S_ISLNK(entry.external_attr >> 16)):
                raise ValueError("archive contains an unsafe member")
            if not entry.is_dir() and not entry.file_size:
                raise ValueError(f"empty member {entry.filename}")
        if required and set(names) != set(required):
            missing = sorted(set(required) - set(names))
            extra = sorted(set(names) - set(required))
            raise ValueError(f"missing members {missing}; unexpected members {extra}")
        if sum(entry.file_size for entry in entries) > 2 * MAX_BYTES:
            raise ValueError("archive expands beyond the validation size limit")
        if archive.testzip() is not None:
            raise ValueError("a member failed the ZIP checksum")


def package(target, required, staging=STAGING):
    if not required:
        raise ValueError("the brief gives no exact member list")
    if any(PurePosixPath(name).name != name or name in {"", ".", ".."}
           for name in required):
        raise ValueError("expected members must be plain file names")
    missing = []
    for name in required:
        file = staging / name
        materialize(file)
        if file.is_symlink() or not file.is_file() or not file.stat().st_size:
            missing.append(name)
    if missing:
        raise ValueError(f"missing authored files in {staging}: {', '.join(missing)}")
    if sum((staging / name).stat().st_size for name in required) > 2 * MAX_BYTES:
        raise ValueError("authored files exceed the validation size limit")
    target.parent.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(dir=target.parent, suffix=".partial")
    os.close(fd)
    temporary = Path(name)
    try:
        with zipfile.ZipFile(temporary, "w", zipfile.ZIP_DEFLATED) as archive:
            for name in required:
                archive.write(staging / name, name)
        verify(temporary, required)
        os.replace(temporary, target)
    finally:
        temporary.unlink(missing_ok=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("target", type=Path)
    parser.add_argument("members", nargs="*")
    parser.add_argument("--pack", action="store_true")
    parser.add_argument("--isolate-invalid", action="store_true")
    args = parser.parse_args()
    try:
        if args.pack:
            package(args.target, args.members)
        verify(args.target, args.members)
    except (OSError, ValueError, RuntimeError, zipfile.BadZipFile) as exc:
        print(f"ZIP ERROR: {exc}")
        marker = Path("/tmp/.ple_start")
        if (args.isolate_invalid and marker.is_file() and args.target.is_file()
                and not args.target.is_symlink()
                and args.target.stat().st_mtime_ns >= marker.stat().st_mtime_ns):
            rejected = STAGING / "rejected"
            rejected.mkdir(parents=True, exist_ok=True)
            os.replace(args.target, rejected / args.target.name)
            print("Moved structurally invalid output away from the submission path.")
        return 1
    print(f"ZIP OK: {args.target}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
