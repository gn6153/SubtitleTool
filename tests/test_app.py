import tkinter as tk

from subtitle_tool.ui.app import App


def test_both_tasks_open_and_return():
    root = tk.Tk()
    try:
        root.withdraw()
        app = App(root)
        assert [b.cget("text") for b in app.start_buttons] == ["1차 대본 만들기", "자막 만들기"]
        for index in (0, 1):
            app.start_buttons[index].invoke()
            root.update()
            assert app.current.table is not None
            app.home.invoke()
    finally:
        root.destroy()


def test_blank_limit_uses_default():
    from subtitle_tool.ui.workspace import DefaultEntry

    root = tk.Tk()
    try:
        root.withdraw()
        entry = DefaultEntry(root, 42)
        assert entry.value() == "42"
        entry._enter()
        entry.insert(0, "30")
        entry._leave()
        assert entry.value() == "30"
    finally:
        root.destroy()
