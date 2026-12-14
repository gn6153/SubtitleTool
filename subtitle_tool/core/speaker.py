"""배역명 표시 규칙 (01_REQUIREMENTS A3)."""
import re
from dataclasses import dataclass

_LEADING_NOTES = re.compile(r"^(?:\([^()]*\)\s*)*")
_LABEL = re.compile(r"([^:()/]{1,30}?)\s*:(?=\s|$)")
_NAME_SPLIT = re.compile(r"[/,&ㆍ\n]")


@dataclass
class Part:
    label: str  # "Hero" 또는 "Hero/Creature". 배역이 없으면 ""
    text: str
    notes: str = ""  # 배역명 앞에 적힌 "(V.O.)" 등

    def render(self) -> str:
        body = f"{self.label}: {self.text}" if self.label else self.text
        return f"{self.notes} {body}".strip()


def normalize_character(value: str) -> str:
    value = re.sub(r"/\s*\n\s*", "/", value.strip())
    return re.sub(r"\s*\n\s*", " ", value)


# "주민 B", "Male 1", "주민A"의 끝 구분 번호. 영문 이름의 마지막 글자는 띄어 쓴 대문자만 번호로 본다.
_NUMBERED = re.compile(r"^(?P<base>.*?[^\d\s])(?P<gap>\s*)(?P<mark>\d+|(?<=\s)[A-Z]|(?<=[가-힣])[A-Z])$")


def compact_label(label: str) -> str:
    """번호만 다른 같은 배역은 묶는다: 'Male 1 / Male 2 / Guard' → 'Male 1/2 / Guard'."""
    if "/" not in label:
        return label
    groups: dict[str, list] = {}  # 배역 이름 → [앞부분, 번호들]
    for name in (n.strip() for n in label.split("/") if n.strip()):
        match = _NUMBERED.match(name)
        key = match["base"].casefold() if match else f"\0{name}"
        if key not in groups:
            groups[key] = [match["base"] + match["gap"], [match["mark"]]] if match else [name, []]
        elif match and match["mark"] not in groups[key][1]:
            groups[key][1].append(match["mark"])
    names = [head + "/".join(marks) for head, marks in groups.values()]
    return (" / " if " / " in label else "/").join(names)


def _key(name: str) -> str:
    """띄어쓰기와 끝의 구분 번호를 무시한다: '주민 B'와 '주민A'는 같은 배역군."""
    compact = re.sub(r"\s", "", name).casefold()
    return re.sub(r"(?<=.)[0-9a-z]$", "", compact) if re.search(r"[0-9]$|[가-힣][a-z]$", compact) else compact


def cast_keys(characters) -> set[str]:
    return {_key(part) for value in characters for part in _NAME_SPLIT.split(value) if part.strip()}


def _mark_speaker_lines(text: str, cast: set[str]) -> str:
    """셀 안의 줄바꿈 뒤에 배역명이 오면 화자 경계('/')로, 아니면 공백으로 바꾼다."""
    result = ""
    for line in filter(None, (l.strip() for l in text.split("\n"))):
        match = _LABEL.match(line, len(_LEADING_NOTES.match(line)[0]))
        separator = " / " if match and _key(match[1]) in cast else " "
        result = f"{result.removesuffix(' /')}{separator}{line}" if result else line
    return result


def parse(character: str, text: str, cast: set[str]) -> list[Part]:
    """한 셀을 화자별 조각으로 나눈다. D열의 배역명이 C열보다 우선한다."""
    text = _mark_speaker_lines(text.strip(), cast)
    parts: list[Part] = []
    for segment in re.split(r"\s+/\s+", text):
        notes = _LEADING_NOTES.match(segment)[0]
        match = _LABEL.match(segment, len(notes))
        if match and _key(match[1]) in cast:
            parts.append(Part(match[1], segment[match.end():].strip(), notes.strip()))
        elif parts:  # 대사 속 슬래시는 앞 조각에 되돌린다
            parts[-1].text += f" / {segment}"
        else:
            parts.append(Part("", segment))
    if len(parts) == 1 and not parts[0].label:
        parts[0].label = normalize_character(character)
        parts[0].text = text
    for part in parts:
        part.label = compact_label(part.label)
    return parts
