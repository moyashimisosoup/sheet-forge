"""Tk desktop candidate. Synthetic fixtures only until acceptance."""
from __future__ import annotations
import io
import json
import threading
import queue
import os
import webbrowser
from dataclasses import replace
import tkinter as tk
import tkinter.font as tkfont
from tkinter import ttk, filedialog, messagebox
from pathlib import Path
from sheet_forge.core import save_candidate, KINDS, ForgeError
from openpyxl import load_workbook
from openpyxl.utils import get_column_letter
from sheet_forge.studio import load_project, scan_layouts, build, Rule
from sheet_forge.schema_import import load_schema
from sheet_forge.privacy import notices,risks,ensure_exportable,build_protected,standard_rules
from sheet_forge import export_preferences
from sheet_forge.version import VERSION, TRUSTED_SIGNER_SHA256
from sheet_forge import update, private_feed, evaluation_feed
from sheet_forge.launcher import signal_ready
 
KINDS_JA = {"name":"氏名","kana":"フリガナ","email":"メール","phone":"電話",
"address":"住所","id":"ID","category":"選択肢","date":"日付","number":"数値",
"bool":"真偽値","text":"自由記述","blank":"空欄化","remove":"除外","retain":"元値を保持（要承認）","postal":"郵便番号","time":"時刻","datetime":"日時","sum":"合計式（合成列）","formula":"元の数式を残す"}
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
        sw,sh=root.winfo_screenwidth(),root.winfo_screenheight()
        width=min(1160,max(640,sw-80)); height=min(780,max(440,sh-120))
        root.geometry(f"{width}x{height}")
        root.minsize(min(720,width),min(480,height))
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
        bg="#F5F6F8"; ink="#20252B"
        root.configure(background=bg)
        font=tkfont.nametofont("TkDefaultFont")
        if os.name=="nt":font.configure(family="Yu Gothic UI",size=10)
        tkfont.nametofont("TkTextFont").configure(family=font.actual("family"),size=10)
        style.configure(".",background=bg,foreground=ink,font=font)
        style.configure("TButton",padding=(9,5))
        style.configure("Primary.TButton",background="#244D76",foreground="white")
        style.map("Primary.TButton",background=[("disabled","#D6DDE4"),("active","#35628E")],foreground=[("disabled","#707A84")])
        style.configure("Treeview",rowheight=max(24,font.metrics("linespace")+8),background="white",fieldbackground="white")
        style.configure("Treeview.Heading",font=font)
        style.configure("Heading.TLabel",font=(font.actual("family"),17,"bold"))
        style.configure("Step.TLabel",font=(font.actual("family"),11,"bold"),foreground="#697480",padding=(10,7))
        style.configure("Active.Step.TLabel",font=(font.actual("family"),11,"bold"),foreground="#244D76",padding=(10,7))
        style.configure("Hint.TLabel",foreground="#53606B")
        header=ttk.Frame(root,padding=(16,9)); header.pack(fill="x")
        ttk.Label(header,text="Sheet Forge",style="Heading.TLabel").pack(side="left")
        self.update_btn=ttk.Button(header,text="↻ 更新確認",command=self.check_online)
        self.update_btn.pack(side="right",padx=(12,0))
        ttk.Label(header,text=f"v{VERSION} / 評価版 / 端末内処理",style="Hint.TLabel").pack(side="right")
        self.hide_reminder=export_preferences.hidden()
        self.auto_check=tk.BooleanVar(value=update.auto_enabled())
        self.online_check=tk.BooleanVar(value=update.online_enabled())
        menu=tk.Menu(root); um=tk.Menu(menu,tearoff=False)
        um.add_command(label="評価版の配布ページを開く",command=self.open_evaluation_page)
        um.add_command(label="更新を確認（ローカル）",command=self.check_update)
        um.add_checkbutton(label="自動で最新版を確認（GitHub CLI認証済み端末）",variable=self.online_check,command=self.change_online)
        um.add_command(label="更新フォルダーを開く",command=self.open_updates)
        um.add_separator()
        um.add_command(label="保存時の注意を再表示",command=self.restore_reminder)
        um.add_checkbutton(label="起動時・待機時に更新候補を自動確認",variable=self.auto_check,command=self.change_auto)
        menu.add_cascade(label="更新",menu=um); root.configure(menu=menu)
        root.after(1200,self.auto_tick)
        nav=ttk.Frame(root,padding=(12,0));nav.pack(fill="x")
        self.steps=[]
        for i,label in enumerate(("1  入力","2  分析","3  出力")):
            step=ttk.Label(nav,text=label,style="Step.TLabel")
            step.pack(side="left",fill="x",expand=True)
            self.steps.append(step)
        # Reserve a footer before the expandable workspace, so it cannot be clipped.
        self.status=tk.StringVar(value="検収用の架空Excelを選択してください。")
        ttk.Label(root,textvariable=self.status,padding=(12,7),style="Hint.TLabel",wraplength=max(580,width-40)).pack(side="bottom",fill="x")
        self.workspace=ttk.Frame(root,padding=(12,8));self.workspace.pack(fill="both",expand=True)
        self.pages=[ttk.Frame(self.workspace) for _ in range(3)]
        self.page=0
        landing=self.pages[0]
        card=ttk.Frame(landing,padding=24);card.pack(fill="x",pady=16)
        ttk.Label(card,text="開発用サンプルを作る",style="Heading.TLabel").pack(anchor="w",pady=(0,12))
        ttk.Label(card,text="1. Excel / 構造JSONを選ぶ   2. 項目名・型を確認する   3. ダミーExcelを保存する",wraplength=680).pack(anchor="w",pady=4)
        ttk.Label(card,text="元のExcelは変更しません。セル値は新しい架空データへ置き換えます。",wraplength=680).pack(anchor="w",pady=4)
        actions=ttk.Frame(card);actions.pack(fill="x",pady=18)
        ttk.Button(actions,text="Excelを選択",style="Primary.TButton",command=self.open).pack(side="left")
        ttk.Button(actions,text="構造JSONを開く",command=self.open_json).pack(side="left",padx=10)
        ttk.Label(card,text="評価版：機密実データを使わず、同梱の架空帳票で検収してください。",style="Hint.TLabel",wraplength=660).pack(anchor="w")
        analysis=self.pages[1]
        tools=ttk.Frame(analysis,padding=(0,0,0,8));tools.pack(fill="x")
        self.summary=tk.StringVar(value="")
        ttk.Label(tools,textvariable=self.summary,style="Hint.TLabel").pack(side="left")
        ttk.Button(tools,text="最初から",command=self.restart).pack(side="right")
        bottom=ttk.Frame(analysis,padding=(0,8));bottom.pack(side="bottom",fill="x")
        self.rows=tk.StringVar(value="10")
        self.same_rows=tk.BooleanVar(value=False)
        self.palette=tk.BooleanVar(value=False)
        self.coordinates=tk.BooleanVar(value=True)
        ttk.Label(bottom,text="生成行数").pack(side="left",padx=(0,5))
        ttk.Spinbox(bottom,from_=0,to=1000,textvariable=self.rows,width=6).pack(side="left")
        ttk.Checkbutton(bottom,text="元と同じ行数",variable=self.same_rows,command=self.invalidate).pack(side="left",padx=8)
        self.generate_btn=ttk.Button(bottom,text="次へ：ダミーExcelを生成",style="Primary.TButton",command=self.preview)
        self.generate_btn.pack(side="right")
        self.rows.trace_add("write",lambda *_:self.invalidate())
        pane=ttk.Panedwindow(analysis,orient="horizontal");pane.pack(fill="both",expand=True)
        left=ttk.Frame(pane,padding=6);pane.add(left,weight=1)
        center=ttk.Frame(pane,padding=6);pane.add(center,weight=5)
        ttk.Label(left,text="シート・表").pack(anchor="w")
        self.sheets=tk.Listbox(left,exportselection=False,height=6,width=23,font=font,relief="flat",highlightthickness=1,highlightbackground="#D1D7DE")
        self.sheets.pack(fill="both",expand=True,pady=5)
        self.sheets.bind("<<ListboxSelect>>",self.choose_sheet)
        self.edit_layout_btn=ttk.Button(left,text="表の範囲を変更",command=self.edit_layout);self.edit_layout_btn.pack(fill="x",pady=3)
        ttk.Button(left,text="表・書式の設定…",command=self.toggle_layout).pack(fill="x",pady=3)
        self.range_var=tk.StringVar()
        self.depth_var=tk.StringVar(value="1")
        self.region_count=tk.StringVar()
        self.keep_sheet=tk.BooleanVar()
        modes=ttk.Frame(center);modes.pack(fill="x",pady=(0,5))
        ttk.Label(modes,text="出力モード").pack(side="left",padx=(0,6))
        self.mode=tk.StringVar(value="標準")
        self.mode_select=ttk.Combobox(modes,textvariable=self.mode,state="readonly",values=("標準","機密構造保護","カスタム"),width=15)
        self.mode_select.pack(side="left")
        self.mode_select.bind("<<ComboboxSelected>>",self.change_mode)
        ttk.Button(modes,text="説明",command=self.mode_help).pack(side="right")
        self.notice_count=tk.StringVar(value="構造情報")
        ttk.Button(modes,textvariable=self.notice_count,command=self.show_notices).pack(side="right",padx=6)
        self.mode_hint=tk.StringVar(value="名簿・受付・得点一覧：項目名と位置を残し、値を架空化")
        ttk.Label(center,textvariable=self.mode_hint,style="Hint.TLabel",wraplength=620).pack(anchor="w",pady=(0,4))
        heading=ttk.Frame(center);heading.pack(fill="x",pady=(0,5))
        self.default_headers=tk.BooleanVar(value=True)
        self.header_check=ttk.Checkbutton(heading,text="項目名を残す",variable=self.default_headers,command=self.change_header_defaults)
        self.header_check.pack(side="left")
        ttk.Label(heading,text="必要な列をダブルクリックして編集",style="Hint.TLabel").pack(side="right")
        self.tabs=ttk.Notebook(center); self.tabs.pack(fill="both",expand=True)
        fields=ttk.Frame(self.tabs); source=ttk.Frame(self.tabs)
        self.tabs.add(fields,text="項目とデータ型"); self.tabs.add(source,text="元表（端末内）")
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
        table_area=ttk.Frame(fields);table_area.pack(fill="both",expand=True)
        self.table=ttk.Treeview(table_area,columns=("source","label","kind","pattern","keep","link"),show="headings",height=5,selectmode="extended",displaycolumns=("source","label","kind","keep"))
        for k,n,w in [("source","列",45),("label","項目名",180),("kind","生成する型",110),("pattern","ID形式",100),("keep","見出し",80),("link","連動グループ",100)]:
            self.table.heading(k,text=n);self.table.column(k,width=w,minwidth=40)
        table_scroll=ttk.Scrollbar(table_area,orient="vertical",command=self.table.yview)
        tx=ttk.Scrollbar(table_area,orient="horizontal",command=self.table.xview)
        self.table.configure(yscrollcommand=table_scroll.set,xscrollcommand=tx.set)
        self.table.grid(row=0,column=0,sticky="nsew");table_scroll.grid(row=0,column=1,sticky="ns");tx.grid(row=1,column=0,sticky="ew")
        table_area.rowconfigure(0,weight=1);table_area.columnconfigure(0,weight=1)
        self.table.bind("<<TreeviewSelect>>",self.choose_field)
        bar=ttk.Frame(fields,padding=(0,5));bar.pack(side="bottom",fill="x")
        ttk.Button(bar,text="選択列を編集…",command=self.toggle_rules).pack(side="right")
        ttk.Label(bar,text="Ctrl / Shiftで複数列を選択",style="Hint.TLabel").pack(side="left")
        self.table.bind("<Double-1>",lambda e:self.toggle_rules())
        self.kind=tk.StringVar(value="自由記述");self.pattern=tk.StringVar()
        self.keep=tk.BooleanVar();self.link=tk.StringVar()
        self.category_count=tk.StringVar(value="3")
        self.role=tk.StringVar(value="行連動")
        self.parameters=tk.StringVar(value="")
        self.blank_every=tk.StringVar(value="0")
        result=self.pages[2]
        top=ttk.Frame(result,padding=(0,0,0,8));top.pack(fill="x")
        ttk.Button(top,text="← 分析に戻る",command=lambda:self.show_page(1)).pack(side="left")
        self.output_summary=tk.StringVar(value="")
        ttk.Label(top,textvariable=self.output_summary).pack(side="left",padx=12)
        footer=ttk.Frame(result,padding=(0,8));footer.pack(side="bottom",fill="x")
        ttk.Label(footer,text="先頭10行のプレビューです。共有前に保存したファイル全体をご確認ください。",style="Hint.TLabel",wraplength=670).pack(anchor="w",pady=(2,6))
        buttons=ttk.Frame(footer);buttons.pack(fill="x")
        self.save_btn=ttk.Button(buttons,text="ダミーExcelを保存",style="Primary.TButton",command=self.save,state="disabled")
        self.save_btn.pack(side="right")
        self.schema_btn=ttk.Button(buttons,text="構造JSONを保存",command=self.save_schema,state="disabled")
        self.schema_btn.pack(side="right",padx=8)
        self.output_choice=ttk.Combobox(result,state="readonly")
        self.output_choice.pack(fill="x",pady=(0,6))
        self.output_choice.bind("<<ComboboxSelected>>",self.render_output)
        grid=ttk.Frame(result);grid.pack(fill="both",expand=True)
        self.output_table=ttk.Treeview(grid,show="headings",height=5)
        y=ttk.Scrollbar(grid,orient="vertical",command=self.output_table.yview)
        x=ttk.Scrollbar(grid,orient="horizontal",command=self.output_table.xview)
        self.output_table.configure(yscrollcommand=y.set,xscrollcommand=x.set)
        self.output_table.grid(row=0,column=0,sticky="nsew");y.grid(row=0,column=1,sticky="ns");x.grid(row=1,column=0,sticky="ew")
        grid.rowconfigure(0,weight=1);grid.columnconfigure(0,weight=1)
        self.output_regions=[]
        self.show_page(0)

    def show_page(self,i):
        if i==1 and not self.project:return
        if i==2 and self.candidate is None:return
        for page in self.pages:page.pack_forget()
        self.pages[i].pack(fill="both",expand=True)
        self.page=i
        self.update_btn.configure(state="normal" if i==0 and self.project is None else "disabled")
        for j,step in enumerate(self.steps):
            step.configure(style="Active.Step.TLabel" if j==i else "Step.TLabel")

    def restart(self):
        if self.project is None or messagebox.askyesno("最初から","現在の設定を破棄して最初から始めますか？"):
            self.reset()

    def _dialog(self,title):
        d=tk.Toplevel(self.root);d.title(title);d.transient(self.root);d.resizable(False,False);d.grab_set()
        return d

    def toggle_layout(self):
        if not self.active:return
        d=self._dialog("表・書式の設定")
        frame=ttk.Frame(d,padding=14);frame.pack(fill="both",expand=True)
        ttk.Label(frame,text="表の範囲",font=("TkDefaultFont",11,"bold")).grid(row=0,column=0,columnspan=2,sticky="w",pady=(0,8))
        for row,label,var in ((1,"セル範囲（例 A1:F20）",self.range_var),(2,"見出し行数（1〜5）",self.depth_var)):
            ttk.Label(frame,text=label).grid(row=row,column=0,sticky="w",pady=3)
            ttk.Entry(frame,textvariable=var,width=18).grid(row=row,column=1,sticky="ew")
        ttk.Button(frame,text="範囲を再解析",command=lambda:(self.reselect(),d.destroy()),state="normal" if self.path else "disabled").grid(row=3,column=1,sticky="e",pady=5)
        ttk.Separator(frame).grid(row=4,column=0,columnspan=2,sticky="ew",pady=8)
        ttk.Label(frame,text="この表の生成行数（空欄＝共通）").grid(row=5,column=0,sticky="w")
        ttk.Entry(frame,textvariable=self.region_count,width=10).grid(row=5,column=1,sticky="w")
        ttk.Button(frame,text="行数を適用",command=self.apply_region_count).grid(row=6,column=1,sticky="e",pady=5)
        for row,label,var,cmd in ((7,"セル位置を維持",self.coordinates,self.invalidate),(8,"配色を近似再現",self.palette,self.invalidate),(9,"元シート名を残す",self.keep_sheet,self.sheet_approval)):
            ttk.Checkbutton(frame,text=label,variable=var,command=cmd).grid(row=row,column=0,columnspan=2,sticky="w",pady=3)
        ttk.Button(frame,text="閉じる",command=d.destroy).grid(row=10,column=1,sticky="e",pady=(12,0))
        d.wait_window()

    def toggle_rules(self):
        if not self.active or not self.table.selection():return
        if self.mode.get()=="機密構造保護":
            messagebox.showinfo("列の設定","機密構造保護では個別規則を使いません。");return
        self.choose_field()
        d=self._dialog("選択列の設定")
        wrap=ttk.Frame(d,padding=12);wrap.pack(fill="both",expand=True)
        ttk.Label(wrap,text=f"{len(self.table.selection())}列を選択中",style="Hint.TLabel").pack(anchor="w",pady=(0,6))
        tabs=ttk.Notebook(wrap);tabs.pack(fill="both",expand=True)
        basic=ttk.Frame(tabs,padding=12);detail=ttk.Frame(tabs,padding=12);ids=ttk.Frame(tabs,padding=12)
        tabs.add(basic,text="基本");tabs.add(detail,text="数値・空欄");tabs.add(ids,text="ID・連動")
        ttk.Label(basic,text="生成する型").grid(row=0,column=0,sticky="w",pady=4)
        ttk.Combobox(basic,state="readonly",textvariable=self.kind,values=list(KINDS_JA.values()),width=23).grid(row=0,column=1,sticky="ew")
        ttk.Checkbutton(basic,text="項目名を残す",variable=self.keep).grid(row=1,column=0,columnspan=2,sticky="w",pady=8)
        f=next(x for x in self.active.fields if x.column==int(self.table.selection()[0]))
        ttk.Label(basic,text="元の数式：保持可能" if f.formula_template else "元の数式：なし、または保持対象外",style="Hint.TLabel",wraplength=400).grid(row=2,column=0,columnspan=2,sticky="w")
        ttk.Label(basic,text="元値保持はカスタムのみ。元の数式は同じ行の数値を参照する対応式のみ。",wraplength=400).grid(row=3,column=0,columnspan=2,sticky="w",pady=6)
        for row,label,var,lo,hi in ((0,"架空の選択肢数",self.category_count,1,32),(1,"空欄間隔（0＝なし）",self.blank_every,0,1000)):
            ttk.Label(detail,text=label).grid(row=row,column=0,sticky="w",pady=4)
            ttk.Spinbox(detail,from_=lo,to=hi,textvariable=var,width=8).grid(row=row,column=1,sticky="w")
        ttk.Label(detail,text="詳細規則").grid(row=2,column=0,sticky="w",pady=4)
        ttk.Entry(detail,textvariable=self.parameters,width=28).grid(row=2,column=1,sticky="ew")
        ttk.Label(detail,text="数値: 最小,最大,小数桁（例 0,100,0）\n日付: 開始日,終了日\n合成合計: 元の列記号 A,B",wraplength=400).grid(row=3,column=0,columnspan=2,sticky="w",pady=8)
        for row,label,var in ((0,"ID形式（D=数字 U/L=英字）",self.pattern),(1,"連動グループ",self.link)):
            ttk.Label(ids,text=label).grid(row=row,column=0,sticky="w",pady=4)
            ttk.Entry(ids,textvariable=var,width=17).grid(row=row,column=1,sticky="ew")
        ttk.Label(ids,text="連動の種類").grid(row=2,column=0,sticky="w",pady=4)
        ttk.Combobox(ids,state="readonly",textvariable=self.role,values=["行連動","主キー","参照キー"],width=17).grid(row=2,column=1,sticky="ew")
        buttons=ttk.Frame(wrap);buttons.pack(fill="x",pady=(10,0))
        ttk.Button(buttons,text="キャンセル",command=d.destroy).pack(side="right")
        def commit():
            if self.apply():d.destroy()
        ttk.Button(buttons,text="適用",style="Primary.TButton",command=commit).pack(side="right",padx=8)
        d.wait_window();self.choose_field()

    def restore_reminder(self):
        self.hide_reminder=False
        try:export_preferences.set_hidden(False)
        except OSError:pass
        self.status.set("保存時の注意を再表示します。")

    def _sharing_dialog(self, saving=False):
        d=self._dialog("AI活用時のご注意")
        frame=ttk.Frame(d,padding=16);frame.pack(fill="both",expand=True)
        wrap=max(280,min(490,self.root.winfo_screenwidth()-120))
        ttk.Label(frame,text="生成したデータをAI等で活用する際には、以下の点にご注意ください。",wraplength=wrap).pack(anchor="w",pady=(0,10))
        for title,description,example in (
            ("通常の利用例","個人情報などの値を架空化することで、機密性が低くなるもの",
             "一般的なアンケート・名簿・個人のデータ処理で使用する数式など"),
            ("値がダミーでも注意が必要な例","項目名や数式自体が組織の秘密にかかわるもの",
             "社外秘の項目名・独自の原価計算・組織レベルの秘密にかかわる数式など"),
        ):
            bubble=tk.Frame(frame,background="#FFFFFF",highlightbackground="#DCE1E6",highlightthickness=1,padx=12,pady=9)
            bubble.pack(fill="x",pady=(0,8))
            tk.Label(bubble,text=title,background="#FFFFFF",foreground="#20252B",font=("TkDefaultFont",11,"bold"),anchor="w",justify="left",wraplength=wrap-24).pack(fill="x")
            tk.Label(bubble,text=description,background="#FFFFFF",foreground="#53606B",anchor="w",justify="left",wraplength=wrap-24).pack(fill="x",pady=(3,4))
            tk.Label(bubble,text=example,background="#FFFFFF",foreground="#20252B",anchor="w",justify="left",wraplength=wrap-24).pack(fill="x")
        ttk.Label(frame,text="共有の可否は、所属組織の規則等に基づいてご判断ください。",style="Hint.TLabel",wraplength=wrap).pack(anchor="w",pady=(1,5))
        ok=[]
        if saving:
            skip=tk.BooleanVar(value=False)
            ttk.Checkbutton(frame,text="今後このメッセージを表示しない",variable=skip).pack(anchor="w",pady=4)
            buttons=ttk.Frame(frame);buttons.pack(fill="x",pady=(5,0))
            def confirm():
                if skip.get():
                    self.hide_reminder=True
                    try:export_preferences.set_hidden(True)
                    except OSError:pass
                ok.append(True);d.destroy()
            ttk.Button(buttons,text="キャンセル",command=d.destroy).pack(side="right")
            ttk.Button(buttons,text="保存へ進む",style="Primary.TButton",command=confirm).pack(side="right",padx=8)
        else:
            ttk.Button(frame,text="閉じる",command=d.destroy).pack(anchor="e",pady=(5,0))
        d.bind("<Escape>",lambda event:d.destroy())
        d.wait_window()
        return bool(ok)

    def export_reminder(self):
        try:ensure_exportable(self.project)
        except ForgeError:
            messagebox.showerror("出力禁止","合否判定・入学選考等の帳票は出力できません。");return False
        if self.hide_reminder:return True
        return self._sharing_dialog(saving=True)

    def mode_help(self):
        messagebox.showinfo("出力モード","標準：受付名簿・アンケート・得点一覧。項目名と位置を標準で維持し、値は架空化。元値保持は不可。\n\n機密構造保護：内部資料向け。項目名・ID形式・元件数・位置・結合・書式・関連規則を一般化。各表10行、基本的な型だけ維持。\n\nカスタム：列単位の詳細規則と、明示承認した元値保持。標準・カスタムで対応する元数式を個別保持できます。合否判定等は全モードで出力禁止。\n\nどのモードも機密性を保証しません。構造自体が秘密なら共有しないでください。")

    def sharing_help(self):
        self._sharing_dialog()

    def show_notices(self):
        items=notices(self.project) if self.project else []
        messagebox.showinfo("構造情報",("\n\n".join(items) if items else "特記する構造情報はありません。")+"\n\n定型検査は機密性の保証ではありません。通常の採点・評定式は利用者が判断してください。")

    def change_mode(self,event=None):
        mode=self.mode.get()
        self.invalidate()
        self.mode_hint.set({"標準":"名簿・受付・得点一覧：項目名と位置を標準で残し、値を架空化",
                            "機密構造保護":"名称・位置・書式・ID規則等を一般化。各表10行。個別設定は出力に反映しません。",
                            "カスタム":"詳細規則・元値保持を個別設定。共有前の確認が必要です。"}[mode])
        self.header_check.configure(state="disabled" if mode=="機密構造保護" else "normal")
        if mode=="機密構造保護":self.status.set("機密構造保護モードでは個別規則を使わず、新しい簡略帳票を生成します。")
        else:self.status.set("項目名・生成型を確認して生成してください。")

    def change_header_defaults(self):
        if not self.project:return
        for r in self.project.regions:
            for f in r.fields:
                key=(r.key,f.column)
                self.rules[key]=replace(self.rules.get(key,Rule(f.kind,f.pattern)),approved_label=self.default_headers.get())
        self.invalidate();self.choose_sheet()

    def render_output(self,event=None):
        self.output_table.delete(*self.output_table.get_children())
        i=self.output_choice.current()
        if self.candidate is None or not 0<=i<len(self.output_regions):return
        title,r=self.output_regions[i]
        w=load_workbook(io.BytesIO(self.candidate),read_only=True,data_only=False)
        try:
            s=w[title];fields=r["fields"]
            cols=["row"]+[f"c{f['column']}" for f in fields]
            self.output_table.configure(columns=cols)
            self.output_table.heading("row",text="行");self.output_table.column("row",width=48,stretch=False)
            for f in fields:
                key=f"c{f['column']}"
                self.output_table.heading(key,text=get_column_letter(f["column"])+"  "+str(f["label"]))
                self.output_table.column(key,width=max(100,min(270,len(str(f["label"]))*15+45)),stretch=False)
            first=r["header_start"];last=first+r["header_depth"]+min(10,r["rows"])-1
            lo=min(f["column"] for f in fields);hi=max(f["column"] for f in fields)
            for row,vals in enumerate(s.iter_rows(min_row=first,max_row=min(last,s.max_row),min_col=lo,max_col=hi,values_only=True),first):
                self.output_table.insert("","end",values=(row,*["" if vals[f["column"]-lo] is None else str(vals[f["column"]-lo])[:240] for f in fields]))
        finally:w.close()

    def change_online(self):
        if self.online_check.get() and not messagebox.askyesno("更新通信","GitHub CLIの既存認証を使ってPrivate配布版を確認します。Excelを開いていない時のみ通信し、Excelの情報は送信しません。有効にしますか？"):
            self.online_check.set(False)
        try: update.set_online(self.online_check.get())
        except Exception:
            self.online_check.set(False)
            messagebox.showerror("更新設定","設定を保存できません。")

    def open_evaluation_page(self,url=None):
        if self.project is not None or self.update_busy or self.input_busy:
            messagebox.showinfo("更新","Excelを閉じて「最初から」に戻ってください。");return
        # Only a fixed Actions page or a typed, validated CI artifact URL.
        target=evaluation_feed.RUNS_URL if url is None else url
        if target!=evaluation_feed.RUNS_URL and not target.startswith("https://github.com/"+private_feed.REPO+"/actions/runs/"):
            return
        if not messagebox.askyesno("配布ページ","ブラウザーでPrivate GitHubの配布ページを開きます。moyashimisosoupでログインしてください。評価版は手動でSetupを実行します。よろしいですか？"):return
        try:
            if not webbrowser.open(target,new=2):raise RuntimeError()
        except Exception:messagebox.showerror("更新","ブラウザーを開けませんでした。")

    def check_online(self, automatic=False):
        if self.project is not None or self.update_busy or self.input_busy:
            if not automatic: messagebox.showinfo("更新","作業を保存し、リセットしてください。")
            return
        if not automatic and not self.online_check.get():
            if not messagebox.askyesno("更新通信","GitHub CLIの既存認証を使って更新情報を取得しますか？ Excel情報は送信しません。"): return
        self.update_busy=True
        self.status.set("オンライン更新を確認しています…")
        q=queue.Queue()
        def worker():
            try:
                # Unsigned evaluation builds cannot apply signed updates until a pin is installed.
                candidate=private_feed.check() if TRUSTED_SIGNER_SHA256 else None
                if candidate is not None:q.put((True,candidate))
                else:q.put((True,evaluation_feed.check()))
            except Exception:q.put((False,None))
        def poll():
            try:ok,c=q.get_nowait()
            except queue.Empty:
                self.root.after(100,poll);return
            self.update_busy=False
            if not ok:
                self.status.set("自動確認不可。GitHub CLIの導入・認証を確認してください。")
                if not automatic and messagebox.askyesno("最新版の確認","GitHub CLIで確認できませんでした。ブラウザーで配布ページを確認しますか？"):
                    self.open_evaluation_page()
                return
            self.online_candidate=c
            if c is None:
                self.update_btn.configure(text="↻ 更新確認")
                self.status.set("確認範囲に新しい配布版はありません。")
                if not automatic:messagebox.showinfo("最新版の確認",f"現在 v{VERSION}。確認範囲内に新しい配布版はありません。")
                return
            self.status.set(f"更新候補 {c.version} が見つかりました。")
            self.update_btn.configure(text=f"↻ v{c.version} 更新あり")
            if automatic:return
            if isinstance(c,evaluation_feed.Evaluation):
                if messagebox.askyesno("評価版の更新",f"v{c.version} をアプリ内で取得し、配布ハッシュを確認しますか？\n\n未署名評価版のため、インストールは取得後にご自身で行います。"):
                    self.download_evaluation(c)
                return
            if not update.installed():
                messagebox.showinfo("更新","インストール済みの現行版から署名付き更新を適用してください。");return
            if not TRUSTED_SIGNER_SHA256:
                messagebox.showwarning("更新保留","署名の信頼設定が未整備です。更新の取得・適用は保留します。");return
            if messagebox.askyesno("更新確認",f"v{c.version} を取得し署名を確認して更新しますか？"):
                self.download_online(c)
        threading.Thread(target=worker,daemon=True).start()
        self.root.after(100,poll)

    def download_evaluation(self,c):
        if self.project is not None or self.update_busy or self.input_busy or not isinstance(c,evaluation_feed.Evaluation):return
        self.update_busy=True
        q=queue.Queue()
        self.status.set("評価版を取得・検証しています…")
        self.update_btn.configure(text="取得・検証中…",state="disabled")
        def worker():
            try:q.put((True,evaluation_feed.download(c)))
            except Exception:q.put((False,None))
        def poll():
            try:ok,p=q.get_nowait()
            except queue.Empty:
                self.root.after(100,poll);return
            self.update_busy=False
            self.update_btn.configure(text="↻ 更新確認",state="normal")
            if ok and self.project is None:
                self.status.set(f"v{c.version} の取得・ハッシュ確認完了。現在の版は変更していません。")
                if messagebox.askyesno("取得完了","配布ハッシュを確認しました。未署名の評価版です。保存先を開き、組織の規則に従ってSetupを実行してください。\n\n保存先を開きますか？"):
                    try:os.startfile(str(p.parent))
                    except OSError:messagebox.showerror("更新","保存先を開けませんでした。更新フォルダーから確認してください。")
            else:
                self.status.set("評価版の取得に失敗しました。現在の版を維持します。")
                if messagebox.askyesno("取得停止","取得または整合性検査に失敗しました。ブラウザーで配布ページを開きますか？"):
                    self.open_evaluation_page(c.url)
        threading.Thread(target=worker,daemon=True).start()
        self.root.after(100,poll)

    def download_online(self,c):
        if self.project is not None or self.update_busy or self.input_busy or not isinstance(c,private_feed.Candidate):return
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
        if hasattr(self,"save_btn"):
            self.save_btn.configure(state="disabled")
        if hasattr(self,"schema_btn"):self.schema_btn.configure(state="disabled")
        if hasattr(self,"output_table"):
            self.output_table.delete(*self.output_table.get_children());self.output_table.configure(columns=())
            self.output_regions=[];self.output_choice.configure(values=());self.output_choice.set("")
        if getattr(self,"page",0)==2 and self.project is not None:self.show_page(1)

    def refresh_save(self):
        state="normal" if self.candidate is not None and self.project is not None and "decision_block" not in self.project.notices else "disabled"
        self.save_btn.configure(state=state);self.schema_btn.configure(state=state)

    def reset(self):
        self.invalidate(); self.path=None; self.project=None; self.rules={}; self.approved_sheets=set()
        self.selection={}; self.header_depths={}; self.region_rows={}; self.active=None
        self.show_source.set(False);self.render_source()
        self.sheets.delete(0,"end"); self.table.delete(*self.table.get_children())
        self.range_var.set(""); self.keep_sheet.set(False)
        self.schema_btn.configure(state="disabled")
        self.default_headers.set(True);self.mode.set("標準");self.change_mode()
        self.notice_count.set("構造情報")
        self.generate_btn.configure(state="normal")
        self.same_rows.set(False);self.coordinates.set(True);self.palette.set(False)
        self.edit_layout_btn.configure(state="normal");self.tabs.tab(1,state="normal");self.tabs.select(0)
        self.show_page(0);self.status.set("Excelまたは構造JSONを選択してください。")

    def open(self):
        if self.update_busy:
            messagebox.showinfo("更新","更新処理中はExcelを開けません。"); return
        self.input_busy=True
        try:
            p=filedialog.askopenfilename(filetypes=[("Excel workbook","*.xlsx")])
            if p:self.open_project(Path(p))
        finally:self.input_busy=False

    def open_json(self):
        if self.update_busy or self.input_busy:return
        self.input_busy=True
        try:
            p=filedialog.askopenfilename(filetypes=[("Sheet Forge 構造JSON","*.json")])
            if p:self.open_schema(Path(p))
        finally:self.input_busy=False

    def open_schema(self,p):
        if self.update_busy:return
        previous=self.input_busy;self.input_busy=True
        try:
            imported=load_schema(Path(p))
            self.reset()
            self.project=imported.project;self.rules=imported.rules
            self.approved_sheets=imported.sheets
            self.same_rows.set(True);self.coordinates.set(True);self.palette.set(imported.styles)
            self.edit_layout_btn.configure(state="disabled");self.tabs.tab(1,state="disabled")
            self.populate()
            if "decision_block" in self.project.notices:
                self.status.set("合否判定等の語を検出したため出力禁止です。")
            else:
                self.status.set("構造JSONを読み込みました。元データなしで生成できます。"+(f" 元の数式・値保持 {imported.substitutions}列は架空値に置き換えます。" if imported.substitutions else ""))
        except ForgeError:
            messagebox.showerror("JSON読み込み停止","Sheet Forgeで保存した構造JSON（形式v2）と、範囲・項目・生成規則を確認してください。")
        finally:self.input_busy=previous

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
            self.status.set("合否判定等の語を検出したため出力禁止です。" if "decision_block" in self.project.notices else "項目名と推定型を確認してください。データの値は架空化します。")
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
        for r in self.project.regions:
            for f in r.fields:
                self.rules.setdefault((r.key,f.column),Rule(f.kind,f.pattern,approved_label=self.default_headers.get()))
        self.summary.set(f"{len({r.sheet for r in self.project.regions})}シート / {len(self.project.regions)}表 / {sum(len(r.fields) for r in self.project.regions)}項目")
        n=len(risks(self.project))
        blocked="decision_block" in self.project.notices
        self.notice_count.set("出力禁止" if blocked else f"要確認 {n}件" if n else "構造情報")
        self.generate_btn.configure(state="disabled" if blocked else "normal")
        self.sheets.selection_set(0); self.choose_sheet();self.show_page(1)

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
        if len(selected)>1 and (k in {"retain","sum","formula"} or (k=="id" and self.link.get().strip())):
            messagebox.showinfo("一括設定","元値保持、合計式、連動IDは1列ずつ設定してください。見出しの一括保持は専用ボタンを使用してください。");return
        try:
            count=int(self.category_count.get()) if k=="category" else 0
            if k=="category" and not 1<=count<=32: raise ValueError()
            blank=int(self.blank_every.get())
            if not 0<=blank<=1000:raise ValueError()
        except ValueError:
            messagebox.showerror("規則","選択肢数は1〜32、空欄間隔は0〜1000です。");return
        approved_formula=False
        if k=="formula":
            f=next(x for x in self.active.fields if x.column==col)
            if f.formula_template is None:
                messagebox.showerror("数式","同じ行を参照する統一された対応数式がありません。");return False
            if not messagebox.askyesno("数式の保持","この列の計算式を架空数値に対して再利用します。式に機密情報が含まれていないことを確認しましたか？"):return False
            approved_formula=True;blank=0
        retain=False
        if k=="retain" and self.mode.get()!="カスタム":
            messagebox.showinfo("元値保持","元値を残すにはカスタムモードを選択してください。標準・機密構造保護では元値を残しません。");return
        if k=="retain":
            f=next(x for x in self.active.fields if x.column==col)
            if not f.retention_safe:
                messagebox.showerror("元値保持","数式・エラー・非対応値を含む列は保持できません。");return
            if not messagebox.askyesno("元値保持の承認","選んだ列の元の値を出力します。選択範囲の全セルが機密情報を含まないと確認しましたか？ 実データの利用はまだ禁止です。"):
                return
            retain=True;blank=0
            self.same_rows.set(True)
        rule=Rule(k,self.pattern.get().strip() if k=="id" else "",self.keep.get(),self.link.get().strip() if k=="id" else "",count,{"行連動":"row","主キー":"primary","参照キー":"foreign"}[self.role.get()] if k=="id" else "row",blank,retain,self.parameters.get().strip() if k in {"number","date","datetime","sum"} else "",approved_formula)
        for i in selected:self.rules[(self.active.key,i)]=rule
        self.invalidate(); self.choose_sheet()
        if self.table.exists(str(col)):
            self.table.selection_set([str(i) for i in selected]); self.table.see(str(col)); self.choose_field()
        self.status.set(f"{len(selected)}列に規則を適用しました。")
        return True

    def batch_labels(self,keep):
        if not self.active or not self.table.selection():return
        cols=[int(i) for i in self.table.selection()]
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
        mode=self.mode.get()
        try:
            ensure_exportable(self.project)
            if mode=="機密構造保護":raw,report=build_protected(self.project)
            else:
                if mode=="標準":standard_rules(self.project,self.rules)
                raw,report=build(self.project,None if self.same_rows.get() else int(self.rows.get()),self.rules,self.approved_sheets,preserve_coordinates=self.coordinates.get(),region_rows=self.region_rows,preserve_palette=self.palette.get())
            self.candidate=raw;self.report=report
            self.output_regions=[(s["sheet_name"],r) for s in report["output_schema"]["sheets"] for r in s["regions"]]
            self.output_choice.configure(values=[f"{title} / 表 {r['region']}" for title,r in self.output_regions])
            self.output_choice.current(0);self.render_output()
            self.output_summary.set(f"{mode} / {report['sheets']}シート・{report['regions']}表・合計{sum(report['generated_rows'])}行")
            self.show_page(2);self.refresh_save()
            self.status.set("架空データを生成しました。出力内容を確認し、ダミーExcelを保存してください。")
        except ForgeError as exc:
            messages={
                "Admissions decision workbook blocked":"合否判定・入学選考等を示す語を検出しました。全モードで出力できません。",
                "Formula retention requires approved uniform numeric formula":"数式を保持する列には対応式と明示承認が必要です。",
                "Formula requires same-row generated numeric operands":"保持する式の参照先を同じ表の数値生成列にしてください。別行・別表・数式列参照には対応しません。",
                "Source retention requires custom mode":"元値保持の設定が残っています。カスタムモードにするか、生成規則を架空化に戻してください。",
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
            self.invalidate()
            messagebox.showerror("生成停止",messages.get(str(exc),"規則、範囲、元情報との一致、生成行数を確認してください。"))
        except Exception:
            self.invalidate()
            messagebox.showerror("生成停止","規則、範囲、元情報との一致、生成行数を確認してください。")

    def save(self):
        if self.candidate is None or not self.export_reminder():return
        dest=filedialog.asksaveasfilename(defaultextension=".xlsx",initialfile="synthetic-candidate.xlsx",filetypes=[("Excel workbook","*.xlsx")])
        if not dest: return
        try:
            save_candidate(self.candidate,Path(dest))
            self.status.set("ダミーExcelを保存しました。共有前にExcel全体を確認してください。")
        except Exception: messagebox.showerror("保存停止","既存ファイルには上書きしません。別名で保存してください。")

    def save_schema(self):
        if self.candidate is None or self.report is None or not self.export_reminder():return
        dest=filedialog.asksaveasfilename(defaultextension=".json",initialfile="schema-candidate.json",filetypes=[("JSON","*.json")])
        if not dest: return
        try:
            with Path(dest).open("x",encoding="utf-8") as f: json.dump(self.report["output_schema"],f,ensure_ascii=False,indent=2)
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
