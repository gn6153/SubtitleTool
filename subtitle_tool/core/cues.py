"""대본 행을 자막으로 조립하고 검증한다."""
import re
from dataclasses import dataclass, field
from fractions import Fraction

from .script import Row
from .speaker import Part, cast_keys, compact_label, parse
from .split import split_text, wrap
from .timecode import to_seconds

ERROR, WARNING = "오류", "경고"


@dataclass
class Limits:
    line_chars: int
    lines: int = 2
    cps: int = 17
    min_seconds: float = 1.0
    max_seconds: float = 7.0
    solo_chars: int | None = None  # 한 배역만 나오는 자막을 두 줄로 나누는 길이. 비우면 line_chars


# 납품처 기준이 정해지기 전의 임시값
PRESETS = {"ko": Limits(line_chars=16, cps=12), "en": Limits(line_chars=70, cps=17, solo_chars=54)}


@dataclass
class Issue:
    level: str
    message: str


@dataclass
class Cue:
    rows: list[int]
    text: str
    start: Fraction | None = None
    end: Fraction | None = None
    estimated_end: bool = True
    issues: list[Issue] = field(default_factory=list)

    def add(self, level: str, message: str) -> None:
        if all(i.message != message for i in self.issues):
            self.issues.append(Issue(level, message))


def _length(text: str) -> int:
    return len(text.replace("\n", ""))


def _stack(lines: list[str], limits: Limits) -> str:
    """여러 행을 한 자막에 쌓는다. 줄바꿈 때문에 줄 수를 넘기면 행당 한 줄로 둔다."""
    wrapped = "\n".join(wrap(line, limits.line_chars, limits.lines) for line in lines)
    if wrapped.count("\n") < limits.lines:
        return wrapped
    # 한도를 조금 넘는 줄은 그대로 두고, 훨씬 긴 줄이 있으면 그 행만 나눈다.
    return "\n".join(line if len(line) <= min(limits.line_chars * 6 // 5, limits.line_chars + 8)
                     else wrap(line, limits.line_chars, limits.lines) for line in lines)


_SOUND_ONLY = re.compile(r"(\([^()]*\)\s*)+")


def _combine_sounds(parts: list[Part], limits: Limits) -> list[Part]:
    """화자가 셋 이상이면 지문뿐인 소리를 '/'로 한 줄에 모은다. 대사는 화자마다 한 줄을 지킨다."""
    if len(parts) < 3:
        return parts
    result: list[Part] = []
    run: list[Part] = []  # 이어지는 지문 조각

    def flush() -> None:
        groups: list[list[Part]] = []  # 번호만 다른 배역이 같은 소리를 내면 "Male 1/2/3"으로 합친다
        for part in run:
            for group in groups:
                first = group[0]
                pair = compact_label(f"{first.label}/{part.label}")
                if (first.text, first.notes) == (part.text, part.notes) and pair != f"{first.label}/{part.label}":
                    group.append(part)
                    break
            else:
                groups.append([part])
        merged = [Part(compact_label("/".join(p.label for p in g)), g[0].text, g[0].notes) for g in groups]
        lines: list[str] = []
        for part in merged:
            if lines and len(lines[-1]) + 3 + len(part.render()) <= limits.line_chars:
                lines[-1] += f" / {part.render()}"
            else:
                lines.append(part.render())
        result.extend(Part("", line) for line in lines)
        run.clear()

    for part in parts:
        if _SOUND_ONLY.fullmatch(part.text):
            run.append(part)
        else:
            flush()
            result.append(part)
    flush()
    return result


def _pieces(row: Row, cast: set[str], limits: Limits) -> list[str]:
    """한 행을 줄바꿈까지 마친 자막 문구로 나눈다. 화자가 다르면 줄을 바꾼다."""
    parts = parse(row.character, row.text, cast)
    capacity = limits.line_chars * limits.lines
    result: list[str] = []
    # 화자가 혼자면 일찍 나누고, 함께 나오면 줄 수를 아끼려고 한 사람을 한 줄에 길게 둔다
    width = limits.line_chars
    if len(parts) == 1 and limits.solo_chars:
        width = min(width, limits.solo_chars)
    for part in _combine_sounds(parts, limits):
        prefix = len(part.render()) - len(part.text)
        # 지문만 있는 공통 대사는 배역 목록이 길어도 억지로 나누지 않는다.
        if part.text.startswith("(") and part.text.endswith(")"):
            chunks = [part.render()]
        else:
            chunks = []
            for index, text in enumerate(split_text(part.text, max(capacity - prefix, limits.line_chars))):
                label = f"{part.label}: {text}" if part.label else text
                chunks.append(f"{part.notes} {label}".strip() if index == 0 else label)
        for position, chunk in enumerate(chunks):
            wrapped = wrap(chunk, width, limits.lines)
            # 앞 화자의 자막에 줄이 남으면 함께 둔다
            if position == 0 and result and f"{result[-1]}\n{wrapped}".count("\n") < limits.lines:
                result[-1] += f"\n{wrapped}"
            else:
                result.append(wrapped)
    return result


def build_cues(rows: list[Row], limits: Limits, fps: str = "24", offset=0,
               video_end=None) -> list[Cue]:
    cast = cast_keys(r.character for r in rows)
    offset = Fraction(str(offset))
    video_end = None if video_end is None else Fraction(str(video_end))

    untimed: list[Cue] = []
    groups: dict[Fraction, list[tuple[Row, Fraction | None]]] = {}
    for row in rows:
        try:
            if row.time is None or str(row.time).strip() == "":
                raise ValueError("시각이 없습니다")
            start = to_seconds(row.time, fps) + offset
            end = None if row.end in (None, "") else to_seconds(row.end, fps) + offset
        except ValueError as error:
            cue = Cue([row.number], " / ".join(p.render() for p in parse(row.character, row.text, cast)))
            cue.add(ERROR, str(error))
            untimed.append(cue)
            continue
        groups.setdefault(start, []).append((row, end))

    starts = sorted(groups)
    cues: list[Cue] = []
    for index, start in enumerate(starts):
        members = groups[start]
        boundary = starts[index + 1] if index + 1 < len(starts) else video_end
        if len(members) == 1:
            texts = _pieces(members[0][0], cast, limits)
        else:  # 같은 시각의 행은 원래 순서대로 한 자막에 줄을 나눠 표시한다
            texts = [None]
        numbers = [row.number for row, _ in members]
        parts = [p for row, _ in members for p in parse(row.character, row.text, cast)]
        if texts == [None]:
            texts = [_stack([p.render() for p in _combine_sounds(parts, limits)], limits)]

        total = sum(_length(t) for t in texts)
        explicit = max((end for _, end in members if end is not None), default=None)
        if explicit is None:
            wanted = max(Fraction(total, limits.cps), Fraction(str(limits.min_seconds)) * len(texts))
            wanted = min(wanted, Fraction(str(limits.max_seconds)) * len(texts))
            end = start + wanted
            if boundary is not None and boundary > start:
                end = min(end, boundary)
        else:
            end = explicit

        cursor = start
        for position, text in enumerate(texts):
            stop = end if position == len(texts) - 1 else cursor + (end - start) * _length(text) / total
            cue = Cue(numbers, text, cursor, stop, estimated_end=explicit is None)
            if len(texts) > 1:
                cue.add(WARNING, "분할 시각 추정")
            cues.append(cue)
            cursor = stop

    validate(cues, limits, video_end)
    return cues + untimed


def validate(cues: list[Cue], limits: Limits, video_end=None) -> None:
    previous = None
    for cue in cues:
        if not cue.text.strip():
            cue.add(ERROR, "본문 없음")
        if cue.start < 0:
            cue.add(ERROR, "시작이 0보다 앞")
        if cue.end <= cue.start:
            cue.add(ERROR, "종료가 시작보다 빠름")
        if video_end is not None and cue.end > video_end:
            cue.add(ERROR, "영상 길이 초과")
        if previous is not None and cue.start < previous.end:
            cue.add(ERROR, "앞 자막과 겹침")
        previous = cue

        duration = cue.end - cue.start
        if duration > 0:
            if _length(cue.text) / duration > limits.cps:
                cue.add(WARNING, "읽기 속도 초과")
            if duration < Fraction(str(limits.min_seconds)):
                cue.add(WARNING, "노출 시간 짧음")
        lines = cue.text.split("\n")
        if len(lines) > limits.lines or any(len(line) > limits.line_chars for line in lines):
            cue.add(WARNING, "길이 초과")
        if ":" not in cue.text:
            cue.add(WARNING, "배역 확인")
