"""두 작업 화면이 함께 쓰는 편집 동작.

화면은 document, items{표 항목: (행 번호, ...)}, current, loaded, fields와
refresh(select), _fill(number), _editor_values()를 갖는다.
"""
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox

from .. import media
from ..core.document import free_name
from ..draft.cuts import Frames

XLSX = [("Excel", "*.xlsx")]


class StillView:
    """선택한 행의 시각에 해당하는 영상 화면을 보여 준다. still_time(번호)를 화면이 정한다.

    화면은 still, still_size, _later(지연 실행), current를 갖는다.
    """

    def _init_still(self):
        self.frames = None
        self.photo = None

    def open_frames(self, path: Path) -> None:
        frames = Frames(path)
        self.close_frames()
        self.frames = frames

    def close_frames(self) -> None:
        if getattr(self, "frames", None):
            self.frames.close()
            self.frames = None

    def destroy(self):
        self.close_frames()
        super().destroy()

    def _show_still(self):
        """빠르게 행을 넘길 때는 마지막 행의 화면만 읽는다."""
        if not self.frames or self.current is None:
            return
        number = self.current

        def draw():
            if number != self.current or not self.frames:
                return
            seconds = self.still_time(number)
            self.still.delete("all")
            self.photo = None
            if seconds is None:
                return
            try:
                frame = self.frames.at(seconds)
                box = self.still_size
                scale = min(box[0] / frame.width, box[1] / frame.height)
                width, height = int(frame.width * scale), int(frame.height * scale)
                pixels = frame.reformat(width=width, height=height, format="rgb24").to_ndarray()
                self.photo = tk.PhotoImage(master=self, data=b"P6 %d %d 255\n" % (width, height) + pixels.tobytes(),
                                           format="ppm")
            except Exception:  # 영상 끝을 넘는 시각 등은 빈 화면으로 둔다
                self.photo = None
            if self.photo:
                self.still.create_image(self.still_size[0] // 2, self.still_size[1] // 2, image=self.photo)

        self._later(150, draw)


class EditorActions:
    fields = ("time", "character", "text")

    def _init_editor(self):
        self.document = None
        self.video = None
        self.video_path: Path | None = None
        self.player = None
        self.current: int | None = None  # 편집 중인 행 번호
        self.loaded = ("",) * len(self.fields)  # 편집 칸에 채운 값
        self.items: dict[str, tuple] = {}
        self.shortcuts: list[str] = []

    def _connect_editor(self, commands: dict):
        for label, command in {
            "되돌리기": self.undo, "▲ 이전": lambda: self.move(-1), "▼ 다음": lambda: self.move(1),
            "▶ 구간 듣기": self.listen, "여기서 행 나누기": self.split_row, "아래와 합치기": self.merge_row,
            "행 추가": self.add_row, "행 삭제": self.delete_row, "▲": lambda: self.find_step(-1),
            "▼": lambda: self.find_step(1), "바꾸기": self.replace_one, "모두 바꾸기": self.replace_all,
            **commands,
        }.items():
            self.buttons[label].configure(command=command)
        self.table.bind("<<TreeviewSelect>>", self._selected)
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

    # --- 편집 ---------------------------------------------------------------
    def commit(self) -> bool:
        """편집 칸에서 바꾼 값만 행에 반영한다."""
        if not self.document or self.current is None:
            return False
        values = self._editor_values()
        changes = {name: new for name, new, old in zip(self.fields, values, self.loaded) if new != old}
        self.loaded = values
        return bool(changes) and self.document.update(self.current, **changes)

    def _selected(self, _event=None):
        selected = self.table.selection()
        if not selected:
            return
        # 여러 행을 고른 경우에는 마지막에 누른 행을 편집한다.
        item = self.table.focus() if self.table.focus() in selected else selected[0]
        if item not in self.items:
            return
        number = self.items[item][0]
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
        # 한 행이 여러 줄로 보이는 경우에는 다음 '행'으로 옮긴다.
        while 0 <= index + step < len(items):
            index += step
            if self.items[items[index]][0] != self.current:
                break
        number = self.items[items[index]][0]
        self.commit()
        self.table.selection_set(())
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
        self.table.selection_set(())
        self.refresh(select=select)

    def merge_row(self):
        def action(number):
            self.document.merge_below(number)
            return number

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
        self.table.selection_set(())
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

    def _play(self, start: float, end: float):
        if not self.video_path or not self.video.has_audio:
            self.say("음성이 있는 영상을 먼저 선택하세요.")
            return
        self._stop()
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
