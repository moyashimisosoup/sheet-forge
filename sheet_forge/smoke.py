"""Packaged GUI smoke test, synthetic input only; no external services."""
import tempfile
from unittest.mock import patch
from pathlib import Path
import tkinter as tk
from sheet_forge.gui import StudioApp
from sheet_forge.core import save_candidate
from sheet_forge.studio import load_project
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
            if not app.project or app.page!=1:
                raise RuntimeError("Load failed")
            assert all(r.approved_label for r in app.rules.values())
            app.rows.set("3")
            with patch('sheet_forge.gui.messagebox.showerror',side_effect=RuntimeError('GUI error')),patch('sheet_forge.gui.messagebox.askyesno',return_value=True):
                app.preview()
            if app.candidate is None or app.report["status"]!="review_required":
                raise RuntimeError("Preview failed")
            if str(app.save_btn.cget("state"))!="normal":
                raise RuntimeError("Save button unavailable after verified preview")
            save_candidate(app.candidate,dest)
            result=load_workbook(dest)
            try:
                assert result.active["B3"].value=="氏名"
                assert result.active["C4"].value=="AA-0000"
            finally:
                result.close()
            app.reset()
            if app.candidate is not None:
                raise RuntimeError("Reset failed")
            # Drive the actual GUI selection, preview, masked source and per-table rules.
            multi=Path(d)/"multi.xlsx"
            w=Workbook();s=w.active
            s["A1"]="管理ID";s["A2"]="ZZ-1001";s["A3"]="ZZ-1002"
            s["C1"]="区分";s["C2"]="SyntheticChoiceOne";s["C3"]="SyntheticChoiceTwo"
            s["A6"]="備考";s["A7"]="SyntheticNote"
            w.save(multi);w.close()
            project=load_project(multi,{1:["A1:A3","C1:C3","A6:A7"]})
            app.path=multi;app.project=project;app.populate()
            app.sheets.selection_clear(0,"end");app.sheets.selection_set(1);app.choose_sheet()
            assert app.active.key==project.regions[1].key
            values=app.source_table.item(app.source_table.get_children()[1],"values")
            assert "SyntheticChoiceOne" not in str(values)
            app.show_source.set(True);app.render_source()
            values=app.source_table.item(app.source_table.get_children()[1],"values")
            assert "SyntheticChoiceOne" in str(values)
            app.region_count.set("4");app.apply_region_count()
            app.same_rows.set(True)
            app.category_count.set("4");app.kind.set("選択肢");app.apply()
            with patch("sheet_forge.gui.messagebox.showerror",side_effect=RuntimeError("GUI multi preview error")),patch("sheet_forge.gui.messagebox.askyesno",return_value=True):
                app.preview()
            assert app.candidate and app.report["regions"]==3
            assert app.report["generated_rows"]==[2,4,1]
            assert app.report["sheets"]==1
            assert app.page==2
            app.output_choice.current(1);app.render_output()
            shown=str([app.output_table.item(i,"values") for i in app.output_table.get_children()])
            assert "SyntheticChoiceOne" not in shown
            assert "Group-4" in shown
            assert "schema_version" not in shown
            app.reset()
            assert app.page==0 and not app.show_source.get() and not app.source_table.get_children()
            assert not app.output_table.get_children()
            app.open_project(p)
            app.table.selection_set(app.table.get_children());app.kind.set("数値");app.parameters.set("1,3,0");app.keep.set(False);app.apply()
            assert len(app.rules)==2 and all(r.kind=="number" for r in app.rules.values())
            with patch("sheet_forge.gui.messagebox.askyesno",return_value=True):app.batch_labels(True)
            assert all(r.approved_label for r in app.rules.values())
            app.batch_labels(False);assert not any(r.approved_label for r in app.rules.values())
            app.default_headers.set(True);app.change_header_defaults();assert all(r.approved_label for r in app.rules.values())
            app.mode.set("機密構造保護");app.change_mode()
            with patch("sheet_forge.gui.messagebox.showerror",side_effect=RuntimeError("Protected GUI error")):app.preview()
            assert app.candidate and app.report["generated_rows"]==[10]
            assert app.report["output_schema"]["sheets"][0]["fields"][0]["label"]=="Field_001"
            app.mode.set("標準");app.change_mode()
            app.preview()
            assert app.candidate and app.page==2
            with patch.object(app,"export_reminder",return_value=False),patch("sheet_forge.gui.filedialog.asksaveasfilename") as save_dialog:
                app.save();save_dialog.assert_not_called()
            # Inspect the real shared dialog widgets, without entering a modal loop.
            def dialog_widgets(widget):
                for child in widget.winfo_children():
                    yield child
                    yield from dialog_widgets(child)
            def inspect_dialog(dialog,button_text,skip=False):
                widgets=list(dialog_widgets(dialog))
                labels=[str(widget.cget("text")) for widget in widgets if widget.winfo_class() in ("Label","TLabel")]
                assert "通常の利用例" in labels
                assert "値がダミーでも注意が必要な例" in labels
                assert not any("合否判定" in label or "入学選考" in label for label in labels)
                if skip:
                    next(widget for widget in widgets if widget.winfo_class()=="TCheckbutton").invoke()
                next(widget for widget in widgets if widget.winfo_class()=="TButton" and widget.cget("text")==button_text).invoke()
            app.hide_reminder=False
            with patch.object(tk.Toplevel,"wait_window",lambda dialog:inspect_dialog(dialog,"キャンセル")):
                assert not app.export_reminder()
            with patch.object(tk.Toplevel,"wait_window",lambda dialog:inspect_dialog(dialog,"保存へ進む",True)),patch("sheet_forge.gui.export_preferences.set_hidden") as preference:
                assert app.export_reminder()
                preference.assert_called_once_with(True)
            assert app.hide_reminder and app.export_reminder()
            with patch.object(tk.Toplevel,"wait_window",lambda dialog:inspect_dialog(dialog,"閉じる")):
                app.sharing_help()
            with patch("sheet_forge.gui.export_preferences.set_hidden") as preference:
                app.restore_reminder()
                preference.assert_called_once_with(False)
            assert not app.hide_reminder
            schema_path=Path(d)/"structure.json"
            import json
            schema_path.write_text(json.dumps(app.report["output_schema"]),encoding="utf-8")
            app.reset();app.open_schema(schema_path)
            assert app.project and app.path is None and app.same_rows.get()
            assert str(app.edit_layout_btn.cget("state"))=="disabled"
            app.preview();assert app.candidate and app.page==2
            app.reset()
            from sheet_forge.evaluation_feed import Evaluation
            with patch("sheet_forge.gui.messagebox.askyesno",return_value=True),patch("sheet_forge.gui.webbrowser.open",return_value=True) as browser,patch("sheet_forge.gui.messagebox.showinfo"):
                app.open_evaluation_page(Evaluation("0.1.9",123,234,"sha256:"+"a"*64,2000).url)
                assert browser.call_count==1
                app.open_project(p);app.open_evaluation_page()
                assert browser.call_count==1
            app.reset()
            # New in-app retrieval is explicit; no network while a workbook is open.
            offer=Evaluation("0.1.11",123,234,"sha256:"+"a"*64,2000)
            with patch("sheet_forge.gui.evaluation_feed.download") as retrieve:
                app.open_project(p)
                app.download_evaluation(offer)
                retrieve.assert_not_called()
                app.reset()
            p2=Path(d)/"decision.xlsx";w=Workbook();w.active.append(["合否判定"]);w.active.append(["Synthetic"]);w.save(p2);w.close()
            app.open_project(p2);assert str(app.generate_btn.cget("state"))=="disabled"
            app.mode.set("機密構造保護");app.change_mode()
            with patch("sheet_forge.gui.messagebox.showerror") as err:app.preview();assert err.called
            assert app.candidate is None
            app.hide_reminder=True
            with patch("sheet_forge.gui.messagebox.showerror"):assert not app.export_reminder()
            app.reset()
        finally:
            root.destroy()
