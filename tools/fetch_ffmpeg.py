"""배포본에 넣을 FFmpeg(LGPL 공유 빌드)를 vendor/ffmpeg에 받는다. 저장소에는 올리지 않는다."""
import hashlib
import shutil
import urllib.request
from pathlib import Path
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
TARGET = ROOT / "vendor" / "ffmpeg"
# 버전을 바꿀 때는 주소와 해시(배포처의 checksums.sha256)를 함께 바꾼다.
RELEASE = "https://github.com/BtbN/FFmpeg-Builds/releases/download/autobuild-2026-11-30-12-45/"
ARCHIVE = "ffmpeg-n8.1.3-1018-g945159fc5b-win64-lgpl-shared-8.1.zip"
SHA256 = "ee25bbe9f737686b2184ff119cada3f3db3371e73d9a5839c63feaee84537d4e"

NOTICE = f"""이 폴더의 FFmpeg는 LGPL 라이선스(LICENSE.txt)로 배포되는 별도 프로그램입니다.
SubtitleTool은 ffprobe.exe와 ffplay.exe를 실행해 사용하며, 파일을 다른 빌드로 바꿔 넣을 수 있습니다.

빌드: {RELEASE}{ARCHIVE}
빌드 스크립트: https://github.com/BtbN/FFmpeg-Builds
FFmpeg 소스: https://ffmpeg.org/download.html
"""


def fetch() -> Path:
    marker = TARGET / "version.txt"
    if marker.is_file() and marker.read_text(encoding="utf-8") == ARCHIVE:
        return TARGET
    download = ROOT / "vendor" / ARCHIVE
    download.parent.mkdir(exist_ok=True)
    if not download.is_file():
        print(f"FFmpeg 내려받는 중: {ARCHIVE}")
        partial = download.with_suffix(".part")
        urllib.request.urlretrieve(RELEASE + ARCHIVE, partial)
        partial.replace(download)
    with download.open("rb") as stream:
        actual = hashlib.file_digest(stream, "sha256").hexdigest()
    if actual != SHA256:
        download.unlink()
        raise SystemExit("내려받은 FFmpeg의 해시가 다릅니다. 다시 실행하세요.")

    shutil.rmtree(TARGET, ignore_errors=True)
    TARGET.mkdir(parents=True)
    with ZipFile(download) as archive:
        for entry in archive.infolist():
            parts = Path(entry.filename).parts[1:]  # 최상위 폴더 이름을 뺀다
            if not parts or entry.is_dir():
                continue
            name = parts[-1]
            program = parts[0] == "bin" and (name.endswith(".dll") or name in ("ffprobe.exe", "ffplay.exe"))
            if program or parts == ("LICENSE.txt",):
                (TARGET / name).write_bytes(archive.read(entry))
    (TARGET / "NOTICE.txt").write_text(NOTICE, encoding="utf-8")
    marker.write_text(ARCHIVE, encoding="utf-8")
    return TARGET


if __name__ == "__main__":
    print(fetch())
