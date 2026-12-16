"""1차 대본 만들기 화면의 동작."""
import re
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

from .. import media
from ..core.document import format_like
from ..core.speaker import normalize_character
from ..draft import pipeline
from ..draft.document import DraftDocument, load_xlsx
from ..draft.scenario import Line
from . import theme
from .analysis import Analysis
from .editor import XLSX, EditorActions, StillView
from .workspace import DraftScreen as DraftLayout

# 단계가 차지하는 전체 진행률 구간. 11분 영상에서 잰 시간 비율을 따른다.
RANGES = ((0, 3), (3, 88), (88, 90), (90, 100))


def stage_of(message: str) -> tuple[int, float]:
    """진행 문구 → (단계 번호, 그 단계의 진행률 0~1)."""
    found = re.search(r"(\d+)%", message)
    share = int(found[1]) / 100 if found else 0.0
    if message.startswith("컷 번호"):
        return 3, share
    if message.startswith("시나리오"):
        return 2, share
    if message.startswith("음성 인식"):
        return 1, share
    return 0, share


class DraftScreen(Analysis, StillView, EditorActions, DraftLayout):
    fields = ("cut", "time", "character", "text")
    ranges = RANGES
    stage_of = staticmethod(stage_of)

    def __init__(self, master, toolbar=None):
        super().__init__(master, toolbar)
        self._init_editor()
        self._init_analysis()
        self._init_still()
        self.scenario_path: Path | None = None
        self._connect_editor({
            "영상 선택": self.choose_video, "시나리오 선택": self.choose_scenario, "분석 시작": self.start,
            "취소": self.cancel, "XLSX 저장": self.save_xlsx, "XLSX 불러오기": self.choose_xlsx,
            "선택 행에 캐릭터 지정": self.ask_character, "시나리오 넣기": self.insert_scenario,
            "음성 넣기": self.insert_heard,
        })
        self.show.trace_add("write", lambda *_: self.refresh())
        self.say("영상과 시나리오를 선택하고 분석을 시작하세요.")

    def still_time(self, number: int):
        return self.document.row(number).start_seconds + 0.04

    def is_pending(self, number: int) -> bool:
        row = self.document.row(number)
        return bool(row.reason) and number not in self.confirmed

    def listen_range(self, number: int):
        row = self.document.row(number)
        return row.start_seconds, max(row.end_seconds, row.start_seconds + 0.5)

    def format_seconds(self, seconds: float) -> str:
        return format_like(max(seconds, 0), "00:00:00:00", self.document.fps if self.document else "24")

    # --- 입력 ---------------------------------------------------------------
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
        self._show_still()

    def choose_scenario(self):
        path = filedialog.askopenfilename(parent=self, filetypes=[("Word", "*.docx")])
        if path:
            self.scenario_path = Path(path)
            self.scenario_info.configure(text=self.scenario_path.name)

    # --- 분석 ---------------------------------------------------------------
    def start(self):
        if self.process:
            return
        if not self.video_path or not self.scenario_path:
            self.say("영상과 시나리오를 먼저 선택하세요.")
            return
        if not EditorActions.can_leave(self):
            return
        self.run_in_process(pipeline.worker, (str(self.video_path), str(self.scenario_path)), "음성 읽는 중")

    def finished(self, draft):
        self.show_draft(draft)

    def show_draft(self, draft):
        self.document, self.current = DraftDocument(draft), None
        self.confirmed = set()
        self.primary("XLSX 저장")
        self.table.selection_set(())
        self.refresh()
        missing = sum("못 찾음" in r.reason for r in draft.rows)
        message = f"초안 {len(draft.rows)}행 · 영상에서 못 찾은 대사 {missing}개"
        if draft.notice:
            message += f" · {draft.notice}"
        self._report(message)

    # --- 표와 편집 칸 --------------------------------------------------------
    LEVELS = (("err", ("영상에서 못 찾음",)), ("warn", ("음성과 다름", "컷 번호 확인")),
              ("info", ("시나리오에 없음", "소리만 있음")))

    def level(self, row) -> str:
        """사유에 맞는 행 색: 못 찾음=빨강, 다름·확인=호박, 시나리오에 없음·소리만=파랑."""
        for tag, names in self.LEVELS:
            if any(name in row.reason for name in names):
                return tag
        return "warn" if row.reason else ""

    def refresh(self, select: int | None = None):
        if not self.document:
            return
        select = self.current if select is None else select
        chosen = {self.items[i][0] for i in self.table.selection() if i in self.items}
        rows = self.document.rows
        only_problems = self.show.get() == "확인 필요"
        self.table.delete(*self.table.get_children())
        self.items = {}
        for position, row in enumerate(rows, 1):
            if only_problems and not self.is_pending(row.number):
                continue
            done = bool(row.reason) and row.number in self.confirmed
            mark = "✓ 확인함" if done else f"● {row.reason}" if row.reason else ""
            item = self.table.insert("", "end", tags=("done",) if done else (self.level(row),), values=(
                position, row.cut, row.time, row.character, row.text, mark))
            self.items[item] = (row.number,)
        self.set_counts(전체=len(rows), **{"확인 필요": sum(self.is_pending(r.number) for r in rows)})
        self.character.configure(values=self._names())
        found = {number: item for item, (number,) in self.items.items()}
        if select not in found:
            if not found:
                self._fill(None)
                return
            select = next(iter(found))
        keep = [found[n] for n in chosen if n in found] if select in chosen else []
        self.table.selection_set(keep or found[select])
        self.table.focus(found[select])
        self.table.see(found[select])
        self._fill(select)

    def _names(self):
        return sorted({normalize_character(r.character) for r in self.document.rows if r.character})

    def _fill(self, number):
        row = self.document.row(number) if number is not None else None
        values = (row.cut, row.time, row.character, row.text) if row else ("", "", "", "")
        if number != self.current or values != self._editor_values():
            for widget, value in ((self.cut, values[0]), (self.time_entry, values[1])):
                widget.delete(0, "end")
                widget.insert(0, value)
            self.character.set(values[2])
            self.text.delete("1.0", "end")
            self.text.insert("1.0", values[3])
            self.text.edit_reset()
        self.current, self.loaded = number, values
        self._show_source(row)
        self._show_still()
        self._after_fill()

    def _editor_values(self):
        return (self.cut.get().strip(), self.time_entry.get().strip(), self.character.get().strip(),
                self.text.get("1.0", "end-1c").strip())

    def _show_source(self, row):
        """본문에 넣을 수 있는 두 출처를 따로 보여 준다."""
        scenario = self.scenario_of(row) if row else ""
        heard = row.heard if row else ""
        if row and row.sources:  # 서로 다른 낱말에 표시한다
            self.scenario_text.show(scenario, heard)
        else:
            self.scenario_text.show("시나리오에 없는 말" if row else "—")
        self.heard_text.show(heard or "인식한 말 없음" if row else "—", scenario if row and row.sources and heard else "")
        for key, value in (("시나리오 넣기", scenario), ("음성 넣기", row.heard if row else "")):
            self.buttons[key].state(["!disabled" if value else "disabled"])

    def scenario_of(self, row) -> str:
        """지시문을 뺀 시나리오 대사."""
        return " ".join(Line(s.paragraph, s.speaker, s.text).spoken for s in row.sources)

    def _insert(self, value: str):
        if not value:
            self.say("넣을 내용이 없습니다.")
            return
        self.text.delete("1.0", "end")
        self.text.insert("1.0", value)
        if self.commit():
            self.refresh()

    def insert_scenario(self):
        if self.current is not None:
            self._insert(self.scenario_of(self.document.row(self.current)))

    def insert_heard(self):
        if self.current is not None:
            self._insert(self.document.row(self.current).heard)

    def split_row(self):
        position = len(self.text.get("1.0", "insert").lstrip())

        def action(number):
            row = self.document.row(number)
            share = min(position, len(row.text)) / len(row.text) if row.text else 0
            second = row.start_seconds + (row.end_seconds - row.start_seconds) * share
            return self.document.split(number, position, format_like(second, "00:00:00:00", self.document.fps))

        self._edit(action)

    def add_row(self):
        def action(number):
            end = self.document.row(number).end_seconds
            return self.document.add_after(number, format_like(end, "00:00:00:00", self.document.fps), "(새 대사)")

        self._edit(action)

    # --- 캐릭터 지정 ---------------------------------------------------------
    def selected_numbers(self) -> list[int]:
        return [self.items[i][0] for i in self.table.selection() if i in self.items]

    def assign_character(self, numbers, name: str):
        self.commit()
        count = self.document.assign(numbers, name.strip())
        self.current = None
        self.refresh()
        self.say(f"{count}행의 캐릭터를 바꿨습니다.")

    def ask_character(self):
        if not self.document:
            return
        numbers = self.selected_numbers()
        if not numbers:
            self.say("표에서 행을 고르세요. Ctrl·Shift를 누르고 여러 행을 고를 수 있습니다.")
            return
        window = tk.Toplevel(self, background=theme.surface)
        window.title("캐릭터 지정")
        window.transient(self.winfo_toplevel())
        window.resizable(False, False)
        theme.dark_title_bar(window)
        body = ttk.Frame(window, style="Card.TFrame", padding=16)
        body.pack()
        ttk.Label(body, text=f"선택한 {len(numbers)}행의 캐릭터 (비우면 지웁니다)").pack(anchor="w")
        name = ttk.Combobox(body, width=28, values=self._names())
        name.pack(fill="x", pady=10)

        def apply(_event=None):
            value = name.get()
            window.destroy()
            self.assign_character(numbers, value)

        ttk.Button(body, text="지정", style="Primary.TButton", command=apply).pack(side="right")
        ttk.Button(body, text="닫기", command=window.destroy).pack(side="right", padx=6)
        name.bind("<Return>", apply)
        window.bind("<Escape>", lambda e: window.destroy())
        window.grab_set()
        name.focus_set()

    # --- 저장 ---------------------------------------------------------------
    def save_xlsx(self):
        if not self.document:
            self.say("먼저 분석하거나 XLSX를 불러오세요.")
            return
        if self.commit():
            self.refresh()
        source = self.document.path or self.video_path
        stem = source.stem if self.document.path else f"{source.stem}_1차대본"
        path = self._ask_new_file(source.with_name(f"{stem}.xlsx"), "Excel")
        if path:
            self.write_xlsx(path)

    def write_xlsx(self, path: Path):
        try:
            self.document.save_xlsx(path, self.confirmed)
        except OSError as error:
            messagebox.showerror("저장할 수 없습니다", str(error), parent=self)
            return
        self.saved("XLSX", path)

    def choose_xlsx(self):
        """이전에 저장한 1차 대본 XLSX(엑셀에서 고친 것 포함)를 골라 이어서 작업한다."""
        if not EditorActions.can_leave(self):
            return
        folder = (self.document.path.parent if self.document and self.document.path else None)
        chosen = filedialog.askopenfilename(parent=self, filetypes=XLSX, initialdir=folder)
        if chosen:
            self.load(Path(chosen))

    def load(self, path: Path):
        fps = self.document.fps if self.document else pipeline.frame_rate_name(self.video and self.video.fps)
        try:
            document = load_xlsx(path, fps)
        except Exception as error:  # 손상 파일 등 openpyxl의 예외 종류가 여럿이다
            messagebox.showerror("대본을 열 수 없습니다", str(error), parent=self)
            return
        self.document, self.current = document, None
        self.confirmed = set(document.confirmed_numbers)  # 이전에 저장해 둔 '확인함'을 이어 받는다
        self.table.selection_set(())
        self.refresh()
        self.say(f"{path.name} · {len(document.rows)}행을 읽었습니다.")
