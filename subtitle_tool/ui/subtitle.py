"""자막 만들기 화면의 동작."""
import re
import tkinter as tk
from fractions import Fraction
from pathlib import Path
from tkinter import filedialog, messagebox

import openpyxl

from .. import media
from ..core.cues import ERROR, PRESETS, Limits, build_cues
from ..core.document import Document, format_like, time_text
from ..core.script import Mapping, detect
from ..core.speaker import cast_keys, normalize_character, parse
from ..core.srt import save_srt
from ..core.timecode import srt_time, to_seconds
from .editor import XLSX, EditorActions
from .workspace import SubtitleLayout


class SubtitleScreen(EditorActions, SubtitleLayout):
    def __init__(self, master):
        super().__init__(master)
        self._init_editor()
        self.cues = []
        self.languages: dict[str, Mapping] = {}  # 파일에서 찾은 언어별 열
        self._connect()

    # --- 연결 ---------------------------------------------------------------
    def _connect(self):
        self._connect_editor({
            "대본 선택": self.choose_script, "영상 선택": self.choose_video, "SRT 저장": self.save_srt,
            "XLSX로 저장": self.save_xlsx, "XLSX 다시 불러오기": self.reload,
        })
        self.show.bind("<<ComboboxSelected>>", lambda e: self.refresh())
        for widget in (self.sheet, self.first_row, self.time_column, self.character_column, self.text_column):
            for event in ("<<ComboboxSelected>>", "<Return>", "<FocusOut>"):
                widget.bind(event, self._mapping_changed, add="+")
        self.language.bind("<<ComboboxSelected>>", self._language_changed)
        for widget in (self.fps, self.offset, *self.limit_entries.values()):
            for event in ("<<ComboboxSelected>>", "<Return>", "<FocusOut>"):
                widget.bind(event, lambda e: self.refresh(), add="+")

    # --- 파일 ---------------------------------------------------------------
    def choose_script(self):
        if not self.can_leave():
            return
        path = filedialog.askopenfilename(parent=self, filetypes=XLSX)
        if path:
            self.load(Path(path), new_file=True)

    def mapping(self) -> Mapping:
        letters = []
        for widget in (self.time_column, self.character_column, self.text_column):
            letter = widget.get().strip().upper()
            if not re.fullmatch(r"[A-Z]{1,2}", letter):
                raise ValueError("열은 A, B처럼 영문자로 지정하세요")
            letters.append(letter)
        row = self.first_row.get().strip()
        if not row.isdigit() or int(row) < 1:
            raise ValueError("시작 행은 1 이상의 숫자입니다")
        return Mapping(self.sheet.get() or None, int(row), *letters)

    def _set_columns(self, mapping: Mapping):
        if mapping.sheet:
            self.sheet.set(mapping.sheet)
        for widget, value in ((self.first_row, str(mapping.first_row)), (self.time_column, mapping.time),
                              (self.character_column, mapping.character), (self.text_column, mapping.text)):
            widget.delete(0, "end")
            widget.insert(0, value)

    def _language_changed(self, _event=None):
        """한영 열이 함께 있으면 고른 언어의 열을 다시 읽는다."""
        wanted = self.languages.get(self.language.get())
        if not self.document or not wanted or wanted == self.document.mapping:
            self.refresh()
        elif self.can_leave():
            self._set_columns(wanted)
            self.load(self.document.path)

    def load(self, path: Path, new_file=False):
        try:
            if new_file:
                mapping, self.languages = detect(path)
                self._set_columns(mapping)
            book = openpyxl.load_workbook(path, read_only=True)
            sheets = book.sheetnames
            book.close()
            self.sheet.configure(values=sheets)
            if self.sheet.get() not in sheets:
                self.sheet.set(sheets[0])
            document = Document(path, self.mapping())
        except Exception as error:  # 손상 파일 등 openpyxl의 예외 종류가 여럿이다
            messagebox.showerror("대본을 열 수 없습니다", str(error), parent=self)
            return
        self.document, self.current = document, None
        if new_file:
            text = "".join(r.text for r in document.rows)
            hangul = sum("가" <= c <= "힣" for c in text)
            self.language.set("한글" if hangul > len(text) * 0.2 else "영문")
        self.refresh()
        self.say(f"{path.name} · 대사 {len(document.rows)}행을 읽었습니다.")

    def _mapping_changed(self, _event=None):
        if not self.document:
            return
        try:
            mapping = self.mapping()
        except ValueError as error:
            self.say(str(error))
            return
        if mapping != self.document.mapping and self.can_leave():
            self.load(self.document.path)

    def reload(self):
        if not self.document:
            self.say("먼저 대본을 선택하세요.")
        elif self.can_leave():
            self.load(self.document.path)

    def choose_video(self):
        path = filedialog.askopenfilename(
            parent=self, filetypes=[("영상", "*.mp4 *.mov *.mkv *.avi"), ("모두", "*.*")])
        if path:
            self.load_video(Path(path))

    def load_video(self, path: Path):
        try:
            video = media.probe(path)
        except Exception as error:
            messagebox.showerror("영상을 읽을 수 없습니다", str(error), parent=self)
            return
        self.video, self.video_path = video, path
        self.video_info.configure(text=f"{path.name}\n{video.describe()}")
        self.refresh()

    # --- 자막 만들기 ---------------------------------------------------------
    def limits(self) -> Limits:
        language = self.language.get()
        values = [self.limit_entries[language, "line"].value(), self.limit_entries["lines"].value(),
                  self.limit_entries[language, "cps"].value(), self.limit_entries["min"].value(),
                  self.limit_entries["max"].value()]
        try:
            line, lines, cps = (int(v) for v in values[:3])
            low, high = (float(v) for v in values[3:])
        except ValueError:
            raise ValueError("자막 한도에는 숫자를 넣으세요") from None
        if line < 5 or lines < 1 or cps < 1 or not 0 < low <= high:
            raise ValueError("자막 한도 값이 너무 작거나 순서가 맞지 않습니다")
        solo = PRESETS["en" if language == "영문" else "ko"].solo_chars
        return Limits(line, lines, cps, low, high, solo)

    def offset_seconds(self) -> float:
        try:
            return float(self.offset.get().strip() or 0)
        except ValueError:
            raise ValueError("오프셋은 초 단위 숫자입니다") from None

    def build(self):
        end = self.video.duration if self.video else None
        return build_cues(self.document.rows, self.limits(), self.fps.get(), self.offset_seconds(), end)

    def refresh(self, select: int | None = None):
        if not self.document:
            return
        try:
            self.cues = self.build()
        except (ValueError, KeyError) as error:
            self.say(str(error))
            return
        select = self.current if select is None else select
        cast = cast_keys(r.character for r in self.document.rows)
        rows = {r.number: r for r in self.document.rows}
        self.table.delete(*self.table.get_children())
        self.items = {}
        only_problems = self.show.get() == "확인 필요"
        for position, cue in enumerate(self.cues, 1):
            if only_problems and not cue.issues:
                continue
            level = "err" if any(i.level == ERROR for i in cue.issues) else "warn" if cue.issues else ""
            for number in cue.rows:
                row = rows[number]
                # 같은 시각의 행이 한 자막이 되면, 편집할 수 있게 행마다 한 줄씩 보여 준다.
                shown = cue.text if len(cue.rows) == 1 else " / ".join(
                    p.render() for p in parse(row.character, row.text, cast))
                item = self.table.insert("", "end", tags=(level,), values=(
                    position, number if number > 0 else "추가",
                    srt_time(cue.start) if cue.start is not None else "—",
                    srt_time(cue.end) if cue.end is not None else "—",
                    normalize_character(row.character), shown.replace("\n", " ⏎ "),
                    "● " + ", ".join(i.message for i in cue.issues) if cue.issues else ""))
                self.items[item] = (number, cue)
        errors = sum(any(i.level == ERROR for i in c.issues) for c in self.cues)
        warnings = sum(bool(c.issues) for c in self.cues) - errors
        self.summary.configure(text=f"자막 {len(self.cues)}개 · 오류 {errors} · 경고 {warnings}")
        self.character.configure(
            values=sorted({normalize_character(r.character) for r in self.document.rows if r.character}))
        if not self._select(select):
            if self.items:
                self._select(next(iter(self.items.values()))[0])
            else:
                self._fill(None)

    def _select(self, number) -> bool:
        for item, (row_number, _cue) in self.items.items():
            if row_number == number:
                self.table.selection_set(item)
                self.table.see(item)
                self._fill(number)
                return True
        return False

    # --- 편집 ---------------------------------------------------------------
    def _fill(self, number):
        values = ("", "", "")
        if number is not None:
            row = self.document.row(number)
            values = (time_text(row.time), normalize_character(row.character), row.text)
        if number != self.current or values != self._editor_values():
            self.time_entry.delete(0, "end")
            self.time_entry.insert(0, values[0])
            self.character.set(values[1])
            self.text.delete("1.0", "end")
            self.text.insert("1.0", values[2])
            self.text.edit_reset()
        self.current, self.loaded = number, values
        shown = "  |  ".join(c.text.replace("\n", " ⏎ ") for c in self.cues if number in c.rows)
        reasons = dict.fromkeys(i.message for c in self.cues if number in c.rows for i in c.issues)
        if reasons:
            shown += f"\n확인: {', '.join(reasons)}"
        self.preview.configure(text=f"자막 미리보기: {shown or '—'}", wraplength=900)

    def _editor_values(self):
        return (self.time_entry.get().strip(), self.character.get().strip(),
                self.text.get("1.0", "end-1c").strip())

    def split_row(self):
        position = len(self.text.get("1.0", "insert").lstrip())

        def action(number):
            row = self.document.row(number)
            cues = [c for c in self.cues if number in c.rows and c.start is not None]
            second = ""
            if cues and row.text:
                share = Fraction(min(position, len(row.text)), len(row.text))
                second = format_like(
                    to_seconds(row.time, self.fps.get()) + (cues[-1].end - cues[0].start) * share,
                    row.time, self.fps.get())
            return self.document.split(number, position, second)

        self._edit(action)

    def add_row(self):
        def action(number):
            row = self.document.row(number)
            ends = [c.end for c in self.cues if number in c.rows and c.end is not None]
            time = ""
            if ends:
                time = format_like(max(0, ends[-1] - Fraction(str(self.offset_seconds()))),
                                   row.time, self.fps.get())
            return self.document.add_after(number, time, "(새 대사)")

        self._edit(action)

    # --- 듣기와 저장 ---------------------------------------------------------
    def listen(self):
        cues = [c for c in self.cues if self.current in c.rows and c.start is not None]
        if not cues:
            self.say("시각이 있는 행을 선택하세요.")
            return
        self._play(float(cues[0].start), float(cues[-1].end))

    def save_xlsx(self):
        if not self.document:
            self.say("먼저 대본을 선택하세요.")
            return
        if self.commit():
            self.refresh()
        source = self.document.path
        path = self._ask_new_file(source.with_name(f"{source.stem}_수정.xlsx"), "Excel")
        if path:
            self.write_xlsx(path)

    def write_xlsx(self, path: Path):
        try:
            self.document.save_xlsx(path)
        except OSError as error:
            messagebox.showerror("저장할 수 없습니다", str(error), parent=self)
            return
        # 이후의 '다시 불러오기'는 저장한 파일을 읽는다.
        self.current = None
        self.load(path)
        self.say(f"저장했습니다: {path}")

    def save_srt(self):
        if not self.document:
            self.say("먼저 대본을 선택하세요.")
            return
        if self.commit():
            self.refresh()
        try:
            cues = self.build()
        except (ValueError, KeyError) as error:
            self.say(str(error))
            return
        errors = sum(any(i.level == ERROR for i in c.issues) for c in cues)
        if errors:
            self.show.set("확인 필요")
            self.refresh()
            messagebox.showerror("저장할 수 없습니다", f"오류가 있는 자막 {errors}개를 먼저 고치세요.", parent=self)
            return
        warnings = sum(bool(c.issues) for c in cues)
        if warnings and not messagebox.askyesno(
                "확인", f"경고가 있는 자막 {warnings}개가 있습니다. 저장할까요?", parent=self):
            return
        path = self._ask_new_file(self.document.path.with_suffix(".srt"), "SRT")
        if not path:
            return
        try:
            save_srt(path, cues)
        except (ValueError, OSError) as error:
            messagebox.showerror("저장할 수 없습니다", str(error), parent=self)
            return
        self.say(f"저장했습니다: {path}")
