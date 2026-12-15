"""입력 확인 → 시나리오 추출 → 전사 → 대조 → 컷 번호 순서로 1차 대본을 만든다."""
import os
import re
import sys
from dataclasses import dataclass, field, replace

from ..core.document import format_like
from ..core.timecode import FRAME_RATES
from . import speech
from .align import CLOSE, align, normalize, similarity
from .cuts import Frames, Reader, cut_runs, cut_samples
from .document import DraftRow, Source
from .scenario import Scenario, read_scenario


@dataclass
class Draft:
    season: str = ""
    episode: str = ""
    title: str = ""
    fps: str = "24"
    rows: list[DraftRow] = field(default_factory=list)
    notice: str = ""


def frame_rate_name(rate: float | None) -> str:
    if not rate:
        return "24"
    plain = [name for name in FRAME_RATES if not name.endswith("DF")]
    return min(plain, key=lambda name: abs(float(FRAME_RATES[name]) - rate))


MERGE_GAP = 5.0  # 한 대사의 조각으로 볼 수 있는 발화 사이 간격(초)


# "(V.O)", "(OFF)"와 이름 뒤에 붙여 쓴 "VO"는 배역 이름이 아니다
_DIRECTION = re.compile(r"\s*\([^()]*\)|(?<=[가-힣])\s*(?:V\.?O\.?|OFF)$", re.I)


def character_of(speaker: str) -> str:
    """시나리오의 배역 표기에서 캐릭터 이름만 남긴다. 누구인지 알 수 없는 표기는 비운다."""
    name = _DIRECTION.sub("", speaker).strip().replace(",", "/")
    return "" if re.fullmatch(r"(?i)V\.?O\.?|OFF|O\.?S\.?|E|NA", name) else name


def _times(spoken, links, count):
    """시나리오 대사별 (시작, 끝, 들린 말, 시각 추정 여부, 비슷한 정도)와 남는 발화."""
    found: dict[int, list[int]] = {}
    for u, (indexes, _) in enumerate(links):
        for line in indexes:
            found.setdefault(line, []).append(u)
    timed, used = {}, set()
    for line, members in found.items():
        groups = [[members[0]]]
        for u in members[1:]:
            if spoken[u].start - spoken[groups[-1][-1]].end > MERGE_GAP:
                groups.append([])
            groups[-1].append(u)
        best = max(groups, key=lambda g: sum(len(spoken[u].text) for u in g))
        used.update(best)
        timed[line] = best
    return timed, [u for u in range(len(spoken)) if u not in used]


def _join_broken(added: list, starts: list[float]) -> list:
    """길이 제한 때문에 문장 중간에서 끊긴, 시나리오에 없는 말을 다시 잇는다.

    문장이 끝났거나, 잠깐이라도 쉬었거나, 그 사이에 시나리오 대사가 있으면 잇지 않는다.
    """
    result: list = []
    for item in added:
        start, end, text, reason = item
        last = result[-1] if result else None
        if (last and reason == last[3] == "시나리오에 없음" and start - last[1] <= 0.6
                and not re.search(r"[.!?…~]$", last[2]) and len(last[2]) + len(text) <= 120
                and not any(last[0] < other < start for other in starts)):
            result[-1] = (last[0], end, f"{last[2]} {text}", reason)
        else:
            result.append(item)
    return result


def assemble(scenario: Scenario, spoken, sounds, fps: str) -> Draft:
    """시나리오 대사를 본문으로 두고 음성에서 시각을 붙인다. 시나리오에 없는 말은 시각 자리에 넣는다.

    찾지 못한 대사의 타임코드는 비운다. 캐릭터는 시나리오 대사에만 채운다.
    """
    lines = [line for line in scenario.lines if normalize(line.spoken)]
    links = align([u.text for u in spoken], [line.spoken for line in lines])
    timed, extra = _times(spoken, links, len(lines))

    # 한 발화에 여러 대사가 들어 있으면 글자 수 비율로 시각을 나눈다
    shares: dict[int, list[int]] = {}
    for line, members in timed.items():
        if len(members) == 1:
            shares.setdefault(members[0], []).append(line)

    rows, position = [], 0.0  # position: 시각 없는 행의 듣기·정지 화면 위치
    for index, line in enumerate(lines):
        source = Source(line.paragraph, line.speaker, line.text, line.scene)
        row = DraftRow(0, "", character_of(line.speaker), line.spoken, sources=[source], scene=line.scene)
        members = timed.get(index)
        if not members:
            row.reason = "영상에서 못 찾음"
            row.start_seconds, row.end_seconds = position, position + 1.5
        else:
            start, end = spoken[members[0]].start, spoken[members[-1]].end
            reasons = []
            shared = False  # 한 덩어리 발화를 여러 대사가 나눠 가진 경우: 글자 수로 시각을 나누고 따로 표시하지 않는다
            siblings = sorted(shares.get(members[0], [])) if len(members) == 1 else []
            if len(siblings) > 1:
                total = sum(len(lines[i].spoken) for i in siblings)
                before = sum(len(lines[i].spoken) for i in siblings if i < index)
                length = end - start
                start, end = start + length * before / total, start + length * (before + len(line.spoken)) / total
                shared = True
            row.heard = " ".join(spoken[u].text for u in members)
            if not shared and not reasons and similarity(normalize(row.heard), normalize(line.spoken)) < CLOSE:
                reasons.append("음성과 다름")
            row.time = format_like(start, "00:00:00:00", fps)
            row.start_seconds, row.end_seconds, row.reason = start, end, ", ".join(reasons)
            position = end
        rows.append(row)

    added = []
    for u in extra:
        utterance = spoken[u]
        jamo = len(re.findall("[ㄱ-ㅣ]", utterance.text))
        if jamo > len(utterance.text) * 0.3 or (
                utterance.probability < 0.5 and not re.search("[가-힣]", utterance.text)):
            sounds = [*sounds, (utterance.start, utterance.end)]  # 알아들을 수 없는 소리
            continue
        added.append((utterance.start, utterance.end, utterance.text, "시나리오에 없음"))
    added = _join_broken(added, [row.start_seconds for row in rows if row.time])
    added += [(start, end, "", "소리만 있음") for start, end in sounds]

    # 시나리오 순서를 따르되 시각이 있는 행은 시간순. 시각 없는 행은 앞 대사 뒤에 붙인다.
    keyed, last = [], -1.0
    for order, row in enumerate(rows):
        if row.time:
            last = row.start_seconds
        keyed.append(((last, order), row))
    for start, end, text, reason in added:
        row = DraftRow(0, format_like(start, "00:00:00:00", fps), "", text, start_seconds=start,
                       end_seconds=end, reason=reason, heard=text)
        keyed.append(((start, len(rows)), row))
    draft = Draft(scenario.season, scenario.episode, scenario.title, fps)
    scene = ""
    for number, (_, row) in enumerate(sorted(keyed, key=lambda item: item[0]), 1):
        row.number = number
        scene = row.scene = row.scene or scene
        draft.rows.append(row)
    return draft


def _cut_text(text: str, fractions: list[float]) -> list[str] | None:
    """글자 수 비율로 나누되 가까운 띄어쓰기에 맞춘다. 나눌 수 없으면 None."""
    if not text or len(text) < len(fractions) + 1:
        return None
    marks, last = [], 0
    for fraction in fractions:
        want = round(len(text) * fraction)
        spaces = [i + 1 for i, c in enumerate(text) if c == " " and last < i + 1 < len(text)]
        at = min(spaces, key=lambda i: abs(i - want)) if spaces else want
        at = min(max(at, last + 1), len(text) - 1)
        if at <= last:
            return None
        marks.append(at)
        last = at
    parts = [text[a:b].strip() for a, b in zip([0, *marks], [*marks, len(text)])]
    return parts if all(parts) else None


def split_by_cuts(row: DraftRow, runs, fps: str) -> list[DraftRow]:
    """한 행이 여러 컷에 걸치면 컷마다 행을 나눈다. 말이 한 호흡으로 이어져 나눌 수 없으면 한 행에 "A / B"로 둔다."""
    if len(runs) < 2:
        row.cut = runs[0][0] if runs else ""
        return [row]
    length = row.end_seconds - row.start_seconds
    edges = [(runs[i][2] + runs[i + 1][1]) / 2 for i in range(len(runs) - 1)]  # 컷이 바뀐 시각
    fractions = [(edge - row.start_seconds) / length for edge in edges] if length > 0 else []
    parts = _cut_text(row.text, fractions) if fractions else None
    if not parts:
        row.cut = " / ".join(run[0] for run in runs)
        return [row]
    heard = _cut_text(row.heard, fractions) or [row.heard] + [""] * len(edges)
    bounds = [row.start_seconds, *edges, row.end_seconds]
    rows = []
    for index, (run, text) in enumerate(zip(runs, parts)):
        start, end = bounds[index], bounds[index + 1]
        piece = replace(row, text=text, cut=run[0], start_seconds=start, end_seconds=end,
                        sources=list(row.sources), heard=heard[index])
        piece.time = format_like(start, "00:00:00:00", fps) if row.time else ""
        rows.append(piece)
    return rows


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
        rows = []
        for index, row in enumerate(draft.rows):
            if index % 10 == 0:
                progress(f"컷 번호 읽는 중 {index / len(draft.rows):.0%}")
            if not row.time:
                rows.append(row)
                continue
            samples, reason = cut_samples(frames, reader, row.start_seconds, row.end_seconds)
            if reason:
                row.reason = ", ".join(filter(None, (row.reason, reason)))
            rows += split_by_cuts(row, cut_runs(samples), draft.fps)
        for number, row in enumerate(rows, 1):
            row.number = number
        draft.rows = rows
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
