"""Confirm that the exported task file is the requested, readable ZIP."""

import argparse
from pathlib import Path
from zipfile import ZipFile, is_zipfile

from ptools.package_output import verify
from zip_deliverable import detect


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("task_dir", type=Path)
    parser.add_argument("artifact_dir", type=Path)
    args = parser.parse_args()
    brief = (args.task_dir / "instruction.md").read_text(encoding="utf-8")
    delivery = detect(brief, "/filesystem")
    if not delivery:
        parser.error("the brief does not identify a unique output ZIP")
    files = args.artifact_dir / "files"
    archives = list(files.rglob(Path(delivery.target).name))
    if len(archives) != 1:
        parser.error(f"expected one exported {Path(delivery.target).name}, found {len(archives)}")
    verify(archives[0], delivery.members)
    with ZipFile(archives[0]) as archive:
        for member in archive.infolist():
            suffix = Path(member.filename).suffix.lower()
            if suffix == ".pdf" and not archive.open(member).read(5).startswith(b"%PDF-"):
                parser.error(f"{member.filename} is not a readable PDF")
            if suffix in (".xlsx", ".docx", ".pptx"):
                with archive.open(member) as raw:
                    if not is_zipfile(raw):
                        parser.error(f"{member.filename} is not a readable Office file")
    print(f"Confirmed ZIP integrity and member formats for {args.task_dir.name}.")


if __name__ == "__main__":
    main()
