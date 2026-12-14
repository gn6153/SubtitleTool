"""두 작업이 함께 쓰는 검수·편집 화면. 동작은 작업별 모듈에서 연결한다."""
import tkinter as tk
from tkinter import ttk

from ..core.cues import PRESETS
from . import theme

NOT_READY = "아직 연결하지 않은 기능입니다."


class DefaultEntry(ttk.Entry):
    """비어 있으면 기본값을 회색으로 보여 주는 입력칸. value()는 비었을 때 기본값을 돌려준다."""

    def __init__(self, master, default, width=5):
        super().__init__(master, width=width)
        self.default = str(default)
        self.empty = False
        self.bind("<FocusIn>", self._enter)
        self.bind("<FocusOut>", self._leave)
        self._leave()

    def _enter(self, _event=None):
        if self.empty:
            self.delete(0, "end")
            self.configure(style="TEntry")
            self.empty = False

    def _leave(self, _event=None):
        if not self.get().strip():
            self.delete(0, "end")
            self.insert(0, self.default)
            self.configure(style="Placeholder.TEntry")
            self.empty = True

    def value(self) -> str:
        return self.default if self.empty else self.get().strip()


class Workspace(ttk.Frame):
    title = ""
    columns: tuple = ()  # (이름, 폭, 남는 폭을 가져갈지)
    save_actions: tuple = ()

    def __init__(self, master):
        super().__init__(master, style="App.TFrame", padding=10)
        self.buttons: dict[str, ttk.Button] = {}
        self.status = tk.StringVar(master=self, value="파일을 선택하세요.")
        self.columnconfigure(1, weight=1)
        self.rowconfigure(0, weight=1)

        side = ttk.Frame(self, style="Card.TFrame", padding=10)
        side.grid(row=0, column=0, sticky="ns", padx=(0, 10))
        self.build_side(side)

        main = ttk.Frame(self, style="App.TFrame")
        main.grid(row=0, column=1, sticky="nsew")
        main.columnconfigure(0, weight=1)
        main.rowconfigure(2, weight=1)
        self._toolbar(main).grid(row=0, column=0, sticky="ew")
        self._find_bar(main).grid(row=1, column=0, sticky="ew", pady=6)
        self._table(main).grid(row=2, column=0, sticky="nsew")
        self._editor(main).grid(row=3, column=0, sticky="ew", pady=(8, 0))
        ttk.Label(self, textvariable=self.status, style="Meta.App.TLabel").grid(
            row=1, column=0, columnspan=2, sticky="w", pady=(6, 0))

    # --- 공통 조각 ---------------------------------------------------------
    def button(self, parent, label, style="TButton"):
        button = self.buttons[label] = ttk.Button(
            parent, text=label, style=style, command=lambda: self.status.set(NOT_READY))
        return button

    def group(self, parent, label):
        frame = ttk.LabelFrame(parent, text=label, padding=theme.card_pad)
        frame.pack(fill="x", pady=(0, 6))
        return frame

    def field(self, parent, row, column, label, value="", width=8, values=None):
        ttk.Label(parent, text=label).grid(row=row, column=column, sticky="w", padx=(0, 6), pady=2)
        if values is None:
            widget = ttk.Entry(parent, width=width)
            widget.insert(0, value)
        else:
            widget = ttk.Combobox(parent, width=width, values=values)
            widget.set(value)
        widget.grid(row=row, column=column + 1, sticky="w", padx=(0, 10), pady=2)
        return widget

    def _toolbar(self, parent):
        bar = ttk.Frame(parent, style="App.TFrame")
        self.summary = ttk.Label(bar, text="항목 없음", style="App.TLabel")
        self.summary.pack(side="left")
        show = self.show = ttk.Combobox(bar, width=10, values=("전체", "확인 필요"), state="readonly")
        show.set("전체")
        show.pack(side="left", padx=10)
        labels = ("되돌리기", "XLSX 다시 불러오기", *self.save_actions)
        for index, label in reversed(list(enumerate(labels))):
            style = "Primary.TButton" if index == len(labels) - 1 else "TButton"
            self.button(bar, label, style).pack(side="right", padx=(6, 0))
        return bar

    def _find_bar(self, parent):
        bar = ttk.Frame(parent, style="Card.TFrame", padding=6)
        ttk.Label(bar, text="찾기").pack(side="left", padx=(2, 6))
        self.find_entry = ttk.Entry(bar, width=24)
        self.find_entry.pack(side="left")
        scope = self.scope = ttk.Combobox(bar, width=8, values=("전체 열", "캐릭터", "대사"), state="readonly")
        scope.set("전체 열")
        scope.pack(side="left", padx=6)
        for label in ("▲", "▼"):
            self.button(bar, label).pack(side="left", padx=(0, 4))
        ttk.Label(bar, text="바꾸기").pack(side="left", padx=(10, 6))
        self.replace_entry = ttk.Entry(bar, width=24)
        self.replace_entry.pack(side="left")
        for label in ("바꾸기", "모두 바꾸기"):
            self.button(bar, label).pack(side="left", padx=(6, 0))
        return bar

    def _table(self, parent):
        frame = ttk.Frame(parent, style="Card.TFrame")
        frame.columnconfigure(0, weight=1)
        frame.rowconfigure(0, weight=1)
        names = [c[0] for c in self.columns]
        self.table = ttk.Treeview(frame, columns=names, show="headings", height=4)
        for name, width, stretch in self.columns:
            self.table.heading(name, text=name, anchor="w")
            self.table.column(name, width=width, stretch=stretch, anchor="w")
        self.table.tag_configure("warn", background=theme.warn_bg)
        self.table.tag_configure("err", background=theme.err_bg)
        scroll = ttk.Scrollbar(frame, orient="vertical", command=self.table.yview)
        self.table.configure(yscrollcommand=scroll.set)
        self.table.grid(row=0, column=0, sticky="nsew")
        scroll.grid(row=0, column=1, sticky="ns")
        return frame

    def _editor(self, parent):
        card = ttk.Frame(parent, style="Card.TFrame", padding=10)
        card.columnconfigure(0, weight=1)
        body = ttk.Frame(card, style="Card.TFrame")
        body.grid(row=0, column=0, sticky="nsew")
        body.columnconfigure(0, weight=1)
        self.build_fields(body)
        # 오른쪽에 정지 화면이 있어도 단추가 잘리지 않게 카드 전체 폭에 둔다.
        actions = ttk.Frame(card, style="Card.TFrame")
        actions.grid(row=1, column=0, columnspan=2, sticky="ew", pady=(8, 2))
        for label in ("▲ 이전", "▼ 다음", "▶ 구간 듣기"):
            self.button(actions, label).pack(side="left", padx=(0, 6))
        for label in ("행 삭제", "행 추가", "아래와 합치기", "여기서 행 나누기"):
            self.button(actions, label).pack(side="right", padx=(6, 0))
        ttk.Label(card, style="Meta.TLabel",
                  text="Ctrl+Enter 저장하고 다음 · Ctrl+↑↓ 이동 · Ctrl+Z 되돌리기 · Ctrl+F 찾기 · "
                       "Ctrl+H 바꾸기").grid(row=2, column=0, columnspan=2, sticky="w")
        self.build_extra(card)
        return card

    def editor_text(self, parent):
        widget = tk.Text(parent, height=2, width=20, font="font_edit", undo=True, **theme.text_options())
        return widget

    # --- 작업별 ------------------------------------------------------------
    def build_side(self, parent): raise NotImplementedError

    def build_fields(self, parent): raise NotImplementedError

    def build_extra(self, card): pass


class SubtitleLayout(Workspace):
    title = "자막 만들기"
    columns = (("번호", 50, False), ("원본 행", 70, False), ("시작", 110, False), ("종료", 110, False),
               ("캐릭터", 130, False), ("자막", 360, True), ("확인", 150, False))
    save_actions = ("XLSX로 저장", "SRT 저장")

    def build_side(self, parent):
        files = self.group(parent, "파일")
        self.button(files, "대본 선택").grid(row=0, column=0, sticky="w", pady=2)
        self.button(files, "영상 선택").grid(row=1, column=0, sticky="w", pady=2)
        self.video_info = ttk.Label(files, text="", style="Meta.TLabel", wraplength=230)
        self.video_info.grid(row=2, column=0, sticky="w")
        columns = self.group(parent, "열 지정")
        letters = tuple("ABCDEFGH")
        self.sheet = self.field(columns, 0, 0, "시트", values=(), width=6)
        self.first_row = self.field(columns, 0, 2, "시작 행", "4", width=4)
        self.time_column = self.field(columns, 1, 0, "타임코드", "B", width=4, values=letters)
        self.character_column = self.field(columns, 1, 2, "캐릭터", "C", width=4, values=letters)
        self.text_column = self.field(columns, 2, 0, "대사", "D", width=4, values=letters)
        time = self.group(parent, "시간")
        self.language = self.field(time, 0, 0, "출력 언어", "한글", values=("한글", "영문"))
        self.fps = self.field(time, 1, 0, "대본 FPS", "24", values=("23.976", "24", "25", "29.97", "29.97DF", "30"))
        self.offset = self.field(time, 2, 0, "오프셋(초)", "0.000")
        limits = self.group(parent, "자막 한도")
        ttk.Label(limits, text="한 줄").grid(row=0, column=1, sticky="w")
        ttk.Label(limits, text="초당").grid(row=0, column=2, sticky="w")
        # 비워 두면 회색으로 보이는 기본값을 쓴다.
        self.limit_entries = {}
        korean, english = PRESETS["ko"], PRESETS["en"]
        for row, (language, preset) in enumerate((("한글", korean), ("영문", english)), 1):
            ttk.Label(limits, text=language).grid(row=row, column=0, sticky="w", padx=(0, 8))
            for column, (key, value) in enumerate((("line", preset.line_chars), ("cps", preset.cps)), 1):
                entry = self.limit_entries[language, key] = DefaultEntry(limits, value)
                entry.grid(row=row, column=column, padx=(0, 6), pady=2, sticky="w")
        ttk.Label(limits, text="줄 수").grid(row=3, column=0, sticky="w")
        self.limit_entries["lines"] = DefaultEntry(limits, korean.lines)
        self.limit_entries["lines"].grid(row=3, column=1, sticky="w", pady=2)
        ttk.Label(limits, text="노출(초)").grid(row=4, column=0, sticky="w", padx=(0, 8))
        for column, (key, value) in enumerate((("min", korean.min_seconds), ("max", korean.max_seconds)), 1):
            entry = self.limit_entries[key] = DefaultEntry(limits, f"{value:g}")
            entry.grid(row=4, column=column, sticky="w", pady=2)

    def build_fields(self, parent):
        top = ttk.Frame(parent, style="Card.TFrame")
        top.grid(row=0, column=0, sticky="w")
        self.time_entry = self.field(top, 0, 0, "타임코드", width=12)
        self.character = self.field(top, 0, 2, "캐릭터", width=22, values=())
        self.text = self.editor_text(parent)
        self.text.grid(row=1, column=0, sticky="ew", pady=6)
        self.preview = ttk.Label(parent, text="자막 미리보기: —", style="Meta.TLabel")
        self.preview.grid(row=2, column=0, sticky="w")


class DraftScreen(Workspace):
    title = "1차 대본 만들기"
    columns = (("번호", 50, False), ("컷", 120, False), ("타임코드", 110, False),
               ("캐릭터", 130, False), ("대사", 360, True), ("사유", 200, False))
    save_actions = ("선택 행에 캐릭터 지정", "XLSX 저장")

    def build_side(self, parent):
        files = self.group(parent, "파일")
        self.button(files, "영상 선택").grid(row=0, column=0, sticky="w", pady=2)
        self.video_info = ttk.Label(files, text="", style="Meta.TLabel", wraplength=230)
        self.video_info.grid(row=1, column=0, sticky="w")
        self.button(files, "시나리오 선택").grid(row=2, column=0, sticky="w", pady=2)
        self.scenario_info = ttk.Label(files, text="", style="Meta.TLabel", wraplength=230)
        self.scenario_info.grid(row=3, column=0, sticky="w")
        row = ttk.Frame(parent, style="Card.TFrame")
        row.pack(fill="x")
        self.button(row, "분석 시작", "Primary.TButton").pack(side="left")
        self.button(row, "취소").pack(side="left", padx=6)
        self.progress = ttk.Progressbar(parent, mode="indeterminate", length=230)
        self.progress.pack(fill="x", pady=(10, 4))
        self.progress_info = ttk.Label(parent, text="", style="Meta.TLabel", wraplength=230)
        self.progress_info.pack(anchor="w")

    def build_fields(self, parent):
        top = ttk.Frame(parent, style="Card.TFrame")
        top.grid(row=0, column=0, sticky="w")
        self.cut = self.field(top, 0, 0, "컷", width=14)
        self.time_entry = self.field(top, 0, 2, "타임코드", width=12)
        self.character = self.field(top, 0, 4, "캐릭터", width=18, values=())
        source = ttk.Frame(parent, style="Card.TFrame")
        source.grid(row=1, column=0, sticky="ew", pady=(6, 0))
        source.columnconfigure(1, weight=1)
        ttk.Label(source, text="시나리오", width=8).grid(row=0, column=0, sticky="w")
        self.source_text = ttk.Label(source, text="—", font="font_edit", wraplength=520)
        self.source_text.grid(row=0, column=1, sticky="w", padx=12)
        self.button(source, "↓ 본문에 넣기").grid(row=0, column=2, sticky="e")
        body = ttk.Frame(parent, style="Card.TFrame")
        body.grid(row=2, column=0, sticky="ew", pady=(6, 0))
        body.columnconfigure(1, weight=1)
        ttk.Label(body, text="본문", width=8).grid(row=0, column=0, sticky="w")
        self.text = self.editor_text(body)
        self.text.grid(row=0, column=1, sticky="ew")

    def build_extra(self, card):
        frame = self.still = tk.Canvas(card, width=288, height=162, background=theme.surface_inset,
                          highlightthickness=1, highlightbackground=theme.line)
        frame.create_text(144, 81, text="선택 행의 정지 화면", fill=theme.text_mute, font="font_body")
        frame.grid(row=0, column=1, sticky="n", padx=(12, 0))
