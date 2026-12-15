"""시나리오 DOCX에서 대사를 문단 순서대로 뽑는다 (02_SCRIPT_RULES 2)."""
import re
from dataclasses import dataclass, field

import docx
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.shared import Pt


@dataclass
class Line:
    paragraph: int  # 빈 문단 포함 1부터
    speaker: str
    text: str       # 괄호 지시를 포함한 원문
    scene: str = ""

    @property
    def spoken(self) -> str:
        """지시문을 뺀, 소리 내어 읽는 부분."""
        return " ".join(re.sub(r"\([^()]*\)|\[[^\[\]]*\]|[<>]", " ", self.text).split())


@dataclass
class Scenario:
    season: str = ""
    episode: str = ""
    title: str = ""
    lines: list[Line] = field(default_factory=list)


_SCENE = re.compile(r"S\s*#\s*\d+")
_VOICE_OVER = re.compile(r"^(?P<name>[^\s<>()][^<>()\t]{0,19}?)\s*<\s*(?P<body>V\.?O\.?.*?)>?\s*$")
_EMBEDDED = re.compile(r"<\s*\((?P<name>[^()<>]{1,20})\)\s*(?P<body>[^<>]+)>")
_DIALOGUE = re.compile(r"^\t+(?P<name>[^\t()][^\t]{0,30}?)\t+(?P<body>.*)$", re.S)


# 앞 탭 없이 "이름 <탭> 대사"로 쓰는 문서. 이름이 짧고 문장부호가 없어야 지문과 구분된다.
_FLUSH = re.compile(r"^(?P<name>[^\s()<>.!?…,][^\t<>.!?…,]{0,11}?)[ ]*\t+\s*(?P<body>\S.*)$", re.S)


def _flat(text: str) -> str:
    return " ".join(text.split())


# 이름만 있는 문단: "주인공", "친구(V.O)", "기기(E)"
_NAME_ONLY = re.compile(r"^(?P<name>[^()<>.!?…~,:]{1,12}?)\s*(?:\(\s*(?:V\.?O\.?|O\.?S\.?|E|OFF)\s*\))?$", re.I)


def parse_paragraphs(paragraphs: list[str], centered: set[int] = frozenset(),
                     indented: set[int] = frozenset()) -> Scenario:
    """centered는 가운데 정렬한 문단, indented는 들여쓴 문단의 번호(1부터)."""
    result = Scenario()
    scene = ""
    current: Line | None = None  # 다음 문단으로 이어질 수 있는 대사
    speaker = ""                 # 이름 문단 뒤에서 대사를 기다리는 배역
    # 두 번 넘게 혼자 쓰인 짧은 문단은 배역 이름이다. 처음 나온 자리가 대사 바로 뒤여도 알아본다.
    seen = [_flat(m["name"]) for n, raw in enumerate(paragraphs, 1)
            if n in centered and (m := _NAME_ONLY.match(_flat(raw)))]
    names = {name for name in seen if seen.count(name) > 1}
    for number, raw in enumerate(paragraphs, 1):
        stripped = raw.strip()
        if not stripped:
            current = None
            continue
        name = _NAME_ONLY.match(_flat(stripped)) if scene else None
        # 대사 안의 "친구!!"는 문장부호가 있어 이름으로 보지 않는다
        if name and number in centered and (current is None or _flat(name["name"]) in names):
            speaker, current = _flat(name["name"]), None
            names.add(speaker)
            continue
        if speaker:  # 이름 바로 다음 문단은 정렬이 달라도 대사다
            current = Line(number, speaker, _flat(stripped), scene)
            result.lines.append(current)
            speaker = ""
            continue
        if current and number in centered and not _SCENE.match(stripped) and not raw.startswith("\t"):
            current.text = f"{current.text} {_flat(stripped)}"
            continue
        if not result.lines and not scene:
            if not result.season and "시즌" in stripped:
                result.season = stripped
            elif not result.episode and re.match(r"(?i)(episode|ep\b|ep[_ ]?\d|\d+\s*화)", stripped):
                result.episode = stripped
            elif not result.title and re.fullmatch(r"<[^<>]+>", stripped):
                result.title = stripped[1:-1].strip()
        if _SCENE.match(stripped):
            scene, current = _flat(stripped), None
            continue
        if match := _DIALOGUE.match(raw) or (scene and _FLUSH.match(raw)):
            current = Line(number, _flat(match["name"]), _flat(match["body"]), scene)
            result.lines.append(current)
        elif (raw.startswith("\t") or number in indented) and current:
            current.text = f"{current.text} {_flat(stripped)}".strip()
        elif match := _VOICE_OVER.match(stripped):
            result.lines.append(Line(number, _flat(match["name"]), f"<{_flat(match['body'])}>", scene))
            result.lines[-1].text = re.sub(r"^<\s*V\.?O\.?\s*", "(V.O) ", result.lines[-1].text).rstrip(">")
            current = None
        else:  # 행동 설명. 그 안의 <(이름) 대사>만 후보로 남긴다.
            for match in _EMBEDDED.finditer(stripped):
                body = re.sub(r"^\([^()]*\)\s*", "", _flat(match["body"]))
                result.lines.append(Line(number, _flat(match["name"]), body, scene))
            current = None
    return result


def read_scenario(path) -> Scenario:
    paragraphs = docx.Document(path).paragraphs
    centered = {n for n, p in enumerate(paragraphs, 1) if p.alignment == WD_ALIGN_PARAGRAPH.CENTER}
    indented = {n for n, p in enumerate(paragraphs, 1) if (p.paragraph_format.left_indent or 0) >= Pt(36)}
    return parse_paragraphs([p.text for p in paragraphs], centered, indented)
