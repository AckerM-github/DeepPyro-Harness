"""The TUI process entry point: one terminal app, no web hand-off."""

from __future__ import annotations

import sys
from typing import Any, ClassVar

import pytest

from deeppyro.tui import main as main_module


class FakeApp:
    instances: ClassVar[list[FakeApp]] = []
    result: ClassVar[Any] = None

    def __init__(self, **kwargs: Any) -> None:
        self.kwargs = kwargs
        FakeApp.instances.append(self)

    def run(self) -> Any:
        return self.result


class _ForbiddenWebLaunch:
    """Meta-path hook that fails the test if the deleted web entry is imported."""

    def find_spec(self, fullname: str, path: Any = None, target: Any = None) -> None:
        if fullname == "deeppyro.web.launch":
            raise AssertionError("the TUI entry point must not import the web launch module")
        return None


@pytest.fixture(autouse=True)
def _isolate(monkeypatch: pytest.MonkeyPatch) -> None:
    import deeppyro.paths

    monkeypatch.setattr(deeppyro.paths, "migrate_legacy_layout", lambda: None)
    FakeApp.instances.clear()
    sys.modules.pop("deeppyro.web.launch", None)


def test_tui_entry_point_builds_the_app_and_returns_zero(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import deeppyro.tui.app as app_module

    monkeypatch.setattr(app_module, "DeepPyroApp", FakeApp)

    code = main_module.main(["--cwd", "D:/work", "--provider", "deepseek", "--model", "m1"])

    assert code == 0
    assert FakeApp.instances[0].kwargs == {
        "cwd": "D:/work",
        "provider": "deepseek",
        "model": "m1",
        "resume": None,
    }


def test_resume_session_is_forwarded_to_the_app(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import deeppyro.tui.app as app_module

    monkeypatch.setattr(app_module, "DeepPyroApp", FakeApp)

    assert main_module.main(["--resume", "sess_123"]) == 0
    assert FakeApp.instances[0].kwargs["resume"] == "sess_123"


def test_boot_failure_exit_code_comes_from_the_app(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import deeppyro.tui.app as app_module

    class BrokenApp(FakeApp):
        def run(self) -> Any:
            raise RuntimeError("terminal is broken")

    monkeypatch.setattr(app_module, "DeepPyroApp", BrokenApp)

    with pytest.raises(RuntimeError, match="terminal is broken"):
        main_module.main([])


def test_a_stale_web_result_no_longer_hands_off_to_a_web_host(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A leftover run() marker must not resurrect the deleted browser entry."""
    import deeppyro.tui.app as app_module

    monkeypatch.setattr(app_module, "DeepPyroApp", FakeApp)
    FakeApp.result = "web"
    monkeypatch.setattr(sys, "meta_path", [_ForbiddenWebLaunch(), *sys.meta_path])

    assert main_module.main([]) == 0
