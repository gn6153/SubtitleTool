"""시나리오 DOCX에서 대사를 문단 순서대로 뽑는다 (02_SCRIPT_RULES 2)."""
import re
from dataclasses import dataclass, field

import docx


@dataclass
class Line:
    paragraph: int  # 빈 문단 포함 1부터
    speaker: str
    text: str       # 괄호 지시를 포함한 원문
    scene: str = ""

    @property
    def spoken(self) -> str:
        """지시문을 뺀, 소리 내어 읽는 부분."""
        return " ".join(re.sub(r"\([^()]*\)|[<>]", " ", self.text).split())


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


def _flat(text: str) -> str:
    return " ".join(text.split())


def parse_paragraphs(paragraphs: list[str]) -> Scenario:
    result = Scenario()
    scene = ""
    current: Line | None = None  # 다음 문단으로 이어질 수 있는 대사
    for number, raw in enumerate(paragraphs, 1):
        stripped = raw.strip()
        if not stripped:
            current = None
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
        if match := _DIALOGUE.match(raw):
            current = Line(number, _flat(match["name"]), _flat(match["body"]), scene)
            result.lines.append(current)
        elif raw.startswith("\t") and current:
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
    return parse_paragraphs([p.text for p in docx.Document(path).paragraphs])
