"""1차 대본 화면에서 고치기 → 저장 → 다시 불러오기. 음성 인식은 거치지 않는다."""
import tkinter as tk

from subtitle_tool.draft.pipeline import assemble
from subtitle_tool.draft.scenario import parse_paragraphs
from subtitle_tool.draft.speech import Utterance
from subtitle_tool.ui.app import App

from test_draft import PARAGRAPHS


def test_edit_assign_and_reload(tmp_path):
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
        assert len(screen.table.get_children()) == 3 and screen.current == 1

        screen.move(1)
        root.update()
        assert screen.current == 2
        assert "근처 문장" in screen.source_text.cget("text")
        screen.insert_source()
        assert screen.document.row(2).text == "10포인트 획득"

        screen.table.selection_set(screen.table.get_children()[:2])
        root.update()
        screen.assign_character(screen.selected_numbers(), "Hero")
        assert [r.character for r in screen.document.rows] == ["Hero", "Hero", ""]
        screen.undo()
        assert [r.character for r in screen.document.rows] == ["", "", ""]

        screen.time_entry.delete(0, "end")
        screen.time_entry.insert(0, "00:00:06:00")
        screen.commit()
        row = screen.document.row(screen.current)
        assert row.start_seconds == 6.0

        screen.add_row()
        root.update()
        screen.delete_row()
        screen.merge_row()
        assert len(screen.document.rows) == 2

        target = tmp_path / "draft.xlsx"
        screen.write_xlsx(target)
        assert not screen.document.dirty
        screen.reload()
        root.update()
        assert len(screen.document.rows) == 2 and screen.document.path == target
    finally:
        root.destroy()
