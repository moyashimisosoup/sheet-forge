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


def twice(call, wait=2):
    """A single dropped connection should not end an update. Every check runs again in full."""
    try:
        return call()
    except update.SpaceError:
        raise
    except Exception:
        time.sleep(wait)
        return call()


def reason(error, other):
    """What the user can act on. A full drive needs a different answer from a dropped connection."""
    if isinstance(error, update.SpaceError):
        drive = os.path.splitdrive(str(update.inbox()))[0]
        return f"{drive}ドライブの空きが足りません。{-(-error.need // 2**20)}MB以上の空きを作ってから、もう一度お試しください。"
    return other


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
        if not messagebox.askyesno("配布ページ","ブラウザーで配布ページ（GitHub）を開きます。非公開のページなので、moyashimisosoupでログインしてください。開きますか？"):return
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
        self.status.set("新しい版があるかを確認しています…")
        q=queue.Queue()
        def worker():
            try:
                # Unsigned evaluation builds cannot apply signed updates until a pin is installed.
                candidate=twice(private_feed.check) if TRUSTED_SIGNER_SHA256 else None
                if candidate is not None:q.put((True,candidate))
                else:q.put((True,twice(evaluation_feed.check)))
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
                self.status.set("新しい版はありません。")
                if not automatic:messagebox.showinfo("最新版の確認",f"新しい版はありません。いま使っているのは v{VERSION} です。")
                return
            self.status.set(f"新しい版 v{c.version} があります。")
            self.update_btn.configure(text=f"v{c.version} に更新できます")
            if automatic:return
            if isinstance(c,evaluation_feed.Evaluation):
                if messagebox.askyesno("新しい版",f"新しい版 v{c.version} があります。ダウンロードしますか？\n\n配布元のファイルと同じかどうかは、自動で確かめます。インストールは、ダウンロードのあとにご自身で行います。"):
                    self.download_evaluation(c)
                return
            if not update.installed():
                messagebox.showinfo("更新","更新は、インストールしたSheet Forgeから行ってください。");return
            if not TRUSTED_SIGNER_SHA256:
                messagebox.showwarning("更新","この版では、署名付きの更新を使えません。");return
            if messagebox.askyesno("更新",f"v{c.version} に更新しますか？\n\nダウンロードして署名を確かめたあと、アプリを閉じて更新を始めます。"):
                self.download_online(c)
        threading.Thread(target=worker,daemon=True).start()
        self.root.after(100,poll)

    def download_evaluation(self,c):
        if self.project is not None or self.update_busy or self.input_busy or not isinstance(c,evaluation_feed.Evaluation):return
        self.update_busy=True
        q=queue.Queue()
        self.status.set(f"v{c.version} をダウンロードしています…")
        self.update_btn.configure(text="ダウンロード中…",state="disabled")
        def worker():
            try:q.put((True,twice(lambda:evaluation_feed.download(c))))
            except Exception as exc:q.put((False,exc))
        def poll():
            try:ok,p=q.get_nowait()
            except queue.Empty:
                self.root.after(100,poll);return
            self.update_busy=False
            self.update_btn.configure(text="更新を確認",state="normal")
            if ok and self.project is None:
                self.status.set(f"v{c.version} をダウンロードしました。いま使っている版は、まだ変わっていません。")
                if messagebox.askyesno("ダウンロードしました","配布元のファイルと同じことを確かめました。Sheet Forgeを閉じてから、保存先のSetupを実行すると更新できます。\n\n正式な署名のない評価版なので、Windowsの警告が出ることがあります。所属先の規則に従って実行してください。\n\n保存先を開きますか？"):
                    try:os.startfile(str(p.parent))
                    except OSError:messagebox.showerror("更新","保存先を開けませんでした。「その他」の「ダウンロードした更新の保存先を開く」から、もう一度お試しください。")
            else:
                self.status.set("ダウンロードできませんでした。いま使っている版は、そのまま使えます。")
                if isinstance(p,update.SpaceError):
                    messagebox.showwarning("ダウンロードできませんでした",reason(p,""))
                elif messagebox.askyesno("ダウンロードできませんでした","通信が途切れたか、配布元と同じファイルだと確かめられませんでした。\n\nブラウザーで配布ページを開きますか？"):
                    self.open_evaluation_page(c.url)
        threading.Thread(target=worker,daemon=True).start()
        self.root.after(100,poll)

    def download_online(self,c):
        if self.project is not None or self.update_busy or self.input_busy or not isinstance(c,private_feed.Candidate):return
        self.update_busy=True
        q=queue.Queue()
        self.status.set(f"v{c.version} をダウンロードしています…")
        def worker():
            try:q.put((True,update.stage(twice(lambda:private_feed.download(c)))))
            except Exception as exc:q.put((False,exc))
        def poll():
            try:ok,p=q.get_nowait()
            except queue.Empty:
                self.root.after(100,poll);return
            self.update_busy=False
            if ok and self.project is None:
                self.pending_update=p
                self.root.destroy()
            else:
                self.status.set("更新をやめました。いま使っている版は、そのまま使えます。")
                messagebox.showerror("更新できませんでした",reason(p,"通信が途切れたか、正しい配布元のファイルだと確かめられませんでした。"))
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
        except Exception: messagebox.showerror("更新","保存先を開けませんでした。")

    def auto_tick(self):
        if self.auto_check.get() and self.project is None and not self.update_busy and not self.input_busy:
            try:
                if update.installed():
                    p=update.discover(update.inbox())
                    if p and p.name!=self.notified_update:
                        self.notified_update=p.name
                        self.status.set("更新フォルダーに新しい版があります。「その他」の「手元のファイルで更新する」から確認してください。")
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
                messagebox.showinfo("更新","更新は、インストールしたSheet Forgeから行ってください。"); return
            p=update.discover(update.inbox())
        except Exception:
            messagebox.showerror("更新","更新フォルダーを確認できませんでした。"); return
        if p is None:
            messagebox.showinfo("更新","更新フォルダーに新しい版はありません。"); return
        if not TRUSTED_SIGNER_SHA256:
            messagebox.showwarning("更新","この版では、手元のファイルでの更新を使えません。"); return
        if not messagebox.askyesno("更新","更新フォルダーにある新しい版に更新しますか？\n\n署名を確かめたあと、アプリを閉じて更新を始めます。"):
            return
        self.update_busy=True
        dialog=self._dialog("更新")
        dialog.unbind("<Escape>")
        dialog.protocol("WM_DELETE_WINDOW",lambda:None)
        px=self.theme.px
        ttk.Label(dialog,text="署名を確かめています…",style="Strong.TLabel").pack(padx=px(28),pady=(px(20),px(12)))
        progress=ttk.Progressbar(dialog,mode="indeterminate",length=px(260))
        progress.pack(padx=px(28),pady=(0,px(22)));progress.start(15)
        dialog.geometry(f"+{self.root.winfo_rootx()+px(120)}+{self.root.winfo_rooty()+px(160)}")
        dialog.deiconify();dialog.wait_visibility();dialog.grab_set()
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
            else: messagebox.showerror("更新できませんでした","署名と配布元を確かめられませんでした。いま使っている版は、そのまま使えます。")
        threading.Thread(target=worker,daemon=True).start()
        self.root.after(100,poll)
