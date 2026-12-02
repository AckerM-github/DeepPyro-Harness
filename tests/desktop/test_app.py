"""Tests for the desktop shell: URL handoff, shutdown, errors and the probe."""

from __future__ import annotations

import asyncio
import subprocess
import sys
import threading

from deeppyro.desktop import app as desktop_app
from deeppyro.desktop.__main__ import main as desktop_main


class FakeHost:
    """Stand-in for WebHost: immediate start, blocking serve, idempotent stop."""

    def __init__(self) -> None:
        self.url = "http://127.0.0.1:43210/?token=fake-token"
        self.stopped = False
        self._stop = asyncio.Event()

    @classmethod
    async def start(cls, **kwargs: object) -> FakeHost:
        _LAST_START.clear()
        _LAST_START.update(kwargs)
        if _FAIL:
            raise _FAIL[0]
        host = cls()
        _HOSTS.append(host)
        return host

    async def serve_forever(self) -> None:
        await self._stop.wait()

    async def stop(self) -> None:
        self.stopped = True
        self._stop.set()


class FakeWindow:
    """Records what the desktop shell asked the native window to display."""

    def __init__(self) -> None:
        self.urls: list[str] = []
        self.pages: list[str] = []
        self.url_loaded = threading.Event()

    def load_url(self, url: str) -> None:
        self.urls.append(url)
        self.url_loaded.set()

    def load_html(self, page: str) -> None:
        self.pages.append(page)


class FakeWebview:
    """Minimal pywebview module: one window, one simulated GUI session."""

    def __init__(self, *, wait_for_url: bool = True) -> None:
        self.window = FakeWindow()
        self.wait_for_url = wait_for_url
        self.title = ""
        self.create_kwargs: dict[str, object] = {}
        self.start_kwargs: dict[str, object] = {}
        self.started = False

    def create_window(self, title: str, **kwargs: object) -> FakeWindow:
        self.title = title
        self.create_kwargs = dict(kwargs)
        return self.window

    def start(self, func: object = None, **kwargs: object) -> None:
        self.started = True
        self.start_kwargs = dict(kwargs)
        if callable(func):
            func()
        if self.wait_for_url:
            # Simulate the GUI session: stay up until the host URL is loaded.
            assert self.window.url_loaded.wait(5)
        # Returning models the user closing the window.


_HOSTS: list[FakeHost] = []
_LAST_START: dict[str, object] = {}
_FAIL: list[BaseException] = []


def _install(monkeypatch, fake_webview: FakeWebview) -> None:
    """Wire the fake pywebview and a fake host into the desktop app."""
    monkeypatch.setitem(sys.modules, "webview", fake_webview)
    monkeypatch.setattr(desktop_app, "WebHost", FakeHost)


def _reset_fakes() -> None:
    _HOSTS.clear()
    _LAST_START.clear()
    _FAIL.clear()


def test_splash_is_dark_and_has_no_scripts() -> None:
    page = desktop_app.splash_html()
    assert "#151517" in page
    assert "DEEP" in page
    assert "<script" not in page


def test_run_hands_the_host_url_to_the_window_and_stops_the_host(monkeypatch) -> None:
    _reset_fakes()
    fake = FakeWebview()
    _install(monkeypatch, fake)

    assert desktop_app.run() == 0

    host = _HOSTS[-1]
    assert fake.title == "DeepPyro"
    assert fake.create_kwargs["html"] == desktop_app.splash_html()
    assert fake.create_kwargs["background_color"] == "#151517"
    assert fake.window.urls == [host.url]
    assert fake.window.pages == []
    assert host.stopped is True
    assert _LAST_START["ui"] is True


def test_run_paints_the_error_page_when_the_host_fails_to_boot(monkeypatch) -> None:
    _reset_fakes()
    _FAIL.append(RuntimeError("kernel exploded"))
    fake = FakeWebview(wait_for_url=False)
    _install(monkeypatch, fake)

    assert desktop_app.run() == 0

    assert fake.window.urls == []
    assert len(fake.window.pages) == 1
    assert "kernel exploded" in fake.window.pages[0]
    assert "could not start" in fake.window.pages[0]


def test_run_without_pywebview_reports_the_install_hint(monkeypatch, capsys) -> None:
    _reset_fakes()
    monkeypatch.setitem(sys.modules, "webview", None)

    assert desktop_app.run() == 1

    assert "pywebview is not installed" in capsys.readouterr().err
    assert _HOSTS == []


def test_probe_prints_the_url_and_stops_the_host(monkeypatch, capsys) -> None:
    _reset_fakes()
    _install(monkeypatch, FakeWebview())

    assert desktop_main(["--probe", "--cwd", ".", "--port", "0"]) == 0

    out = capsys.readouterr().out
    host = _HOSTS[-1]
    assert f"URL: {host.url}" in out
    assert host.stopped is True


def test_cli_passes_flags_to_the_host(monkeypatch) -> None:
    _reset_fakes()
    fake = FakeWebview()
    _install(monkeypatch, fake)

    assert desktop_main(["--cwd", ".", "--session", "s-1", "--provider", "p", "--model", "m"]) == 0

    assert _LAST_START["session_id"] == "s-1"
    assert _LAST_START["provider"] == "p"
    assert _LAST_START["model"] == "m"
    assert fake.start_kwargs["debug"] is False


def test_importing_the_desktop_package_does_not_import_pywebview() -> None:
    code = "import sys; import deeppyro.desktop; print('webview' in sys.modules)"
    proc = subprocess.run(
        [sys.executable, "-c", code],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr
    assert proc.stdout.strip() == "False"


def test_run_enables_dpi_awareness_before_creating_the_window(monkeypatch) -> None:
    """create_window sizes in CSS px only when the process is already DPI-aware."""
    _reset_fakes()
    fake = FakeWebview()
    calls: list[str] = []
    monkeypatch.setattr(desktop_app, "_enable_dpi_awareness", lambda: calls.append("aware"))
    original = fake.create_window

    def create_window(*args: object, **kwargs: object) -> FakeWindow:
        calls.append("window")
        return original(*args, **kwargs)

    monkeypatch.setattr(fake, "create_window", create_window)
    _install(monkeypatch, fake)

    assert desktop_app.run() == 0
    assert calls[:2] == ["aware", "window"]


def test_run_hands_the_brand_icon_to_the_gui_loop(monkeypatch) -> None:
    """pywebview takes the window icon on start(); a source run would otherwise
    inherit the Python interpreter's icon in the title bar and taskbar."""
    _reset_fakes()
    fake = FakeWebview()
    _install(monkeypatch, fake)

    assert desktop_app.run() == 0

    icon = desktop_app._window_icon()
    assert icon is not None and icon.endswith("dpyro.ico")
    assert fake.start_kwargs["icon"] == icon
