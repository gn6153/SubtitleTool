"""1차 대본 만들기 화면의 동작."""
import multiprocessing
import queue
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
from .workspace import DraftScreen as DraftLayout

STILL = (288, 162)


def spoken(source) -> str:
    """본문에 넣을 때는 지시문을 뺀다."""
    return Line(source.paragraph, source.speaker, source.text).spoken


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
        self.candidates = []          # '본문에 넣기'에 쓸 시나리오 문장
        self._connect_editor({
            "영상 선택": self.choose_video, "시나리오 선택": self.choose_scenario, "분석 시작": self.start,
            "취소": self.cancel, "XLSX 저장": self.save_xlsx, "XLSX 다시 불러오기": self.reload,
            "선택 행에 캐릭터 지정": self.ask_character, "↓ 본문에 넣기": self.insert_source,
        })
        self.show.bind("<<ComboboxSelected>>", lambda e: self.refresh())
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
        self.video_info.configure(text=f"{path.name}\n{video.describe()}")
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
        self.progress.start(15)
        self._report("분석 시작")
        self._later(200, self._poll)

    def _later(self, delay, action):
        def run():
            self.pending.remove(job)
            action()

        job = self.after(delay, run)
        self.pending.append(job)

    def _report(self, message: str):
        self.progress_info.configure(text=message)
        self.say(message)

    def _poll(self):
        if not self.process:
            return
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
            self.progress.stop()
            self.progress.configure(value=0)

    def cancel(self):
        if self.process:
            self.process.terminate()
            self._kill()
            self._report("분석을 취소했습니다.")

    def show_draft(self, draft):
        self.document, self.current = DraftDocument(draft), None
        self.table.selection_set(())
        self.refresh()
        message = f"초안 {len(draft.rows)}행 · 시나리오에만 있는 대사 {len(draft.unused)}개(XLSX 검수 시트)"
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
            item = self.table.insert("", "end", tags=("warn" if row.reason else "",), values=(
                position, row.cut, row.time, row.character, row.text, row.reason))
            self.items[item] = (row.number,)
        self.summary.configure(text=f"{len(rows)}행 · 확인 필요 {sum(bool(r.reason) for r in rows)}")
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
        self.candidates, label = [], "—"
        if row and row.sources:
            self.candidates = list(row.sources)
            label = "   ".join(f"[{s.speaker}] {s.text}" for s in row.sources)
        elif row:
            nearby = self.document.nearby_unused(row.number)
            if nearby:
                self.candidates = nearby[:1]
                label = f"연결 없음 · 근처 문장: [{nearby[0].speaker}] {nearby[0].text}"
            else:
                label = "연결된 문장 없음"
        self.source_text.configure(text=label)

    def insert_source(self):
        if self.current is None or not self.candidates:
            self.say("넣을 시나리오 문장이 없습니다.")
            return
        self.text.delete("1.0", "end")
        self.text.insert("1.0", " ".join(spoken(s) for s in self.candidates))
        if self.commit():
            self.refresh()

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
                scale = min(STILL[0] / frame.width, STILL[1] / frame.height)
                width, height = int(frame.width * scale), int(frame.height * scale)
                pixels = frame.reformat(width=width, height=height, format="rgb24").to_ndarray()
                self.photo = tk.PhotoImage(master=self, data=b"P6 %d %d 255\n" % (width, height) + pixels.tobytes(),
                                           format="ppm")
            except Exception:  # 영상 끝을 넘는 시각 등은 빈 화면으로 둔다
                self.photo = None
            self.still.delete("all")
            if self.photo:
                self.still.create_image(STILL[0] // 2, STILL[1] // 2, image=self.photo)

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
