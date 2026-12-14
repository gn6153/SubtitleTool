"""Windows 설치 파일과 ZIP을 만든다: python tools/build_windows.py (Inno Setup 6 필요)"""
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
from fetch_ffmpeg import fetch  # noqa: E402
from subtitle_tool import __version__  # noqa: E402


def find_iscc() -> str:
    folders = (os.environ.get("LOCALAPPDATA", "") + r"\Programs", os.environ.get("ProgramFiles(x86)", ""),
               os.environ.get("ProgramFiles", ""))
    for folder in folders:
        compiler = Path(folder) / "Inno Setup 6" / "ISCC.exe"
        if compiler.is_file():
            return str(compiler)
    if found := shutil.which("iscc"):
        return found
    raise SystemExit("Inno Setup 6이 필요합니다: winget install JRSoftware.InnoSetup")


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
    compiler = find_iscc()  # 없으면 빌드를 시작하기 전에 알린다
    ffmpeg = fetch()
    work, release = ROOT / "build", ROOT / "dist"
    work.mkdir(exist_ok=True)
    # 모델과 FFmpeg가 들어가면 커지므로 실행할 때마다 푸는 onefile 대신 폴더 방식을 쓴다.
    subprocess.run([
        sys.executable, "-m", "PyInstaller", "--onedir", "--windowed", "--noupx", "--noconfirm",
        "--name", NAME, "--paths", str(ROOT), "--workpath", str(work), "--specpath", str(work),
        "--distpath", str(release), str(ROOT / "tools" / "app_entry.py"),
    ], cwd=ROOT, env=build_environment(work), check=True)
    shutil.copytree(ffmpeg, release / NAME / "ffmpeg", ignore=shutil.ignore_patterns("version.txt"))
    check(release / NAME / f"{NAME}.exe")
    print(shutil.make_archive(str(release / NAME), "zip", release, NAME))
    subprocess.run([compiler, "/Qp", f"/DAppVersion={__version__}", str(ROOT / "tools" / "installer.iss")],
                   check=True)
    print(release / f"{NAME}-{__version__}-setup.exe")


if __name__ == "__main__":
    main()
