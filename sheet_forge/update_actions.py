"""Update menu actions. Separate from workbook handling: never runs while a table is loaded."""
import os
import queue
import threading
import time
import webbrowser
import tkinter as tk
from tkinter import ttk, messagebox
from . import update, private_feed, evaluation_feed
from .version import VERSION, TRUSTED_SIGNER_SHA256


class UpdateActions:
    """Mixin for StudioApp. Expects root, project, status, input_busy and update_btn."""

    def change_online(self):
        if self.online_check.get() and not messagebox.askyesno("更新通信","起動中に新しい版があるかを自動で確認します。\n\n表を開いていないときだけ、GitHub CLIにあるmoyashimisosoupのログインを使って配布元に問い合わせます。ログイン情報は保存しません。表の内容も送りません。有効にしますか？"):
            self.online_check.set(False)
        try: update.set_online(self.online_check.get())
        except Exception:
            self.online_check.set(False)
            messagebox.showerror("更新設定","設定を保存できません。")

    def open_evaluation_page(self,url=None):
        if self.project is not None or self.update_busy or self.input_busy:
            messagebox.showinfo("更新","作業中は更新できません。「別の表で作る」で最初の画面に戻ってください。");return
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
            if not automatic: messagebox.showinfo("更新","作業中は更新できません。「別の表で作る」で最初の画面に戻ってください。")
            return
        if not automatic and not self.online_check.get():
            if not messagebox.askyesno("更新通信","GitHub CLIにあるmoyashimisosoupのログインを使って、配布元に新しい版があるかを問い合わせます。ログイン情報は保存しません。表の内容も送りません。確認しますか？"): return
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
                self.status.set("更新を確認できませんでした。通信と、GitHub CLIのログインを確かめてください。")
                if not automatic and messagebox.askyesno("最新版の確認","新しい版があるかを確認できませんでした。GitHub CLIにmoyashimisosoupでログインしているかを確かめてください。\n\nブラウザーで配布ページを開きますか？"):
                    self.open_evaluation_page()
                return
            self.online_candidate=c
            if c is None:
                self.update_btn.configure(text="更新を確認")
                self.status.set("確認範囲に新しい配布版はありません。")
                if not automatic:messagebox.showinfo("最新版の確認",f"現在 v{VERSION}。確認範囲内に新しい配布版はありません。")
                return
            self.status.set(f"更新候補 {c.version} が見つかりました。")
            self.update_btn.configure(text=f"v{c.version} に更新できます")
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
            self.update_btn.configure(text="更新を確認",state="normal")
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
            messagebox.showinfo("更新","作業中は更新できません。「別の表で作る」で最初の画面に戻ってください。"); return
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
        if self.online_check.get() and self.project is None and not self.update_busy and not self.input_busy and (self.online_checked is None or time.monotonic()-self.online_checked>3600):
            self.online_checked=time.monotonic()
            self.check_online(automatic=True)
        self.root.after(60000,self.auto_tick)

    def check_update(self):
        if self.project is not None or self.update_busy or self.input_busy:
            messagebox.showinfo("更新","作業中は更新できません。「別の表で作る」で最初の画面に戻ってください。"); return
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
