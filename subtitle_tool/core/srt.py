"""SRT 직렬화와 저장."""
from pathlib import Path

from .cues import ERROR, Cue
from .timecode import srt_time


def to_srt(cues: list[Cue]) -> str:
    broken = [c for c in cues if any(i.level == ERROR for i in c.issues)]
    if broken:
        raise ValueError(f"오류가 있는 자막 {len(broken)}개를 고쳐야 저장할 수 있습니다")
    blocks = []
    for number, cue in enumerate(cues, 1):
        start, end = srt_time(cue.start), srt_time(cue.end)
        if start >= end:
            raise ValueError(f"{number}번 자막의 시간이 밀리초 반올림 후 0이 됩니다")
        blocks.append(f"{number}\n{start} --> {end}\n{cue.text}\n")
    return "\n".join(blocks)


def save_srt(path, cues: list[Cue]) -> None:
    """기존 파일은 덮어쓰지 않는다."""
    content = to_srt(cues)
    with Path(path).open("x", encoding="utf-8", newline="\r\n") as file:
        file.write(content)
