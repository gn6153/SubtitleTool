"""타임코드 문자열·엑셀 시간값을 초(Fraction)로 바꾼다."""
import datetime as dt
import re
from fractions import Fraction

FRAME_RATES = {
    "23.976": Fraction(24000, 1001),
    "24": Fraction(24),
    "25": Fraction(25),
    "29.97": Fraction(30000, 1001),
    "29.97DF": Fraction(30000, 1001),
    "30": Fraction(30),
}

_FRAMES = re.compile(r"(\d{1,2}):([0-5]\d):([0-5]\d)([:;])(\d{2})")
_MILLIS = re.compile(r"(\d{1,2}):([0-5]\d):([0-5]\d)[,.](\d{1,3})")


def to_seconds(value, fps: str = "24") -> Fraction:
    if isinstance(value, dt.timedelta):
        return Fraction(round(value.total_seconds() * 1000), 1000)
    if isinstance(value, dt.datetime):
        value = value.time()
    if isinstance(value, dt.time):
        whole = value.hour * 3600 + value.minute * 60 + value.second
        return whole + Fraction(value.microsecond, 1_000_000)
    if isinstance(value, float) and 0 <= value < 1:  # 엑셀의 하루 비율
        return Fraction(round(value * 86_400_000), 1000)

    text = str(value).strip()
    if m := _MILLIS.fullmatch(text):
        h, mi, s = (int(x) for x in m.groups()[:3])
        return h * 3600 + mi * 60 + s + Fraction(int(m[4].ljust(3, "0")), 1000)
    if m := _FRAMES.fullmatch(text):
        h, mi, s, frame = int(m[1]), int(m[2]), int(m[3]), int(m[5])
        rate = FRAME_RATES[fps]
        nominal = round(rate)
        if frame >= nominal:
            raise ValueError(f"{fps}fps에는 {frame}번 프레임이 없습니다: {text}")
        count = (h * 3600 + mi * 60 + s) * nominal + frame
        if fps == "29.97DF":
            minutes = h * 60 + mi
            if s == 0 and frame < 2 and minutes % 10:
                raise ValueError(f"드롭 프레임에 없는 타임코드입니다: {text}")
            count -= 2 * (minutes - minutes // 10)
        return count / rate
    raise ValueError(f"알 수 없는 타임코드 형식입니다: {value!r}")


def srt_time(seconds) -> str:
    total = round(Fraction(seconds) * 1000)
    hours, rest = divmod(total, 3_600_000)
    minutes, rest = divmod(rest, 60_000)
    secs, millis = divmod(rest, 1000)
    return f"{hours:02}:{minutes:02}:{secs:02},{millis:03}"
