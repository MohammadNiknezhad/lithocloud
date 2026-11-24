"""Fix A (session V5, 2026-11-24): atomic_write_json retries a momentary
PermissionError from os.replace (Windows: another process holds the target),
then raises the original error; the temporary file never stays behind."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from lithocloud.core import _util
from lithocloud.core._util import REPLACE_RETRY_WAITS, atomic_write_json


@pytest.fixture()
def sleeps(monkeypatch) -> list[float]:
    waited: list[float] = []
    monkeypatch.setattr(_util.time, "sleep", waited.append)       # no real waiting
    return waited


def failing_replace(monkeypatch, failures: int, error: type[OSError] = PermissionError) -> list[OSError]:
    real = _util.os.replace
    raised: list[OSError] = []

    def replace(source, target):
        if len(raised) < failures:
            exc = error(13, "The process cannot access the file because it is being used")
            raised.append(exc)
            raise exc
        return real(source, target)

    monkeypatch.setattr(_util.os, "replace", replace)
    return raised


def temp_files(folder: Path) -> list[str]:
    return sorted(p.name for p in folder.iterdir() if p.name.endswith(".tmp"))


def test_the_retry_numbers() -> None:
    assert REPLACE_RETRY_WAITS == (0.05, 0.1, 0.2, 0.4, 0.8)
    assert sum(REPLACE_RETRY_WAITS) == pytest.approx(1.55)


def test_it_succeeds_after_a_retry(tmp_path: Path, monkeypatch, sleeps) -> None:
    target = tmp_path / "manifest.json"
    raised = failing_replace(monkeypatch, failures=2)
    atomic_write_json(target, {"run": 1})
    assert json.loads(target.read_text(encoding="utf-8")) == {"run": 1}
    assert len(raised) == 2 and sleeps == [0.05, 0.1]
    assert temp_files(tmp_path) == []


def test_it_raises_the_original_error_after_the_last_retry(tmp_path: Path, monkeypatch, sleeps) -> None:
    target = tmp_path / "manifest.json"
    target.write_text('{"before": true}\n', encoding="utf-8")
    raised = failing_replace(monkeypatch, failures=99)
    with pytest.raises(PermissionError) as caught:
        atomic_write_json(target, {"after": True})
    assert caught.value is raised[0]                         # the first error, not a wrapper
    assert len(raised) == len(REPLACE_RETRY_WAITS) + 1       # 1 try + 5 retries
    assert sleeps == list(REPLACE_RETRY_WAITS)
    assert temp_files(tmp_path) == []                        # cleaned up
    assert json.loads(target.read_text(encoding="utf-8")) == {"before": True}   # untouched


def test_without_retry_the_first_permission_error_is_raised_at_once(tmp_path: Path, monkeypatch, sleeps) -> None:
    """form_state writes what it merged with the file just read: no retry."""
    raised = failing_replace(monkeypatch, failures=99)
    with pytest.raises(PermissionError):
        atomic_write_json(tmp_path / "state.json", {"x": 1}, retry=False)
    assert len(raised) == 1 and sleeps == []
    assert temp_files(tmp_path) == []


def test_form_state_saves_are_not_retried(tmp_path: Path, monkeypatch, sleeps) -> None:
    """Review FIXES_DOCS-1: a retried form-state save could undo another
    studio's save made in between; it fails and the next save merges again."""
    from lithocloud.core import ActionState, FormStateError, FormStateStore

    store = FormStateStore(tmp_path)
    store.put("demo/run", ActionState(values={"a": 1}))
    raised = failing_replace(monkeypatch, failures=99)
    with pytest.raises(FormStateError):
        store.save()
    assert len(raised) == 1 and sleeps == []


def test_any_other_error_is_raised_at_once(tmp_path: Path, monkeypatch, sleeps) -> None:
    raised = failing_replace(monkeypatch, failures=99, error=FileNotFoundError)
    with pytest.raises(FileNotFoundError):
        atomic_write_json(tmp_path / "manifest.json", {"x": 1})
    assert len(raised) == 1 and sleeps == []
    assert temp_files(tmp_path) == []


def test_without_trouble_nothing_changes(tmp_path: Path, sleeps) -> None:
    target = atomic_write_json(tmp_path / "sub" / "a.json", {"é": [1, 2]})
    assert target.read_text(encoding="utf-8") == '{\n  "é": [\n    1,\n    2\n  ]\n}\n'
    assert sleeps == [] and temp_files(target.parent) == []
