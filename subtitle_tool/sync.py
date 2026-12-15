"""최종 영상의 음성과 대본 시각을 비교한다. 시각은 고치지 않고, 음성에서 찾은 시작 시각만 돌려준다."""
import os
import re
import sys
from bisect import bisect_left

from .draft import speech
from .draft.align import normalize, similarity

WINDOW = 6.0      # 대본 시각 앞뒤로 찾는 범위(초)
MINIMUM = 5       # 이보다 짧은 대사는 비교하지 않는다
THRESHOLD = 0.8   # 이보다 덜 비슷하면 같은 대사로 보지 않는다


def spoken_text(text: str) -> str:
    """지문과 앞의 배역명을 뺀 비교용 글자."""
    text = re.sub(r"\([^()]*\)", " ", text).strip()
    return normalize(re.sub(r"(?:^|(?<=/))\s*[^:/]{1,12}:", " ", text))


def find_voice_starts(rows: list[tuple[int, float, str]], words: list[tuple],
                      window: float = WINDOW) -> dict[int, float]:
    """rows는 (행 번호, 영상 기준 시각, 한글 대사). 음성에서 확실히 찾은 행의 시작 시각을 돌려준다."""
    starts = [w[0] for w in words]
    normal = [normalize(w[2]) for w in words]
    found: dict[int, float] = {}
    for number, seconds, text in rows:
        wanted = spoken_text(text)
        if len(wanted) < MINIMUM:
            continue
        best = None
        first = bisect_left(starts, seconds - window)
        for index in range(first, len(words)):
            if starts[index] > seconds + window:
                break
            joined = ""
            for part in normal[index:index + 40]:
                joined += part
                if len(joined) >= len(wanted) * 0.8:
                    break
            candidate = (similarity(wanted, joined), -abs(starts[index] - seconds), starts[index])
            if best is None or candidate > best:
                best = candidate
        if best and best[0] >= THRESHOLD:
            found[number] = best[2]
    return found


def worker(video, queue) -> None:
    """별도 프로세스에서 음성을 낱말 단위로 인식한다. 취소하면 프로세스를 끝낸다."""
    for name in ("stdout", "stderr"):  # 창 모드 실행 파일에는 콘솔이 없다
        if getattr(sys, name) is None:
            setattr(sys, name, open(os.devnull, "w"))
    try:
        queue.put(("progress", "음성 읽는 중"))
        audio = speech.load_audio(video)
        queue.put(("progress", "음성 인식 준비 중"))
        words = speech.transcribe_words(audio, lambda f: queue.put(("progress", f"음성 인식 중 {f:.0%}")))
        if not words:
            raise RuntimeError("말소리를 찾지 못했습니다. 음성이 있는 영상인지 확인하세요.")
        queue.put(("done", words))
    except Exception as error:
        queue.put(("error", str(error)))
