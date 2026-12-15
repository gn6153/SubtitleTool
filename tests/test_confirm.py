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
        assert screen.buttons["▶ 구간 듣기"].cget("text") == "■ 정지"
        assert screen.strip_now.cget("text") == screen.format_seconds(start + 0.5)
        screen.toggle_listen()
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
