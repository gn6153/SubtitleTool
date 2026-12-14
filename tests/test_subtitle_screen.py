"""화면에서 열기 → 고치기 → 저장까지. 파일 대화상자는 거치지 않는다."""
import tkinter as tk

import openpyxl

from subtitle_tool.core.script import read_rows
from subtitle_tool.ui.app import App


def make_script(path):
    book = openpyxl.Workbook()
    sheet = book.active
    for values in (["title"], ["info"], ["Cut No.", None, "Character", "Dialogue"],
                   [None, "00:00:01:00", "Hero", "Hello there."],
                   [None, "00:00:03:00", "Device", "Ready."],
                   [None, "00:00:03:00", "Creature", "Pi!"]):
        sheet.append(values)
    book.save(path)


def test_edit_and_save(tmp_path):
    source = tmp_path / "script.xlsx"
    make_script(source)
    root = tk.Tk()
    try:
        root.withdraw()
        app = App(root)
        app.start_buttons[1].invoke()
        screen = app.current
        screen.load(source, new_file=True)
        root.update()
        assert screen.language.get() == "영문"
        assert len(screen.table.get_children()) == 3  # 같은 시각의 두 행도 따로 고칠 수 있다
        assert screen.current == 4

        screen.text.delete("1.0", "end")
        screen.text.insert("1.0", "Good morning.")
        screen.commit_and_next()
        root.update()
        assert screen.document.row(4).text == "Good morning." and screen.current == 5

        screen.find_entry.insert(0, "Device")
        screen.replace_entry.insert(0, "Gadget")
        screen.replace_all()
        assert screen.document.row(5).character == "Gadget"
        screen.undo()
        assert screen.document.row(5).character == "Device"

        screen.add_row()
        root.update()
        screen.delete_row()
        assert len(screen.document.rows) == 3

        target = tmp_path / "out.xlsx"
        screen.write_xlsx(target)
        assert read_rows(target)[0].text == "Good morning."
        assert not screen.document.dirty
    finally:
        root.destroy()
