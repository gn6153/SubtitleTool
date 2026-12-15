"""편집 중인 대본. 원본 파일은 읽기만 하고 결과는 새 파일로 저장한다."""
import re
from copy import copy
from dataclasses import replace
from fractions import Fraction
from pathlib import Path

import openpyxl
from openpyxl.utils import column_index_from_string

from .script import Mapping, Row, read_rows
from .timecode import FRAME_RATES, srt_time, to_seconds


def time_text(value) -> str:
    if value is None:
        return ""
    if isinstance(value, str):
        return value.strip()
    return srt_time(to_seconds(value))


def format_like(seconds, sample, fps: str) -> str:
    """sample과 같은 형식의 타임코드를 만든다. 드롭 프레임은 밀리초 형식을 쓴다."""
    if re.fullmatch(r"\d{1,2}:\d\d:\d\d:\d\d", time_text(sample)) and fps != "29.97DF":
        rate = FRAME_RATES[fps]
        total, frame = divmod(round(Fraction(seconds) * rate), round(rate))
        hours, rest = divmod(total, 3600)
        minutes, secs = divmod(rest, 60)
        return f"{hours:02}:{minutes:02}:{secs:02}:{frame:02}"
    return srt_time(seconds)


class Document:
    """행 번호가 음수인 행은 화면에서 새로 만든 행이다."""

    def __init__(self, path, mapping: Mapping = Mapping()):
        self.path = Path(path)
        self.mapping = mapping
        self.rows = read_rows(path, mapping)
        self.original_numbers = [r.number for r in self.rows]
        self.confirmed_keys = read_confirmed(path)
        self.history: list[list[Row]] = []
        self.dirty = False
        self._new = 0

    def index(self, number: int) -> int:
        return next(i for i, row in enumerate(self.rows) if row.number == number)

    def row(self, number: int) -> Row:
        return self.rows[self.index(number)]

    def _remember(self) -> None:
        self.history.append([copy(r) for r in self.rows])
        del self.history[:-200]
        self.dirty = True

    def undo(self) -> bool:
        if not self.history:
            return False
        self.rows = self.history.pop()
        self.dirty = True
        return True

    def update(self, number: int, **changes) -> bool:
        index = self.index(number)
        changed = replace(self.rows[index], **changes)
        if changed == self.rows[index]:
            return False
        self._remember()
        self.rows[index] = changed
        return True

    def set_times(self, times: dict[int, str]) -> int:
        """여러 행의 타임코드를 한 번에 바꾼다. 되돌리기 한 번으로 복원된다."""
        targets = {n: t for n, t in times.items() if n in {r.number for r in self.rows}}
        if not any(self.row(n).time != t for n, t in targets.items()):
            return 0
        self._remember()
        count = 0
        for index, row in enumerate(self.rows):
            if row.number in targets and row.time != targets[row.number]:
                self.rows[index] = replace(row, time=targets[row.number])
                count += 1
        return count

    def _next_number(self) -> int:
        self._new -= 1
        return self._new

    def _blank(self, row, **changes):
        """row 아래에 새로 만드는 행."""
        return Row(**{"number": self._next_number(), "character": row.character, **changes})

    def add_after(self, number: int, time: str = "", text: str = "") -> int:
        index = self.index(number)
        self._remember()
        row = self._blank(self.rows[index], time=time, text=text)
        self.rows.insert(index + 1, row)
        return row.number

    def delete(self, number: int) -> None:
        index = self.index(number)
        self._remember()
        del self.rows[index]

    def split(self, number: int, position: int, second_time: str) -> int:
        index = self.index(number)
        row = self.rows[index]
        first, second = row.text[:position].strip(), row.text[position:].strip()
        if not first or not second:
            raise ValueError("나눌 위치를 문장 중간에서 고르세요")
        self._remember()
        new = self._blank(row, time=second_time, text=second)
        new.end = row.end
        self.rows[index] = replace(row, text=first, end=None)
        self.rows.insert(index + 1, new)
        return new.number

    def merge_below(self, number: int) -> None:
        index = self.index(number)
        if index + 1 >= len(self.rows):
            raise ValueError("아래에 합칠 행이 없습니다")
        first, second = self.rows[index], self.rows[index + 1]
        self._remember()
        if first.character == second.character:
            merged = replace(first, text=f"{first.text} {second.text}".strip(), end=second.end)
        else:  # 화자가 다르면 배역명을 남기고 '/'로 구분한다
            text = " / ".join(f"{r.character}: {r.text}" if r.character else r.text for r in (first, second))
            names = "/".join(r.character for r in (first, second) if r.character)
            merged = replace(first, character=names, text=text, end=second.end)
        self.rows[index:index + 2] = [merged]

    # --- 찾기와 바꾸기 ------------------------------------------------------
    @staticmethod
    def _fields(scope: str) -> tuple[str, ...]:
        return {"캐릭터": ("character",), "대사": ("text",)}.get(scope, ("character", "text"))

    def find(self, query: str, scope: str = "전체 열") -> list[int]:
        needle = query.casefold()
        if not needle:
            return []
        return [r.number for r in self.rows
                if any(needle in getattr(r, f).casefold() for f in self._fields(scope))]

    def replace_text(self, query: str, value: str, scope: str = "전체 열", number: int | None = None) -> int:
        """number가 없으면 모두 바꾼다. 되돌리기 한 번으로 복원된다."""
        targets = set(self.find(query, scope))
        if number is not None:
            targets &= {number}
        if not targets:
            return 0
        pattern = re.compile(re.escape(query), re.IGNORECASE)
        self._remember()
        count = 0
        for index, row in enumerate(self.rows):
            if row.number not in targets:
                continue
            changes = {}
            for name in self._fields(scope):
                changes[name], found = pattern.subn(lambda _: value, getattr(row, name))
                count += found
            self.rows[index] = replace(row, **changes)
        return count

    # --- 저장 --------------------------------------------------------------
    def confirmed_numbers(self) -> set[int]:
        """파일에 기록된 '확인함' 행 중 지금도 그대로 있는 행의 번호."""
        return {r.number for r in self.rows if row_key(r) in self.confirmed_keys}

    def save_xlsx(self, path, confirmed=()) -> None:
        """새 파일로 저장한다. 행이 그대로면 원본 서식을 유지하고, 늘거나 줄면 값만 옮긴다.
        confirmed: 확인 완료한 행 번호. '확인함' 시트에 남겨 다음에 이어서 쓸 수 있다."""
        target = Path(path)
        if target.exists():
            raise FileExistsError(f"이미 있는 파일입니다: {target.name}")
        columns = {name: column_index_from_string(letter)
                   for name, letter in (("time", self.mapping.time), ("character", self.mapping.character),
                                        ("text", self.mapping.text), ("end", self.mapping.end)) if letter}
        book = openpyxl.load_workbook(self.path)
        sheet = book[self.mapping.sheet] if self.mapping.sheet else book.worksheets[0]
        rows = {r.number: r for r in self.rows}

        def cells(row: Row) -> dict[int, object]:
            values = {"time": row.time, "character": row.character or None, "text": row.text, "end": row.end}
            return {column: values[name] for name, column in columns.items()}

        if [r.number for r in self.rows] == self.original_numbers:
            for number, row in rows.items():
                for column, value in cells(row).items():
                    cell = sheet.cell(number, column)
                    if type(cell).__name__ != "MergedCell":
                        cell.value = value
            self._write_confirmed(book, confirmed)
            book.save(target)
            return

        inserted: dict[int, list[Row]] = {}
        anchor = 0
        for row in self.rows:
            if row.number > 0:
                anchor = row.number
            else:
                inserted.setdefault(anchor, []).append(row)
        output = openpyxl.Workbook()
        result = output.active
        result.title = sheet.title
        width = max(sheet.max_column, *columns.values())
        originals = set(self.original_numbers)

        def append_new(anchor_number):
            for row in inserted.get(anchor_number, []):
                values = cells(row)
                result.append([values.get(c) for c in range(1, width + 1)])

        for number, source in enumerate(sheet.iter_rows(max_col=width, values_only=True), 1):
            if number == self.mapping.first_row:
                append_new(0)
            if number not in originals:
                result.append(list(source))
            elif number in rows:
                values = cells(rows[number])
                result.append([values.get(c, source[c - 1]) for c in range(1, width + 1)])
                append_new(number)
        for letter, dimension in sheet.column_dimensions.items():
            result.column_dimensions[letter].width = dimension.width
        self._write_confirmed(output, confirmed)
        output.save(target)

    def _write_confirmed(self, book, confirmed) -> None:
        if CONFIRMED_SHEET in book.sheetnames:
            del book[CONFIRMED_SHEET]
        keys = [row_key(r) for r in self.rows if r.number in set(confirmed)]
        if keys:
            page = book.create_sheet(CONFIRMED_SHEET)
            page.append(["타임코드", "인물", "대사", "(확인 완료한 행입니다. 지우면 다시 확인 필요로 돌아갑니다)"])
            for key in keys:
                page.append(list(key))
            for column, width in zip("ABC", (16, 16, 60)):
                page.column_dimensions[column].width = width


CONFIRMED_SHEET = "확인함"


def row_key(row) -> tuple[str, str, str]:
    """행을 알아보는 값. 행 위치가 바뀌어도 시각·인물·대사가 같으면 같은 행이다."""
    return tuple("" if v is None else str(v).strip() for v in (row.time, row.character, row.text))


def read_confirmed(path) -> set:
    book = openpyxl.load_workbook(path, read_only=True)
    try:
        if CONFIRMED_SHEET not in book.sheetnames:
            return set()
        return {tuple("" if v is None else str(v).strip() for v in (list(values) + [None] * 3)[:3])
                for values in book[CONFIRMED_SHEET].iter_rows(min_row=2, values_only=True)
                if any(values[:3])}
    finally:
        book.close()


def free_name(path: Path) -> Path:
    """있는 파일을 덮어쓰지 않는 이름."""
    candidate, number = path, 2
    while candidate.exists():
        candidate = path.with_name(f"{path.stem} ({number}){path.suffix}")
        number += 1
    return candidate
