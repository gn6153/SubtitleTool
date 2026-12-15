"""두 작업 화면이 함께 쓰는 편집 동작.

화면은 document, items{표 항목: (행 번호, ...)}, current, loaded, fields와
refresh(select), _fill(number), _editor_values()를 갖는다.
"""
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox

from .. import media
from . import dialogs, theme
from .workspace import CONFIRM
from ..core.document import free_name
from ..core.speaker import normalize_character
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
        self.playback: media.Playback | None = None
        self.paused: tuple[float, float] | None = None  # 일시정지한 (위치, 구간 끝)
        self.head: float | None = None   # 듣기 막대에 표시할 위치(재생 중·일시정지·끝난 뒤)
        self.play_row: int | None = None  # 듣고 있는 행
        self.strip_data: dict | None = None   # 듣기 막대에 그릴 구간 {lo, hi, bands, marks}
        self.confirmed: set[int] = set()      # 확인 완료를 누른 행(XLSX에 저장하고, 다시 열면 이어 받는다)
        self.current: int | None = None  # 편집 중인 행 번호
        self.loaded = ("",) * len(self.fields)  # 편집 칸에 채운 값
        self.items: dict[str, tuple] = {}
        self.shortcuts: list[str] = []

    def _connect_editor(self, commands: dict):
        for label, command in {
            "되돌리기": self.undo, "▲ 이전": lambda: self.move(-1), "▼ 다음": lambda: self.move(1),
            "▶ 구간 듣기": self.toggle_listen, "커서 위치에서 나누기": self.split_row,
            "아래 행과 합치기": self.merge_row, "아래에 행 추가": self.add_row, "행 삭제": self.delete_row,
            CONFIRM: self.confirm, "▲": lambda: self.find_step(-1),
            "▼": lambda: self.find_step(1), "바꾸기": self.replace_one, "모두 바꾸기": self.replace_all,
            **commands,
        }.items():
            self.buttons[label].configure(command=command)
        self.table.bind("<<TreeviewSelect>>", self._selected)
        self.find_entry.bind("<Return>", lambda e: self.find_step(1))
        top = self.winfo_toplevel()
        for sequence, command in (("<Control-Return>", self.confirm),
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
        for event in ("<Return>", "<FocusOut>"):
            self.character.bind(event, lambda e: self._remember_character(), add="+")
        self.find_entry.bind("<KeyRelease>", lambda e: self._update_find_count(), add="+")
        self.scope.bind("<<ComboboxSelected>>", lambda e: self._update_find_count(), add="+")
        self.strip.bind("<Button-1>", self._strip_click)
        self.strip.bind("<Configure>", lambda e: self._draw_strip())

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

    def _remember_character(self):
        """칸에 직접 쓴 새 이름을 바로 선택 목록에 넣는다. 행을 옮긴 뒤에는 행에 남은 이름으로 목록이 만들어진다."""
        name = normalize_character(self.character.get().strip())
        names = list(self.character.cget("values"))
        if name and name not in names:
            self.character.configure(values=sorted([*names, name]))

    def _update_find_count(self):
        """찾는 말이 있는 행의 수와, 지금 보는 행이 그중 몇 번째인지 표시한다."""
        query = self.find_entry.get() if self.document else ""
        if not query:
            self.find_count.configure(text="", foreground=theme.text)
            return
        found = self.document.find(query, self.scope.get())
        if not found:
            self.find_count.configure(text="결과 없음", foreground=theme.amber)
        elif self.current in found:
            self.find_count.configure(text=f"{found.index(self.current) + 1} / {len(found)}", foreground=theme.focus)
        else:
            self.find_count.configure(text=f"{len(found)}개 행", foreground=theme.text)

    def _after_fill(self):
        """행을 채운 뒤 듣기 막대와 찾기 개수를 새로 그린다. 다른 행으로 옮기면 듣던 것을 멈춘다."""
        if self.play_row is not None and self.play_row != self.current:
            self._stop()
            self.play_row = None
        self._update_strip()
        self._update_find_count()

    # --- 확인 ---------------------------------------------------------------
    def is_pending(self, number: int) -> bool:
        """확인할 것이 남은 행인가. 화면이 정한다."""
        raise NotImplementedError

    def can_confirm(self, number: int) -> bool:
        return True

    def visible_numbers(self) -> list[int]:
        """지금 표에 보이는 행 번호(중복 없이, 표의 순서대로)."""
        seen = []
        for item in self.table.get_children():
            number = self.items[item][0]
            if number not in seen:
                seen.append(number)
        return seen

    def confirm(self):
        """이 행을 확인한 것으로 하고 다음 확인할 행으로 넘어간다."""
        if not self.document or self.current is None:
            self.say("먼저 행을 선택하세요.")
            return
        self.commit()
        number = self.current
        self._stop()
        if self.is_pending(number):
            if not self.can_confirm(number):
                return
            self.confirmed.add(number)
            self.document.dirty = True  # 확인함도 저장할 내용이다
        self.resolved(number)

    def resolved(self, number: int):
        """number 행을 처리한 뒤, 이 아래에서 확인할 행으로 간다. 없으면 바로 다음 행으로 간다."""
        before = self.visible_numbers()
        self.refresh(select=number)  # 확인 표시가 표에 반영되도록 다시 만든다
        shown = self.visible_numbers()
        later = [n for n in (before[before.index(number) + 1:] if number in before else []) if n in shown]
        pending = [n for n in later if self.is_pending(n)]
        target = (pending or later or [number])[0]
        self.table.selection_set(())
        self.refresh(select=target)
        if not pending:
            left = any(self.is_pending(n.number) for n in self.document.rows)
            self.say("이 아래에는 확인할 항목이 없습니다. 위쪽에 남은 항목이 있습니다." if left
                     else "확인할 항목을 모두 확인했습니다.")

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
            self._update_find_count()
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
        self.say(f"{found.index(number) + 1} / {len(found)}번째 행에서 찾았습니다.")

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
        query, value, scope = self.find_entry.get(), self.replace_entry.get(), self.scope.get()
        rows = len(self.document.find(query, scope))
        count = self.document.replace_text(query, value, scope)
        number, self.current = self.current, None
        self.refresh(select=number)
        if count:
            self.say(f"{count}곳을 바꿨습니다.")
            messagebox.showinfo("모두 바꿨습니다",
                                f"‘{query}’을(를) ‘{value}’(으)로 {count}곳 바꿨습니다. ({rows}개 행)\n"
                                "되돌리기로 한 번에 취소할 수 있습니다.", parent=self)
        else:
            self.say("찾는 말이 없습니다.")
            messagebox.showinfo("바꿀 말이 없습니다", f"‘{query}’을(를) 찾지 못해 바꾼 곳이 없습니다.", parent=self)

    # --- 듣기 ---------------------------------------------------------------
    def listen_range(self, number: int) -> tuple[float, float] | None:
        """행의 듣기 구간(영상 기준 초). 화면이 정한다."""
        raise NotImplementedError

    def strip_for(self, number: int) -> dict | None:
        """듣기 막대 내용. 기본은 듣기 구간 하나."""
        found = self.listen_range(number)
        if not found:
            return None
        return {"lo": found[0], "hi": found[1], "bands": [(found[0], found[1], theme.band)], "marks": [],
                "info": f"듣기 구간 {self.format_seconds(found[0])} – {self.format_seconds(found[1])}"}

    def format_seconds(self, seconds: float) -> str:
        raise NotImplementedError

    def _update_strip(self):
        self.strip_data = self.strip_for(self.current) if self.document and self.current is not None else None
        self._draw_strip()

    def toggle_listen(self):
        """듣기 단추 하나로: 듣기 → 일시정지 → 이어 듣기. 멈춘 자리의 타임코드는 계속 보인다."""
        if self.playback and self.playback.running:
            self._pause()
            return
        if self.paused:
            start, end = self.paused
            self.paused = None
            if end - start < 0.3:  # 끝에서 멈췄으면 처음부터 다시 듣는다
                found = self.listen_range(self.current) if self.current is not None else None
                start, end = found if found else (start, end)
            self._play(start, end)
            return
        found = self.listen_range(self.current) if self.current is not None else None
        if not found:
            self.say("시각이 있는 행을 선택하세요.")
            return
        self._play(*found)

    def _pause(self):
        playback = self.playback
        position = playback.position if playback.position is not None else playback.start
        end = playback.start + playback.length
        playback.stop()
        self.playback = None
        self.paused, self.head = (position, end), position
        self.buttons["▶ 구간 듣기"].configure(text="▶ 이어 듣기")
        self.strip_now.configure(text=self.format_seconds(position))
        self._draw_strip()

    def _stop(self):
        """듣기를 끝내고 표시를 비운다. 행을 옮기거나 저장·확인할 때 쓴다."""
        playback = getattr(self, "playback", None)
        if playback:
            playback.stop()
        self.playback, self.paused, self.head = None, None, None
        if hasattr(self, "buttons") and "▶ 구간 듣기" in self.buttons:
            self.buttons["▶ 구간 듣기"].configure(text="▶ 구간 듣기")
            self.strip_now.configure(text="")
            self._draw_strip()

    def _play(self, start: float, end: float):
        """앞뒤 여유 없이 start~end만 재생한다."""
        if not self.video_path or not self.video.has_audio:
            self.say("음성이 있는 영상을 먼저 선택하세요.")
            return
        self._stop()
        try:
            self.playback = media.Playback(self.video_path, max(0.0, start), max(end - start, 0.3))
        except RuntimeError as error:
            self.say(str(error))
            return
        self.play_row = self.current
        self.buttons["▶ 구간 듣기"].configure(text="❚❚ 일시정지")
        self._play_tick()

    def _play_tick(self):
        playback = self.playback
        if not playback:
            return
        position = playback.position if playback.position is not None else playback.start
        self.head = position
        self.strip_now.configure(text=self.format_seconds(position))
        if not playback.running:  # 끝까지 들었다: 마지막 위치를 남겨 둔다
            self.playback = None
            self.buttons["▶ 구간 듣기"].configure(text="▶ 구간 듣기")
        self._draw_strip()
        if self.playback:
            self._later(80, self._play_tick)

    def _draw_strip(self, position: float | None = None):
        position = self.head if position is None else position
        bar = self.strip
        bar.delete("all")
        data = self.strip_data
        if not data:
            self.strip_info.configure(text="행을 고르면 듣기 구간이 여기에 표시됩니다")
            return
        width = max(bar.winfo_width(), 120)
        low, high = data["lo"], max(data["hi"], data["lo"] + 0.1)
        edge = 12

        def x(seconds):
            return edge + (min(max(seconds, low), high) - low) / (high - low) * (width - 2 * edge)

        bar.create_line(edge, 27, width - edge, 27, fill=theme.line, width=3)
        for a, b, color in data["bands"]:
            bar.create_rectangle(x(a), 21, max(x(b), x(a) + 3), 33, fill=color, outline=theme.band_edge)
        for seconds, color, label, above in data["marks"]:
            bar.create_line(x(seconds), 14, x(seconds), 40, fill=color, width=2)
            anchor_x = min(max(x(seconds), 70), width - 70)
            bar.create_text(anchor_x, 7 if above else 46, text=label, fill=color, font="font_small")
        if position is not None:
            bar.create_line(x(position), 12, x(position), 42, fill=theme.focus, width=3)
        self.strip_info.configure(text=data["info"])

    def _strip_click(self, event):
        """막대를 누르면 그 지점부터 구간 끝까지 듣는다."""
        data = self.strip_data
        if not data or not self.document:
            return
        width = max(self.strip.winfo_width(), 120)
        edge = 12
        share = min(max((event.x - edge) / (width - 2 * edge), 0), 1)
        start = data["lo"] + share * (data["hi"] - data["lo"])
        self._play(start, data["hi"])

    # --- 저장 ---------------------------------------------------------------
    def saved(self, what: str, path: Path):
        self.say(f"저장했습니다: {path}")
        dialogs.saved(self, what, path)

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
