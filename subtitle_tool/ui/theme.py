"""검정 바탕에 빨강을 주 색으로 쓰는 화면 모양(앱 아이콘의 색). 색과 글꼴은 여기에서만 정한다.

글꼴은 설치돼 있으면 쓰고 없으면 Windows 기본 글꼴을 쓴다. 외부 파일에 기대지 않아
설치 배포본에서도 같은 코드로 동작한다.
"""
import ctypes
import tkinter as tk
from tkinter import font, ttk

bg = "#0c0c0f"
surface = "#141418"
surface_inset = "#0f0f12"
surface_hover = "#1e1e24"
surface_pick = "#1b1b21"
line = "#2a2a31"
ctl_border = "#74747f"
text = "#f5f5f7"
text_sub = "#b4b4bd"
text_mute = "#92929d"
primary = "#d42a3e"
primary_hover = "#c0213a"
primary_pressed = "#a81d31"
secondary_hover = "#2a2a33"
focus = "#5fd3ee"
row_selected = "#283248"
warn_bg, err_bg, info_bg = "#2e2412", "#3a1519", "#122536"  # 행 배경: 오류(빨강) · 경고(호박) · 참고(파랑)
err_text, info_text = "#ff8a96", "#7cc4ee"                 # 같은 뜻의 글자색
diff_bg, diff_text = "#5a4710", "#ffe9a8"                  # 시나리오와 음성이 다른 낱말
header = "#1b1b21"                                           # 표 머리글, 카드 제목줄
card_border = "#3a3a44"
amber = "#e8b04a"
confirm_bg, confirm_border, confirm_text = "#12331f", "#3f9a5d", "#c9f4d6"
band = "#1f3a52"
amber_band = "#4a3a14"
band_edge = "#4a86b4"

window = (1400, 1060)
minimum_window = (1280, 720)
card_pad = (12, 5)
control_h = 30


def enable_dpi_awareness() -> None:
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except (AttributeError, OSError):
        pass


def dark_title_bar(win) -> None:
    def apply():
        try:
            hwnd = ctypes.windll.user32.GetParent(win.winfo_id()) or win.winfo_id()
            value = ctypes.c_int(1)
            for attribute in (20, 19):
                if ctypes.windll.dwmapi.DwmSetWindowAttribute(
                        hwnd, attribute, ctypes.byref(value), ctypes.sizeof(value)) == 0:
                    break
        except (AttributeError, OSError, tk.TclError):
            pass

    apply()
    win.after_idle(apply)


def text_options() -> dict:
    return dict(background=surface_inset, foreground=text, insertbackground=text,
                selectbackground=row_selected, selectforeground=text, relief="flat", borderwidth=0,
                highlightbackground=ctl_border, highlightcolor=focus, highlightthickness=2,
                padx=10, pady=6, wrap="word")


def install(root: tk.Tk) -> None:
    style = ttk.Style(root)
    style.theme_use("clam")
    families = {name.casefold(): name for name in font.families(root)}
    default = font.nametofont("TkDefaultFont", root).actual("family")

    def installed(*names):
        return next((families[n.casefold()] for n in names if n.casefold() in families), default)

    body = installed("Noto Sans KR", "Pretendard", "맑은 고딕", "Malgun Gothic")
    root.fonts = {
        name: font.Font(root, name=name, family=family, size=size, weight=weight)
        for name, family, size, weight in (
            ("font_title", body, 16, "bold"), ("font_heading", body, 12, "bold"),
            ("font_body", body, 10, "normal"), ("font_small", body, 9, "normal"),
            ("font_bold", body, 10, "bold"), ("font_edit", body, 13, "normal"), ("font_percent", body, 56, "bold"))
    }
    font.nametofont("TkDefaultFont", root).configure(family=body, size=10)
    root.configure(background=bg)
    dark_title_bar(root)
    root.option_add("*TCombobox*Listbox.background", surface_inset)
    root.option_add("*TCombobox*Listbox.foreground", text)
    root.option_add("*TCombobox*Listbox.selectBackground", surface_pick)

    rowheight = root.fonts["font_body"].metrics("linespace") + 10
    padding = max(3, (control_h - rowheight + 10) // 2)
    style.configure(".", background=surface, foreground=text, font="font_body",
                    bordercolor=ctl_border, darkcolor=surface, lightcolor=surface,
                    focuscolor=focus, troughcolor=surface_inset)
    style.configure("App.TFrame", background=bg)
    style.configure("Card.TFrame", background=surface)
    style.configure("App.TLabel", background=bg)
    style.configure("Title.App.TLabel", font="font_title")
    style.configure("Meta.TLabel", font="font_small", foreground=text_mute)
    style.configure("Meta.App.TLabel", font="font_small", foreground=text_mute, background=bg)
    style.configure("TLabelframe", background=surface, bordercolor=line, lightcolor=line, darkcolor=line)
    style.configure("TLabelframe.Label", background=surface, foreground=text, font="font_heading")

    style.configure("TButton", padding=(9, padding), borderwidth=2, relief="flat", width=0)
    for name, base, active, pressed in (
            ("TButton", surface_pick, secondary_hover, surface_hover),
            ("Primary.TButton", primary, primary_hover, primary_pressed),
            ("Accent.TButton", surface_pick, secondary_hover, surface_hover)):
        style.configure(name, background=base, foreground=text, bordercolor=ctl_border)
        style.map(name, background=[("disabled", surface_hover), ("pressed", pressed), ("active", active)],
                  foreground=[("disabled", text_mute)], bordercolor=[("focus", focus)])
    style.configure("Primary.TButton", font="font_bold", padding=(18, padding + 1))
    style.configure("Accent.TButton", foreground=focus, bordercolor=focus)
    style.map("Accent.TButton", foreground=[("disabled", text_mute)], bordercolor=[("disabled", ctl_border)])
    style.configure("Inset.TFrame", background=surface_inset)
    style.configure("Inset.TLabel", background=surface_inset)
    style.configure("Start.TButton", font="font_heading", padding=(16, 18))
    style.configure("Start.Primary.TButton", font="font_heading", padding=(16, 18))

    for name in ("TEntry", "TCombobox"):
        style.configure(name, fieldbackground=surface_inset, foreground=text, borderwidth=2,
                        insertcolor=text, arrowcolor=text, padding=(6, 3))
        style.map(name, bordercolor=[("focus", focus)], fieldbackground=[("readonly", surface_inset)],
                  selectbackground=[("focus", row_selected)], selectforeground=[("focus", text)])
    style.configure("Placeholder.TEntry", foreground=text_mute)
    style.configure("Sub.TLabel", font="font_heading", foreground=text_sub)
    style.configure("Percent.TLabel", font="font_percent")
    style.configure("Chip.TRadiobutton", padding=(12, 5), background=bg, foreground=text_sub,
                    indicatorsize=0, borderwidth=0)
    style.layout("Chip.TRadiobutton", [("Radiobutton.padding", {"sticky": "nswe", "children": [
        ("Radiobutton.label", {"sticky": "nswe"})]})])
    style.map("Chip.TRadiobutton", background=[("selected", surface_pick), ("active", surface_hover)],
              foreground=[("selected", text)])
    # 보기 전환: 선택된 쪽을 청록색으로 채워 필터임을 드러낸다.
    style.configure("Seg.TRadiobutton", padding=(14, 5), background=surface, foreground=text_sub,
                    indicatorsize=0, borderwidth=0)
    # 키보드로 옮겨 다닐 때 보이도록 초점 테두리를 둔다. 선택된(청록) 칸에서는 어두운 테두리로 바꾼다.
    style.layout("Seg.TRadiobutton", [("Radiobutton.padding", {"sticky": "nswe", "children": [
        ("Radiobutton.focus", {"sticky": "nswe", "children": [
            ("Radiobutton.label", {"sticky": "nswe"})]})]})])
    style.configure("Seg.TRadiobutton", focuscolor=focus, focusthickness=2)
    style.map("Seg.TRadiobutton", background=[("selected", focus), ("active", surface_hover)],
              foreground=[("selected", bg)], focuscolor=[("selected", bg)])
    style.configure("Confirm.TButton", background=confirm_bg, foreground=confirm_text, bordercolor=confirm_border,
                    font="font_bold", padding=(14, padding + 1))
    style.map("Confirm.TButton", background=[("disabled", surface_hover), ("pressed", "#0d2817"), ("active", "#194a2c")],
              foreground=[("disabled", text_mute)], bordercolor=[("focus", focus), ("disabled", ctl_border)])
    style.configure("Now.TLabel", font="font_heading", foreground=focus)
    # 위 도구 막대: 테두리 없는 납작한 단추. 아이콘과 글자를 함께 둔다.
    style.configure("Tool.TButton", background=surface, foreground=text, bordercolor=surface,
                    padding=(12, padding), borderwidth=1)
    style.map("Tool.TButton", background=[("disabled", surface), ("pressed", surface_hover), ("active", surface_hover)],
              foreground=[("disabled", text_mute)], bordercolor=[("focus", focus)])
    style.configure("Row.TButton", padding=(2, padding))
    style.configure("Bar.TFrame", background=surface)
    style.configure("Bar.TLabel", background=surface)
    style.configure("Panel.TFrame", background=bg)
    style.configure("Head.TFrame", background=header)
    style.configure("Head.TLabel", background=header, font="font_bold")
    style.configure("Notice.TLabel", font="font_small", foreground=amber)  # 지나치기 쉬운 주의 안내
    style.configure("TScrollbar", background=surface_pick, troughcolor=surface_inset, arrowcolor=text)
    style.map("TScrollbar", background=[("active", secondary_hover)])
    style.configure("Horizontal.TProgressbar", background=primary, troughcolor=surface_inset,
                    bordercolor=line, lightcolor=primary, darkcolor=primary)
    style.configure("Treeview", background=surface, fieldbackground=surface, foreground=text,
                    rowheight=rowheight, borderwidth=1, relief="flat")
    style.map("Treeview", background=[("selected", row_selected)], foreground=[("selected", text)])
    style.configure("Treeview.Heading", background=header, foreground=text,
                    font="font_bold", relief="flat", padding=(6, 5))
    style.map("Treeview.Heading", background=[("active", surface_hover)])
