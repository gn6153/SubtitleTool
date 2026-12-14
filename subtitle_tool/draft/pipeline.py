"""입력 확인 → 시나리오 추출 → 전사 → 대조 → 컷 번호 순서로 1차 대본을 만든다."""
import os
import re
import sys
from dataclasses import dataclass, field

from ..core.document import format_like
from ..core.timecode import FRAME_RATES
from . import speech
from .align import CLOSE, align
from .cuts import Frames, Reader, cuts_between
from .document import DraftRow, Source
from .scenario import Scenario, read_scenario


@dataclass
class Draft:
    season: str = ""
    episode: str = ""
    title: str = ""
    fps: str = "24"
    rows: list[DraftRow] = field(default_factory=list)
    unused: list[Source] = field(default_factory=list)  # 시나리오에만 있는 대사
    notice: str = ""


def frame_rate_name(rate: float | None) -> str:
    if not rate:
        return "24"
    plain = [name for name in FRAME_RATES if not name.endswith("DF")]
    return min(plain, key=lambda name: abs(float(FRAME_RATES[name]) - rate))


def assemble(scenario: Scenario, spoken, sounds, fps: str) -> Draft:
    """발화와 소리 구간을 시간순 행으로 만든다. 캐릭터 칸은 비운다."""
    lines = [line for line in scenario.lines if line.spoken]
    links = align([u.text for u in spoken], [line.spoken for line in lines])

    def source(line):
        return Source(line.paragraph, line.speaker, line.text, line.scene)

    items = []
    for utterance, (indexes, ratio) in zip(spoken, links):
        text = utterance.text
        if not indexes and utterance.probability < 0.5 and not re.search("[가-힣]", text):
            sounds = [*sounds, (utterance.start, utterance.end)]  # 알아들을 수 없는 소리
            continue
        reasons = []
        if not indexes:
            reasons.append("영상에만 있음")
        elif ratio < CLOSE:
            reasons.append("문구 다름")
        if utterance.probability < 0.45:
            reasons.append("불확실한 발성")
        items.append((utterance.start, utterance.end, text, reasons,
                      [source(lines[i]) for i in indexes]))
    items += [(start, end, "", ["소리만 있음"], []) for start, end in sounds]
    items.sort(key=lambda item: item[0])

    draft = Draft(scenario.season, scenario.episode, scenario.title, fps)
    for number, (start, end, text, reasons, sources) in enumerate(items, 1):
        draft.rows.append(DraftRow(
            number, format_like(start, "00:00:00:00", fps), "", text, start_seconds=start, end_seconds=end,
            reason=", ".join(reasons), sources=sources, scene=sources[0].scene if sources else ""))
    used = {i for indexes, _ in links for i in indexes}
    draft.unused = [source(line) for i, line in enumerate(lines) if i not in used]
    return draft


def run(video, scenario_path, progress=lambda message: None) -> Draft:
    from .. import media

    progress("입력 확인 중")
    info = media.probe(video)
    if not info.has_audio:
        raise RuntimeError("음성이 없는 영상입니다. 음성이 포함된 영상을 선택하세요.")
    scenario = read_scenario(scenario_path)
    if not scenario.lines:
        raise RuntimeError("시나리오에서 대사를 찾지 못했습니다. 탭으로 구분된 대사 형식인지 확인하세요.")

    progress("음성 읽는 중")
    audio = speech.load_audio(video)
    progress("음성 인식 준비 중")
    spoken = speech.transcribe(audio, lambda f: progress(f"음성 인식 중 {f:.0%}"))
    if not spoken:
        raise RuntimeError("말소리를 찾지 못했습니다. 시나리오만으로 시각을 만들지 않습니다.")
    progress("시나리오와 대조 중")
    draft = assemble(scenario, spoken, speech.unheard_sounds(audio, spoken), frame_rate_name(info.fps))

    try:
        reader, frames = Reader(), Frames(video)
    except Exception as error:  # OCR이 없어도 컷 번호만 비우고 진행한다
        draft.notice = f"컷 번호를 읽지 못했습니다: {error}"
        return draft
    try:
        for index, row in enumerate(draft.rows):
            if index % 10 == 0:
                progress(f"컷 번호 읽는 중 {index / len(draft.rows):.0%}")
            row.cut, reason = cuts_between(frames, reader, row.start_seconds, row.end_seconds)
            if reason:
                row.reason = ", ".join(filter(None, (row.reason, reason)))
    finally:
        frames.close()
    return draft


def worker(video, scenario_path, queue) -> None:
    """별도 프로세스에서 실행한다. 취소하면 프로세스를 끝낸다."""
    for name in ("stdout", "stderr"):  # 창 모드 실행 파일에는 콘솔이 없어 진행 표시 출력이 실패한다
        if getattr(sys, name) is None:
            setattr(sys, name, open(os.devnull, "w"))
    try:
        queue.put(("done", run(video, scenario_path, lambda message: queue.put(("progress", message)))))
    except Exception as error:
        queue.put(("error", str(error)))
