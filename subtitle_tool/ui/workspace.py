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

    find_width = 24

    def _find_bar(self, parent):
        bar = ttk.Frame(parent, style="Card.TFrame", padding=6)
        ttk.Label(bar, text="찾기").pack(side="left", padx=(2, 6))
        self.find_entry = ttk.Entry(bar, width=self.find_width)
        self.find_entry.pack(side="left")
        scope = self.scope = ttk.Combobox(bar, width=8, values=("전체 열", "캐릭터", "대사"), state="readonly")
        scope.set("전체 열")
        scope.pack(side="left", padx=6)
        for label in ("▲", "▼"):
            self.button(bar, label).pack(side="left", padx=(0, 4))
        ttk.Label(bar, text="바꾸기").pack(side="left", padx=(10, 6))
        self.replace_entry = ttk.Entry(bar, width=self.find_width)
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


STAGES = ("음성 읽기", "음성 인식", "시나리오 대조", "컷 번호 읽기")


class DraftScreen(Workspace):
    """검수 배치: 파일은 위 한 줄, 표는 왼쪽, 정지 화면과 편집은 오른쪽."""

    title = "1차 대본 만들기"
    columns = (("번호", 46, False), ("컷", 110, False), ("타임코드", 100, False),
               ("캐릭터", 90, False), ("대사", 320, True), ("확인", 150, False))
    still_size = (432, 243)
    find_width = 16

    def __init__(self, master):
        ttk.Frame.__init__(self, master, style="App.TFrame", padding=10)
        self.buttons = {}
        self.status = tk.StringVar(master=self, value="파일을 선택하세요.")
        if self.winfo_screenheight() < 960:  # 낮은 화면에서는 편집 칸이 잘리지 않게 줄인다
            self.still_size = (336, 189)
        self.columnconfigure(0, weight=1)
        self.rowconfigure(1, weight=1)
        self._file_bar().grid(row=0, column=0, sticky="ew", pady=(0, 10))

        self.body = ttk.Frame(self, style="App.TFrame")
        self.body.grid(row=1, column=0, sticky="nsew")
        self.body.columnconfigure(0, weight=1)
        self.body.rowconfigure(0, weight=1)
        self._list_side(self.body).grid(row=0, column=0, sticky="nsew", padx=(0, 12))
        self._inspector(self.body).grid(row=0, column=1, sticky="nsew")
        self.progress_view = self._progress_view()

        ttk.Label(self, textvariable=self.status, style="Meta.App.TLabel").grid(
            row=2, column=0, sticky="w", pady=(6, 0))

    def _file_bar(self):
        bar = ttk.Frame(self, style="App.TFrame")
        for label, attribute in (("영상 선택", "video_info"), ("시나리오 선택", "scenario_info")):
            chip = ttk.Frame(bar, style="Card.TFrame", padding=(4, 4, 10, 4))
            chip.pack(side="left", padx=(0, 8))
            self.button(chip, label).pack(side="left", padx=(0, 10))
            info = ttk.Label(chip, text="선택 안 함", style="Meta.TLabel")
            info.pack(side="left")
            setattr(self, attribute, info)
        self.button(bar, "XLSX 저장").pack(side="right")
        self.button(bar, "XLSX 다시 불러오기").pack(side="right", padx=6)
        self.button(bar, "분석 시작", "Primary.TButton").pack(side="right")
        return bar

    def _list_side(self, parent):
        side = ttk.Frame(parent, style="App.TFrame")
        side.columnconfigure(0, weight=1)
        side.rowconfigure(2, weight=1)
        chips = ttk.Frame(side, style="App.TFrame")
        chips.grid(row=0, column=0, sticky="ew")
        self.show = tk.StringVar(master=self, value="전체")
        self.filters = {}
        for value in ("전체", "확인 필요"):
            chip = self.filters[value] = ttk.Radiobutton(
                chips, text=value, value=value, variable=self.show, style="Chip.TRadiobutton")
            chip.pack(side="left", padx=(0, 4))
        self.summary = ttk.Label(chips, text="", style="Meta.App.TLabel")
        self.summary.pack(side="right")
        self._find_bar(side).grid(row=1, column=0, sticky="ew", pady=6)
        self._table(side).grid(row=2, column=0, sticky="nsew")
        below = ttk.Frame(side, style="App.TFrame")
        below.grid(row=3, column=0, sticky="ew", pady=(8, 0))
        for label in ("되돌리기", "선택 행에 캐릭터 지정"):
            self.button(below, label).pack(side="left", padx=(0, 6))
        ttk.Label(below, style="Meta.App.TLabel",
                  text="Ctrl+Enter 저장하고 다음 · Ctrl+↑↓ 이동 · Ctrl+F 찾기").pack(side="right")
        return side

    def _inspector(self, parent):
        width, height = self.still_size
        panel = ttk.Frame(parent, style="Card.TFrame", padding=12)
        self.still = tk.Canvas(panel, width=width, height=height, background=theme.surface_inset,
                               highlightthickness=1, highlightbackground=theme.line)
        self.still.create_text(width // 2, height // 2, text="선택 행의 정지 화면",
                               fill=theme.text_mute, font="font_body")
        self.still.pack()

        def buttons(labels, **pack):
            row = ttk.Frame(panel, style="Card.TFrame")
            row.pack(fill="x", **pack)
            for column, label in enumerate(labels):
                row.columnconfigure(column, weight=1)
                self.button(row, label).grid(row=0, column=column, sticky="ew", padx=(0 if not column else 6, 0))

        buttons(("▲ 이전", "▶ 구간 듣기", "▼ 다음"), pady=(10, 0))
        buttons(("여기서 행 나누기", "아래와 합치기", "행 추가", "행 삭제"), side="bottom")

        fields = ttk.Frame(panel, style="Card.TFrame")
        fields.pack(fill="x", pady=(10, 0))
        widgets = []
        for column, (label, size, values) in enumerate(
                (("컷", 12, None), ("타임코드", 12, None), ("캐릭터", 14, ()))):
            fields.columnconfigure(column, weight=1)
            ttk.Label(fields, text=label, style="Meta.TLabel").grid(row=0, column=column, sticky="w")
            widget = ttk.Entry(fields, width=size) if values is None else ttk.Combobox(fields, width=size)
            widget.grid(row=1, column=column, sticky="ew", padx=(0 if not column else 8, 0))
            widgets.append(widget)
        self.cut, self.time_entry, self.character = widgets

        sources = ttk.Frame(panel, style="Card.TFrame")
        sources.pack(fill="x", pady=(10, 0))
        sources.columnconfigure(1, weight=1)
        labels = []
        for row, (name, key) in enumerate((("시나리오", "시나리오 넣기"), ("음성 인식", "음성 넣기"))):
            ttk.Label(sources, text=name, style="Meta.TLabel").grid(row=row, column=0, sticky="nw", pady=(7, 0))
            label = ttk.Label(sources, text="—", wraplength=width - 170, justify="left")
            label.grid(row=row, column=1, sticky="w", padx=8, pady=(5, 0))
            button = self.button(sources, key)
            button.configure(text="↓ 넣기")
            button.grid(row=row, column=2, sticky="ne", pady=(4, 0))
            labels.append(label)
        self.scenario_text, self.heard_text = labels
        ttk.Label(panel, text="본문 (XLSX에 저장되는 대사)", style="Meta.TLabel").pack(anchor="w", pady=(10, 4))
        self.text = self.editor_text(panel)
        self.text.configure(height=3, wrap="word")
        self.text.pack(fill="x")
        return panel

    def _progress_view(self):
        view = ttk.Frame(self, style="App.TFrame")
        card = ttk.Frame(view, style="Card.TFrame", padding=(40, 28))
        card.place(relx=0.5, rely=0.46, anchor="center", width=620)
        ttk.Label(card, text="대본을 만들고 있습니다", style="Sub.TLabel").pack()
        self.percent = ttk.Label(card, text="0%", style="Percent.TLabel")
        self.percent.pack()
        self.progress = ttk.Progressbar(card, mode="determinate", length=520, maximum=100)
        self.progress.pack(fill="x", pady=(0, 8))
        self.progress_info = ttk.Label(card, text="", style="Meta.TLabel")
        self.progress_info.pack(pady=(0, 14))
        stages = ttk.Frame(card, style="Card.TFrame")
        stages.pack()
        self.stage_labels = []
        for row, name in enumerate(STAGES):
            mark = ttk.Label(stages, text="○", width=3, style="Meta.TLabel")
            label = ttk.Label(stages, text=name, width=26, style="Meta.TLabel")
            state = ttk.Label(stages, text="대기", width=6, anchor="e", style="Meta.TLabel")
            for column, widget in enumerate((mark, label, state)):
                widget.grid(row=row, column=column, sticky="w", pady=2)
            self.stage_labels.append((mark, label, state))
        self.button(card, "취소").pack(pady=(16, 0))
        return view

    def primary(self, label: str):
        """빨간 버튼은 지금 할 일 하나에만 둔다."""
        for name in ("분석 시작", "XLSX 저장"):
            self.buttons[name].configure(style="Primary.TButton" if name == label else "TButton")

    def show_progress(self, running: bool):
        for name in ("영상 선택", "시나리오 선택", "분석 시작", "XLSX 다시 불러오기", "XLSX 저장"):
            self.buttons[name].state(["disabled" if running else "!disabled"])
        if running:
            self.body.grid_remove()
            self.progress_view.grid(row=1, column=0, sticky="nsew")
        else:
            self.progress_view.grid_remove()
            self.body.grid()
