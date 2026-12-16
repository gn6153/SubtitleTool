import ctypes
import tkinter as tk
from pathlib import Path
from tkinter import ttk

from . import icons, theme
from .draft import DraftScreen
from .subtitle import SubtitleScreen
from .workspace import picture

SCREENS = (
    (DraftScreen, "영상 + 시나리오 → 검수용 XLSX"),
    (SubtitleScreen, "최종 영상 + 검수한 대본 → SRT"),
)


ICON = Path(__file__).with_name("icon.ico")


def set_icon(root: tk.Tk) -> None:
    """창과 작업표시줄에 앱 아이콘을 쓴다. ID를 주지 않으면 작업표시줄에서 Python으로 묶인다."""
    try:
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("SubtitleTool")
    except (AttributeError, OSError):
        pass
    try:
        root.iconbitmap(default=str(ICON))
    except tk.TclError:
        pass  # 아이콘이 없어도 실행은 한다


class App:
    def __init__(self, root: tk.Tk):
        self.root = root
        theme.install(root)
        self.current: ttk.Frame | None = None
        # 머리줄: 앱 아이콘과 화면 이름, 그 옆에 화면별 도구 단추가 놓인다.
        self.header = ttk.Frame(root, style="Bar.TFrame", padding=(14, 8, 14, 8))
        self.header.pack(fill="x")
        tk.Frame(root, height=1, background=theme.line).pack(fill="x")
        self.logo = tk.PhotoImage(master=root, data=icons.LOGO)
        ttk.Label(self.header, image=self.logo, style="Bar.TLabel").pack(side="left", padx=(0, 10))
        self.name = ttk.Label(self.header, style="Bar.TLabel", font="font_title")
        self.name.pack(side="left", padx=(0, 18))
        self.home = ttk.Button(self.header, text="처음으로", style="Tool.TButton", command=self.show_start,
                               image=picture(root, "back", "gray", 18), compound="left")
        self.toolbar = ttk.Frame(self.header, style="Bar.TFrame")
        self.toolbar.pack(side="left", fill="x", expand=True)
        self.home.lift()  # 막대 안에 놓일 때 막대 뒤에 가려지지 않게 한다
        self.show_start()
        root.protocol("WM_DELETE_WINDOW", self.close)

    def _can_leave(self) -> bool:
        check = getattr(self.current, "can_leave", None)
        return check is None or check()

    def close(self) -> None:
        if self._can_leave():
            self.root.destroy()

    def _clear_toolbar(self) -> None:
        """앞 화면의 도구 단추를 치운다(처음으로는 남긴다)."""
        for widget in self.toolbar.winfo_children():
            if widget is not self.home:
                widget.destroy()

    def _replace(self, frame: ttk.Frame, title: str) -> None:
        if self.current is not None:
            self.current.destroy()
        self.current = frame
        self.name.configure(text=title)
        self.root.title(title)

    def show_start(self) -> None:
        if not self._can_leave():
            return
        frame = ttk.Frame(self.root, style="App.TFrame")
        card = ttk.Frame(frame, style="Card.TFrame", padding=24)
        card.place(relx=0.5, rely=0.42, anchor="center", width=460)
        self.start_buttons = []
        for screen, hint in SCREENS:
            button = ttk.Button(card, text=screen.title, style="Start.TButton",
                                command=lambda s=screen: self.open(s))
            button.pack(fill="x")
            ttk.Label(card, text=hint, style="Meta.TLabel").pack(pady=(4, 14))
            self.start_buttons.append(button)
        self.home.pack_forget()
        self._clear_toolbar()
        self._replace(frame, "SubtitleTool")
        frame.pack(fill="both", expand=True)

    def open(self, screen) -> None:
        self._clear_toolbar()
        frame = screen(self.root, self.toolbar)
        self._replace(frame, screen.title)
        self.home.pack(in_=self.toolbar, side="right", padx=(8, 0))  # 화면의 저장 단추 왼쪽에 놓인다
        frame.pack(fill="both", expand=True)


def create() -> App:
    theme.enable_dpi_awareness()
    root = tk.Tk()
    set_icon(root)
    app = App(root)
    width = min(theme.window[0], root.winfo_screenwidth())
    height = min(theme.window[1], root.winfo_screenheight() - 80)
    root.geometry(f"{width}x{height}")
    root.minsize(*theme.minimum_window)
    return app


def main() -> None:
    create().root.mainloop()
