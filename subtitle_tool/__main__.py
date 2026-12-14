import subprocess
import sys
from pathlib import Path

from subtitle_tool import media
from subtitle_tool.ui.app import create, main


def check_bundled_ffmpeg() -> None:
    """배포본에 넣은 FFmpeg가 실제로 실행되는지 확인한다. 이 PC에 설치된 것은 인정하지 않는다."""
    folder = Path(sys.executable).parent / "ffmpeg"
    for name in ("ffprobe", "ffplay"):
        tool = media.find_tool(name)
        if not tool or Path(tool).parent != folder:
            sys.exit(2)
        try:
            subprocess.run([tool, "-version"], check=True, capture_output=True, timeout=30,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        except (OSError, subprocess.SubprocessError):
            sys.exit(3)  # 창 없는 배포본에서 오류 창을 띄우지 않고 종료 코드로 알린다


def check_analysis() -> None:
    """넣은 음성 인식 모델과 음성 감지, OCR 연결이 배포본에서도 동작하는지 확인한다."""
    import numpy as np

    from subtitle_tool.draft import speech
    from subtitle_tool.draft.cuts import Reader

    try:
        silence = np.zeros(16000, dtype=np.float32)
        speech.unheard_sounds(silence, speech.transcribe(silence))
        try:
            Reader().text(np.full((100, 300), 255, dtype=np.uint8))
        except RuntimeError:
            pass  # OCR 언어 팩이 없는 PC에서는 컷 번호만 비운다
    except Exception:
        sys.exit(4)


def run() -> None:
    if "--check" in sys.argv:  # 배포본이 화면까지 뜨는지 확인한다
        if getattr(sys, "frozen", False):
            check_bundled_ffmpeg()
            check_analysis()
        app = create()
        app.root.update()
        app.root.destroy()
        return
    main()


if __name__ == "__main__":
    run()
