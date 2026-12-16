"""Windows 배포본(풀어서 쓰는 ZIP)을 만든다: python tools/build_windows.py"""
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
NAME = "SubtitleTool"
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))
from collect_licenses import collect as collect_licenses  # noqa: E402
from fetch_ffmpeg import fetch  # noqa: E402
from fetch_model import fetch as fetch_model  # noqa: E402
from subtitle_tool import __version__  # noqa: E402


def build_environment(work: Path) -> dict:
    """Python 3.14의 Tcl/Tk는 압축 파일이라 풀어서 PyInstaller에 알려 준다."""
    environment = os.environ.copy()
    for prefix, variable, entry in (("tcl", "TCL_LIBRARY", "init.tcl"), ("tk", "TK_LIBRARY", "tk.tcl")):
        archives = sorted((Path(sys.base_prefix) / "tcl").glob(f"lib{prefix}9*.zip"))
        if archives:
            output = work / "tcl-tk"
            with ZipFile(archives[-1]) as archive:
                archive.extractall(output)
            library = output / f"{prefix}_library"
            if not (library / entry).is_file():
                raise RuntimeError(f"Tcl/Tk 압축 파일에 {entry}가 없습니다.")
            environment[variable] = str(library)
    return environment


def check(executable: Path) -> None:
    """방금 만든 실행 파일은 백신 검사 때문에 잠깐 막힐 수 있어 몇 번 다시 시도한다."""
    for attempt in range(1, 4):
        code = subprocess.run([str(executable), "--check"], timeout=120).returncode
        if code == 0:
            return
        print(f"실행 점검 실패 (종료 코드 {code}), {attempt}/3")
        time.sleep(15)
    raise SystemExit("실행 점검에 실패했습니다. 백신이 dist 폴더의 실행 파일을 막는지 확인하세요.")


def main() -> None:
    ffmpeg, model = fetch(), fetch_model()
    work, release = ROOT / "build", ROOT / "dist"
    work.mkdir(exist_ok=True)
    icon = ROOT / "subtitle_tool" / "ui" / "icon.ico"
    # 모델과 FFmpeg가 들어가면 커지므로 실행할 때마다 푸는 onefile 대신 폴더 방식을 쓴다.
    subprocess.run([
        sys.executable, "-m", "PyInstaller", "--onedir", "--windowed", "--noupx", "--noconfirm",
        "--name", NAME, "--paths", str(ROOT), "--workpath", str(work), "--specpath", str(work),
        "--distpath", str(release),
        "--icon", str(icon), "--add-data", f"{icon}{os.pathsep}subtitle_tool/ui",
        # 음성 감지 모델(faster_whisper/assets)과 Windows OCR 연결 모듈은 자동으로 잡히지 않는다.
        "--collect-data", "faster_whisper", "--collect-binaries", "ctranslate2", "--collect-all", "winrt",
        str(ROOT / "tools" / "app_entry.py"),
    ], cwd=ROOT, env=build_environment(work), check=True)
    shutil.copytree(ffmpeg, release / NAME / "ffmpeg", ignore=shutil.ignore_patterns("version.txt"))
    shutil.copytree(model, release / NAME / "models" / model.name, ignore=shutil.ignore_patterns(".cache"))
    # 라이선스 고지(THIRD_PARTY_NOTICES.txt)와 전문(licenses/)을 ZIP에 함께 넣는다. 목록이 없으면 빌드를 멈춘다.
    shutil.copyfile(ROOT / "THIRD_PARTY_NOTICES.txt", release / NAME / "THIRD_PARTY_NOTICES.txt")
    if not collect_licenses(release / NAME).is_file():
        raise SystemExit("라이선스 목록을 만들지 못했습니다.")
    check(release / NAME / f"{NAME}.exe")
    shutil.copyfile(ROOT / "설치안내.txt", release / NAME / "설치안내.txt")
    print(shutil.make_archive(str(release / f"{NAME}-{__version__}"), "zip", release, NAME))


if __name__ == "__main__":
    main()
