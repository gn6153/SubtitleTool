"""1차 대본 화면에서 고치기 → 저장 → 불러오기. 음성 인식은 거치지 않는다."""
import tkinter as tk
from tkinter import filedialog

from subtitle_tool.draft.pipeline import assemble
from subtitle_tool.draft.scenario import parse_paragraphs
from subtitle_tool.draft.speech import Utterance
from subtitle_tool.ui.app import App

from test_draft import PARAGRAPHS


def test_edit_assign_and_reload(tmp_path, monkeypatch):
    spoken = [Utterance(1.0, 3.0, "첫날이라 너무 긴장해서 일찍 일어났나 그럼 산책이나 할까"),
              Utterance(5.0, 5.5, "삐"), Utterance(9.0, 10.0, "오늘은 그냥 쉬고 싶은데")]
    root = tk.Tk()
    try:
        root.withdraw()
        app = App(root)
        app.start_buttons[0].invoke()
        screen = app.current
        screen.show_draft(assemble(parse_paragraphs(PARAGRAPHS), spoken, [], "24"))
        root.update()
        count = len(screen.document.rows)
        assert len(screen.table.get_children()) == count and screen.current == 1

        screen.text.delete("1.0", "end")
        assert screen.scenario_text.cget("text").startswith("첫날이라")
        screen.insert_heard()
        assert screen.document.row(1).text.endswith("산책이나 할까")
        screen.insert_scenario()
        assert screen.document.row(1).text.endswith("산책이나 할까.")
        screen.move(1)
        root.update()
        assert screen.current == 2

        before = [r.character for r in screen.document.rows]
        screen.table.selection_set(screen.table.get_children()[:2])
        root.update()
        screen.assign_character(screen.selected_numbers(), "Hero")
        assert [r.character for r in screen.document.rows] == ["Hero", "Hero", *before[2:]]
        screen.undo()
        assert [r.character for r in screen.document.rows] == before

        screen.table.selection_set(screen.table.get_children()[0])
        root.update()
        screen.time_entry.delete(0, "end")
        screen.time_entry.insert(0, "00:00:06:00")
        screen.commit()
        row = screen.document.row(screen.current)
        assert row.start_seconds == 6.0

        screen.add_row()
        root.update()
        screen.delete_row()
        screen.merge_row()
        assert len(screen.document.rows) == count - 1

        target = tmp_path / "draft.xlsx"
        screen.write_xlsx(target)
        assert not screen.document.dirty
        monkeypatch.setattr(filedialog, "askopenfilename", lambda **kw: str(target))
        screen.choose_xlsx()
        root.update()
        assert len(screen.document.rows) == count - 1 and screen.document.path == target
    finally:
        root.destroy()
