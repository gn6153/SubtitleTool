"""화면의 컷 번호를 Windows 내장 OCR로 읽는다.

좌상단 번호를 읽고, 없으면 상단 가운데 파일명(에피소드 3자리 + 컷 4자리 + 단계명, 단계명은 무엇이든)에서 읽는다. 둘이 다르면 파일명을 쓰고 표시한다.
다른 위치의 숫자(프레임 카운터 등)는 읽지 않고, 읽지 못하면 비워 둔다.
"""
import re

import av
import numpy as np

_TOP_LEFT = re.compile(r"^\s*(\d{4})(\s*[A-Za-z]{2,5})?\s*$")
_FILENAME = re.compile(r"(?<!\d)\d{3}[ _]+(\d{4})(?!\d)")


class Frames:
    """영상에서 필요한 시각의 프레임만 읽는다."""

    def __init__(self, path):
        self.container = av.open(str(path))
        self.stream = self.container.streams.video[0]
        self.stream.thread_type = "AUTO"

    def at(self, seconds: float):
        self.container.seek(max(0, int(seconds / self.stream.time_base)), stream=self.stream)
        frame = None
        for frame in self.container.decode(self.stream):
            if frame.time is None or frame.time >= seconds - 0.001:
                break
        return frame

    def close(self) -> None:
        self.container.close()


class Reader:
    def __init__(self):
        from winrt.windows.media.ocr import OcrEngine

        self.engine = OcrEngine.try_create_from_user_profile_languages()
        if self.engine is None:
            raise RuntimeError("Windows OCR 언어 팩이 없어 컷 번호를 읽을 수 없습니다")

    def text(self, gray: np.ndarray) -> str:
        from winrt.windows.graphics.imaging import BitmapPixelFormat, SoftwareBitmap
        from winrt.windows.storage.streams import DataWriter

        gray = np.ascontiguousarray(gray)
        height, width = gray.shape
        writer = DataWriter()
        writer.write_bytes(np.dstack([gray, gray, gray, np.full_like(gray, 255)]).tobytes())
        bitmap = SoftwareBitmap.create_copy_from_buffer(
            writer.detach_buffer(), BitmapPixelFormat.BGRA8, width, height)
        return self.engine.recognize_async(bitmap).get().text

    def cut(self, frame) -> tuple[str, str]:
        """(컷 번호, 검수 사유)."""
        gray = frame.to_ndarray(format="gray")
        height, width = gray.shape
        corner = _TOP_LEFT.match(self.text(gray[int(height * .10):int(height * .22),
                                                int(width * .03):int(width * .22)]))
        name = _FILENAME.search(self.text(gray[0:int(height * .07), int(width * .3):int(width * .7)]))
        return choose(corner, name)


def choose(corner, name) -> tuple[str, str]:
    top = corner[1] if corner else ""
    suffix = (corner[2] or "").strip() if corner else ""
    header = name[1] if name else ""
    if top and header and top != header:
        return header, "컷 번호 확인"
    number = top or header
    return (f"{number} {suffix}".strip() if number else ""), ""


def cut_samples(frames: Frames, reader: Reader, start: float, end: float, step: float = 0.5):
    """구간을 일정 간격으로 훑어 (시각, 컷 번호) 목록과 사유를 돌려준다. 못 읽은 곳은 건너뛴다."""
    times = [start + 0.04]
    while times[-1] + step < end:
        times.append(times[-1] + step)
    if end - 0.08 > times[-1]:
        times.append(end - 0.08)
    samples: list[tuple[float, str]] = []
    reasons = set()
    for time in times:
        frame = frames.at(time)
        if frame is None:
            continue
        cut, reason = reader.cut(frame)
        if reason:
            reasons.add(reason)
        if cut:
            samples.append((time, cut))
    return samples, ", ".join(sorted(reasons))


def cut_runs(samples):
    """표본을 컷 번호가 바뀌는 곳에서 끊어 [(컷, 처음 본 시각, 마지막으로 본 시각)]으로 묶는다."""
    runs: list[list] = []
    for time, cut in samples:
        if runs and runs[-1][0] == cut:
            runs[-1][2] = time
        elif any(run[0] == cut for run in runs):
            continue  # 이미 지나간 컷이 다시 읽히면 읽기 오류로 본다
        else:
            runs.append([cut, time, time])
    return [tuple(run) for run in runs]


def cuts_between(frames: Frames, reader: Reader, start: float, end: float, step: float = 0.5):
    """발화가 걸친 컷 번호를 순서대로 모은다."""
    samples, reasons = cut_samples(frames, reader, start, end, step)
    return " / ".join(run[0] for run in cut_runs(samples)), reasons
