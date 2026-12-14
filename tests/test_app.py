import tkinter as tk

from subtitle_tool.ui.app import build


def test_start_screen_has_two_tasks():
    root = tk.Tk()
    try:
        root.withdraw()
        build(root)
        buttons = root.winfo_children()[0].winfo_children()
        assert [b.cget("text") for b in buttons] == ["1차 대본 만들기", "자막 만들기"]
    finally:
        root.destroy()
