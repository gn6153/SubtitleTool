"""저장을 마쳤다는 알림처럼, 두 작업 화면이 함께 쓰는 작은 창."""
import subprocess
import tkinter as tk
from pathlib import Path
from tkinter import ttk

from . import theme


def open_folder(path: Path) -> None:
    """저장한 파일이 선택된 상태로 탐색기를 연다."""
    try:
        subprocess.Popen(["explorer", f"/select,{path}"])
    except OSError:
        pass


def saved(parent, what: str, path: Path) -> None:
    """'저장했습니다' 창. 폴더 열기를 고를 수 있다."""
    window = tk.Toplevel(parent, background=theme.surface)
    window.title("저장했습니다")
    window.transient(parent.winfo_toplevel())
    window.resizable(False, False)
    theme.dark_title_bar(window)
    body = ttk.Frame(window, style="Card.TFrame", padding=18)
    body.pack()
    ttk.Label(body, text=f"{what}를 저장했습니다.", font="font_heading").pack(anchor="w")
    ttk.Label(body, text=str(path), style="Meta.TLabel", wraplength=420, justify="left").pack(anchor="w", pady=(8, 16))
    buttons = ttk.Frame(body, style="Card.TFrame")
    buttons.pack(fill="x")
    ok = ttk.Button(buttons, text="확인", style="Primary.TButton", command=window.destroy)
    ok.pack(side="right")

    def folder():
        open_folder(path)
        window.destroy()

    ttk.Button(buttons, text="폴더 열기", command=folder).pack(side="right", padx=(0, 8))
    window.bind("<Escape>", lambda e: window.destroy())
    window.bind("<Return>", lambda e: window.destroy())
    window.grab_set()
    ok.focus_set()
    window.wait_window()
