"""음성 인식 모델을 models/small에 받는다: python tools/fetch_model.py"""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REPOSITORY = "Systran/faster-whisper-small"  # MIT
REVISION = "536b0662742c02347bc0e980a01041f333bce120"
FILES = ("config.json", "model.bin", "tokenizer.json", "vocabulary.txt")
NOTICE = f"""이 폴더의 음성 인식 모델: {REPOSITORY} (revision {REVISION})
OpenAI Whisper small 모델을 CTranslate2 형식으로 바꾼 것이며 둘 다 MIT License다.

MIT License

Copyright (c) 2022 OpenAI
Copyright (c) 2023 SYSTRAN

Permission is hereby granted, free of charge, to any person obtaining a copy of this software and associated
documentation files (the "Software"), to deal in the Software without restriction, including without limitation
the rights to use, copy, modify, merge, publish, distribute, sublicense, and/or sell copies of the Software, and
to permit persons to whom the Software is furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all copies or substantial portions of
the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR IMPLIED, INCLUDING BUT NOT LIMITED TO
THE WARRANTIES OF MERCHANTABILITY, FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER LIABILITY, WHETHER IN AN ACTION OF
CONTRACT, TORT OR OTHERWISE, ARISING FROM, OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS
IN THE SOFTWARE.
"""


def fetch() -> Path:
    folder = ROOT / "models" / "small"
    if not all((folder / name).is_file() for name in FILES):
        from huggingface_hub import snapshot_download

        snapshot_download(REPOSITORY, revision=REVISION, local_dir=folder, allow_patterns=list(FILES))
    (folder / "LICENSE.txt").write_text(NOTICE, encoding="utf-8-sig")
    return folder


if __name__ == "__main__":
    print(fetch())
