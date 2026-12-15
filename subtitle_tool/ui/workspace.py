"""두 작업이 함께 쓰는 검수 배치. 파일은 위 한 줄, 표는 왼쪽, 정지 화면과 편집은 오른쪽. 동작은 작업별 모듈에서 연결한다."""
import tkinter as tk
from tkinter import ttk

from ..core.cues import PRESETS
from . import theme

NOT_READY = "아직 연결하지 않은 기능입니다."
CONFIRM = "✓ 확인 완료 · 다음 항목  (Ctrl+Enter)"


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


class ScrollPane(ttk.Frame):
    """내용이 넘칠 때만 세로 스크롤 막대가 생기는 칸. 안쪽 칸은 inner에 채운다."""

    def __init__(self, master, width):
        super().__init__(master, style="Card.TFrame")
        self.canvas = tk.Canvas(self, width=width, height=1, background=theme.surface, highlightthickness=0)
        self.bar = ttk.Scrollbar(self, orient="vertical", command=self.canvas.yview)
        self.canvas.configure(yscrollcommand=self.bar.set)
        self.inner = ttk.Frame(self.canvas, style="Card.TFrame")
        self.window = self.canvas.create_window(0, 0, window=self.inner, anchor="nw")
        self.canvas.pack(side="left", fill="both", expand=True)
        self.inner.bind("<Configure>", lambda e: self._fit())
        self.canvas.bind("<Configure>", self._resize)
        self.canvas.bind("<Enter>", lambda e: self.canvas.bind_all("<MouseWheel>", self._wheel))
        self.canvas.bind("<Leave>", lambda e: self.canvas.unbind_all("<MouseWheel>"))

    def _resize(self, event):
        self.canvas.itemconfigure(self.window, width=event.width)
        self._fit()

    def _fit(self):
        self.canvas.configure(scrollregion=self.canvas.bbox("all"))
        if self.inner.winfo_reqheight() > self.canvas.winfo_height() > 1:
            self.bar.pack(side="right", fill="y")
        else:
            self.bar.pack_forget()
            self.canvas.yview_moveto(0)

    def _wheel(self, event):
        if event.widget.winfo_class() == "Text" or not self.bar.winfo_ismapped():
            return
        self.canvas.yview_scroll(-1 if event.delta > 0 else 1, "units")


class Workspace(ttk.Frame):
    """표, 찾기 줄, 입력칸을 만드는 공통 조각."""

    columns: tuple = ()  # (이름, 폭, 남는 폭을 가져갈지)
    find_width = 24

    def button(self, parent, label, style="TButton"):
        button = self.buttons[label] = ttk.Button(
            parent, text=label, style=style, command=lambda: self.status.set(NOT_READY))
        return button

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

    def _find_bar(self, parent):
        bar = ttk.Frame(parent, style="Card.TFrame", padding=6)
        ttk.Label(bar, text="찾기").pack(side="left", padx=(2, 6))
        self.find_entry = ttk.Entry(bar, width=self.find_width)
        self.find_entry.pack(side="left")
        scope = self.scope = ttk.Combobox(bar, width=8, values=("전체 열", "캐릭터", "대사"), state="readonly")
        scope.set("전체 열")
        scope.pack(side="left", padx=6)
        # 찾는 말이 몇 행에 있고 지금 몇 번째 행을 보고 있는지 알려 준다.
        self.find_count = ttk.Label(bar, text="", width=9, anchor="center")
        self.find_count.pack(side="left", padx=(0, 4))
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
        scroll = ttk.Scrollbar(frame, orient="vertical", command=self.table.yview)
        self.table.configure(yscrollcommand=scroll.set)
        # 두 화면이 같은 색을 쓴다: 오류=빨강, 경고=호박, 참고=파랑. 색만으로 알리지 않도록 사유 글자도 함께 보인다.
        self.table.tag_configure("err", background=theme.err_bg)
        self.table.tag_configure("warn", background=theme.warn_bg)
        self.table.tag_configure("info", background=theme.info_bg)
        self.table.tag_configure("done", foreground=theme.text_mute)
        self.table.grid(row=0, column=0, sticky="nsew")
        scroll.grid(row=0, column=1, sticky="ns")
        return frame

    def editor_text(self, parent):
        return tk.Text(parent, height=2, width=20, font="font_edit", undo=True, **theme.text_options())


class ReviewLayout(Workspace):
    """검수 배치. 작업별 화면은 아래 값과 build_* 조각만 채운다."""

    title = ""
    chips: tuple = ("전체", "확인 필요")
    file_chips: tuple = ()      # (단추 이름, 정보 글자를 담을 속성)
    file_actions: tuple = ()    # 오른쪽부터 놓는 (단추 이름, 모양)
    busy_buttons: tuple = ()    # 분석 중에 막는 단추
    below_buttons: tuple = ("되돌리기",)
    stages: tuple = ()
    progress_title = ""
    text_label = ""
    still_size = (432, 243)

    def __init__(self, master):
        ttk.Frame.__init__(self, master, style="App.TFrame", padding=10)
        self.buttons = {}
        self.status = tk.StringVar(master=self, value="파일을 선택하세요.")
        height = self.winfo_screenheight()  # 낮은 화면에서는 편집 칸이 잘리지 않게 줄인다
        self.still_size = (352, 198) if height >= 1000 else (288, 162)
        self.columnconfigure(0, weight=1)
        self.rowconfigure(2, weight=1)
        self._file_bar().grid(row=0, column=0, sticky="ew", pady=(0, 10))
        self.settings = self.build_settings()
        if self.settings:
            self.settings.grid(row=1, column=0, sticky="ew", pady=(0, 10))
            self.settings.grid_remove()

        self.body = ttk.Frame(self, style="App.TFrame")
        self.body.grid(row=2, column=0, sticky="nsew")
        self.body.columnconfigure(0, weight=1)
        self.body.rowconfigure(0, weight=1)
        self._list_side(self.body).grid(row=0, column=0, sticky="nsew", padx=(0, 12))
        self._inspector(self.body).grid(row=0, column=1, sticky="nsew")
        self.progress_view = self._progress_view()
        ttk.Label(self, textvariable=self.status, style="Meta.App.TLabel").grid(
            row=3, column=0, sticky="w", pady=(6, 0))

    def _file_bar(self):
        bar = ttk.Frame(self, style="App.TFrame")
        for label, attribute in self.file_chips:
            chip = ttk.Frame(bar, style="Card.TFrame", padding=(4, 4, 10, 4))
            chip.pack(side="left", padx=(0, 8))
            self.button(chip, label).pack(side="left", padx=(0, 10))
            info = ttk.Label(chip, text="선택 안 함", style="Meta.TLabel", justify="left")
            info.pack(side="left")
            setattr(self, attribute, info)
        for index, (label, style) in enumerate(self.file_actions):
            self.button(bar, label, style).pack(side="right", padx=(6 if index else 0, 0))
        return bar

    def _list_side(self, parent):
        side = ttk.Frame(parent, style="App.TFrame")
        side.columnconfigure(0, weight=1)
        side.rowconfigure(2, weight=1)
        chips = ttk.Frame(side, style="App.TFrame")
        chips.grid(row=0, column=0, sticky="ew")
        self.show = tk.StringVar(master=self, value="전체")
        self.filters, self.counts = {}, {}
        ttk.Label(chips, text="보기", style="Meta.App.TLabel").pack(side="left", padx=(0, 8))
        # 청록 테두리 안에 붙여 놓아, 목록을 거르는 전환 단추임을 드러낸다.
        group = tk.Frame(chips, background=theme.focus, padx=1, pady=1)
        group.pack(side="left")
        for index, value in enumerate(self.chips):
            chip = self.filters[value] = ttk.Radiobutton(
                group, text=value, value=value, variable=self.show, style="Seg.TRadiobutton")
            chip.pack(side="left", padx=(1 if index else 0, 0))
        self.show.trace_add("write", lambda *_: self._render_filters())
        self.summary = ttk.Label(chips, text="", style="Meta.App.TLabel")
        self.summary.pack(side="right")
        self._find_bar(side).grid(row=1, column=0, sticky="ew", pady=6)
        self._table(side).grid(row=2, column=0, sticky="nsew")
        below = ttk.Frame(side, style="App.TFrame")
        below.grid(row=3, column=0, sticky="ew", pady=(8, 0))
        for label in self.below_buttons:
            self.button(below, label).pack(side="left", padx=(0, 6))
        ttk.Label(below, style="Meta.App.TLabel",
                  text="Ctrl+Enter 확인 완료 · Ctrl+↑↓ 이동 · Ctrl+F 찾기").pack(side="right")
        return side

    def set_counts(self, **counts):
        """보기 단추에 개수를 적는다. 지금 고른 보기에는 ●를 붙인다."""
        self.counts = counts
        self._render_filters()

    def _render_filters(self):
        for name, chip in self.filters.items():
            number = self.counts.get(name)
            chip.configure(text=("● " if self.show.get() == name else "") + name
                           + ("" if number is None else f" {number}"))

    def _inspector(self, parent):
        width, height = self.still_size
        panel = self.panel = ttk.Frame(parent, style="Card.TFrame", padding=12)
        # 확인 완료는 늘 보이게 맨 아래에 두고, 나머지는 창이 낮으면 스크롤한다.
        pinned = ttk.Frame(panel, style="Card.TFrame")
        pinned.pack(side="bottom", fill="x", pady=(6, 0))
        self.button(pinned, CONFIRM, "Confirm.TButton").pack(fill="x")
        pane = self.pane = ScrollPane(panel, width + 4)
        pane.pack(side="top", fill="both", expand=True)
        body = pane.inner
        self.still = tk.Canvas(body, width=width, height=height, background=theme.surface_inset,
                               highlightthickness=1, highlightbackground=theme.line)
        self.still.create_text(width // 2, height // 2, text="선택 행의 정지 화면",
                               fill=theme.text_mute, font="font_body")
        self.still.pack()

        def buttons(labels, **pack):
            row = ttk.Frame(body, style="Card.TFrame")
            row.pack(fill="x", **pack)
            for column, label in enumerate(labels):
                row.columnconfigure(column, weight=1)
                self.button(row, label).grid(row=0, column=column, sticky="ew", padx=(0 if not column else 6, 0))

        buttons(("▲ 이전", "▶ 구간 듣기", "▼ 다음"), pady=(8, 0))
        self._strip(body)
        self.build_fields(body)
        self.build_middle(body)
        ttk.Label(body, text=self.text_label, style="Meta.TLabel").pack(anchor="w", pady=(8, 3))
        self.text = self.editor_text(body)
        self.text.configure(height=2, wrap="word")
        self.text.pack(fill="x")
        self.build_below_text(body)
        ttk.Label(body, style="Notice.TLabel", justify="left", wraplength=self.still_size[0],
                  text="행 추가: 타임코드는 선택 행의 끝 시각으로 들어갑니다. 같은 시각이 필요하면 직접 고치세요."
                  ).pack(anchor="w", pady=(8, 0))
        buttons(("커서 위치에서 나누기", "아래 행과 합치기"), pady=(6, 0))
        buttons(("아래에 행 추가", "행 삭제"), pady=(6, 0))
        return panel

    def _strip(self, panel):
        """듣는 구간 막대. 구간(띠), 표시(대본·음성 시각), 지금 들리는 위치(재생선)를 그린다."""
        frame = ttk.Frame(panel, style="Card.TFrame")
        frame.pack(fill="x", pady=(8, 0))
        self.strip = tk.Canvas(frame, width=self.still_size[0], height=52, background=theme.surface_inset,
                               highlightthickness=0, cursor="hand2")
        self.strip.pack(fill="x")
        info = ttk.Frame(frame, style="Card.TFrame")
        info.pack(fill="x", pady=(4, 0))
        self.strip_now = ttk.Label(info, text="", style="Now.TLabel")
        self.strip_now.pack(side="right")
        self.strip_info = ttk.Label(info, text="", style="Meta.TLabel", justify="left",
                                    wraplength=self.still_size[0] - 130)
        self.strip_info.pack(side="left")

    def _progress_view(self):
        view = ttk.Frame(self, style="App.TFrame")
        card = ttk.Frame(view, style="Card.TFrame", padding=(40, 28))
        card.place(relx=0.5, rely=0.46, anchor="center", width=620)
        ttk.Label(card, text=self.progress_title, style="Sub.TLabel").pack()
        self.percent = ttk.Label(card, text="0%", style="Percent.TLabel")
        self.percent.pack()
        self.progress = ttk.Progressbar(card, mode="determinate", length=520, maximum=100)
        self.progress.pack(fill="x", pady=(0, 8))
        self.progress_info = ttk.Label(card, text="", style="Meta.TLabel")
        self.progress_info.pack(pady=(0, 14))
        stages = ttk.Frame(card, style="Card.TFrame")
        stages.pack()
        self.stage_labels = []
        for row, name in enumerate(self.stages):
            mark = ttk.Label(stages, text="○", width=3, style="Meta.TLabel")
            label = ttk.Label(stages, text=name, width=26, style="Meta.TLabel")
            state = ttk.Label(stages, text="대기", width=6, anchor="e", style="Meta.TLabel")
            for column, widget in enumerate((mark, label, state)):
                widget.grid(row=row, column=column, sticky="w", pady=2)
            self.stage_labels.append((mark, label, state))
        self.button(card, "취소").pack(pady=(16, 0))
        return view

    def show_progress(self, running: bool):
        for name in self.busy_buttons:
            self.buttons[name].state(["disabled" if running else "!disabled"])
        if running:
            self.body.grid_remove()
            self.progress_view.grid(row=2, column=0, sticky="nsew")
        else:
            self.progress_view.grid_remove()
            self.body.grid()

    # --- 작업별 조각 --------------------------------------------------------
    def build_settings(self):
        return None

    def build_fields(self, panel): raise NotImplementedError

    def build_middle(self, panel): pass

    def build_below_text(self, panel): pass


class SubtitleLayout(ReviewLayout):
    title = "자막 만들기"
    columns = (("번호", 46, False), ("시작", 100, False), ("캐릭터", 90, False), ("자막", 240, True),
               ("음성 차이", 76, False), ("확인", 230, False))
    chips = ("전체", "싱크 차이", "확인 필요")
    file_chips = (("대본 선택", "script_info"), ("영상 선택", "video_info"))
    below_buttons = ("되돌리기", "남은 싱크 차이 모두 적용…")
    file_actions = (("SRT 저장", "Primary.TButton"), ("XLSX 저장", "TButton"),
                    ("음성으로 싱크 확인", "Accent.TButton"), ("설정 ▾", "TButton"))
    busy_buttons = ("대본 선택", "영상 선택", "SRT 저장", "XLSX 저장", "음성으로 싱크 확인", "설정 ▾")
    stages = ("음성 읽기", "음성 인식")
    progress_title = "음성과 싱크를 확인하고 있습니다"
    text_label = "자막 (XLSX에 저장되는 대사)"

    def build_settings(self):
        frame = ttk.Frame(self, style="Card.TFrame", padding=10)

        def card(column, label):
            box = ttk.LabelFrame(frame, text=label, padding=theme.card_pad)
            box.grid(row=0, column=column, sticky="nw", padx=(0, 10))
            return box

        columns = card(0, "열 지정")
        letters = tuple("ABCDEFGH")
        self.sheet = self.field(columns, 0, 0, "시트", values=(), width=6)
        self.first_row = self.field(columns, 0, 2, "시작 행", "4", width=4)
        self.time_column = self.field(columns, 1, 0, "타임코드", "B", width=4, values=letters)
        self.character_column = self.field(columns, 1, 2, "캐릭터", "C", width=4, values=letters)
        self.text_column = self.field(columns, 2, 0, "대사", "D", width=4, values=letters)
        time = card(1, "시간")
        self.language = self.field(time, 0, 0, "출력 언어", "한글", values=("한글", "영문"))
        self.fps = self.field(time, 1, 0, "대본 FPS", "24", values=("23.976", "24", "25", "29.97", "29.97DF", "30"))
        self.offset = self.field(time, 2, 0, "오프셋(초)", "0.000")
        limits = card(2, "자막 한도")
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
        return frame

    def toggle_settings(self):
        opened = not self.settings.winfo_ismapped()
        if opened:
            self.settings.grid()
            self.still.pack_forget()
        else:
            self.settings.grid_remove()
            self.still.pack(before=self.still.master.winfo_children()[1])
        self.buttons["설정 ▾"].configure(text="설정 ▴" if opened else "설정 ▾")

    def build_fields(self, panel):
        fields = ttk.Frame(panel, style="Card.TFrame")
        fields.pack(fill="x", pady=(8, 0))
        for column, label in enumerate(("타임코드", "캐릭터 (입력 가능)")):
            fields.columnconfigure(column, weight=1)
            ttk.Label(fields, text=label, style="Meta.TLabel").grid(row=0, column=column, sticky="w")
        self.time_entry = ttk.Entry(fields, width=12)
        self.time_entry.grid(row=1, column=0, sticky="ew")
        self.character = ttk.Combobox(fields, width=14)
        self.character.grid(row=1, column=1, sticky="ew", padx=(8, 0))

    def build_middle(self, panel):
        box = self.sync_box = ttk.Frame(panel, style="Inset.TFrame", padding=8)
        box.pack(fill="x", pady=(8, 0))
        self.sync_title = ttk.Label(box, text="싱크", style="Inset.TLabel", font="font_bold")
        self.sync_title.pack(anchor="w")
        self.sync_text = ttk.Label(box, text="", style="Inset.TLabel", wraplength=self.still_size[0] - 30,
                                   justify="left")
        self.sync_text.pack(anchor="w", pady=(2, 0))
        for labels, styles in ((("▶ 대본 시각에서 듣기", "▶ 음성 시각에서 듣기"), ("TButton", "TButton")),
                               (("음성 시각으로 적용", "이대로 두기"), ("Accent.TButton", "TButton"))):
            row = ttk.Frame(box, style="Inset.TFrame")
            row.pack(fill="x", pady=(6, 0))
            for column, (label, style) in enumerate(zip(labels, styles)):
                row.columnconfigure(column, weight=1)
                self.button(row, label, style).grid(row=0, column=column, sticky="ew", padx=(0 if not column else 6, 0))

    def build_below_text(self, panel):
        self.preview = ttk.Label(panel, text="자막 미리보기: —", style="Meta.TLabel",
                                 wraplength=self.still_size[0] - 10, justify="left")
        self.preview.pack(anchor="w", pady=(6, 0))


STAGES = ("음성 읽기", "음성 인식", "시나리오 대조", "컷 번호 읽기")


class DraftScreen(ReviewLayout):
    title = "1차 대본 만들기"
    columns = (("번호", 46, False), ("컷", 110, False), ("타임코드", 100, False),
               ("캐릭터", 90, False), ("대사", 320, True), ("확인", 150, False))
    file_chips = (("영상 선택", "video_info"), ("시나리오 선택", "scenario_info"))
    file_actions = (("XLSX 저장", "TButton"), ("XLSX 불러오기", "TButton"), ("분석 시작", "Primary.TButton"))
    busy_buttons = ("영상 선택", "시나리오 선택", "분석 시작", "XLSX 불러오기", "XLSX 저장")
    below_buttons = ("되돌리기", "선택 행에 캐릭터 지정")
    stages = STAGES
    progress_title = "대본을 만들고 있습니다"
    text_label = "본문 (XLSX에 저장되는 대사)"
    find_width = 16

    def build_fields(self, panel):
        fields = ttk.Frame(panel, style="Card.TFrame")
        fields.pack(fill="x", pady=(10, 0))
        widgets = []
        for column, (label, size, values) in enumerate(
                (("컷", 12, None), ("타임코드", 12, None), ("캐릭터 (입력 가능)", 14, ()))):
            fields.columnconfigure(column, weight=1)
            ttk.Label(fields, text=label, style="Meta.TLabel").grid(row=0, column=column, sticky="w")
            widget = ttk.Entry(fields, width=size) if values is None else ttk.Combobox(fields, width=size)
            widget.grid(row=1, column=column, sticky="ew", padx=(0 if not column else 8, 0))
            widgets.append(widget)
        self.cut, self.time_entry, self.character = widgets

    def build_middle(self, panel):
        sources = ttk.Frame(panel, style="Card.TFrame")
        sources.pack(fill="x", pady=(10, 0))
        sources.columnconfigure(1, weight=1)
        labels = []
        for row, (name, key) in enumerate((("시나리오", "시나리오 넣기"), ("음성 인식", "음성 넣기"))):
            ttk.Label(sources, text=name, style="Meta.TLabel").grid(row=row, column=0, sticky="nw", pady=(7, 0))
            label = ttk.Label(sources, text="—", wraplength=self.still_size[0] - 170, justify="left")
            label.grid(row=row, column=1, sticky="w", padx=8, pady=(5, 0))
            button = self.button(sources, key)
            button.configure(text="↓ 넣기")
            button.grid(row=row, column=2, sticky="ne", pady=(4, 0))
            labels.append(label)
        self.scenario_text, self.heard_text = labels

    def primary(self, label: str):
        """빨간 버튼은 지금 할 일 하나에만 둔다."""
        for name in ("분석 시작", "XLSX 저장"):
            self.buttons[name].configure(style="Primary.TButton" if name == label else "TButton")
