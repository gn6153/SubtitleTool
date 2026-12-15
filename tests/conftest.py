"""화면 시험은 저장 완료 창이 떠서 멈추지 않도록 그 창을 기록만 한다."""
import pytest

from subtitle_tool.ui import dialogs


@pytest.fixture(autouse=True)
def quiet_dialogs(monkeypatch):
    shown = []
    monkeypatch.setattr(dialogs, "saved", lambda parent, what, path: shown.append((what, path)))
    return shown
