import tkinter as tk
from tkinter import messagebox, ttk


def build(root: tk.Tk) -> None:
    root.title("SubtitleTool")
    root.minsize(360, 160)
    frame = ttk.Frame(root, padding=24)
    frame.pack(fill="both", expand=True)
    # 두 작업은 서로 독립이며 사용자가 직접 선택한다.
    for label in ("1차 대본 만들기", "자막 만들기"):
        ttk.Button(
            frame,
            text=label,
            command=lambda name=label: messagebox.showinfo(name, "아직 구현 전입니다."),
        ).pack(fill="x", pady=6)


def main() -> None:
    root = tk.Tk()
    build(root)
    root.mainloop()
