"""Regression checks for ZIP delivery without task data."""

from pathlib import Path
import tempfile
import unittest
import zipfile

from ptools import package_output
import zip_deliverable


class ZipDeliverableTest(unittest.TestCase):
    def test_exact_members_from_instruction(self):
        result = zip_deliverable.detect(
            "Read `task.md`. Write **`output/submission.zip`** containing "
            "exactly these two files:\n**1. `summary.md`** — results\n"
            "**2. `data.csv`** — measurements",
            "/filesystem/project",
        )
        self.assertEqual(result.target, "/filesystem/project/output/submission.zip")
        self.assertEqual(result.members, ("summary.md", "data.csv"))

    def test_refuses_to_replace_archive_when_author_file_is_missing(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            draft = root / "draft"
            draft.mkdir()
            (draft / "summary.md").write_text("Recorded results.", encoding="utf-8")
            target = root / "out" / "submission.zip"
            package_output.package(target, ("summary.md",), draft)
            original = target.read_bytes()
            with self.assertRaisesRegex(ValueError, "data.csv"):
                package_output.package(target, ("summary.md", "data.csv"), draft)
            self.assertEqual(target.read_bytes(), original)
            (draft / "data.csv").write_text("day,total\n1,5\n", encoding="utf-8")
            package_output.package(target, ("summary.md", "data.csv"), draft)
            package_output.verify(target, ("summary.md", "data.csv"))

    def test_rejects_archive_path_traversal(self):
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "submission.zip"
            with zipfile.ZipFile(target, "w") as archive:
                archive.writestr("../summary.md", "data")
            with self.assertRaisesRegex(ValueError, "unsafe"):
                package_output.verify(target, ())

    def test_renders_authored_sources_before_packaging(self):
        from io import BytesIO
        from openpyxl import load_workbook

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            draft = root / "draft"
            draft.mkdir()
            (draft / "schedule.xlsx.json").write_text(
                '{"Loads":[["scenario","load_kN"],["Example",2.5]]}',
                encoding="utf-8",
            )
            (draft / "calculations.pdf.md").write_text(
                "# Verification\n## Method\nThe measured load is 2.5 kN. "
                "For the supplied 2 m span the product is 5 kN·m.",
                encoding="utf-8",
            )
            target = root / "output" / "submission.zip"
            members = ("schedule.xlsx", "calculations.pdf")
            package_output.package(target, members, draft)
            with zipfile.ZipFile(target) as archive:
                self.assertEqual(set(archive.namelist()), set(members))
                with BytesIO(archive.read("schedule.xlsx")) as data:
                    book = load_workbook(data, read_only=True)
                    self.assertEqual(book["Loads"]["B2"].value, 2.5)
                    book.close()
                self.assertTrue(archive.read("calculations.pdf").startswith(b"%PDF-"))
            spreadsheet_source = draft / "schedule.xlsx.json"
            spreadsheet_source.write_text(
                '{"Loads":[["scenario","load_kN"],["Example",3.0]]}',
                encoding="utf-8",
            )
            package_output.package(target, members, draft)
            with zipfile.ZipFile(target) as archive:
                with BytesIO(archive.read("schedule.xlsx")) as data:
                    book = load_workbook(data, read_only=True)
                    self.assertEqual(book["Loads"]["B2"].value, 3.0)
                    book.close()
