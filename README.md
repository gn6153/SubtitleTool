# SubtitleTool

Windows 로컬에서 1차 대본(XLSX)과 자막(SRT)을 만드는 도구. 기획과 규칙은 [docs/](docs/00_PLAN.md)를 본다.

## 준비

Python 3.14와 FFmpeg가 필요하다.

```
pip install -r requirements.txt
winget install Gyan.FFmpeg
```

## 실행

```
python -m subtitle_tool
python -m pytest
```

## 배포본 만들기

```
python tools/build_windows.py
```

빌드하는 PC에는 Inno Setup 6(`winget install JRSoftware.InnoSetup`)이 필요하다.

처음 빌드할 때 FFmpeg(LGPL 공유 빌드)를 `vendor/`에 내려받아 배포본의 `ffmpeg/` 폴더에 넣는다.

`dist/`에 설치 파일 `SubtitleTool-<버전>-setup.exe`와 ZIP이 만들어진다. 받는 사람은 설치 파일을 실행한다. 관리자 권한과 Python은 필요 없다. 버전은 `subtitle_tool/__init__.py`에서 올린다.

테스트 자료는 `data/for_test/`에 둔다. 저장소에는 올리지 않는다.
