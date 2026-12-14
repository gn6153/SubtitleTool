# SubtitleTool

Windows 로컬에서 1차 대본(XLSX)과 자막(SRT)을 만드는 도구. 기획과 규칙은 [docs/](docs/00_PLAN.md)를 본다.

## 준비

Python 3.14와 FFmpeg가 필요하다.

```
pip install -r requirements.txt
winget install Gyan.FFmpeg
python tools/fetch_model.py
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

처음 빌드할 때 FFmpeg(LGPL 공유 빌드)를 `vendor/`에 내려받아 배포본의 `ffmpeg/` 폴더에 넣는다.

음성 인식 모델(faster-whisper small, 약 470MB)도 배포본의 `models/`에 들어간다. 분석은 이 PC에서만 하며 영상과 대본을 밖으로 보내지 않는다.

`dist/SubtitleTool-<버전>.zip`이 만들어진다. 받는 사람은 압축을 풀고 `SubtitleTool.exe`를 실행한다([설치안내.txt](설치안내.txt)). Python은 필요 없다. 버전은 `subtitle_tool/__init__.py`에서 올린다.

테스트 자료는 `data/for_test/`에 둔다. 저장소에는 올리지 않는다.
