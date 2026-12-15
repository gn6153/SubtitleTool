"""가녹음 전사. 미리 받아 둔 로컬 모델만 쓰고 네트워크에 접속하지 않는다."""
import os
import re
import sys
from dataclasses import dataclass
from pathlib import Path

os.environ.setdefault("HF_HUB_OFFLINE", "1")
os.environ.setdefault("HF_HUB_DISABLE_TELEMETRY", "1")

MODEL = "small"
# 음성이 없거나 음악만 있을 때 Whisper가 지어내는 문구
_HALLUCINATIONS = re.compile(r"시청해\s*주셔서|구독|좋아요와|다음 영상에서|MBC 뉴스|한글자막")


@dataclass
class Utterance:
    start: float
    end: float
    text: str
    probability: float = 1.0


def model_folder() -> Path:
    base = Path(sys.executable).parent if getattr(sys, "frozen", False) else Path(__file__).resolve().parents[2]
    folder = base / "models" / MODEL
    if not (folder / "model.bin").is_file():
        raise RuntimeError(f"음성 인식 모델이 없습니다: {folder}")
    return folder


def clean(text: str) -> str:
    """울음소리 등에 섞이는 다른 언어 문자와 끝없는 반복을 정리한다."""
    text = re.sub(r"[^\x20-\x7e가-힣ㄱ-ㅣ…‘’“”]", "", text)
    return " ".join(re.sub(r"(.)\1{5,}", r"\1\1\1", text).split())


def utterances(words: list[tuple], gap: float = 0.5, limit: int = 45) -> list[Utterance]:
    """(시작, 끝, 낱말, 확률) 목록을 발화 단위로 묶는다."""
    groups: list[list[tuple]] = []
    for word in words:
        previous = groups[-1][-1] if groups else None
        if previous is not None:
            pause = word[0] - previous[1]
            sentence_end = re.search(r"(?<!\.)[.!?]$|[…~]$", previous[2].strip())
            length = sum(len(w[2]) for w in groups[-1])
            if pause <= gap and not (sentence_end and pause > 0.02) and length < limit:
                groups[-1].append(word)
                continue
        groups.append([word])
    found = [(g, clean("".join(w[2] for w in g))) for g in groups]
    result: list[Utterance] = []
    for group, text in found:
        if not text:
            continue
        new = Utterance(group[0][0], group[-1][1], text, sum(w[3] for w in group) / len(group))
        last = result[-1] if result else None
        # 연달아 외치는 같은 말은 한 행으로 둔다
        if last and last.text.split()[-1] == new.text and new.start - last.end <= 1.0 and len(last.text) < limit:
            last.text, last.end = f"{last.text} {new.text}", new.end
        else:
            result.append(new)
    return result


def load_audio(video):
    from faster_whisper.audio import decode_audio

    return decode_audio(str(video), sampling_rate=16000)


def transcribe_words(audio, progress=lambda fraction: None) -> list[tuple]:
    """(시작, 끝, 낱말, 확률) 목록."""
    import ctranslate2
    from faster_whisper import WhisperModel

    ctranslate2.set_random_seed(0)  # 알아듣기 어려운 구간의 재시도가 실행할 때마다 달라지지 않게 한다
    threads = max(2, min(8, (os.cpu_count() or 4) // 2))
    model = WhisperModel(str(model_folder()), device="cpu", compute_type="int8", cpu_threads=threads,
                         local_files_only=True)
    segments, info = model.transcribe(audio, language="ko", word_timestamps=True, vad_filter=False,
                                      condition_on_previous_text=False, beam_size=5)
    words = []
    for segment in segments:
        progress(min(1.0, segment.end / info.duration))
        if (segment.no_speech_prob > 0.6 and segment.avg_logprob < -1) or _HALLUCINATIONS.search(segment.text):
            continue
        words.extend((w.start, w.end, w.word, w.probability) for w in (segment.words or []))
    return words


def transcribe(audio, progress=lambda fraction: None) -> list[Utterance]:
    return utterances(transcribe_words(audio, progress))


def unheard_sounds(audio, spoken: list[Utterance], minimum: float = 0.6) -> list[tuple[float, float]]:
    """사람 소리로 보이지만 전사되지 않은 구간. 지문을 지어내지 않고 검수할 위치만 알려 준다."""
    from faster_whisper.vad import VadOptions, get_speech_timestamps

    found = []
    for region in get_speech_timestamps(audio, VadOptions(min_silence_duration_ms=300, speech_pad_ms=0)):
        start, end = region["start"] / 16000, region["end"] / 16000
        covered = sum(max(0.0, min(end, u.end + 0.2) - max(start, u.start - 0.2)) for u in spoken)
        if end - start >= minimum and covered < (end - start) * 0.2:
            found.append((start, end))
    return found
