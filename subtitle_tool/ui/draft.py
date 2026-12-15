"""1차 대본 만들기 화면의 동작."""
import multiprocessing
import queue
import re
import time
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

from .. import media
from ..core.document import format_like
from ..core.speaker import normalize_character
from ..draft import pipeline
from ..draft.cuts import Frames
from ..draft.document import DraftDocument, load_xlsx
from ..draft.scenario import Line
from . import theme
from .editor import XLSX, EditorActions
from .workspace import STAGES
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


class DraftScreen(EditorActions, DraftLayout):
    fields = ("cut", "time", "character", "text")

    def __init__(self, master):
        super().__init__(master)
        self._init_editor()
        self.scenario_path: Path | None = None
        self.process = None
        self.queue = None
        self.frames = None
        self.photo = None
        self.pending: list[str] = []  # after 예약
        self._connect_editor({
            "영상 선택": self.choose_video, "시나리오 선택": self.choose_scenario, "분석 시작": self.start,
            "취소": self.cancel, "XLSX 저장": self.save_xlsx, "XLSX 다시 불러오기": self.reload,
            "선택 행에 캐릭터 지정": self.ask_character, "시나리오 넣기": self.insert_scenario,
            "음성 넣기": self.insert_heard,
        })
        self.show.trace_add("write", lambda *_: self.refresh())
        self.started = 0.0
        self.say("영상과 시나리오를 선택하고 분석을 시작하세요.")

    def destroy(self):
        self._kill()
        for job in self.pending:
            self.after_cancel(job)
        if self.frames:
            self.frames.close()
        super().destroy()

    def can_leave(self) -> bool:
        if self.process:
            if not messagebox.askyesno("분석 중", "분석을 취소하고 나갈까요?", parent=self):
                return False
            self.cancel()
        return super().can_leave()

    # --- 입력 ---------------------------------------------------------------
    def choose_video(self):
        path = filedialog.askopenfilename(
            parent=self, filetypes=[("영상", "*.mp4 *.mov *.mkv *.avi"), ("모두", "*.*")])
        if path:
            self.load_video(Path(path))

    def load_video(self, path: Path):
        try:
            video = media.probe(path)
            frames = Frames(path)
        except Exception as error:
            messagebox.showerror("영상을 읽을 수 없습니다", str(error), parent=self)
            return
        if self.frames:
            self.frames.close()
        self.video, self.video_path, self.frames = video, path, frames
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
        context = multiprocessing.get_context("spawn")
        self.queue = context.Queue()
        self.process = context.Process(
            target=pipeline.worker, args=(str(self.video_path), str(self.scenario_path), self.queue), daemon=True)
        self.process.start()
        self.started = time.monotonic()
        self.show_progress(True)
        self._report("음성 읽는 중")
        self._later(200, self._poll)

    def _later(self, delay, action):
        def run():
            self.pending.remove(job)
            action()

        job = self.after(delay, run)
        self.pending.append(job)

    def _report(self, message: str):
        self.say(message)
        if not self.process:
            return
        stage, share = stage_of(message)
        low, high = RANGES[stage]
        percent = low + (high - low) * share
        self.progress.configure(value=percent)
        self.percent.configure(text=f"{percent:.0f}%")
        for index, (mark, label, state) in enumerate(self.stage_labels):
            done, now = index < stage, index == stage
            mark.configure(text="✓" if done else "●" if now else "○")
            label.configure(style="TLabel" if now else "Meta.TLabel")
            state.configure(text="끝" if done else f"{share:.0%}" if now and share else "진행" if now else "대기")
        self._tick()

    def _tick(self):
        """지난 시간과, 어느 정도 진행된 뒤에는 남은 시간을 보여 준다."""
        elapsed = int(time.monotonic() - self.started)
        percent = float(self.progress.cget("value"))
        parts = [f"{elapsed // 60}분 {elapsed % 60:02}초 지남"]
        if percent >= 10:
            left = elapsed * (100 - percent) / percent
            parts.insert(0, f"약 {round(left / 60)}분 남음" if left >= 60 else "1분 안에 끝남")
        self.progress_info.configure(text="  ·  ".join(parts))

    def _poll(self):
        if not self.process:
            return
        self._tick()
        alive = self.process.is_alive()  # 큐를 비우기 전에 확인해야 마지막 결과를 놓치지 않는다
        try:
            while True:
                kind, value = self.queue.get(timeout=0.5) if not alive else self.queue.get_nowait()
                if kind == "progress":
                    self._report(value)
                    continue
                self._kill()
                if kind == "done":
                    self.show_draft(value)
                else:
                    self._report("분석하지 못했습니다.")
                    messagebox.showerror("분석하지 못했습니다", value, parent=self)
                return
        except queue.Empty:
            pass
        if not alive:
            self._kill()
            self._report("분석이 중간에 끝났습니다. 메모리가 부족하지 않은지 확인하고 다시 시도하세요.")
            return
        self._later(200, self._poll)

    def _kill(self):
        if self.process:
            if self.process.is_alive():
                self.process.join(timeout=1)
            if self.process.is_alive():
                self.process.terminate()
            self.process = None
            self.show_progress(False)

    def cancel(self):
        if self.process:
            self.process.terminate()
            self._kill()
            self._report("분석을 취소했습니다.")

    def show_draft(self, draft):
        self.document, self.current = DraftDocument(draft), None
        self.primary("XLSX 저장")
        self.table.selection_set(())
        self.refresh()
        missing = sum("못 찾음" in r.reason for r in draft.rows)
        message = f"초안 {len(draft.rows)}행 · 영상에서 못 찾은 대사 {missing}개"
        if draft.notice:
            message += f" · {draft.notice}"
        self._report(message)

    # --- 표와 편집 칸 --------------------------------------------------------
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
            if only_problems and not row.reason:
                continue
            item = self.table.insert("", "end", values=(
                position, row.cut, row.time, row.character, row.text, f"● {row.reason}" if row.reason else ""))
            self.items[item] = (row.number,)
        self.filters["전체"].configure(text=f"전체 {len(rows)}")
        self.filters["확인 필요"].configure(text=f"확인 필요 {sum(bool(r.reason) for r in rows)}")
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

    def _editor_values(self):
        return (self.cut.get().strip(), self.time_entry.get().strip(), self.character.get().strip(),
                self.text.get("1.0", "end-1c").strip())

    def _show_source(self, row):
        """본문에 넣을 수 있는 두 출처를 따로 보여 준다."""
        scenario = self.scenario_of(row) if row else ""
        if row and row.sources:
            self.scenario_text.configure(text=scenario)
        else:
            self.scenario_text.configure(text="시나리오에 없는 말" if row else "—")
        self.heard_text.configure(text=row.heard if row and row.heard else "인식한 말 없음" if row else "—")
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

    # --- 정지 화면과 듣기 ----------------------------------------------------
    def _show_still(self):
        """빠르게 행을 넘길 때는 마지막 행의 화면만 읽는다."""
        if not self.frames or not self.document or self.current is None:
            return
        number = self.current

        def draw():
            if number != self.current:
                return
            row = self.document.row(number)
            try:
                frame = self.frames.at(row.start_seconds + 0.04)
                box = self.still_size
                scale = min(box[0] / frame.width, box[1] / frame.height)
                width, height = int(frame.width * scale), int(frame.height * scale)
                pixels = frame.reformat(width=width, height=height, format="rgb24").to_ndarray()
                self.photo = tk.PhotoImage(master=self, data=b"P6 %d %d 255\n" % (width, height) + pixels.tobytes(),
                                           format="ppm")
            except Exception:  # 영상 끝을 넘는 시각 등은 빈 화면으로 둔다
                self.photo = None
            self.still.delete("all")
            if self.photo:
                self.still.create_image(self.still_size[0] // 2, self.still_size[1] // 2, image=self.photo)

        self._later(150, draw)

    def listen(self):
        if self.current is None:
            self.say("행을 선택하세요.")
            return
        row = self.document.row(self.current)
        self._play(row.start_seconds, max(row.end_seconds, row.start_seconds + 0.5))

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
            self.document.save_xlsx(path)
        except OSError as error:
            messagebox.showerror("저장할 수 없습니다", str(error), parent=self)
            return
        self.say(f"저장했습니다: {path}")

    def reload(self):
        """저장한 XLSX(엑셀에서 고친 것 포함)를 다시 연다."""
        if not EditorActions.can_leave(self):
            return
        path = self.document.path if self.document else None
        if not path:
            chosen = filedialog.askopenfilename(parent=self, filetypes=XLSX)
            if not chosen:
                return
            path = Path(chosen)
        self.load(path)

    def load(self, path: Path):
        fps = self.document.fps if self.document else pipeline.frame_rate_name(self.video and self.video.fps)
        try:
            document = load_xlsx(path, fps)
        except Exception as error:  # 손상 파일 등 openpyxl의 예외 종류가 여럿이다
            messagebox.showerror("대본을 열 수 없습니다", str(error), parent=self)
            return
        self.document, self.current = document, None
        self.table.selection_set(())
        self.refresh()
        self.say(f"{path.name} · {len(document.rows)}행을 읽었습니다.")
