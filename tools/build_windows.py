"""Windows 설치 파일과 ZIP을 만든다: python tools/build_windows.py (Inno Setup 6 필요)"""
import os
import shutil
import subprocess
import sys
from pathlib import Path
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
NAME = "SubtitleTool"
sys.path.insert(0, str(ROOT))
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


def main() -> None:
    compiler = find_iscc()  # 없으면 빌드를 시작하기 전에 알린다
    work, release = ROOT / "build", ROOT / "dist"
    work.mkdir(exist_ok=True)
    # 모델과 FFmpeg가 들어가면 커지므로 실행할 때마다 푸는 onefile 대신 폴더 방식을 쓴다.
    subprocess.run([
        sys.executable, "-m", "PyInstaller", "--onedir", "--windowed", "--noupx", "--noconfirm",
        "--name", NAME, "--paths", str(ROOT), "--workpath", str(work), "--specpath", str(work),
        "--distpath", str(release), str(ROOT / "tools" / "app_entry.py"),
    ], cwd=ROOT, env=build_environment(work), check=True)
    subprocess.run([str(release / NAME / f"{NAME}.exe"), "--check"], check=True, timeout=60)
    print(shutil.make_archive(str(release / NAME), "zip", release, NAME))
    subprocess.run([compiler, "/Qp", f"/DAppVersion={__version__}", str(ROOT / "tools" / "installer.iss")],
                   check=True)
    print(release / f"{NAME}-{__version__}-setup.exe")


if __name__ == "__main__":
    main()
