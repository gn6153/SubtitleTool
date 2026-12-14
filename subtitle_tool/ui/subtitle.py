"""자막 만들기 화면의 동작."""
import re
import tkinter as tk
from fractions import Fraction
from pathlib import Path
from tkinter import filedialog, messagebox

import openpyxl

from .. import media
from ..core.cues import ERROR, Limits, build_cues
from ..core.document import Document, format_like, free_name, time_text
from ..core.script import Mapping, detect
from ..core.speaker import cast_keys, normalize_character, parse
from ..core.srt import save_srt
from ..core.timecode import srt_time, to_seconds
from .workspace import SubtitleLayout

XLSX = [("Excel", "*.xlsx")]


class SubtitleScreen(SubtitleLayout):
    def __init__(self, master):
        super().__init__(master)
        self.document: Document | None = None
        self.cues = []
        self.video = None
        self.video_path: Path | None = None
        self.player = None
        self.current: int | None = None  # 편집 중인 행 번호
        self.loaded = ("", "", "")       # 편집 칸에 채운 값
        self.items: dict[str, tuple] = {}
        self.shortcuts: list[str] = []
        self.languages: dict[str, Mapping] = {}  # 파일에서 찾은 언어별 열
        self._connect()

    # --- 연결 ---------------------------------------------------------------
    def _connect(self):
        for label, command in {
            "대본 선택": self.choose_script, "영상 선택": self.choose_video, "SRT 저장": self.save_srt,
            "XLSX로 저장": self.save_xlsx, "XLSX 다시 불러오기": self.reload, "되돌리기": self.undo,
            "▲ 이전": lambda: self.move(-1), "▼ 다음": lambda: self.move(1), "▶ 구간 듣기": self.listen,
            "여기서 행 나누기": self.split_row, "아래와 합치기": self.merge_row, "행 추가": self.add_row,
            "행 삭제": self.delete_row, "▲": lambda: self.find_step(-1), "▼": lambda: self.find_step(1),
            "바꾸기": self.replace_one, "모두 바꾸기": self.replace_all,
        }.items():
            self.buttons[label].configure(command=command)
        self.table.bind("<<TreeviewSelect>>", self._selected)
        self.show.bind("<<ComboboxSelected>>", lambda e: self.refresh())
        for widget in (self.sheet, self.first_row, self.time_column, self.character_column, self.text_column):
            for event in ("<<ComboboxSelected>>", "<Return>", "<FocusOut>"):
                widget.bind(event, self._mapping_changed, add="+")
        self.language.bind("<<ComboboxSelected>>", self._language_changed)
        for widget in (self.fps, self.offset, *self.limit_entries.values()):
            for event in ("<<ComboboxSelected>>", "<Return>", "<FocusOut>"):
                widget.bind(event, lambda e: self.refresh(), add="+")
        self.find_entry.bind("<Return>", lambda e: self.find_step(1))
        top = self.winfo_toplevel()
        for sequence, command in (("<Control-Return>", self.commit_and_next),
                                  ("<Control-Up>", lambda: self.move(-1)), ("<Control-Down>", lambda: self.move(1)),
                                  ("<Control-f>", self.find_entry.focus_set),
                                  ("<Control-h>", self.replace_entry.focus_set)):
            def handler(_event, run=command):
                run()
                return "break"

            top.bind(sequence, handler)
            self.text.bind(sequence, handler)
            self.shortcuts.append(sequence)
        top.bind("<Control-z>", self._undo_key)
        self.shortcuts.append("<Control-z>")

    def destroy(self):
        self._stop()
        top = self.winfo_toplevel()
        for sequence in self.shortcuts:
            top.unbind(sequence)
        super().destroy()

    def can_leave(self) -> bool:
        self.commit()
        if not (self.document and self.document.dirty):
            return True
        return messagebox.askyesno("저장하지 않은 수정",
                                   "XLSX로 저장하지 않은 수정이 있습니다. 버리고 계속할까요?", parent=self)

    def say(self, message: str):
        self.status.set(message)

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
        return Limits(line, lines, cps, low, high)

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
                    ", ".join(i.message for i in cue.issues)))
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

    def commit(self) -> bool:
        """편집 칸에서 바꾼 값만 행에 반영한다."""
        if not self.document or self.current is None:
            return False
        values = self._editor_values()
        changes = {name: new for name, new, old in zip(("time", "character", "text"), values, self.loaded)
                   if new != old}
        self.loaded = values
        return bool(changes) and self.document.update(self.current, **changes)

    def _selected(self, _event=None):
        selected = self.table.selection()
        if not selected or selected[0] not in self.items:
            return
        number = self.items[selected[0]][0]
        if number == self.current:
            return
        if self.commit():
            self.refresh(select=number)
        else:
            self._fill(number)

    def move(self, step: int):
        items = self.table.get_children()
        if not items:
            return
        selected = self.table.selection()
        index = items.index(selected[0]) if selected else 0
        # 한 행이 여러 자막으로 나뉜 경우에는 다음 '행'으로 옮긴다.
        while 0 <= index + step < len(items):
            index += step
            if self.items[items[index]][0] != self.current:
                break
        number = self.items[items[index]][0]
        self.commit()
        self.refresh(select=number)

    def commit_and_next(self):
        self.commit()
        self.refresh()
        self.move(1)

    def undo(self):
        if not self.document:
            return
        self.commit()
        if self.document.undo():
            number, self.current = self.current, None
            if number not in {r.number for r in self.document.rows}:
                number = None
            self.refresh(select=number)
            self.say("되돌렸습니다.")

    def _undo_key(self, event):
        # 입력칸 안에서는 그 칸의 되돌리기를 쓴다.
        if event.widget.winfo_class() not in ("Text", "TEntry", "TCombobox", "Entry"):
            self.undo()

    def _edit(self, action):
        if not self.document or self.current is None:
            self.say("먼저 행을 선택하세요.")
            return
        self.commit()
        try:
            select = action(self.current)
        except ValueError as error:
            self.say(str(error))
            return
        self.current = None
        self.refresh(select=select)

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

    def merge_row(self):
        def action(number):
            self.document.merge_below(number)
            return number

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

    def delete_row(self):
        def action(number):
            index = self.document.index(number)
            self.document.delete(number)
            rows = self.document.rows
            return rows[min(index, len(rows) - 1)].number if rows else None

        self._edit(action)

    # --- 찾기와 바꾸기 -------------------------------------------------------
    def find_step(self, step: int):
        if not self.document:
            return
        if self.commit():
            self.refresh()
        found = self.document.find(self.find_entry.get(), self.scope.get())
        if not found:
            self.say("찾는 말이 없습니다.")
            return
        order = [r.number for r in self.document.rows]
        here = order.index(self.current) if self.current in order else -1
        ahead = [n for n in found if (order.index(n) - here) * step > 0]
        if ahead:
            number = ahead[0] if step > 0 else ahead[-1]
        else:
            number = found[0 if step > 0 else -1]
        self.show.set("전체")
        self.refresh(select=number)
        self.say(f"{found.index(number) + 1} / {len(found)}")

    def replace_one(self):
        query = self.find_entry.get()
        if not self.document or not query:
            return
        self.commit()
        number = self.current
        if number not in self.document.find(query, self.scope.get()):
            self.find_step(1)
            return
        self.document.replace_text(query, self.replace_entry.get(), self.scope.get(), number)
        self.current = None
        self.refresh(select=number)
        self.find_step(1)

    def replace_all(self):
        if not self.document or not self.find_entry.get():
            return
        self.commit()
        count = self.document.replace_text(self.find_entry.get(), self.replace_entry.get(), self.scope.get())
        number, self.current = self.current, None
        self.refresh(select=number)
        self.say(f"{count}곳을 바꿨습니다." if count else "찾는 말이 없습니다.")

    # --- 듣기와 저장 ---------------------------------------------------------
    def _stop(self):
        if getattr(self, "player", None) and self.player.poll() is None:
            self.player.terminate()

    def listen(self):
        if not self.video_path or not self.video.has_audio:
            self.say("음성이 있는 영상을 먼저 선택하세요.")
            return
        cues = [c for c in self.cues if self.current in c.rows and c.start is not None]
        if not cues:
            self.say("시각이 있는 행을 선택하세요.")
            return
        self._stop()
        start, end = float(cues[0].start), float(cues[-1].end)
        try:
            self.player = media.play(self.video_path, max(0, start - 0.2), end - start + 0.4)
        except RuntimeError as error:
            self.say(str(error))

    def _ask_new_file(self, default: Path, kind: str) -> Path | None:
        default = free_name(default)
        path = filedialog.asksaveasfilename(
            parent=self, initialdir=default.parent, initialfile=default.name, defaultextension=default.suffix,
            filetypes=[(kind, f"*{default.suffix}")], confirmoverwrite=False)
        if not path:
            return None
        if Path(path).exists():
            messagebox.showwarning("덮어쓰지 않습니다", "이미 있는 파일입니다. 다른 이름으로 저장하세요.", parent=self)
            return None
        return Path(path)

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
