"""ffprobe로 영상 정보를 읽고 ffplay로 구간 소리를 듣는다."""
import json
import shutil
import subprocess
import sys
from dataclasses import dataclass
from fractions import Fraction
from pathlib import Path

_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
BLOCKED = "FFmpeg를 실행하지 못했습니다. 백신이 검사 중이거나 막았을 수 있으니 잠시 뒤 다시 시도하세요."


def find_tool(name: str) -> str | None:
    """실행 파일 옆의 ffmpeg 폴더, PATH, winget 설치 위치 순으로 찾는다."""
    bundled = Path(sys.executable).parent / "ffmpeg" / f"{name}.exe"
    if bundled.is_file():
        return str(bundled)
    if found := shutil.which(name):
        return found
    # 방금 설치해 PATH가 아직 갱신되지 않은 경우
    packages = Path.home() / "AppData/Local/Microsoft/WinGet/Packages"
    installed = sorted(packages.glob(f"Gyan.FFmpeg*/*/bin/{name}.exe"))
    return str(installed[-1]) if installed else None


@dataclass
class Video:
    duration: float
    fps: float | None
    has_audio: bool

    def describe(self) -> str:
        minutes, seconds = divmod(round(self.duration), 60)
        fps = f"{self.fps:g}fps · " if self.fps else ""
        return f"{fps}{minutes}:{seconds:02} · {'음성 있음' if self.has_audio else '음성 없음'}"


def probe(path) -> Video:
    tool = find_tool("ffprobe")
    if not tool:
        raise RuntimeError("FFmpeg가 없어 영상 정보를 읽을 수 없습니다")
    try:
        done = subprocess.run(
            [tool, "-v", "error", "-show_entries", "format=duration:stream=codec_type,avg_frame_rate",
             "-of", "json", str(path)],
            capture_output=True, encoding="utf-8", creationflags=_NO_WINDOW, timeout=60)
    except OSError as error:
        raise RuntimeError(BLOCKED) from error
    if done.returncode:
        raise RuntimeError("영상 파일을 읽을 수 없습니다")
    data = json.loads(done.stdout)
    streams = data.get("streams", [])
    rate = next((s["avg_frame_rate"] for s in streams if s["codec_type"] == "video"), "0/0")
    fps = None if rate.endswith("/0") else round(float(Fraction(rate)), 3)
    return Video(float(data["format"]["duration"]), fps, any(s["codec_type"] == "audio" for s in streams))


def play(path, start: float, length: float) -> subprocess.Popen:
    tool = find_tool("ffplay")
    if not tool:
        raise RuntimeError("FFmpeg(ffplay)가 없어 소리를 들을 수 없습니다")
    try:
        return subprocess.Popen(
            [tool, "-nodisp", "-autoexit", "-loglevel", "quiet", "-ss", f"{start:.3f}", "-t", f"{length:.3f}",
             str(path)], creationflags=_NO_WINDOW)
    except OSError as error:
        raise RuntimeError(BLOCKED) from error
