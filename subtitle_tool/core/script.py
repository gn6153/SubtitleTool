"""검수한 대본 XLSX를 읽는다. 원본은 읽기만 한다."""
from dataclasses import dataclass

import openpyxl
from openpyxl.utils import column_index_from_string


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
