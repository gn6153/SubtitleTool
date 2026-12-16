"""음성과 대본 시각 비교. 실제 음성 인식은 거치지 않고 낱말 목록을 직접 만든다."""
import tkinter as tk
from tkinter import messagebox

import openpyxl

from subtitle_tool.core.document import Document
from subtitle_tool.sync import find_voice_starts, spoken_text
from subtitle_tool.ui.app import App


def words_of(text, start, step=0.3):
    return [(start + i * step, start + i * step + 0.25, w, 0.9) for i, w in enumerate(text.split())]


def test_spoken_text_drops_directions_and_names():
    assert spoken_text("(V.O) 주인공: 안녕하세요 반가워요") == spoken_text("안녕하세요 반가워요")
    assert spoken_text("A: 오늘은 날씨가 좋네 / B: 정말 그렇네요") == spoken_text("오늘은 날씨가 좋네 정말 그렇네요")


def test_find_voice_starts_matches_near_the_script_time():
    words = words_of("오늘은 날씨가 정말 좋네요", 6.5) + words_of("저쪽으로 같이 가볼까요", 10.2) + \
        words_of("오늘은 날씨가 정말 좋네요", 60.0)  # 멀리서 반복되는 같은 말은 고르지 않는다
    rows = [(4, 5.0, "오늘은 날씨가 정말 좋네요"), (5, 10.0, "저쪽으로 같이 가볼까요"),
            (6, 20.0, "호흡"), (7, 30.0, "(호흡) 으아")]
    assert find_voice_starts(rows, words) == {4: 6.5, 5: 10.2}  # 짧은 소리와 지문은 비교하지 않는다


def test_set_times_is_one_undo_step(tmp_path):
    path = tmp_path / "script.xlsx"
    book = openpyxl.Workbook()
    for values in (["t"], ["i"], ["컷", "타임코드", "인물", "대사"], [None, "00:00:01:00", "A", "하나"],
                   [None, "00:00:02:00", "A", "둘"]):
        book.active.append(values)
    book.save(path)
    document = Document(path)
    assert document.set_times({4: "00:00:01:12", 5: "00:00:02:12"}) == 2
    assert [r.time for r in document.rows] == ["00:00:01:12", "00:00:02:12"]
    assert document.set_times({4: "00:00:01:12"}) == 0
    document.undo()
    assert [r.time for r in document.rows] == ["00:00:01:00", "00:00:02:00"]


def make_script(path):
    book = openpyxl.Workbook()
    for values in (["title"], ["info"], ["컷", "타임코드", "인물", "대사", "Character (ENG)", "Dialogue"],
                   ["0010", "00:00:05:00", "주인공", "오늘은 날씨가 정말 좋네요", "Hero", "The weather is so nice today."],
                   [None, "00:00:10:00", "친구", "저쪽으로 같이 가볼까요", "Friend", "Shall we go over there?"],
                   [None, "00:00:15:00", "주인공", "(호흡)", "Hero", "(breathing)"]):
        book.active.append(values)
    book.save(path)


def test_screen_flags_applies_and_undoes(tmp_path, monkeypatch):
    source = tmp_path / "script.xlsx"
    make_script(source)
    words = words_of("오늘은 날씨가 정말 좋네요", 6.5) + words_of("저쪽으로 같이 가볼까요", 10.2)
    root = tk.Tk()
    try:
        root.withdraw()
        app = App(root)
        app.start_buttons[1].invoke()
        screen = app.current
        screen.load(source, new_file=True)
        screen.language.set("영문")  # 영문 자막도 한글 열로 음성과 맞춘다
        screen._language_changed()
        root.update()
        assert screen.document.row(4).text.startswith("The weather")

        screen.finished(words)
        root.update()
        values = [screen.table.item(i, "values") for i in screen.table.get_children()]
        assert [v[5] for v in values] == ["+1.5", "+0.2", "—"]  # 차이(초)
        assert values[0][4].startswith("00:00:06,") and values[2][4] == "—"  # 음성 시각
        assert screen.filters["싱크 차이"].cget("text") == "싱크 차이 1"
        assert "00:00:06,500" in screen.sync_text.cget("text") and "1.5초" in screen.sync_text.cget("text")

        screen.show.set("싱크 차이")
        root.update()
        assert len(screen.table.get_children()) == 1
        screen.show.set("전체")

        screen.apply_sync()
        root.update()
        assert screen.document.row(4).time == "00:00:06:12"
        assert screen.filters["싱크 차이"].cget("text") == "싱크 차이 0"
        screen.undo()
        assert screen.document.row(4).time == "00:00:05:00"

        monkeypatch.setattr(messagebox, "askyesno", lambda *a, **k: True)
        screen.apply_all_sync()
        assert screen.document.row(4).time == "00:00:06:12" and screen.document.row(5).time == "00:00:10:00"
        screen.undo()
        assert screen.document.row(4).time == "00:00:05:00"

        screen.table.selection_set(screen.table.get_children()[0])
        root.update()
        screen.confirm()  # '이대로 두기'와 같다
        assert screen.filters["싱크 차이"].cget("text") == "싱크 차이 0"
        assert 4 in screen.confirmed
    finally:
        root.destroy()


def test_screen_without_korean_column_cannot_compare(tmp_path):
    source = tmp_path / "script.xlsx"
    book = openpyxl.Workbook()
    for values in (["t"], ["i"], ["Cut", None, "Character", "Dialogue"], [None, "00:00:01:00", "Hero", "Hello there."]):
        book.active.append(values)
    book.save(source)
    root = tk.Tk()
    try:
        root.withdraw()
        app = App(root)
        app.start_buttons[1].invoke()
        screen = app.current
        screen.load(source, new_file=True)
        assert screen._korean_text() is None
    finally:
        root.destroy()
