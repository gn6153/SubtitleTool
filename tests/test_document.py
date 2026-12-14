import openpyxl
import pytest

from subtitle_tool.core.document import Document, format_like, free_name
from subtitle_tool.core.script import read_rows


@pytest.fixture
def source(tmp_path):
    book = openpyxl.Workbook()
    sheet = book.active
    for values in (["title"], ["info"], ["Cut No.", None, "Character", "Dialogue"], ["S#1. Camp"],
                   ["0010", "00:00:01:00", "Device", "Battery low."],
                   ["0020", "00:00:03:00", "Hero", "Wait. What is that?"],
                   [None, "00:00:05:00", "Creature", "Pi!"]):
        sheet.append(values)
    path = tmp_path / "script.xlsx"
    book.save(path)
    return path


def test_replace_all_in_character_column_and_undo(source):
    doc = Document(source)
    assert doc.replace_text("device", "Gadget", "캐릭터") == 1
    assert doc.row(5).character == "Gadget" and doc.row(5).text == "Battery low."
    assert doc.undo() and doc.row(5).character == "Device"


def test_split_and_merge(source):
    doc = Document(source)
    new = doc.split(6, 5, "00:00:04:00")
    assert [(r.text, r.time) for r in doc.rows[1:3]] == [("Wait.", "00:00:03:00"), ("What is that?", "00:00:04:00")]
    assert doc.row(new).character == "Hero"
    doc.merge_below(6)
    assert doc.row(6).text == "Wait. What is that?"
    doc.merge_below(6)
    assert (doc.row(6).character, doc.row(6).text) == ("Hero/Creature", "Hero: Wait. What is that? / Creature: Pi!")


def test_saved_copy_keeps_scene_rows_and_original_is_untouched(source, tmp_path):
    before = source.read_bytes()
    doc = Document(source)
    doc.update(6, text="Changed.")
    same = tmp_path / "same.xlsx"
    doc.save_xlsx(same)
    assert [r.text for r in read_rows(same)] == ["Battery low.", "Changed.", "Pi!"]

    doc.delete(5)
    doc.add_after(6, "00:00:04:00", "Added.")
    changed = tmp_path / "changed.xlsx"
    doc.save_xlsx(changed)
    assert [r.text for r in read_rows(changed)] == ["Changed.", "Added.", "Pi!"]
    sheet = openpyxl.load_workbook(changed).active
    assert sheet["A4"].value == "S#1. Camp" and sheet["A5"].value == "0020" and sheet["C3"].value == "Character"
    assert source.read_bytes() == before
    with pytest.raises(FileExistsError):
        doc.save_xlsx(source)
    assert free_name(source).name == "script (2).xlsx"


def test_time_keeps_source_format():
    assert format_like(1.5, "00:00:00:00", "24") == "00:00:01:12"
    assert format_like(1.5, "00:00:00,000", "24") == "00:00:01,500"


def test_detects_script_sheet_and_language_columns(tmp_path):
    from subtitle_tool.core.script import detect

    book = openpyxl.Workbook()
    book.active.title = "cast"
    book.active.append(["name"])
    sheet = book.create_sheet("script")
    for values in (["title"], ["info"], ["컷넘버", None, "인물", "대사", "Character (ENG)", "Dialogue (ENG)"],
                   [None, "00:00:01:00", "주인공", "안녕하세요.", "Hero", "Hello."]):
        sheet.append(values)
    path = tmp_path / "both.xlsx"
    book.save(path)

    mapping, languages = detect(path)
    assert (mapping.sheet, mapping.first_row, mapping.text) == ("script", 4, "D")
    assert (languages["영문"].character, languages["영문"].text) == ("E", "F")
    assert [r.text for r in read_rows(path, languages["영문"])] == ["Hello."]
