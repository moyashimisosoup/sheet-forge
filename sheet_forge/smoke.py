"""Packaged GUI smoke test, synthetic input only; no external services."""
import tempfile
from unittest.mock import patch
from pathlib import Path
import tkinter as tk
from sheet_forge.gui import StudioApp
from sheet_forge.core import save_candidate
from openpyxl import Workbook, load_workbook

def run():
    with tempfile.TemporaryDirectory() as d:
        p=Path(d)/"synthetic.xlsx"
        dest=Path(d)/"candidate.xlsx"
        w=Workbook()
        s=w.active
        s["B3"]="氏名";s["C3"]="管理ID";s["B4"]="SyntheticInputCanary";s["C4"]="ZZ-0007"
        w.save(p);w.close()
        root=tk.Tk()
        root.withdraw()
        try:
            app=StudioApp(root)
            with patch('sheet_forge.gui.messagebox.showerror',side_effect=RuntimeError('GUI error')):
                app.open_project(p)
            if not app.project:
                raise RuntimeError("Load failed")
            app.rows.set("3")
            with patch('sheet_forge.gui.messagebox.showerror',side_effect=RuntimeError('GUI error')):
                app.preview()
            if app.candidate is None or app.report["status"]!="review_required":
                raise RuntimeError("Preview failed")
            if str(app.save_btn.cget("state"))!="disabled":
                raise RuntimeError("Missing review gate")
            app.review.set(True);app.refresh_save()
            if str(app.save_btn.cget("state"))!="normal":
                raise RuntimeError("Review gate failed")
            save_candidate(app.candidate,dest)
            result=load_workbook(dest)
            try:
                assert result.active["B3"].value=="Field_002"
                assert result.active["C4"].value=="AA-0000"
            finally:
                result.close()
            app.reset()
            if app.candidate is not None:
                raise RuntimeError("Reset failed")
        finally:
            root.destroy()
