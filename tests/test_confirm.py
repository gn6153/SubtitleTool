"""확인 완료 흐름, 보기 토글 표시, 듣기 막대. 두 작업 화면이 같은 방식으로 동작하는지 함께 본다."""
import tkinter as tk

import openpyxl

from subtitle_tool import media
from subtitle_tool.draft.pipeline import assemble
from subtitle_tool.draft.scenario import parse_paragraphs
from subtitle_tool.draft.speech import Utterance
from subtitle_tool.ui.app import App

from test_draft import PARAGRAPHS


def draft_screen(root):
    spoken = [Utterance(1.0, 3.0, "첫날이라 너무 긴장해서 일찍 일어났나 그럼 산책이나 할까"),
              Utterance(5.0, 5.5, "삐"), Utterance(9.0, 10.0, "전혀 다른 말")]
    app = App(root)
    app.start_buttons[0].invoke()
    screen = app.current
    screen.show_draft(assemble(parse_paragraphs(PARAGRAPHS), spoken, [], "24"))
    root.update()
    return screen


def test_draft_confirm_removes_row_and_moves_on():
    root = tk.Tk()
    try:
        root.withdraw()
        screen = draft_screen(root)
        problems = [r.number for r in screen.document.rows if r.reason]
        assert problems and "시각 추정" not in " ".join(r.reason for r in screen.document.rows)
        assert screen.counts["확인 필요"] == len(problems)
        screen.show.set("확인 필요")
        root.update()
        assert screen.filters["확인 필요"].cget("text").startswith("● 확인 필요")  # 고른 보기를 표시한다
        assert not screen.filters["전체"].cget("text").startswith("●")
        assert [screen.items[i][0] for i in screen.table.get_children()] == problems

        screen.table.selection_set(screen.table.get_children()[0])
        root.update()
        assert screen.current == problems[0]
        screen.confirm()
        root.update()
        assert screen.counts["확인 필요"] == len(problems) - 1
        assert problems[0] not in [screen.items[i][0] for i in screen.table.get_children()]
        if len(problems) > 1:
            assert screen.current == problems[1]  # 다음 확인할 행으로 넘어간다

        screen.show.set("전체")
        root.update()
        marks = [screen.table.item(i, "values")[5] for i in screen.table.get_children()
                 if screen.items[i][0] == problems[0]]
        assert marks == ["✓ 확인함"]
    finally:
        root.destroy()


def test_listen_strip_and_playback(monkeypatch):
    class FakePlayback:
        def __init__(self, path, start, length):
            self.start, self.length, self.position, self.running = start, length, start + 0.5, True
            started.append((start, length))

        def stop(self):
            self.running = False

    started = []
    monkeypatch.setattr(media, "Playback", FakePlayback)
    root = tk.Tk()
    try:
        root.withdraw()
        screen = draft_screen(root)
        screen.video_path, screen.video = "x.mp4", media.Video(60.0, 24.0, True)
        row = screen.document.row(screen.current)
        assert screen.strip_data["lo"] == row.start_seconds
        assert "듣기 구간" in screen.strip_info.cget("text")

        screen.toggle_listen()
        start, length = started[-1]
        assert start == row.start_seconds  # 앞뒤 여유 없이 그 구간만 듣는다
        assert screen.buttons["▶ 구간 듣기"].cget("text") == "❚❚ 일시정지"
        assert screen.strip_now.cget("text") == screen.format_seconds(start + 0.5)

        screen.toggle_listen()  # 일시정지: 멈춘 자리의 타임코드가 남는다
        assert screen.buttons["▶ 구간 듣기"].cget("text") == "▶ 이어 듣기"
        assert screen.strip_now.cget("text") == screen.format_seconds(start + 0.5)
        screen.toggle_listen()  # 이어 듣기: 멈춘 자리부터
        assert started[-1][0] == start + 0.5 and len(started) == 2
        assert screen.buttons["▶ 구간 듣기"].cget("text") == "❚❚ 일시정지"

        screen.toggle_listen()
        screen.move(1)  # 다른 행으로 옮기면 듣던 것을 비운다
        root.update()
        assert screen.buttons["▶ 구간 듣기"].cget("text") == "▶ 구간 듣기" and screen.strip_now.cget("text") == ""
    finally:
        root.destroy()


def subtitle_screen(root, tmp_path, rows):
    source = tmp_path / "script.xlsx"
    book = openpyxl.Workbook()
    for values in (["t"], ["i"], ["Cut", None, "Character", "Dialogue"], *rows):
        book.active.append(values)
    book.save(source)
    app = App(root)
    app.start_buttons[1].invoke()
    screen = app.current
    screen.load(source, new_file=True)
    root.update()
    return screen


def test_subtitle_warning_confirm_and_error_blocked(tmp_path):
    root = tk.Tk()
    try:
        root.withdraw()
        # 첫 줄: 노출 시간이 너무 짧아 경고, 둘째 줄은 정상
        rows = [[None, "00:00:01:00", "Hero", "Hello there, my old friend, how have you been so long?"],
                [None, "00:00:01:02", "Hero", "Hi."],
                [None, "00:00:09:00", "Hero", "Fine."]]
        screen = subtitle_screen(root, tmp_path, rows)
        pending = [n for n in (r.number for r in screen.document.rows) if screen._issue_pending(n)]
        assert pending and screen.counts["확인 필요"] == len(pending)
        errors = [n for n in pending if any(i.level == "오류" for i in screen._issues(n))]
        screen.table.selection_set(screen.table.get_children()[0])
        root.update()
        first = screen.current
        screen.confirm()
        if first in errors:
            assert first not in screen.confirmed  # 오류는 확인 완료로 넘기지 못한다
        else:
            assert first in screen.confirmed and screen.counts["확인 필요"] == len(pending) - 1
    finally:
        root.destroy()


def test_typed_character_joins_choice_list():
    root = tk.Tk()
    try:
        root.withdraw()
        screen = draft_screen(root)
        assert str(screen.character.cget("state")) == "normal"  # 선택만이 아니라 직접 쓸 수 있다
        screen.character.set("새 인물")
        screen._remember_character()
        assert "새 인물" in screen.character.cget("values")
        screen.commit()
        screen.refresh()
        assert "새 인물" in screen.character.cget("values")  # 행에 남았으니 행을 옮겨도 목록에 있다
    finally:
        root.destroy()


def test_find_count_and_replace_all_notice(quiet_dialogs):
    root = tk.Tk()
    try:
        root.withdraw()
        screen = draft_screen(root)
        assert screen.find_count.cget("text") == ""
        screen.find_entry.insert(0, "zzz")
        screen._update_find_count()
        assert screen.find_count.cget("text") == "결과 없음"
        screen.find_entry.delete(0, "end")
        screen.find_entry.insert(0, "오늘")
        total = len(screen.document.find("오늘", screen.scope.get()))
        assert total
        screen.find_step(1)
        root.update()
        assert screen.find_count.cget("text") == f"1 / {total}"  # 지금 보는 행이 몇 번째인지

        screen.replace_entry.insert(0, "내일")
        screen.replace_all()
        assert any("모두 바꿨습니다" in str(a) for a in quiet_dialogs)  # 완료 창
        assert not screen.document.find("오늘", screen.scope.get())
        assert screen.find_count.cget("text") == "결과 없음"
    finally:
        root.destroy()


def test_draft_confirmed_rows_survive_save_and_reload(tmp_path):
    from subtitle_tool.draft.document import DraftDocument, DraftRow, load_xlsx
    from subtitle_tool.draft.pipeline import Draft

    rows = [DraftRow(1, "00:00:01:00", "가", "첫째", start_seconds=1, end_seconds=2, reason="음성과 다름"),
            DraftRow(2, "00:00:03:00", "나", "둘째", start_seconds=3, end_seconds=4, reason="음성과 다름")]
    document = DraftDocument(Draft("S1", "1화", "제목", "24", rows))
    document.save_xlsx(tmp_path / "a.xlsx", confirmed={1})
    loaded = load_xlsx(tmp_path / "a.xlsx")
    assert [r.text for r in loaded.rows if r.number in loaded.confirmed_numbers] == ["첫째"]


def test_subtitle_confirmed_rows_survive_save_and_reload(tmp_path):
    import openpyxl
    from subtitle_tool.core.document import Document

    book = openpyxl.Workbook()
    sheet = book.active
    for values in (["title"], ["info"], ["Cut No.", None, "Character", "Dialogue"],
                   ["0010", "00:00:01:00", "Hero", "First line."], ["0020", "00:00:03:00", "Device", "Second line."]):
        sheet.append(values)
    book.save(tmp_path / "s.xlsx")
    document = Document(tmp_path / "s.xlsx")
    assert document.confirmed_numbers() == set() and len(document.rows) == 2
    target = tmp_path / "s_수정.xlsx"
    document.save_xlsx(target, confirmed={document.rows[1].number})
    again = Document(target)
    assert [r.text for r in again.rows if r.number in again.confirmed_numbers()] == ["Second line."]
