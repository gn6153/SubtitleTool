"""검수 중인 1차 대본. XLSX로 저장하고 다시 불러온다."""
from dataclasses import dataclass, field, replace
from pathlib import Path

import openpyxl
from openpyxl.styles import Alignment, Font

from ..core.document import Document
from ..core.script import Row
from ..core.timecode import to_seconds


@dataclass
class Source:
    paragraph: int
    speaker: str
    text: str
    scene: str = ""


@dataclass
class DraftRow(Row):
    cut: str = ""
    start_seconds: float = 0.0
    end_seconds: float = 0.0
    reason: str = ""
    sources: list = field(default_factory=list)
    scene: str = ""


REVIEW = "검수"
_REVIEW_HEAD = ["본문 행", "타임코드", "컷", "시나리오 문단", "시나리오 배역", "시나리오 원문", "장면", "사유", "끝(초)"]


class DraftDocument(Document):
    def __init__(self, draft):
        self.path = None
        self.season, self.episode, self.title, self.fps = draft.season, draft.episode, draft.title, draft.fps
        self.rows = list(draft.rows)
        self.unused = list(draft.unused)
        self.history = []
        self.dirty = True  # 아직 파일로 저장하지 않았다
        self._new = 0

    def _blank(self, row, **changes):
        return DraftRow(**{"number": self._next_number(), "character": row.character, "scene": row.scene,
                           "end": None, **changes})

    def _seconds(self, time: str, fallback: float) -> float:
        try:
            return float(to_seconds(time, self.fps))
        except ValueError:
            return fallback

    def update(self, number: int, **changes) -> bool:
        if "time" in changes:  # 타임코드를 고치면 듣기와 정지 화면도 따라간다
            row = self.row(number)
            start = self._seconds(changes["time"], row.start_seconds)
            changes.update(start_seconds=start, end_seconds=start + row.end_seconds - row.start_seconds)
        return super().update(number, **changes)

    def split(self, number: int, position: int, second_time: str) -> int:
        row = self.row(number)
        new = super().split(number, position, second_time)
        second = self.row(new)
        second.start_seconds = self._seconds(second_time, row.start_seconds)
        second.end_seconds = row.end_seconds
        second.cut, second.sources, second.reason = row.cut, row.sources, row.reason
        self.row(number).end_seconds = second.start_seconds
        return new

    def merge_below(self, number: int) -> None:
        index = self.index(number)
        second = self.rows[index + 1] if index + 1 < len(self.rows) else None
        super().merge_below(number)
        first = self.rows[index]
        first.end_seconds = second.end_seconds
        cuts = (first.cut + " / " + second.cut).split(" / ")
        first.cut = " / ".join(dict.fromkeys(filter(None, cuts)))
        first.sources = first.sources + [s for s in second.sources if s not in first.sources]
        first.reason = ", ".join(dict.fromkeys(filter(None, f"{first.reason}, {second.reason}".split(", "))))

    def add_after(self, number: int, time: str = "", text: str = "") -> int:
        start = self._seconds(time, self.row(number).end_seconds)
        new = super().add_after(number, time, text)
        row = self.row(new)
        row.start_seconds, row.end_seconds = start, start + 1.5
        return new

    def assign(self, numbers, name: str) -> int:
        targets = [i for i, r in enumerate(self.rows) if r.number in set(numbers) and r.character != name]
        if targets:
            self._remember()
            for index in targets:
                self.rows[index] = replace(self.rows[index], character=name)
        return len(targets)

    def nearby_unused(self, number: int) -> list:
        """연결이 없는 행의 앞뒤 연결 사이에 있는, 아직 쓰이지 않은 시나리오 문장."""
        index = self.index(number)
        before = next((r.sources[-1].paragraph for r in reversed(self.rows[:index]) if r.sources), 0)
        after = next((r.sources[0].paragraph for r in self.rows[index + 1:] if r.sources), None)
        return [s for s in self.unused if s.paragraph > before and (after is None or s.paragraph < after)]

    def save_xlsx(self, path) -> None:
        target = Path(path)
        if target.exists():
            raise FileExistsError(f"이미 있는 파일입니다: {target.name}")
        book = openpyxl.Workbook()
        sheet = book.active
        sheet.title = "Sheet1"
        sheet.append([self.season])
        sheet.append(["방영 순서 화", "타임코드 (본편 녹음시)", " ".join(
            filter(None, (self.episode, f"<{self.title}>" if self.title else "")))])
        sheet.append(["컷넘버", None, "인물", "대사"])
        review = book.create_sheet(REVIEW)
        review.append(_REVIEW_HEAD)
        scene = ""
        for row in self.rows:
            if row.scene and row.scene != scene:
                scene = row.scene
                sheet.append([scene])
            sheet.append([row.cut or None, row.time, row.character or None, row.text or None])
            review.append([sheet.max_row, row.time, row.cut, ", ".join(str(s.paragraph) for s in row.sources),
                           ", ".join(s.speaker for s in row.sources), " ".join(s.text for s in row.sources),
                           row.scene, row.reason, round(row.end_seconds, 3)])
        for source in self.unused:  # 본문 행과 영상 시각을 비워 둔다
            review.append([None, None, None, source.paragraph, source.speaker, source.text, source.scene,
                           "시나리오에만 있음", None])

        for page, widths in ((sheet, (12, 16, 22, 70)), (review, (9, 13, 12, 12, 16, 60, 24, 24, 9))):
            for index, width in enumerate(widths):
                page.column_dimensions[chr(65 + index)].width = width
            for line in page.iter_rows():
                for cell in line:
                    cell.alignment = Alignment(vertical="top", wrap_text=True)
        for cell in (*sheet[3], *review[1]):
            cell.font = Font(bold=True)
        for line in sheet.iter_rows(min_row=4, max_col=2):
            for cell in line:
                cell.number_format = "@"  # 선행 0과 타임코드를 글자로 유지한다
        book.save(target)
        self.path, self.dirty = target, False


def load_xlsx(path, fps: str = "24") -> DraftDocument:
    """이 도구가 저장한(엑셀에서 고친) 1차 대본을 다시 연다."""
    from .pipeline import Draft

    book = openpyxl.load_workbook(path, data_only=True)
    sheet = book.worksheets[0]

    def text(value):
        return "" if value is None else str(value).strip()

    notes, unused = {}, []
    if REVIEW in book.sheetnames:
        for values in book[REVIEW].iter_rows(min_row=2, values_only=True):
            values = list(values) + [None] * (9 - len(values))
            number, time, _cut, paragraph, speaker, original, scene, reason, end = values[:9]
            if number is None:
                if original:
                    unused.append(Source(paragraph or 0, text(speaker), text(original), text(scene)))
                continue
            source = [Source(int(text(paragraph).split(",")[0]), text(speaker), text(original), text(scene))] \
                if text(paragraph) else []
            # 엑셀에서 행을 옮겨도 맞도록 타임코드로 연결한다
            notes.setdefault(text(time), []).append((source, text(reason), end))

    rows, scene = [], ""
    for number, values in enumerate(sheet.iter_rows(min_row=4, max_col=4, values_only=True), 4):
        cut, time, character, line = (text(v) for v in values)
        if not time and not line:
            scene = cut or scene
            continue
        try:
            start = float(to_seconds(time, fps))
        except ValueError:
            start = 0.0
        sources, reason, end = notes.get(time, []).pop(0) if notes.get(time) else ([], "", None)
        rows.append(DraftRow(number, time, character, line, cut=cut, start_seconds=start,
                             end_seconds=float(end) if end else start + 1.5,
                             reason=reason, sources=sources, scene=scene))
    head = text(sheet.cell(2, 3).value)
    episode, _, title = head.partition("<")
    document = DraftDocument(Draft(text(sheet.cell(1, 1).value), episode.strip(), title.rstrip(">").strip(),
                                   fps, rows, unused))
    document.path, document.dirty = Path(path), False
    return document
