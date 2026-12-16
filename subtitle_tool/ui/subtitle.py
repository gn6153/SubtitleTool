"""자막 만들기 화면의 동작."""
import re
import tkinter as tk
from fractions import Fraction
from pathlib import Path
from tkinter import filedialog, messagebox

import openpyxl

from .. import media, sync
from ..core.cues import ERROR, PRESETS, Limits, build_cues
from ..core.document import Document, format_like, time_text
from ..core.script import Mapping, detect, read_rows
from ..core.speaker import cast_keys, normalize_character, parse
from ..core.srt import save_srt
from ..core.timecode import srt_time, to_seconds
from . import theme
from .analysis import Analysis
from .editor import XLSX, EditorActions, StillView
from .workspace import SubtitleLayout

SYNC_LIMIT = 1.0  # 대본 시각이 음성과 이만큼(초) 넘게 다르면 확인 표시를 한다
RANGES = ((0, 3), (3, 100))


def stage_of(message: str) -> tuple[int, float]:
    found = re.search(r"(\d+)%", message)
    share = int(found[1]) / 100 if found else 0.0
    return (1, share) if message.startswith("음성 인식") else (0, share)


class SubtitleScreen(Analysis, StillView, EditorActions, SubtitleLayout):
    ranges = RANGES
    stage_of = staticmethod(stage_of)
    failure_title = "싱크를 확인하지 못했습니다"

    def __init__(self, master, toolbar=None):
        super().__init__(master, toolbar)
        self._init_editor()
        self._init_analysis()
        self._init_still()
        self.cues = []
        self.languages: dict[str, Mapping] = {}  # 파일에서 찾은 언어별 열
        self._reset_sync()
        self._connect()

    # --- 연결 ---------------------------------------------------------------
    def _connect(self):
        self._connect_editor({
            "대본 선택": self.choose_script, "영상 선택": self.choose_video, "SRT 저장": self.save_srt,
            "XLSX 저장": self.save_xlsx, "설정 ▾": self.toggle_settings,
            "음성으로 싱크 확인": self.start_sync, "취소": self.cancel, "음성 시각으로 적용": self.apply_sync,
            "▶ 대본 시각에서 듣기": self.listen_script, "▶ 음성 시각에서 듣기": self.listen_voice,
            "이대로 두기": self.confirm, "남은 싱크 차이 모두 적용…": self.apply_all_sync,
        })
        self.show.trace_add("write", lambda *_: self.refresh())
        for widget in (self.sheet, self.first_row, self.time_column, self.character_column, self.text_column):
            for event in ("<<ComboboxSelected>>", "<Return>", "<FocusOut>"):
                widget.bind(event, self._mapping_changed, add="+")
        self.language.bind("<<ComboboxSelected>>", self._language_changed)
        for widget in (self.fps, self.offset, *self.limit_entries.values()):
            for event in ("<<ComboboxSelected>>", "<Return>", "<FocusOut>"):
                widget.bind(event, lambda e: self.refresh(), add="+")
        self.say("대본과 영상을 선택하세요.")

    def still_time(self, number: int):
        starts = [c.start for c in self.cues if number in c.rows and c.start is not None]
        return float(starts[0]) + 0.04 if starts else None

    def format_seconds(self, seconds: float) -> str:
        return srt_time(Fraction(seconds).limit_denominator(1000))

    def listen_range(self, number: int):
        cues = [c for c in self.cues if number in c.rows and c.start is not None]
        return (float(cues[0].start), float(cues[-1].end)) if cues else None

    def _length(self, number: int) -> float:
        found = self.listen_range(number)
        return max(found[1] - found[0], 1.0) if found else 2.5

    def strip_for(self, number: int):
        """싱크 차이가 있는 행은 대본 구간과 음성 구간을 함께 보여 준다."""
        found = self.listen_range(number)
        rows = {r.number: r for r in self.document.rows}
        if found and self._flagged(number, rows):
            voice, length = self.voice[number], self._length(number)
            script = found[0]
            return {"lo": min(script, voice), "hi": max(found[1], voice + length),
                    "bands": [(script, found[1], theme.band), (voice, voice + length, theme.amber_band)],
                    "marks": [(script, theme.text_sub, f"대본 {self.format_seconds(script)}", True),
                              (voice, theme.amber, f"음성 {self.format_seconds(voice)}", False)],
                    "info": f"대본 구간 {self.format_seconds(script)} – {self.format_seconds(found[1])}\n"
                            f"음성 구간 {self.format_seconds(voice)} – {self.format_seconds(voice + length)}"}
        return super().strip_for(number)

    # --- 확인 ---------------------------------------------------------------
    def _issues(self, number: int):
        return [i for c in self.cues if number in c.rows for i in c.issues]

    def _issue_pending(self, number: int) -> bool:
        """오류는 고칠 때까지, 경고는 확인 완료를 누를 때까지 남는다."""
        return any(i.level == ERROR or number not in self.confirmed for i in self._issues(number))

    def is_pending(self, number: int) -> bool:
        rows = {r.number: r for r in self.document.rows}
        return self._flagged(number, rows) or self._issue_pending(number)

    def can_confirm(self, number: int) -> bool:
        if any(i.level == ERROR for i in self._issues(number)):
            self.say("오류는 확인 완료로 넘길 수 없습니다. 고친 뒤 저장하세요.")
            return False
        return True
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
        self.confirmed = document.confirmed_numbers()  # 이전에 저장해 둔 '확인함'을 이어 받는다
        if new_file:
            text = "".join(r.text for r in document.rows)
            hangul = sum("가" <= c <= "힣" for c in text)
            self.language.set("한글" if hangul > len(text) * 0.2 else "영문")
            self._reset_sync()
        self.script_info.configure(text=f"{path.name}  ·  대사 {len(document.rows)}행 · {self.language.get()}")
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

    def choose_video(self):
        path = filedialog.askopenfilename(
            parent=self, filetypes=[("영상", "*.mp4 *.mov *.mkv *.avi"), ("모두", "*.*")])
        if path:
            self.load_video(Path(path))

    def load_video(self, path: Path):
        try:
            video = media.probe(path)
            self.open_frames(path)
        except Exception as error:
            messagebox.showerror("영상을 읽을 수 없습니다", str(error), parent=self)
            return
        self.video, self.video_path = video, path
        self.video_info.configure(text=f"{path.name}  ·  {video.describe()}")
        self._reset_sync()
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
        flagged = {n for n in rows if self._flagged(n, rows)}
        mode = self.show.get()
        self.table.delete(*self.table.get_children())
        self.items = {}
        listed = set()  # 긴 대사가 두 자막으로 나뉘어도 싱크 차이 목록에는 한 번만 보인다
        for position, cue in enumerate(self.cues, 1):
            for number in cue.rows:
                if mode == "확인 필요" and not self._issue_pending(number):
                    continue
                if mode == "싱크 차이" and (number not in flagged or number in listed):
                    continue
                listed.add(number)
                row = rows[number]
                issues = [i for i in cue.issues if i.level == ERROR or number not in self.confirmed]
                level = "err" if any(i.level == ERROR for i in issues) else "warn" if issues or (
                    number in flagged and number not in self.confirmed) else ""
                # 같은 시각의 행이 한 자막이 되면, 편집할 수 있게 행마다 한 줄씩 보여 준다.
                shown = cue.text if len(cue.rows) == 1 else " / ".join(
                    p.render() for p in parse(row.character, row.text, cast))
                notes = (["싱크 확인"] if number in flagged else []) + [i.message for i in issues]
                delta = self._delta(number, rows) if self.analyzed else None
                done = not notes and number in self.confirmed and (
                    bool(cue.issues) or (delta is not None and abs(delta) >= SYNC_LIMIT))
                item = self.table.insert("", "end", tags=(level or ("done" if done else ""),), values=(
                    position, srt_time(cue.start) if cue.start is not None else "—",
                    normalize_character(row.character), shown.replace("\n", " ⏎ "),
                    self._voice_time(number), self._diff_text(number, rows),
                    "✓ 확인함" if done else "● " + ", ".join(notes) if notes else ""))
                self.items[item] = (number, cue)
        errors = sum(any(i.level == ERROR for i in c.issues) for c in self.cues)
        warnings = sum(bool(c.issues) for c in self.cues) - errors
        self.summary.configure(text=f"자막 {len(self.cues)}개 · 오류 {errors} · 경고 {warnings}")
        self.set_counts(전체=len(rows), **{"싱크 차이": len(flagged),
                                         "확인 필요": sum(self._issue_pending(n) for n in rows)})
        self.buttons["남은 싱크 차이 모두 적용…"].state(["!disabled" if flagged else "disabled"])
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
        self.preview.configure(text=f"자막 미리보기: {shown or '—'}")
        self._show_sync(number)
        self._show_still()
        self._after_fill()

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

    # --- 음성과 싱크 -----------------------------------------------------------
    def _reset_sync(self):
        self.voice: dict[int, float] = {}   # 행 번호 → 음성에서 찾은 시작 시각(영상 기준 초)
        self.voice_words = None             # 인식한 낱말. 같은 영상이면 다시 인식하지 않는다
        self.analyzed = False
        self.confirmed = set()              # 확인 완료(싱크 차이는 '이대로 두기'와 같다)

    def _script_seconds(self, row):
        """대본 시각을 영상 기준 초로. 시각이 없거나 읽을 수 없으면 None."""
        try:
            if row.time is None or str(row.time).strip() == "":
                return None
            return float(to_seconds(row.time, self.fps.get()) + Fraction(str(self.offset_seconds())))
        except (ValueError, KeyError):
            return None

    def _delta(self, number, rows) -> float | None:
        """음성 시각 − 대본 시각(초)."""
        voice, row = self.voice.get(number), rows.get(number)
        seconds = self._script_seconds(row) if row is not None else None
        return None if voice is None or seconds is None else voice - seconds

    def _flagged(self, number, rows) -> bool:
        delta = self._delta(number, rows) if self.analyzed else None
        return delta is not None and abs(delta) >= SYNC_LIMIT and number not in self.confirmed

    def _voice_time(self, number) -> str:
        """음성에서 찾은 시작 시각. 분석 전이나 찾지 못했으면 비운다."""
        if not self.analyzed:
            return ""
        voice = self.voice.get(number)
        return "—" if voice is None else srt_time(voice)

    def _diff_text(self, number, rows) -> str:
        if not self.analyzed:
            return ""
        delta = self._delta(number, rows)
        if delta is None:
            return "—"
        return "0.0" if abs(delta) < 0.05 else f"{delta:+.1f}".replace("-", "−")

    def _korean_text(self) -> dict[int, str] | None:
        """대본의 한글 대사 열. 영문 자막도 한글 열로 음성과 맞춘다."""
        try:
            korean = detect(self.document.path)[1].get("한글")
            return {r.number: r.text for r in read_rows(self.document.path, korean)} if korean else None
        except Exception:  # 열려 있던 파일이 바뀌었거나 읽을 수 없는 경우
            return None

    def start_sync(self):
        if self.process:
            return
        if not self.document:
            self.say("먼저 대본을 선택하세요.")
            return
        if not self.video_path:
            self.say("먼저 영상을 선택하세요.")
            return
        if not self.video.has_audio:
            self.say("음성이 없는 영상은 싱크를 확인할 수 없습니다.")
            return
        if self._korean_text() is None:
            messagebox.showinfo("싱크를 확인할 수 없습니다",
                                "대본에서 한글 대사 열을 찾지 못했습니다. 음성과 비교하려면 한글 대사가 필요합니다.",
                                parent=self)
            return
        self.commit()
        if self.voice_words:  # 같은 영상은 다시 인식하지 않는다
            self.finished(self.voice_words)
            return
        self.run_in_process(sync.worker, (str(self.video_path),), "음성 읽는 중")

    def finished(self, words):
        self.voice_words = words
        korean = self._korean_text() or {}
        items = []
        for row in self.document.rows:
            seconds = self._script_seconds(row)
            if row.number in korean and seconds is not None:
                items.append((row.number, seconds, korean[row.number]))
        self.voice = sync.find_voice_starts(items, words)
        self.analyzed = True
        self.refresh()
        rows = {r.number: r for r in self.document.rows}
        flagged = sum(self._flagged(n, rows) for n in rows)
        self.say(f"음성에서 확인한 대사 {len(self.voice)}줄 중 {flagged}줄이 {SYNC_LIMIT:g}초 넘게 다릅니다.")

    def _show_sync(self, number):
        """선택한 행의 음성 시각과 대본 시각을 비교해 보여 준다."""
        rows = {r.number: r for r in self.document.rows} if self.document else {}
        delta = self._delta(number, rows) if self.analyzed and number is not None else None
        flagged = number is not None and self._flagged(number, rows)
        big = delta is not None and abs(delta) >= SYNC_LIMIT
        if not self.analyzed:
            title, text = "싱크", "‘음성으로 싱크 확인’을 누르면 대본 시각을 영상의 음성과 비교합니다."
        elif delta is None:
            title, text = "음성 비교", "음성에서 확실히 찾지 못했습니다. 짧은 대사, 소리, 지문은 비교하지 않습니다."
        elif flagged:
            title = "● 싱크 확인"
            text = (f"대본 {self.format_seconds(self.voice[number] - delta)} → 음성 "
                    f"{self.format_seconds(self.voice[number])} ({delta:+.1f}초)")
        elif big and number in self.confirmed:
            title, text = "✓ 확인함", "이 대사의 싱크는 확인했습니다."
        else:
            title, text = "음성 비교", f"음성과 {delta:+.1f}초 차이입니다 ({SYNC_LIMIT:g}초 이내)."
        self.sync_title.configure(text=title, foreground=theme.amber if flagged else theme.text_sub)
        self.sync_text.configure(text=text)
        for label, enabled in (("▶ 대본 시각에서 듣기", delta is not None), ("▶ 음성 시각에서 듣기", delta is not None),
                               ("음성 시각으로 적용", delta is not None and abs(delta) >= 0.05),
                               ("이대로 두기", flagged)):
            self.buttons[label].state(["!disabled" if enabled else "disabled"])

    def apply_sync(self):
        """이 행의 시작 시각을 음성 시각으로 바꾸고, 다음 확인할 행으로 간다."""
        number = self.current
        if number is None or number not in self.voice:
            return
        self.commit()
        row = self.document.row(number)
        seconds = max(0.0, self.voice[number] - self.offset_seconds())
        time = format_like(Fraction(f"{seconds:.3f}"), row.time, self.fps.get())
        self.document.update(number, time=time)
        self._stop()
        self.resolved(number)
        self.say(f"타임코드를 {time}으로 바꿨습니다. 되돌리기로 취소할 수 있습니다.")

    def apply_all_sync(self):
        if not self.analyzed:
            return
        self.commit()
        rows = {r.number: r for r in self.document.rows}
        times = {}
        for number, row in rows.items():
            if self._flagged(number, rows):
                seconds = max(0.0, self.voice[number] - self.offset_seconds())
                times[number] = format_like(Fraction(f"{seconds:.3f}"), row.time, self.fps.get())
        if not times:
            self.say("남은 싱크 차이가 없습니다.")
            return
        if not messagebox.askyesno(
                "남은 싱크 차이를 모두 적용할까요?",
                f"1초 넘게 다른 {len(times)}줄의 시작 시각을 음성 기준으로 바꿉니다.\n"
                "한 줄씩 확인하지 않은 줄도 포함됩니다. 되돌리기 한 번으로 취소할 수 있습니다.", parent=self):
            return
        count = self.document.set_times(times)
        number, self.current = self.current, None
        self.refresh(select=number)
        self.say(f"{count}줄의 타임코드를 음성에 맞췄습니다. 되돌리기 한 번으로 취소할 수 있습니다.")

    def listen_script(self):
        found = self.listen_range(self.current) if self.current is not None else None
        if found:
            self._play(*found)

    def listen_voice(self):
        number = self.current
        if number is None or number not in self.voice:
            return
        self._play(self.voice[number], self.voice[number] + self._length(number))

    # --- 저장 ---------------------------------------------------------------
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
            self.document.save_xlsx(path, self.confirmed)
        except OSError as error:
            messagebox.showerror("저장할 수 없습니다", str(error), parent=self)
            return
        self.current = None
        self.load(path)
        self.saved("XLSX", path)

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
        self.saved("SRT", path)
