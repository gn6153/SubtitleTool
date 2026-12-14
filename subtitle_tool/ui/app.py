import tkinter as tk
from tkinter import ttk

from . import theme
from .subtitle import SubtitleScreen
from .workspace import DraftScreen

SCREENS = (
    (DraftScreen, "영상 + 시나리오 → 검수용 XLSX"),
    (SubtitleScreen, "최종 영상 + 검수한 대본 → SRT"),
)


class App:
    def __init__(self, root: tk.Tk):
        self.root = root
        theme.install(root)
        self.current: ttk.Frame | None = None
        self.header = ttk.Frame(root, style="App.TFrame", padding=(14, 10, 14, 0))
        self.header.pack(fill="x")
        self.home = ttk.Button(self.header, text="← 처음으로", command=self.show_start)
        self.name = ttk.Label(self.header, style="Title.App.TLabel")
        self.name.pack(side="left")
        self.show_start()
        root.protocol("WM_DELETE_WINDOW", self.close)

    def _can_leave(self) -> bool:
        check = getattr(self.current, "can_leave", None)
        return check is None or check()

    def close(self) -> None:
        if self._can_leave():
            self.root.destroy()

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
        self._replace(frame, "SubtitleTool")
        frame.pack(fill="both", expand=True)

    def open(self, screen) -> None:
        frame = screen(self.root)
        self._replace(frame, screen.title)
        self.home.pack(side="right")
        frame.pack(fill="both", expand=True)


def create() -> App:
    theme.enable_dpi_awareness()
    root = tk.Tk()
    app = App(root)
    width = min(theme.window[0], root.winfo_screenwidth())
    height = min(theme.window[1], root.winfo_screenheight() - 80)
    root.geometry(f"{width}x{height}")
    root.minsize(*theme.minimum_window)
    return app


def main() -> None:
    create().root.mainloop()
