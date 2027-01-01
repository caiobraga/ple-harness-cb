import io
import os
import unittest
import zipfile
from unittest.mock import patch, AsyncMock
import extras
from ptools.engineering import compare_designs, reconcile


class Review(unittest.TestCase):
    def test_select(self):
        with patch.dict(os.environ, {}, clear=True):
            self.assertEqual(extras.audit_plan(["a.xlsx"]),["descartes"])
            self.assertEqual(extras.audit_plan(["model.ifc"]),["socrates"])
            self.assertEqual(extras.audit_plan(["a.md","b.pdf"]),["aristotle"])
            self.assertEqual(extras.audit_plan(["a.md"]),[])
            os.environ["PT_EXAMINERS"]="0"
            self.assertEqual(extras.audit_plan(["a.xlsx"]),[])

    def test_coverage(self):
        self.assertEqual(reconcile(["a","b"],["a","a"]),
                         dict(missing={"b":1},excess={"a":1}))

    def test_budget(self):
        best, reasons, n = compare_designs([1,3,4,2],lambda x:{"load":x-2},float,3)
        self.assertEqual((best[1],reasons,n),(3,{"load":1},3))
        self.assertIsNone(compare_designs([1],lambda x:{"load":-1},float)[0])
        with self.assertRaises(ValueError):
            compare_designs([1,2],lambda x:{str(x):1},float)

    def test_formula(self):
        ns = {}
        exec(extras.CHECK_SCRIPT.split("def csv_fault")[0],ns)
        buf=io.BytesIO()
        with zipfile.ZipFile(buf,"w") as archive:
            for name,formula in [('broken','SUM(#REF!)'),('ok','IF(A1,"#REF!",0)')]:
                archive.writestr(name,'<sheetData><row><c r="B9"><f>'+formula+'</f></c></row></sheetData>')
        with zipfile.ZipFile(buf) as archive:
            self.assertIn("B9 #REF!",ns["xlsx_cells_fault"](archive,["broken"]))
            self.assertEqual(ns["xlsx_cells_fault"](archive,["ok"]),"")


class Rollback(unittest.IsolatedAsyncioTestCase):
    async def test_restore_on_interruption(self):
        session=AsyncMock()
        with patch.object(extras,"backup",return_value=True), patch.object(
                extras,"fingerprints",side_effect=["before","after","before"]), patch.object(
                extras,"restore") as restore:
            with self.assertRaises(TimeoutError):
                await extras.audited_turn(session,["a"],AsyncMock(side_effect=TimeoutError()))
            restore.assert_awaited_once_with(session,["a"])

    async def test_incomplete_backup(self):
        turn=AsyncMock()
        with patch.object(extras,"backup",return_value=False), patch.object(
                extras,"fingerprints",return_value="before"):
            await extras.audited_turn(AsyncMock(),["a"],turn)
            turn.assert_not_awaited()
