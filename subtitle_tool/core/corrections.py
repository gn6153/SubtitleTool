"""제작팀이 승인한 정정. 행과 원문이 일치할 때만 바꾼다 (A14)."""
import json
from dataclasses import replace
from pathlib import Path

from .script import Row


def load(path) -> list[dict]:
    """[{"script": "파일명", "row": 5, "before": "...", "after": "..."}] 형식의 로컬 JSON."""
    return json.loads(Path(path).read_text(encoding="utf-8"))


def apply(rows: list[Row], corrections: list[dict], script_name: str) -> list[Row]:
    table = {(c["row"], c["before"]): c["after"] for c in corrections if c["script"] == script_name}
    return [replace(r, text=table.get((r.number, r.text), r.text)) for r in rows]
