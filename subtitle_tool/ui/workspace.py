"""두 작업이 함께 쓰는 검수 배치. 파일은 위 한 줄, 표는 왼쪽, 정지 화면과 편집은 오른쪽. 동작은 작업별 모듈에서 연결한다."""
import tkinter as tk
from tkinter import ttk

from ..core.cues import PRESETS
from . import icons, theme

NOT_READY = "아직 연결하지 않은 기능입니다."
# 단추에 붙는 아이콘: 이름 → (그림, 색). 빨간 주 단추가 될 수 있는 것은 흰색을 쓴다.
BUTTON_ICONS = {
    "영상 선택": ("folder", "gray"), "대본 선택": ("folder", "gray"), "시나리오 선택": ("doc", "gray"),
    "분석 시작": ("play", "white"), "XLSX 불러오기": ("up", "gray"), "XLSX 저장": ("down", "white"),
    "SRT 저장": ("down", "white"), "음성으로 싱크 확인": ("wave", "gray"), "설정 ▾": ("gear", "gray"),
    "처음으로": ("back", "gray"),
}
ROW_ICONS = {"나누기": "cut", "합치기": "merge", "행 추가": "plus", "행 삭제": "trash"}
INFO_NAMES = {"영상 선택": "영상", "대본 선택": "대본", "시나리오 선택": "시나리오"}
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


def picture(widget, name, color, size):
    """아이콘 그림. 위젯이 살아 있는 동안 그림이 지워지지 않게 위젯에 붙여 둔다."""
    store = widget.__dict__.setdefault("_pictures", {})
    key = (name, color, size)
    if key not in store:
        store[key] = tk.PhotoImage(master=widget, data=icons.DATA[key])
    return store[key]


class ScrollPane(ttk.Frame):
    """내용이 넘칠 때만 세로 스크롤 막대가 생기는 칸. 안쪽 칸은 inner에 채운다."""

    def __init__(self, master, width):
        super().__init__(master, style="Panel.TFrame")
        self.canvas = tk.Canvas(self, width=width, height=1, background=theme.bg, highlightthickness=0)
        self.bar = ttk.Scrollbar(self, orient="vertical", command=self.canvas.yview)
        self.canvas.configure(yscrollcommand=self.bar.set)
        self.inner = ttk.Frame(self.canvas, style="Panel.TFrame")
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


class DiffText(tk.Text):
    """시나리오·음성 인식 문구를 보여 주는 읽기 전용 칸. 상대와 다른 낱말에 표시를 한다."""

    def __init__(self, master):
        super().__init__(master, height=1, width=1, wrap="word", font="font_body", background=theme.surface,
                         foreground=theme.text, relief="flat", borderwidth=0, highlightthickness=0, padx=0, pady=0,
                         cursor="arrow", takefocus=0, state="disabled")
        self.tag_configure("diff", background=theme.diff_bg, foreground=theme.diff_text, underline=True)
        self._text = ""
        self._width = 0
        self.bind("<Configure>", self._resized)  # 폭이 정해진 뒤에 줄 수를 맞춘다

    @staticmethod
    def _plain(word: str) -> str:
        return "".join(c for c in word if c.isalnum())

    def show(self, text: str, other: str = "") -> None:
        """text를 보여 주고, other에 없는 낱말(띄어쓰기·문장부호는 무시)을 표시한다."""
        import difflib

        self._text = text
        words = text.split(" ")
        marked = set()
        if other and text and other != text:
            mine, theirs = [self._plain(w) for w in words], [self._plain(w) for w in other.split()]
            for tag, i1, i2, _j1, _j2 in difflib.SequenceMatcher(None, mine, theirs, autojunk=False).get_opcodes():
                if tag in ("replace", "delete"):
                    marked.update(range(i1, i2))
        self.configure(state="normal")
        self.delete("1.0", "end")
        for index, word in enumerate(words):
            if index:
                self.insert("end", " ")
            self.insert("end", word, ("diff",) if index in marked and self._plain(word) else ())
        self.configure(state="disabled")
        self.after_idle(self._fit)

    def _resized(self, event) -> None:
        if event.width != self._width:  # 높이만 바뀐 알림에는 다시 맞추지 않는다(끝없이 되풀이됨)
            self._width = event.width
            self._fit()

    def _fit(self) -> None:
        try:
            lines = int(self.tk.call(self._w, "count", "-displaylines", "1.0", "end") or 1)
        except tk.TclError:
            return
        wanted = min(max(lines, 1), 4)
        if int(self.cget("height")) != wanted:
            super().configure(height=wanted)

    def configure(self, cnf=None, **kw):
        if "text" in kw:
            self.show(kw.pop("text"))
        return super().configure(cnf, **kw) if (cnf or kw) else None

    def cget(self, key):
        return self._text if key == "text" else super().cget(key)


class Workspace(ttk.Frame):
    """표, 찾기 줄, 입력칸을 만드는 공통 조각."""

    columns: tuple = ()  # (이름, 폭, 남는 폭을 가져갈지)
    find_width = 24

    def button(self, parent, label, style="TButton"):
        button = self.buttons[label] = ttk.Button(
            parent, text=label, style=style, command=lambda: self.status.set(NOT_READY))
        if label in BUTTON_ICONS:
            name, color = BUTTON_ICONS[label]
            button.configure(image=picture(self, name, color, 18), compound="left")
        elif label in ROW_ICONS:
            button.configure(image=picture(self, ROW_ICONS[label], "gray", 16), compound="left")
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
    file_chips: tuple = ()      # (단추 이름, 정보 글자를 담을 속성): 파일 이름은 막대 아래 한 줄에 보인다
    tools: tuple = ()           # 위 막대 왼쪽에 놓는 (단추 이름, 모양)
    file_actions: tuple = ()    # 위 막대 오른쪽 끝에 놓는 (단추 이름, 모양)
    legend: tuple = ()          # 표 색의 뜻: (글자, 색)
    busy_buttons: tuple = ()    # 분석 중에 막는 단추
    below_buttons: tuple = ("되돌리기",)
    stages: tuple = ()
    progress_title = ""
    text_label = ""
    middle_title, middle_icon = "", "chat"
    fields_title = ""
    still_size = (432, 243)
    still_trim = 0              # 칸이 더 많은 화면은 정지 화면 높이를 줄여 한 화면에 담는다

    def __init__(self, master, toolbar=None):
        ttk.Frame.__init__(self, master, style="App.TFrame", padding=10)
        self.buttons = {}
        self.status = tk.StringVar(master=self, value="파일을 선택하세요.")
        height = self.winfo_screenheight()  # 낮은 화면에서는 편집 칸이 잘리지 않게 줄인다
        self.still_size = (304, 171 - self.still_trim) if height >= 1000 else (256, 144 - self.still_trim)
        self.columnconfigure(0, weight=1)
        self.rowconfigure(2, weight=1)
        # 위 막대는 앱 머리줄에 놓인다. 단독으로 만들면(시험) 화면에 붙이지 않은 막대에 단추를 만든다.
        self.toolbar = toolbar if toolbar is not None else ttk.Frame(self, style="Bar.TFrame")
        self._tool_bar(self.toolbar)
        self._file_line().grid(row=0, column=0, sticky="ew", pady=(0, 8))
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

    def _tool_bar(self, bar):
        """위 막대: 아이콘 단추를 칸막이로 나눠 놓고, 저장 같은 마무리 단추는 오른쪽 끝에 둔다."""
        for index, (label, style) in enumerate(self.tools):
            if index:
                tk.Frame(bar, width=1, height=22, background=theme.line).pack(side="left", padx=2)
            self.button(bar, label, style).pack(side="left")
        for index, (label, style) in enumerate(self.file_actions):
            self.button(bar, label, style).pack(side="right", padx=(8 if index else 0, 0))

    def _file_line(self):
        """고른 파일 이름을 한 줄로 보여 준다."""
        line = ttk.Frame(self, style="App.TFrame")
        for label, attribute in self.file_chips:
            ttk.Label(line, text=INFO_NAMES.get(label, label), style="Meta.App.TLabel").pack(side="left", padx=(0, 6))
            info = ttk.Label(line, text="선택 안 함", style="App.TLabel")
            info.pack(side="left", padx=(0, 26))
            setattr(self, attribute, info)
        return line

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
        for words, color in reversed(self.legend):  # 행 색의 뜻. 색만으로 알리지 않고 사유 글자도 함께 보인다.
            ttk.Label(chips, text=words, style="Meta.App.TLabel").pack(side="right", padx=(0, 12))
            ttk.Label(chips, text="■", style="Meta.App.TLabel", foreground=color).pack(side="right", padx=(0, 3))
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

    def _card(self, parent, title, icon, last=False):
        """제목줄(빨간 막대 + 아이콘 + 이름)이 달린 칸. 안쪽 칸을 돌려준다."""
        box = tk.Frame(parent, background=theme.card_border, padx=1, pady=1)
        box.pack(fill="x", pady=(0, 0 if last else 8))
        inner = ttk.Frame(box, style="Card.TFrame")
        inner.pack(fill="both")
        head = ttk.Frame(inner, style="Head.TFrame")
        head.pack(fill="x")
        tk.Frame(head, width=3, background=theme.primary).pack(side="left", fill="y")
        ttk.Label(head, image=picture(self, icon, "red", 16), style="Head.TLabel").pack(side="left", padx=(8, 6), pady=4)
        ttk.Label(head, text=title, style="Head.TLabel").pack(side="left")
        body = ttk.Frame(inner, style="Card.TFrame", padding=(10, 6))
        body.pack(fill="x")
        box.body = body
        return box, body

    def _inspector(self, parent):
        width, height = self.still_size
        panel = self.panel = ttk.Frame(parent, style="Panel.TFrame", padding=10)
        # 확인 완료는 늘 보이게 맨 아래에 두고, 나머지는 창이 낮으면 스크롤한다.
        pinned = ttk.Frame(panel, style="Panel.TFrame")
        pinned.pack(side="bottom", fill="x", pady=(6, 0))
        self.button(pinned, CONFIRM, "Confirm.TButton").pack(fill="x")
        pane = self.pane = ScrollPane(panel, 392 if height >= 1000 else 340)
        pane.pack(side="top", fill="both", expand=True)
        body = pane.inner

        def buttons(host, labels, weights=None, **pack):
            row = ttk.Frame(host, style="Card.TFrame")
            row.pack(fill="x", **pack)
            for column, label in enumerate(labels):
                # 가운데 단추는 "❚❚ 일시정지"처럼 글자가 길어 더 넓게 준다
                row.columnconfigure(column, weight=(weights or (1,) * len(labels))[column],
                                    uniform="row" if weights is None else "")
                self.button(row, label, "Row.TButton" if label in ROW_ICONS else "TButton").grid(
                    row=0, column=column, sticky="ew", padx=(0 if not column else 6, 0))

        # 정지 화면
        self.still_card = tk.Frame(body, background=theme.card_border, padx=1, pady=1)
        self.still_card.pack(fill="x", pady=(0, 8))
        self.still = tk.Canvas(self.still_card, width=width, height=height, background=theme.surface_inset,
                               highlightthickness=0)
        self.still.create_text(width // 2, height // 2, text="선택 행의 정지 화면",
                               fill=theme.text_mute, font="font_body")
        self.still.pack(fill="x")
        # 구간 듣기: 막대와 재생 위치, 지금 들리는 타임코드
        self.listen_card, listen = self._card(body, "구간 듣기", "head")
        buttons(listen, ("▲ 이전", "▶ 구간 듣기", "▼ 다음"), weights=(2, 3, 2))
        self._strip(listen)
        # 작업별 칸: 대사 비교 / 싱크 확인, 그리고 시각·캐릭터 입력
        _, middle = self._card(body, self.middle_title, self.middle_icon)
        self.build_middle(middle)
        _, fields = self._card(body, self.fields_title, "clap")
        self.build_fields(fields)
        _, edit = self._card(body, self.text_label, "edit", last=True)
        self.text = self.editor_text(edit)
        self.text.configure(height=2, wrap="word")
        self.text.pack(fill="x")
        self.build_below_text(edit)
        buttons(edit, ("나누기", "합치기", "행 추가", "행 삭제"), pady=(8, 0))
        ttk.Label(edit, style="Notice.TLabel", justify="left", wraplength=width - 10,
                  text="나누기: 커서 위치에서 · 합치기: 아래 행과 · 행 추가: 아래에. "
                       "행 추가의 타임코드는 선택 행의 끝 시각입니다. 같은 시각이면 직접 고치세요."
                  ).pack(anchor="w", pady=(6, 0))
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
                                    wraplength=self.still_size[0] - 40)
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
    columns = (("번호", 46, False), ("대본 시각", 112, False), ("캐릭터", 84, False), ("자막", 260, True),
               ("음성 시각", 112, False), ("차이(초)", 76, False), ("확인", 190, False))
    chips = ("전체", "싱크 차이", "확인 필요")
    file_chips = (("대본 선택", "script_info"), ("영상 선택", "video_info"))
    below_buttons = ("되돌리기", "남은 싱크 차이 모두 적용…")
    tools = (("대본 선택", "Tool.TButton"), ("영상 선택", "Tool.TButton"), ("음성으로 싱크 확인", "Accent.TButton"),
             ("XLSX 저장", "Tool.TButton"), ("설정 ▾", "Tool.TButton"))
    file_actions = (("SRT 저장", "Primary.TButton"),)
    middle_title, middle_icon, fields_title = "싱크 확인", "wave", "타임코드 · 캐릭터"
    still_trim = 40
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
            self.still_card.pack_forget()
        else:
            self.settings.grid_remove()
            self.still_card.pack(before=self.listen_card, fill="x", pady=(0, 8))
        self.buttons["설정 ▾"].configure(text="설정 ▴" if opened else "설정 ▾")

    def build_fields(self, panel):
        fields = ttk.Frame(panel, style="Card.TFrame")
        fields.pack(fill="x")
        for column, label in enumerate(("타임코드", "캐릭터 (입력 가능)")):
            fields.columnconfigure(column, weight=1)
            ttk.Label(fields, text=label, style="Meta.TLabel").grid(row=0, column=column, sticky="w")
        self.time_entry = ttk.Entry(fields, width=12)
        self.time_entry.grid(row=1, column=0, sticky="ew")
        self.character = ttk.Combobox(fields, width=14)
        self.character.grid(row=1, column=1, sticky="ew", padx=(8, 0))

    def build_middle(self, panel):
        box = self.sync_box = ttk.Frame(panel, style="Card.TFrame")
        box.pack(fill="x")
        self.sync_title = ttk.Label(box, text="싱크", font="font_bold")
        self.sync_title.pack(anchor="w")
        self.sync_text = ttk.Label(box, text="", wraplength=self.still_size[0] - 30, justify="left")
        self.sync_text.pack(anchor="w", pady=(2, 0))
        for labels, styles in ((("▶ 대본 시각에서 듣기", "▶ 음성 시각에서 듣기"), ("Row.TButton", "Row.TButton")),
                               (("음성 시각으로 적용", "이대로 두기"), ("Accent.TButton", "TButton"))):
            row = ttk.Frame(box, style="Card.TFrame")
            row.pack(fill="x", pady=(6, 0))
            for column, (label, style) in enumerate(zip(labels, styles)):
                row.columnconfigure(column, weight=1, uniform="sync")
                self.button(row, label, style).grid(row=0, column=column, sticky="ew", padx=(0 if not column else 6, 0))

    def build_below_text(self, panel):
        self.preview = ttk.Label(panel, text="자막 미리보기: —", style="Meta.TLabel",
                                 wraplength=self.still_size[0] - 10, justify="left")
        self.preview.pack(anchor="w", pady=(6, 0))


STAGES = ("음성 읽기", "음성 인식", "시나리오 대조", "컷 번호 읽기")


class DraftScreen(ReviewLayout):
    title = "1차 대본 만들기"
    columns = (("번호", 46, False), ("컷", 110, False), ("타임코드", 100, False),
               ("캐릭터", 90, False), ("대사", 320, True), ("확인", 190, False))
    file_chips = (("영상 선택", "video_info"), ("시나리오 선택", "scenario_info"))
    tools = (("영상 선택", "Tool.TButton"), ("시나리오 선택", "Tool.TButton"), ("분석 시작", "Primary.TButton"),
             ("XLSX 불러오기", "Tool.TButton"))
    file_actions = (("XLSX 저장", "Tool.TButton"),)
    legend = (("영상에서 못 찾음", theme.err_text), ("음성과 다름", theme.amber), ("시나리오에 없음", theme.info_text))
    middle_title, middle_icon, fields_title = "대사 비교 (다른 낱말은 노란색 표시)", "chat", "컷 · 타임코드 · 캐릭터"
    busy_buttons = ("영상 선택", "시나리오 선택", "분석 시작", "XLSX 불러오기", "XLSX 저장")
    below_buttons = ("되돌리기", "선택 행에 캐릭터 지정")
    stages = STAGES
    progress_title = "대본을 만들고 있습니다"
    text_label = "본문 (XLSX에 저장되는 대사)"
    find_width = 16

    def build_fields(self, panel):
        fields = ttk.Frame(panel, style="Card.TFrame")
        fields.pack(fill="x")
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
        sources.pack(fill="x")
        sources.columnconfigure(1, weight=1)
        labels = []
        for row, (name, key) in enumerate((("시나리오", "시나리오 넣기"), ("음성 인식", "음성 넣기"))):
            ttk.Label(sources, text=name, style="Meta.TLabel").grid(row=row, column=0, sticky="nw", pady=(7, 0))
            label = DiffText(sources)
            label.grid(row=row, column=1, sticky="ew", padx=8, pady=(5, 0))
            button = self.button(sources, key)
            button.configure(text="↓ 넣기")
            button.grid(row=row, column=2, sticky="ne", pady=(4, 0))
            labels.append(label)
        self.scenario_text, self.heard_text = labels

    def primary(self, label: str):
        """빨간 버튼은 지금 할 일 하나에만 둔다."""
        for name in ("분석 시작", "XLSX 저장"):
            self.buttons[name].configure(style="Primary.TButton" if name == label else "Tool.TButton")
