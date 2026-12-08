"""Tk desktop candidate. Synthetic fixtures only until acceptance."""
from __future__ import annotations
import io
import json
import threading
import queue
import os
from dataclasses import replace
import tkinter as tk
from tkinter import ttk, filedialog, messagebox
from pathlib import Path
from sheet_forge.core import save_candidate, KINDS, ForgeError
from openpyxl import load_workbook
from openpyxl.utils import get_column_letter
from sheet_forge.studio import load_project, scan_layouts, build, Rule
from sheet_forge.version import VERSION, TRUSTED_SIGNER_SHA256
from sheet_forge import update, private_feed
from sheet_forge.launcher import signal_ready
 
KINDS_JA = {"name":"氏名","kana":"フリガナ","email":"メール","phone":"電話",
"address":"住所","id":"ID","category":"選択肢","date":"日付","number":"数値",
"bool":"真偽値","text":"自由記述","blank":"空欄化","remove":"除外","retain":"元値を保持（要承認）","postal":"郵便番号","time":"時刻","datetime":"日時","sum":"合計式（合成列）"}
REVERSE = {v:k for k,v in KINDS_JA.items()}

class StudioApp:
    def __init__(self, root):
        self.root = root
        root.title(f"Sheet Forge {VERSION} | 評価版")
        self.pending_update=None
        self.update_busy=False
        self.input_busy=False
        self.notified_update=None
        self.online_candidate=None
        self.online_checked=None
        root.geometry("1180x780")
        root.minsize(900,650)
        self.path = None
        self.project = None
        self.rules = {}
        self.approved_sheets = set()
        self.selection = {}
        self.header_depths = {}
        self.region_rows = {}
        self.candidate = None
        self.report = None
        self.active = None
        self.editing = False
        style = ttk.Style(root)
        style.theme_use("clam")
        style.configure("TButton",padding=6)
        style.configure("Treeview",rowheight=27)
        style.configure("Heading.TLabel",font=("Segoe UI",16,"bold"))
        header=ttk.Frame(root,padding=(16,12)); header.pack(fill="x")
        ttk.Label(header,text="Sheet Forge",style="Heading.TLabel").pack(side="left")
        ttk.Label(header,text=f"v{VERSION} / 評価版 / 端末内処理").pack(side="right")
        self.auto_check=tk.BooleanVar(value=update.auto_enabled())
        self.online_check=tk.BooleanVar(value=update.online_enabled())
        menu=tk.Menu(root); um=tk.Menu(menu,tearoff=False)
        um.add_command(label="オンライン更新を確認",command=self.check_online)
        um.add_command(label="更新を確認（ローカル）",command=self.check_update)
        um.add_checkbutton(label="オンライン自動確認（GitHub認証済み端末）",variable=self.online_check,command=self.change_online)
        um.add_command(label="更新フォルダーを開く",command=self.open_updates)
        um.add_checkbutton(label="起動時・待機時に更新候補を自動確認",variable=self.auto_check,command=self.change_auto)
        menu.add_cascade(label="更新",menu=um); root.configure(menu=menu)
        root.after(1200,self.auto_tick)
        tools=ttk.Frame(root,padding=(16,4)); tools.pack(fill="x")
        ttk.Button(tools,text="Excelを開く",command=self.open).pack(side="left")
        ttk.Button(tools,text="リセット",command=self.reset).pack(side="left",padx=5)
        ttk.Label(tools,text="生成行数").pack(side="left",padx=(16,4))
        self.rows=tk.StringVar(value="10")
        ttk.Spinbox(tools,from_=0,to=1000,textvariable=self.rows,width=7).pack(side="left")
        self.rows.trace_add("write",lambda *_:self.invalidate())
        self.same_rows=tk.BooleanVar(value=False)
        ttk.Checkbutton(tools,text="元の行数",variable=self.same_rows,command=self.invalidate).pack(side="left",padx=4)
        self.palette=tk.BooleanVar(value=False)
        self.coordinates=tk.BooleanVar(value=True)
        ttk.Checkbutton(tools,text="セル位置を維持",variable=self.coordinates,command=self.invalidate).pack(side="left",padx=8)
        ttk.Button(tools,text="生成プレビュー",command=self.preview).pack(side="right")
        self.save_btn=ttk.Button(tools,text="候補を保存",command=self.save,state="disabled")
        self.save_btn.pack(side="right",padx=6)
        self.schema_btn=ttk.Button(tools,text="構造JSON保存",command=self.save_schema,state="disabled")
        self.schema_btn.pack(side="right")
        pane=ttk.Panedwindow(root,orient="horizontal"); pane.pack(fill="both",expand=True,padx=16,pady=8)
        left=ttk.Frame(pane,padding=6); pane.add(left,weight=1)
        center=ttk.Frame(pane,padding=6); pane.add(center,weight=5)
        ttk.Label(left,text="シート / 表領域").pack(anchor="w")
        self.sheets=tk.Listbox(left,exportselection=False,height=8,width=22)
        self.sheets.pack(fill="both",expand=True,pady=5)
        self.sheets.bind("<<ListboxSelect>>",self.choose_sheet)
        self.range_var=tk.StringVar()
        ttk.Label(left,text="範囲（例 B3:F20）").pack(anchor="w")
        ttk.Entry(left,textvariable=self.range_var).pack(fill="x")
        self.depth_var=tk.StringVar(value="1")
        ttk.Label(left,text="見出しの行数 (1〜5)").pack(anchor="w",pady=(6,0))
        ttk.Spinbox(left,from_=1,to=5,textvariable=self.depth_var,width=6).pack(anchor="w")
        ttk.Button(left,text="範囲を再解析",command=self.reselect).pack(fill="x",pady=5)
        ttk.Button(left,text="表を追加・選択",command=self.edit_layout).pack(fill="x",pady=3)
        ttk.Label(left,text="表ごとの行数（空欄=共通設定）").pack(anchor="w",pady=(8,0))
        self.region_count=tk.StringVar()
        ttk.Entry(left,textvariable=self.region_count,width=8).pack(anchor="w")
        ttk.Button(left,text="表の行数を適用",command=self.apply_region_count).pack(fill="x",pady=3)
        ttk.Checkbutton(left,text="配色を近似再現",variable=self.palette,command=self.invalidate).pack(anchor="w")
        self.keep_sheet=tk.BooleanVar()
        ttk.Checkbutton(left,text="元シート名を保持（要確認）",variable=self.keep_sheet,command=self.sheet_approval).pack(anchor="w")
        self.tabs=ttk.Notebook(center); self.tabs.pack(fill="both",expand=True)
        fields=ttk.Frame(self.tabs); result=ttk.Frame(self.tabs)
        source=ttk.Frame(self.tabs)
        self.tabs.add(fields,text="生成規則"); self.tabs.add(source,text="元表（端末内）"); self.tabs.add(result,text="出力プレビュー")
        self.show_source=tk.BooleanVar(value=False)
        ttk.Checkbutton(source,text="元のセル値を画面に表示（端末内のみ）",variable=self.show_source,command=self.render_source).pack(anchor="w",pady=4)
        source_grid=ttk.Frame(source);source_grid.pack(fill="both",expand=True)
        self.source_table=ttk.Treeview(source_grid,show="headings",height=14)
        sy=ttk.Scrollbar(source_grid,orient="vertical",command=self.source_table.yview)
        sx=ttk.Scrollbar(source_grid,orient="horizontal",command=self.source_table.xview)
        self.source_table.configure(yscrollcommand=sy.set,xscrollcommand=sx.set)
        self.source_table.grid(row=0,column=0,sticky="nsew");sy.grid(row=0,column=1,sticky="ns");sx.grid(row=1,column=0,sticky="ew")
        source_grid.rowconfigure(0,weight=1);source_grid.columnconfigure(0,weight=1)
        ttk.Label(source,text="選択範囲の先頭30行。非表示行・列は除外。元データは出力しません。").pack(anchor="w")
        self.table=ttk.Treeview(fields,columns=("source","label","kind","pattern","keep","link"),show="headings",height=11)
        for k,n,w in [("source","列",45),("label","元見出し（端末内）",150),("kind","生成型",100),("pattern","ID形式",100),("keep","見出し保持",85),("link","連動グループ",100)]:
            self.table.heading(k,text=n); self.table.column(k,width=w,minwidth=35)
        table_scroll=ttk.Scrollbar(fields,orient="vertical",command=self.table.yview)
        self.table.configure(yscrollcommand=table_scroll.set)
        table_scroll.pack(side="right",fill="y")
        self.table.pack(fill="both",expand=True,side="top")
        self.table.bind("<<TreeviewSelect>>",self.choose_field)
        edit=ttk.LabelFrame(fields,text="選択列の規則",padding=8); edit.pack(fill="x",pady=8)
        self.kind=tk.StringVar(value="自由記述"); self.pattern=tk.StringVar()
        self.keep=tk.BooleanVar(); self.link=tk.StringVar()
        ttk.Label(edit,text="生成型").grid(row=0,column=0,sticky="w")
        ttk.Combobox(edit,state="readonly",textvariable=self.kind,values=list(KINDS_JA.values()),width=14).grid(row=1,column=0,sticky="ew",padx=(0,8))
        ttk.Label(edit,text="ID形式 D=数字 U/L=英字").grid(row=0,column=1,sticky="w")
        ttk.Entry(edit,textvariable=self.pattern,width=22).grid(row=1,column=1,sticky="ew",padx=(0,8))
        ttk.Label(edit,text="ID連動グループ").grid(row=0,column=2,sticky="w")
        ttk.Entry(edit,textvariable=self.link,width=14).grid(row=1,column=2,sticky="ew")
        ttk.Checkbutton(edit,text="この元見出しを保持（機密なしと確認）",variable=self.keep).grid(row=2,column=0,columnspan=2,sticky="w",pady=5)
        ttk.Button(edit,text="選択列に適用",command=self.apply).grid(row=2,column=2,sticky="e")
        batch=ttk.Frame(edit);batch.grid(row=8,column=0,columnspan=3,sticky="ew",pady=(5,0))
        ttk.Button(batch,text="選択見出しを保持",command=lambda:self.batch_labels(True)).pack(side="left")
        ttk.Button(batch,text="選択見出しを一般化",command=lambda:self.batch_labels(False)).pack(side="left",padx=5)
        ttk.Label(batch,text="Ctrl/Shiftで複数列を選択").pack(side="left",padx=5)
        self.category_count=tk.StringVar(value="3")
        ttk.Label(edit,text="架空の選択肢数 (1〜32)").grid(row=3,column=0,sticky="w")
        ttk.Spinbox(edit,from_=1,to=32,textvariable=self.category_count,width=7).grid(row=3,column=1,sticky="w")
        self.role=tk.StringVar(value="行連動")
        ttk.Label(edit,text="ID連動の種類").grid(row=4,column=0,sticky="w")
        ttk.Combobox(edit,state="readonly",textvariable=self.role,values=["行連動","主キー","参照キー"],width=14).grid(row=4,column=1,sticky="w")
        self.parameters=tk.StringVar(value="")
        self.blank_every=tk.StringVar(value="0")
        ttk.Label(edit,text="空欄間隔（0=なし）").grid(row=5,column=0,sticky="w")
        ttk.Spinbox(edit,from_=0,to=1000,textvariable=self.blank_every,width=7).grid(row=5,column=1,sticky="w")
        ttk.Label(edit,text="詳細規則（任意）").grid(row=6,column=0,sticky="w")
        ttk.Entry(edit,textvariable=self.parameters,width=35).grid(row=6,column=1,columnspan=2,sticky="ew")
        ttk.Label(edit,text="数値: -10,100,2 / 日付: 2000-01-01,2000-12-31 / 合計: A,B（元列記号）",wraplength=570).grid(row=7,column=0,columnspan=3,sticky="w")
        self.preview_text=tk.Text(result,wrap="none",state="disabled",font=("Consolas",10))
        yscroll=ttk.Scrollbar(result,orient="vertical",command=self.preview_text.yview)
        self.preview_text.configure(yscrollcommand=yscroll.set)
        yscroll.pack(side="right",fill="y")
        self.preview_text.pack(fill="both",expand=True)
        self.preview_text.configure(takefocus=True)
        self.review=tk.BooleanVar()
        ttk.Checkbutton(result,text="保持した元値も含め、出力全体を別途確認する必要があることを理解した",variable=self.review,command=self.refresh_save).pack(anchor="w",pady=5)
        self.status=tk.StringVar(value="架空のExcelで評価してください。実データは使用しないでください。")
        ttk.Label(root,textvariable=self.status,padding=(16,8),wraplength=1000).pack(fill="x")

    def change_online(self):
        if self.online_check.get() and not messagebox.askyesno("更新通信","GitHub CLIの既存認証を使ってPrivate配布版を確認します。Excelを開いていない時のみ通信し、Excelの情報は送信しません。有効にしますか？"):
            self.online_check.set(False)
        try: update.set_online(self.online_check.get())
        except Exception:
            self.online_check.set(False)
            messagebox.showerror("更新設定","設定を保存できません。")

    def check_online(self, automatic=False):
        if self.project is not None or self.update_busy or self.input_busy:
            if not automatic: messagebox.showinfo("更新","作業を保存し、リセットしてください。")
            return
        if not update.installed():
            if not automatic: messagebox.showinfo("更新","インストール済みの現行版から使用してください。")
            return
        if not automatic and not self.online_check.get():
            if not messagebox.askyesno("更新通信","GitHub CLIの既存認証を使って更新情報を取得しますか？ Excel情報は送信しません。"): return
        self.update_busy=True
        self.status.set("オンライン更新を確認しています…")
        q=queue.Queue()
        def worker():
            try: q.put((True,private_feed.check()))
            except Exception:q.put((False,None))
        def poll():
            try:ok,c=q.get_nowait()
            except queue.Empty:
                self.root.after(100,poll);return
            self.update_busy=False
            if not ok:
                self.status.set("更新確認不可。GitHub CLIの導入・認証・通信を確認してください。")
                return
            self.online_candidate=c
            if c is None:
                self.status.set("新しい配布版はありません。");return
            self.status.set(f"更新候補 {c.version} が見つかりました。")
            if automatic:return
            if not TRUSTED_SIGNER_SHA256:
                messagebox.showwarning("更新保留","署名の信頼設定が未整備です。更新の取得・適用は保留します。");return
            if messagebox.askyesno("更新確認",f"v{c.version} を取得し署名を確認して更新しますか？"):
                self.download_online(c)
        threading.Thread(target=worker,daemon=True).start()
        self.root.after(100,poll)

    def download_online(self,c):
        if self.project is not None or self.update_busy or self.input_busy:return
        self.update_busy=True
        q=queue.Queue()
        self.status.set("更新ファイルを取得・検証しています…")
        def worker():
            try:q.put((True,update.stage(private_feed.download(c))))
            except Exception:q.put((False,None))
        def poll():
            try:ok,p=q.get_nowait()
            except queue.Empty:
                self.root.after(100,poll);return
            self.update_busy=False
            if ok and self.project is None:
                self.pending_update=p
                self.root.destroy()
            else:
                self.status.set("更新を停止しました。現在の版を維持します。")
                messagebox.showerror("更新停止","通信、サイズ、ハッシュまたは署名を確認できませんでした。")
        threading.Thread(target=worker,daemon=True).start()
        self.root.after(100,poll)

    def change_auto(self):
        try: update.set_auto(self.auto_check.get())
        except Exception:
            self.auto_check.set(False)
            messagebox.showerror("更新設定","設定を保存できません。")

    def open_updates(self):
        if self.project is not None:
            messagebox.showinfo("更新","先に作業を保存し、リセットしてください。"); return
        try: os.startfile(str(update.inbox()))
        except Exception: messagebox.showerror("更新","更新フォルダーを開けません。")

    def auto_tick(self):
        if self.auto_check.get() and self.project is None and not self.update_busy and not self.input_busy:
            try:
                if update.installed():
                    p=update.discover(update.inbox())
                    if p and p.name!=self.notified_update:
                        self.notified_update=p.name
                        self.status.set("新しいローカル更新候補があります。更新メニューから確認してください。")
            except Exception: pass
        import time
        if self.online_check.get() and self.project is None and not self.update_busy and not self.input_busy and (self.online_checked is None or time.monotonic()-self.online_checked>3600):
            self.online_checked=time.monotonic()
            self.check_online(automatic=True)
        self.root.after(60000,self.auto_tick)

    def check_update(self):
        if self.project is not None or self.update_busy or self.input_busy:
            messagebox.showinfo("更新","先に作業を保存し、リセットしてください。"); return
        try:
            if not update.installed():
                messagebox.showinfo("更新","インストール済みの現行版から使用してください。"); return
            p=update.discover(update.inbox())
        except Exception:
            messagebox.showerror("更新","更新フォルダーを確認できません。"); return
        if p is None:
            messagebox.showinfo("更新","新しいローカル更新候補はありません。"); return
        if not TRUSTED_SIGNER_SHA256:
            messagebox.showwarning("更新保留","正式署名の信頼設定が未整備です。未署名の自動適用は行いません。"); return
        if not messagebox.askyesno("更新確認","候補の署名と版を検証し、正常ならアプリを閉じてインストーラーを開始しますか？"):
            return
        self.update_busy=True
        dialog=tk.Toplevel(self.root)
        dialog.title("更新の検証"); dialog.transient(self.root); dialog.grab_set()
        dialog.protocol("WM_DELETE_WINDOW",lambda:None)
        ttk.Label(dialog,text="署名を確認しています…",padding=20).pack()
        progress=ttk.Progressbar(dialog,mode="indeterminate",length=240)
        progress.pack(padx=20,pady=12);progress.start(12)
        result=queue.Queue()
        def worker():
            try: result.put((True,update.stage(p)))
            except Exception: result.put((False,None))
        def poll():
            try: ok,path=result.get_nowait()
            except queue.Empty:
                self.root.after(100,poll);return
            self.update_busy=False
            progress.stop();dialog.grab_release();dialog.destroy()
            if ok and self.project is None:
                self.pending_update=path
                self.root.destroy()
            else: messagebox.showerror("更新停止","署名、配布元またはバージョンを確認できません。現在の版を維持します。")
        threading.Thread(target=worker,daemon=True).start()
        self.root.after(100,poll)

    def invalidate(self):
        self.candidate=None; self.report=None
        if hasattr(self,"review"):
            self.review.set(False)
        if hasattr(self,"save_btn"):
            self.save_btn.configure(state="disabled")
        if hasattr(self,"preview_text"):
            self.preview_text.configure(state="normal")
            self.preview_text.delete("1.0","end")
            self.preview_text.configure(state="disabled")

    def refresh_save(self):
        self.save_btn.configure(state="normal" if self.candidate is not None and self.review.get() else "disabled")

    def reset(self):
        self.invalidate(); self.path=None; self.project=None; self.rules={}; self.approved_sheets=set()
        self.selection={}; self.header_depths={}; self.region_rows={}; self.active=None
        self.show_source.set(False);self.render_source()
        self.sheets.delete(0,"end"); self.table.delete(*self.table.get_children())
        self.range_var.set(""); self.keep_sheet.set(False)
        self.schema_btn.configure(state="disabled")
        self.status.set("リセットしました。")

    def open(self):
        if self.update_busy:
            messagebox.showinfo("更新","更新処理中はExcelを開けません。"); return
        self.input_busy=True
        try:
            p=filedialog.askopenfilename(filetypes=[("Excel workbook","*.xlsx")])
            if p:self.open_project(Path(p))
        finally:self.input_busy=False

    def open_project(self,p):
        if self.update_busy:return
        previous=self.input_busy
        self.input_busy=True
        try:
            self.reset()
            try:
                candidate=load_project(Path(p))
            except Exception:
                candidate=self.manual_layout(Path(p))
                if candidate is None: return
            self.path=Path(p); self.project=candidate
            self.populate()
            self.status.set("元見出しは端末内だけに表示します。初期値はすべて一般化です。")
        finally:self.input_busy=previous

    def edit_layout(self):
        if not self.path or self.update_busy:return
        self.input_busy=True
        try:
            candidate=self.manual_layout(self.path)
            if candidate is not None:
                self.invalidate();self.project=candidate;self.rules={};self.approved_sheets=set();self.region_rows={};self.show_source.set(False);self.populate()
                self.status.set("表範囲を更新しました。保持承認・生成規則はリセットしました。")
        finally:self.input_busy=False

    def manual_layout(self,path):
        try: layouts=scan_layouts(path)
        except Exception:
            messagebox.showerror("読み込み停止","対応形式・サイズを確認してください。");return None
        dialog=tk.Toplevel(self.root);dialog.title("表範囲を指定");dialog.transient(self.root);dialog.grab_set()
        ttk.Label(dialog,text="表範囲をカンマ区切りで指定（例 A1:C10,E1:G8）。見出し行数も同じ順番で指定。",padding=10).pack()
        frame=ttk.Frame(dialog,padding=8);frame.pack(fill="both",expand=True)
        entries=[]
        for i,(idx,title,box) in enumerate(layouts):
            regs=[r for r in self.project.regions if r.sheet==idx] if self.project else []
            enabled=tk.BooleanVar(value=bool(regs) if self.project else True)
            rng=tk.StringVar(value=",".join(f"{get_column_letter(r.left)}{r.top}:{get_column_letter(r.right)}{r.bottom}" for r in regs) if regs else box)
            depth=tk.StringVar(value=",".join(str(r.header_depth) for r in regs) if regs else "1")
            ttk.Checkbutton(frame,text=title,variable=enabled).grid(row=i,column=0,sticky="w")
            ttk.Entry(frame,textvariable=rng,width=36).grid(row=i,column=1,padx=4)
            ttk.Entry(frame,textvariable=depth,width=14).grid(row=i,column=2,padx=4)
            entries.append((idx,enabled,rng,depth))
        result=[]
        def suggest():
            try:
                choices={i:items for i,_,items in scan_layouts(path,proposals=True)}
                for i,e,r,h in entries:
                    if e.get() and i in choices:
                        r.set(",".join(a for a,b in choices[i]));h.set(",".join(str(b) for a,b in choices[i]))
            except Exception:messagebox.showerror("候補","表候補を解析できません。手動指定してください。",parent=dialog)
        ttk.Button(dialog,text="表範囲の候補を提案",command=suggest).pack(pady=4)
        ttk.Label(dialog,text="候補は空白行・空白列やExcelテーブルから推定します。解析前に範囲を確認してください。",wraplength=720).pack()
        def confirm():
            try:
                selected={i:[part.strip() for part in r.get().split(",")] for i,e,r,h in entries if e.get()}
                depths={i:[int(part.strip()) for part in h.get().split(",")] for i,e,r,h in entries if e.get()}
                depths={i:(v[0] if len(v)==1 else v) for i,v in depths.items()}
                if not selected: raise ValueError()
                result.append(load_project(path,selected,depths))
            except Exception:
                messagebox.showerror("範囲エラー","範囲と見出し行数を確認してください。データ部分の結合セルは対象外です。",parent=dialog);return
            dialog.destroy()
        ttk.Button(dialog,text="解析",command=confirm).pack(pady=8)
        dialog.wait_window()
        return result[0] if result else None

    def populate(self):
        self.sheets.delete(0,"end"); self.selection={}; self.header_depths={}
        for r in self.project.regions:
            box=f"{get_column_letter(r.left)}{r.top}:{get_column_letter(r.right)}{r.bottom}"
            self.sheets.insert("end",f"{r.label} | {box}")
            self.selection[r.key]=box
            self.header_depths[r.key]=r.header_depth
        self.sheets.selection_set(0); self.choose_sheet()
        self.schema_btn.configure(state="normal")

    def render_source(self):
        self.source_table.delete(*self.source_table.get_children())
        if not self.active:
            self.source_table.configure(columns=());return
        cols=["row"]+[f"c{f.column}" for f in self.active.fields]
        self.source_table.configure(columns=cols)
        self.source_table.heading("row",text="行");self.source_table.column("row",width=48,stretch=False)
        for f in self.active.fields:
            key=f"c{f.column}";self.source_table.heading(key,text=get_column_letter(f.column));self.source_table.column(key,width=max(80,min(250,f.width*8)),stretch=False)
        for row,values in self.active.preview:
            shown=values if self.show_source.get() else tuple("●" if v else "" for v in values)
            self.source_table.insert("","end",values=(row,*shown))

    def choose_sheet(self,event=None):
        if not self.project or not self.sheets.curselection(): return
        r=self.project.regions[self.sheets.curselection()[0]]; self.active=r
        self.range_var.set(self.selection[r.key]); self.depth_var.set(str(r.header_depth)); self.keep_sheet.set(r.sheet in self.approved_sheets)
        self.region_count.set(str(self.region_rows[r.key]) if r.key in self.region_rows else "")
        self.table.delete(*self.table.get_children())
        for f in r.fields:
            rule=self.rules.get((r.key,f.column),Rule(f.kind,f.pattern))
            self.table.insert("","end",iid=str(f.column),values=(get_column_letter(f.column),f.label,KINDS_JA[rule.kind],rule.pattern,"保持" if rule.approved_label else "一般化",rule.link))
        kids=self.table.get_children()
        if kids: self.table.selection_set(kids[0]); self.choose_field()
        self.render_source()

    def choose_field(self,event=None):
        if not self.active or not self.table.selection(): return
        col=int(self.table.selection()[0])
        f=next(f for f in self.active.fields if f.column==col)
        r=self.rules.get((self.active.key,col),Rule(f.kind,f.pattern))
        self.kind.set(KINDS_JA[r.kind]); self.pattern.set(r.pattern)
        self.keep.set(r.approved_label); self.link.set(r.link)
        self.category_count.set(str(r.category_count or f.category_count))
        self.role.set({"row":"行連動","primary":"主キー","foreign":"参照キー"}[r.link_role])
        self.blank_every.set(str(r.blank_every))
        self.parameters.set(r.parameters)

    def apply(self):
        if not self.active or not self.table.selection(): return
        selected=[int(i) for i in self.table.selection()]
        col=selected[0]; k=REVERSE[self.kind.get()]
        if len(selected)>1 and (k in {"retain","sum"} or (k=="id" and self.link.get().strip()) or self.keep.get()):
            messagebox.showinfo("一括設定","元値保持、合計式、連動IDは1列ずつ設定してください。見出しの一括保持は専用ボタンを使用してください。");return
        if self.keep.get() and not messagebox.askyesno("見出し保持","この見出しに機密情報がないと確認しましたか？"):
            return
        try:
            count=int(self.category_count.get()) if k=="category" else 0
            if k=="category" and not 1<=count<=32: raise ValueError()
            blank=int(self.blank_every.get())
            if not 0<=blank<=1000:raise ValueError()
        except ValueError:
            messagebox.showerror("規則","選択肢数は1〜32、空欄間隔は0〜1000です。");return
        retain=False
        if k=="retain":
            f=next(x for x in self.active.fields if x.column==col)
            if not f.retention_safe:
                messagebox.showerror("元値保持","数式・エラー・非対応値を含む列は保持できません。");return
            if not messagebox.askyesno("元値保持の承認","選んだ列の元の値を出力します。選択範囲の全セルが機密情報を含まないと確認しましたか？ 実データの利用はまだ禁止です。"):
                return
            retain=True;blank=0
            self.same_rows.set(True)
        rule=Rule(k,self.pattern.get().strip() if k=="id" else "",self.keep.get(),self.link.get().strip() if k=="id" else "",count,{"行連動":"row","主キー":"primary","参照キー":"foreign"}[self.role.get()] if k=="id" else "row",blank,retain,self.parameters.get().strip() if k in {"number","date","datetime","sum"} else "")
        for i in selected:self.rules[(self.active.key,i)]=rule
        self.invalidate(); self.choose_sheet()
        if self.table.exists(str(col)):
            self.table.selection_set([str(i) for i in selected]); self.table.see(str(col)); self.choose_field()
        self.status.set(f"{len(selected)}列に規則を適用しました。")

    def batch_labels(self,keep):
        if not self.active or not self.table.selection():return
        cols=[int(i) for i in self.table.selection()]
        if keep and not messagebox.askyesno("見出しの一括保持",f"選択した{len(cols)}列のすべての見出しに機密情報がないことを確認しましたか？ 元のセル値は保持しません。"):return
        for f in self.active.fields:
            if f.column in cols:
                key=(self.active.key,f.column)
                rule=self.rules.get(key,Rule(f.kind,f.pattern))
                self.rules[key]=replace(rule,approved_label=keep)
        self.invalidate();self.choose_sheet();self.table.selection_set([str(i) for i in cols]);self.choose_field()
        self.status.set("見出し保持の承認を更新しました。")

    def apply_region_count(self):
        if not self.active:return
        try:
            value=self.region_count.get().strip()
            if value:
                n=int(value)
                if not 0<=n<=1000:raise ValueError()
                self.region_rows[self.active.key]=n
            else:self.region_rows.pop(self.active.key,None)
            self.invalidate();self.status.set("表の行数を更新しました。")
        except ValueError:messagebox.showerror("行数","0〜1000、または空欄を指定してください。")

    def sheet_approval(self):
        if not self.active: return
        if self.keep_sheet.get():
            if not messagebox.askyesno("シート名保持","このシート名に機密情報がないと確認しましたか？"):
                self.keep_sheet.set(False); return
            self.approved_sheets.add(self.active.sheet)
        else: self.approved_sheets.discard(self.active.sheet)
        self.invalidate()

    def reselect(self):
        if not self.active or not self.path: return
        chosen={};depths={}
        try:
            for r in self.project.regions:
                chosen.setdefault(r.sheet,[]).append(self.range_var.get().strip() if r.key==self.active.key else self.selection[r.key])
                depths.setdefault(r.sheet,[]).append(int(self.depth_var.get()) if r.key==self.active.key else self.header_depths[r.key])
            new=load_project(self.path,chosen,depths)
        except Exception:
            messagebox.showerror("範囲エラー","範囲・非表示・結合セルを確認してください。"); return
        self.invalidate(); self.project=new; self.rules={}; self.approved_sheets=set(); self.region_rows={}; self.show_source.set(False); self.populate()
        self.status.set("範囲を更新しました。安全のためすべての保持承認・規則をリセットしました。")

    def preview(self):
        if not self.project: return
        self.invalidate()
        try:
            raw,report=build(self.project,None if self.same_rows.get() else int(self.rows.get()),self.rules,self.approved_sheets,preserve_coordinates=self.coordinates.get(),region_rows=self.region_rows,preserve_palette=self.palette.get())
            w=load_workbook(io.BytesIO(raw),read_only=True,data_only=False)
            try:
                chunks=[]
                for sheet in report["output_schema"]["sheets"]:
                    s=w[sheet["sheet_name"]]
                    for r in sheet["regions"]:
                        chunks.append("["+s.title+f" / 表 {r['region']}]")
                        first=r["header_start"]
                        for row in s.iter_rows(min_row=first,max_row=min(first+r["header_depth"]+min(10,r["rows"])-1,s.max_row),min_col=min(f["column"] for f in r["fields"]),max_col=max(f["column"] for f in r["fields"]),values_only=True):
                            chunks.append("\t".join("" if v is None else str(v) for v in row))
                        chunks.append("")
            finally: w.close()
            self.candidate=raw; self.report=report
            self.preview_text.configure(state="normal")
            self.preview_text.insert("1.0","\n".join(chunks)+"\n"+json.dumps(report,ensure_ascii=False,indent=2))
            self.preview_text.configure(state="disabled"); self.tabs.select(2)
            self.status.set("候補生成・基本検査完了。プレビューは先頭10行です。全体の人手確認が必要です。")
        except ForgeError as exc:
            messages={
                "Generated regions overlap or exceed bounds; reduce rows or stack regions":"生成する表が重なっています。表ごとの行数を減らすか、セル位置維持を解除してください。",
                "Source text collision; candidate blocked":"元の文字列と一致する生成結果が見つかったため停止しました。保持範囲と生成規則を見直してください。",
                "ID capacity or source collision: choose a longer pattern":"IDの候補数が足りないか元IDと衝突しました。ID形式を長くするか生成行数を減らしてください。",
                "Retention requires explicit approval, safe literal values and matching original row count":"元値を保持する列は元の可視行数と一致させ、明示承認してください。",
                "Each relational group requires one nonempty primary":"連動グループには主キーを1列だけ指定してください。参照キーがある場合は主キーの行数が必要です。",
                "Inconsistent linked ID pattern or storage type":"連動グループのID形式と数値/文字の型を統一してください。",
                "Output cell limit":"生成範囲が大きすぎます。表範囲または行数を縮小してください。",
                "Invalid generator settings":"詳細規則を確認してください。数値は最小,最大,小数桁、日付は開始,終了、合計は元の列記号をカンマ区切りで指定します。",
                "Sum requires numeric generated columns in the same table":"合計式には同じ表内の数値生成列だけを指定してください。保持列、除外列、数式列は指定できません。",
            }
            messagebox.showerror("生成停止",messages.get(str(exc),"規則、範囲、元情報との一致、生成行数を確認してください。"))
        except Exception:
            messagebox.showerror("生成停止","規則、範囲、元情報との一致、生成行数を確認してください。")

    def save(self):
        if self.candidate is None or not self.review.get(): return
        dest=filedialog.asksaveasfilename(defaultextension=".xlsx",initialfile="synthetic-candidate.xlsx",filetypes=[("Excel workbook","*.xlsx")])
        if not dest: return
        try:
            save_candidate(self.candidate,Path(dest))
            self.status.set("候補保存完了。AI共有前に全体を確認してください。")
        except Exception: messagebox.showerror("保存停止","既存ファイルには上書きしません。別名で保存してください。")

    def save_schema(self):
        if not self.project: return
        if not messagebox.askyesno("構造情報","項目型・構造にも機密性があります。生成したJSONを共有前に確認してください。"): return
        dest=filedialog.asksaveasfilename(defaultextension=".json",initialfile="schema-candidate.json",filetypes=[("JSON","*.json")])
        if not dest: return
        try:
            with Path(dest).open("x",encoding="utf-8") as f: json.dump(self.report["output_schema"] if self.report else self.project.schema(),f,ensure_ascii=False,indent=2)
        except Exception: messagebox.showerror("保存停止","別の保存先を選択してください。")

def main(ready_event=None):
    pending=None
    try:
        with update.AppMutex():
            root=tk.Tk()
            app=StudioApp(root)
            root.protocol("WM_DELETE_WINDOW",lambda: root.destroy() if not app.update_busy else None)
            if ready_event: root.after_idle(lambda: signal_ready(ready_event))
            root.mainloop()
            pending=app.pending_update
    except update.UpdateError:
        root=tk.Tk();root.withdraw()
        messagebox.showinfo("Sheet Forge","すでに起動しているか、起動ロックを取得できません。")
        root.destroy()
        return
    if pending:
        try: update.launch_staged(pending)
        except Exception:
            root=tk.Tk();root.withdraw()
            messagebox.showerror("更新停止","インストーラーを開始できませんでした。現在の版を維持します。")
            root.destroy()

if __name__=="__main__": main()
