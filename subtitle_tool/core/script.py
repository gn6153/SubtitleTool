"""검수한 대본 XLSX를 읽는다. 원본은 읽기만 한다."""
import re
from dataclasses import dataclass, replace

import openpyxl
from openpyxl.utils import column_index_from_string, get_column_letter


@dataclass
class Mapping:
    sheet: str | None = None  # None이면 첫 시트
    first_row: int = 4
    time: str = "B"
    character: str = "C"
    text: str = "D"
    end: str | None = None


@dataclass
class Row:
    number: int
    time: object
    character: str
    text: str
    end: object = None


def _clean(value) -> str:
    return "" if value is None else str(value).strip()


_TIMECODE = re.compile(r"\s*\d{1,2}:\d\d:\d\d")
_CHARACTER_HEADS = ("인물", "캐릭터", "character")
_TEXT_HEADS = ("대사", "dialogue")


def detect(path) -> tuple[Mapping, dict[str, Mapping]]:
    """타임코드가 가장 많은 시트와, 머리줄에서 찾은 언어별 열을 돌려준다."""
    book = openpyxl.load_workbook(path, read_only=True, data_only=True)
    try:
        def timecodes(sheet):
            return sum(1 for row in sheet.iter_rows(max_col=4, values_only=True)
                       if any(isinstance(v, str) and _TIMECODE.match(v) for v in row))

        sheet = max(book.worksheets, key=timecodes)
        base = Mapping(sheet=sheet.title)
        languages: dict[str, Mapping] = {}
        for number, row in enumerate(sheet.iter_rows(max_row=20, values_only=True), 1):
            heads = [_clean(v).casefold() for v in row]
            characters = [i for i, h in enumerate(heads) if h.startswith(_CHARACTER_HEADS)]
            texts = [i for i, h in enumerate(heads) if h.startswith(_TEXT_HEADS)]
            if not characters or len(characters) != len(texts):
                continue
            base = replace(base, first_row=number + 1)
            data = list(sheet.iter_rows(min_row=number + 1, values_only=True))
            for character, text in zip(characters, texts):
                sample = "".join(_clean(r[text]) for r in data if text < len(r))
                if not sample:
                    continue
                hangul = sum("가" <= c <= "힣" for c in sample)
                language = "한글" if hangul > len(sample) * 0.2 else "영문"
                languages.setdefault(language, replace(
                    base, character=get_column_letter(character + 1), text=get_column_letter(text + 1)))
            break
        return next(iter(languages.values()), base), languages
    finally:
        book.close()


def read_rows(path, mapping: Mapping = Mapping()) -> list[Row]:
    """대사가 있는 행만 돌려준다. 장면명 행과 공백 행은 대사 열이 비어 있다."""
    book = openpyxl.load_workbook(path, read_only=True, data_only=True)
    try:
        sheet = book[mapping.sheet] if mapping.sheet else book.worksheets[0]
        columns = {
            name: column_index_from_string(letter) - 1
            for name, letter in (("time", mapping.time), ("character", mapping.character),
                                 ("text", mapping.text), ("end", mapping.end))
            if letter
        }
        rows = []
        for number, cells in enumerate(sheet.iter_rows(values_only=True), 1):
            if number < mapping.first_row:
                continue

            def cell(name):
                index = columns.get(name)
                return cells[index] if index is not None and index < len(cells) else None

            text = _clean(cell("text"))
            if text:
                rows.append(Row(number, cell("time"), _clean(cell("character")), text, cell("end")))
        return rows
    finally:
        book.close()
