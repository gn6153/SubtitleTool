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

테스트 자료는 `data/for_test/`에 둔다. 저장소에는 올리지 않는다.
