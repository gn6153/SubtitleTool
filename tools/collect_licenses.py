"""배포 폴더에 넣을 라이선스 자료를 모으고, 수동 목록을 실제 빌드 결과와 대조한다(빌드 스크립트가 호출).
- 배포본에 실제로 들어가는 파이썬 패키지의 라이선스 파일을 설치된 패키지에서 복사한다.
- 파일이 없는 패키지는 숨기지 않고 INVENTORY.txt에 '라이선스 파일 없음'으로 적는다.
- 저장소의 licenses/third_party(수집한 전문·안내문)와 Python 라이선스도 함께 넣는다.
- 수동 지정 목록(SHIPPED_MODULES)을 PyInstaller 분석 결과(PYZ-00.toc)와 최종 배포 폴더(dist-info·DLL·모델)에 대조하고,
  목록에 없거나 전문이 없는 것은 '확인 필요'로 INVENTORY.txt에 적는다. 정확한 버전과 대조하지 않은 전문은 '검증 완료'로 적지 않는다."""
import importlib.metadata as metadata
import re
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
APP_NAME = "SubtitleTool"
APP_MODULES = {"subtitle_tool"}
MARKER = ".generated-by-collect_licenses"
# PyInstaller PYZ 목록(build/.../PYZ-00.toc)에서 확인한 서드파티 최상위 모듈. 빌드 구성이 바뀌면 audit 결과(확인 필요)로 드러난다.
SHIPPED_MODULES = (
    "PIL", "anyio", "av", "click", "colorama", "ctranslate2", "docx", "et_xmlfile", "faster_whisper", "filelock",
    "fsspec", "h11", "hf_xet", "httpcore2", "httpx2", "huggingface_hub", "idna", "iniconfig", "lxml", "numpy",
    "onnxruntime", "openpyxl", "packaging", "pluggy", "py", "pygments", "pytest", "setuptools", "tokenizers", "tqdm",
    "truststore", "typing_extensions", "winrt", "yaml",
)
LICENSE_NAME = re.compile(r"(^|/)(LICEN[CS]E|COPYING|NOTICE|AUTHORS)[^/]*$", re.IGNORECASE)

# licenses/third_party/<폴더> 상태. kind: 원문(공식 저장소에서 받은 전문) / 안내문(원문 아님).
# exact: 배포본에 들어간 정확한 버전과 대조했는가. 대조하지 않았으면 False이며 '검증 완료'로 적지 않는다.
THIRD_PARTY = {
    "FFmpeg": ("원문", "n8.0.1 태그", False, "배포본은 FFmpeg 8.0 계열(libavcodec 62.11)이며 정확한 패치 버전·빌드 소스는 대조하지 못함"),
    "x264_x265": ("원문", "저장소 현재판", False, "배포본 libx264-165·libx265의 정확한 버전은 대조하지 못함"),
    "CTranslate2": ("원문", "v4.9.3 태그", True, "배포본 ctranslate2 4.9.3과 같은 버전"),
    "tokenizers": ("원문", "v0.23.3 태그", True, "배포본 tokenizers 0.23.3과 같은 버전"),
    "silero-vad": ("원문", "master", False, "배포본 silero_vad_v6.onnx와 같은 조건인지 버전 대조 못함"),
    "OpenSSL": ("원문", "3.0.0 Apache-2.0", False, "배포본은 OpenSSL 3.5.9. 3.5.9 시점 LICENSE와 대조 못함"),
    "libffi": ("원문", "v3.4.6 태그", False, "배포본 libffi-8.dll의 정확한 버전 대조 못함"),
    "Tcl-Tk": ("원문", "core-9-0-4 태그", True, "배포본 Tcl/Tk 9.0.4(tkinter patchlevel로 확인)와 같은 버전"),
    "SQLite": ("안내문", "-", False, "원문 아님(퍼블릭 도메인 고지문)"),
    "libtommath": ("안내문", "-", False, "원문 아님"),
    "VC-runtime": ("안내문", "-", False, "원문 아님. Microsoft 재배포 조건 원문 대조 못함"),
}
# 아직 수집하지 못했거나 확인하지 못한 것(THIRD_PARTY_NOTICES.txt의 '확인 필요'와 같은 내용을 유지한다).
UNCOLLECTED = (
    "Intel OpenMP(libiomp5md.dll) 라이선스 전문과 재배포 조건",
    "NVIDIA cuDNN(cudnn64_9.dll) 약관 사본과 이 파일의 배포 가능 여부",
    "PyAV 휠에 내장된 코덱·런타임 라이브러리의 개별 전문(libopenh264, libvpx, libaom, SVT-AV1, dav1d, libmp3lame, libopus, libvorbis/ogg, libspeex, libopencore-amr, libwebp, libvpl, libiconv, zlib, libgcc/libstdc++/libwinpthread 등)",
    "SQLite·libtommath·VC 런타임의 원문/재배포 조건 원문",
    "OpenSSL 3.5.9, libffi, FFmpeg, x264·x265, silero-vad의 정확한 버전 대조(위 상태 표 참고)",
)
# 배포 폴더(_internal) DLL 이름 → (구성 요소, 수집한 전문 폴더 또는 None)
DLL_RULES = (
    (r"^(avcodec|avdevice|avfilter|avformat|avutil|swscale|swresample)-", "FFmpeg", "FFmpeg"),
    (r"^libx26[45]", "x264/x265", "x264_x265"),
    (r"^libcrypto|^libssl", "OpenSSL", "OpenSSL"),
    (r"^libffi", "libffi", "libffi"),
    (r"^(tcl|tk)", "Tcl/Tk", "Tcl-Tk"),
    (r"^sqlite3", "SQLite", "SQLite"),
    (r"^libtommath", "libtommath", "libtommath"),
    (r"^(vcruntime|msvcp|vcomp|concrt)", "Visual C++ 런타임", "VC-runtime"),
    (r"^python\d*", "Python", "python"),
    (r"^(ctranslate2|onnxruntime)", "해당 패키지 자체 DLL", "package"),
    (r"^libiomp5md", "Intel OpenMP", None),
    (r"^cudnn", "NVIDIA cuDNN", None),
    (r"^(libgcc|libstdc|libwinpthread|libiconv|zlib)", "MinGW 런타임 계열", None),
    (r"^lib(openh264|vpx|aom|dav1d|mp3lame|ogg|opencore|opus|sharpyuv|speex|vorbis|vpl|webp|SvtAv1)", "PyAV 내장 코덱", None),
)
# 배포 폴더 최상위에 따로 들어가는 별도 프로그램(폴더 이름 → 설명). 폴더 안에 LICENSE.txt와 NOTICE.txt가 있어야 한다. 
SEPARATE_COMPONENTS: dict[str, str] = {"ffmpeg": "BtbN FFmpeg LGPL 공유 빌드(ffprobe·ffplay), PyAV 내장 FFmpeg와 별개"}
# 위 규칙 없이도 해당 패키지가 자기 라이선스 파일을 가진 DLL 위치(최상위 폴더 이름)
PACKAGE_DIRS = {"numpy.libs": "numpy", "onnxruntime": "onnxruntime", "ctranslate2": "ctranslate2", "lxml": "lxml", "PIL": "PIL",
                "tokenizers": "tokenizers", "hf_xet": "hf_xet", "av": "av", "winrt": "winrt"}


def distributions_for(modules=SHIPPED_MODULES) -> dict[str, metadata.Distribution]:
    mapping = metadata.packages_distributions()
    found: dict[str, metadata.Distribution] = {}
    for module in modules:
        for name in mapping.get(module, []):
            found[name] = metadata.distribution(name)
    for dist in metadata.distributions():  # winrt-* 연결 패키지는 모듈 하나(winrt)를 여러 배포 패키지가 나눠 가진다
        name = dist.metadata["Name"] or ""
        if name.lower().startswith("winrt"):
            found[name] = dist
    return found


def license_files(dist: metadata.Distribution) -> list:
    return [f for f in (dist.files or []) if LICENSE_NAME.search(str(f).replace("\\", "/"))]


def license_label(meta) -> str:
    """메타데이터의 라이선스 표기를 자르지 않고 그대로 쓴다. 전문이 들어 있으면 길이만 알리고 파일을 보게 한다."""
    expr = meta.get("License-Expression")
    if expr:
        return expr
    text = (meta.get("License") or "").strip()
    classifiers = "; ".join(c.split("::")[-1].strip() for c in meta.get_all("Classifier") or [] if c.startswith("License"))
    if text and "\n" not in text and len(text) <= 200:
        return text
    if text:
        return f"License 필드에 긴 본문({len(text)}자)이 있음 — 라이선스 파일 참조" + (f"; 분류: {classifiers}" if classifiers else "")
    return classifiers or "(표기 없음)"


def _prepare_target(dest: Path) -> Path:
    """dest/licenses 를 비운 새 폴더로 만든다. 소스(저장소의 licenses/)나 사용자 파일을 지우지 않도록 막는다."""
    target = (dest / "licenses").resolve()
    source = (ROOT / "licenses").resolve()
    if target == source or source in target.parents or target in source.parents or target == ROOT or target in ROOT.parents:
        raise SystemExit(f"라이선스 출력 위치가 저장소 소스와 겹칩니다: {target}")
    allowed = [ROOT / "build", ROOT / "dist"]
    if not any(base.resolve() in target.parents for base in allowed):
        raise SystemExit(f"라이선스 출력은 build/ 또는 dist/ 아래에만 만들 수 있습니다: {target}")
    if target.exists():
        if not (target / MARKER).is_file():
            raise SystemExit(f"이 도구가 만들지 않은 licenses 폴더라 지우지 않습니다. 직접 확인하세요: {target}")
        shutil.rmtree(target)
    (target / "python").mkdir(parents=True)
    (target / MARKER).write_text("collect_licenses.py가 만든 폴더입니다. 이 표시가 있어야 다시 만들 때 지웁니다.\n", encoding="utf-8")
    return target


def pyz_toplevel(toc: Path) -> set[str]:
    """PyInstaller PYZ-00.toc 에서 서드파티 최상위 모듈 이름을 읽는다(표준 라이브러리·앱 모듈 제외)."""
    names = set(re.findall(r"\(\s*'([A-Za-z_][\w.]*)'\s*,\s*'[^']*'\s*,\s*'PYMODULE'", toc.read_text(encoding="utf-8", errors="replace")))
    top = {n.split(".")[0] for n in names}
    return {n for n in top if n not in sys.stdlib_module_names and n not in APP_MODULES and not n.startswith("_")}


def audit(dest: Path, build_dir: Path, accounted: set[str]) -> list[str]:
    """수동 목록·수집 결과를 PyInstaller 분석과 최종 배포 폴더에 대조한다. '확인 필요' 줄 목록을 돌려준다."""
    lines: list[str] = []
    internal = dest / "_internal"
    toc = build_dir / "PYZ-00.toc"
    if toc.is_file():
        found = pyz_toplevel(toc)
        for name in sorted(found - set(SHIPPED_MODULES)):
            lines.append(f"[확인 필요] PyInstaller 분석에는 있으나 수집 목록(SHIPPED_MODULES)에 없는 모듈: {name}")
        for name in sorted(set(SHIPPED_MODULES) - found):
            lines.append(f"[확인 필요] 수집 목록에는 있으나 PyInstaller 분석 결과에 없는 모듈: {name} (목록 정리 대상)")
    else:
        lines.append(f"[확인 필요] PyInstaller 분석 결과를 찾지 못해 모듈 목록을 대조하지 못함: {toc}")
    if internal.is_dir():
        for info in sorted(internal.glob("*.dist-info")):
            meta = info / "METADATA"
            match = re.search(r"^Name:\s*(.+)$", meta.read_text(encoding="utf-8", errors="replace"), re.M) if meta.is_file() else None
            norm = re.sub(r"[-_.]+", "-", match.group(1).strip()).lower() if match else ""
            if norm not in accounted:
                lines.append(f"[확인 필요] 배포본에 들어 있으나 라이선스를 수집하지 않은 패키지: {info.name}")
        third = {p.name for p in (dest / "licenses" / "third_party").glob("*") if p.is_dir()}
        seen: dict[str, list[str]] = {}
        for dll in sorted(internal.rglob("*")):
            if dll.suffix.lower() not in {".dll"}:
                continue
            top = dll.relative_to(internal).parts[0]
            if top in PACKAGE_DIRS and top not in ("av", "ctranslate2", "onnxruntime"):
                continue
            for pattern, comp, folder in DLL_RULES:
                if re.search(pattern, dll.name, re.IGNORECASE):
                    break
            else:
                lines.append(f"[확인 필요] 어느 구성 요소인지 규칙에 없는 DLL: {dll.relative_to(internal)}")
                continue
            if folder is None:
                seen.setdefault(comp, []).append(dll.name)
            elif folder not in ("python", "package") and folder not in third:
                lines.append(f"[확인 필요] {comp} 전문 폴더(licenses/third_party/{folder})가 배포본에 없음: {dll.name}")
        for comp, names in sorted(seen.items()):
            lines.append(f"[확인 필요] {comp} — 개별 라이선스 전문 미수집, DLL {len(names)}개: " + ", ".join(sorted(names)))
    else:
        lines.append(f"[확인 필요] 배포 폴더(_internal)가 없어 DLL·패키지 대조를 하지 못함: {internal}")
    for folder, label in SEPARATE_COMPONENTS.items():
        part = dest / folder
        if not part.is_dir():
            lines.append(f"[확인 필요] 별도 프로그램 폴더가 배포본에 없음: {folder} ({label})")
            continue
        for needed in ("LICENSE.txt", "NOTICE.txt"):
            if not (part / needed).is_file():
                lines.append(f"[확인 필요] {folder}/{needed} 없음 ({label})")
        lines.append(f"[참고] 별도 프로그램 {folder}/ ({label}): " + ", ".join(sorted(p.name for p in part.iterdir() if p.is_file())))
    models = dest / "models"
    if models.is_dir():
        for model in sorted(p for p in models.iterdir() if p.is_dir()):
            if not (model / "LICENSE.txt").is_file():
                lines.append(f"[확인 필요] 모델 폴더에 LICENSE.txt가 없음: models/{model.name}")
    else:
        lines.append("[확인 필요] models/ 폴더가 배포본에 없음")
    return lines


def collect(dest: Path, build_dir: Path | None = None) -> Path:
    """dest/licenses/ 를 만들고 INVENTORY.txt 경로를 돌려준다."""
    target = _prepare_target(dest)
    build_dir = build_dir or ROOT / "build" / APP_NAME
    lines = ["배포본에 포함된 파이썬 패키지 목록과 라이선스 파일 위치(빌드할 때 자동 생성).",
             "메타데이터의 라이선스 표기는 패키지가 스스로 적은 값이며 법적 판단이 아니다.", ""]
    accounted: set[str] = set()
    for name, dist in sorted(distributions_for().items(), key=lambda kv: kv[0].lower()):
        label = license_label(dist.metadata)
        files = license_files(dist)
        folder = target / f"{re.sub(r'[^A-Za-z0-9._-]+', '_', name)}-{dist.version.split('!')[-1]}"
        copied = []
        for f in files:
            source = Path(dist.locate_file(f))
            if source.is_file():
                folder.mkdir(exist_ok=True)
                out = folder / source.name
                n = 2
                while out.exists():  # 같은 이름이 여러 개면 번호를 붙인다
                    out = folder / f"{source.stem}_{n}{source.suffix}"
                    n += 1
                shutil.copyfile(source, out)
                copied.append(out.name)
        accounted.add(re.sub(r"[-_.]+", "-", name).lower())
        status = f"{len(copied)}개 파일 → {folder.name}/" if copied else "라이선스 파일 없음(메타데이터 표기만) — 공식 저장소에서 확인 필요"
        lines.append(f"- {name} {dist.version} | {label} | {status}")
    python_license = Path(sys.base_prefix) / "LICENSE.txt"
    if python_license.is_file():
        shutil.copyfile(python_license, target / "python" / "Python-LICENSE.txt")
        lines += ["", "- Python (PSF License) → python/Python-LICENSE.txt. Tcl/Tk는 Python 배포본에 포함된 것을 쓰며 Tcl 라이선스(BSD 계열)를 따른다."]
    shared = ROOT / "licenses" / "third_party"
    if shared.is_dir():
        shutil.copytree(shared, target / "third_party")
        lines += ["", "licenses/third_party/ 상태 (kind=원문/안내문, 대조=배포본의 정확한 버전과 대조했는지):"]
        folders = sorted(p.name for p in shared.iterdir() if p.is_dir())
        for name in folders:
            kind, version, exact, note = THIRD_PARTY.get(name, ("(미등록)", "-", False, "tools/collect_licenses.py의 THIRD_PARTY에 상태가 없음 — 확인 필요"))
            lines.append(f"- {name} | {kind} | 수집 기준: {version} | 정확한 버전 대조: {'완료' if exact else '미완료(검증 완료 아님)'} | {note}")
        for name in sorted(set(THIRD_PARTY) - set(folders)):
            lines.append(f"- {name} | 상태표에는 있으나 폴더가 없음 — 확인 필요")
    lines += ["", "아직 수집하지 못했거나 확인하지 못한 것:"] + [f"- {item}" for item in UNCOLLECTED]
    findings = audit(dest, build_dir, accounted)
    needed = [x for x in findings if x.startswith("[확인 필요]")]
    lines += ["", f"수동 목록과 실제 빌드 결과 대조 (확인 필요 {len(needed)}건):"] + ([f"- {x}" for x in findings] or ["- 불일치 없음"])
    inventory = target / "INVENTORY.txt"
    inventory.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"라이선스 목록: 확인 필요 {len(needed)}건 → {inventory}")
    return inventory


if __name__ == "__main__":
    # 기본값: build/licenses-preview 에 만들어 본다(실제 배포 폴더가 없으면 대조 항목은 '확인 필요'로 남는다).
    print(collect(Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "build" / "licenses-preview"))
