"""Desktop product: a native window that hosts the loopback web UI.

The desktop build is one Python binary: a pywebview window (WebView2 on Windows)
pointed at the same loopback URL a browser would open. WebHost stays the single
backend entry point, so the desktop UI and the browser UI share one wire and one
bundle; only the window host changes.

pywebview is an optional extra and is imported lazily inside run(), so --probe,
the unit tests and the TUI never need it installed.
"""

from __future__ import annotations

import asyncio
import contextlib
import html
import sys
import threading
import time
from pathlib import Path
from typing import Any

from deeppyro.web.host import WebHost

TITLE = "DeepPyro"
WINDOW_SIZE = (1280, 800)
MIN_WINDOW_SIZE = (900, 640)
WINDOW_BACKGROUND = "#151517"
SHUTDOWN_TIMEOUT = 10.0
STARTUP_POLL = 0.02


def _enable_dpi_awareness() -> None:
    """Make the process DPI-aware before pywebview sizes the window.

    ``create_window`` width/height are CSS pixels: pywebview multiplies them by
    the monitor DPI while building the WinForms form.  It only enables awareness
    inside ``webview.start()``, which is too late for the initial size, so on a
    150% display the SPA would get ~850 CSS pixels and clip its content.  This
    must run first; pywebview's later call is a harmless no-op.  No-op off Windows.
    """
    try:
        import ctypes
    except Exception:  # noqa: BLE001 - without ctypes there is nothing to do
        return
    setters = (
        lambda: ctypes.windll.shcore.SetProcessDpiAwareness(1),  # type: ignore[attr-defined]
        ctypes.windll.user32.SetProcessDPIAware,  # type: ignore[attr-defined]
    )
    for setter in setters:
        try:
            setter()
            return
        except Exception:  # noqa: BLE001 - try the next API, then give up
            continue


def _window_icon() -> str | None:
    """Window/taskbar icon shipped next to this module (frozen tree included).

    pywebview sets the WinForms ``Icon`` from this path; without it a window
    started from a Python interpreter (``python -m deeppyro.desktop``) inherits
    the interpreter's own icon.  In the frozen exe it matches ``EXE(icon=...)``.
    """
    icon = Path(__file__).with_name("assets") / "dpyro.ico"
    return str(icon) if icon.is_file() else None


_SPLASH = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<title>DeepPyro</title>
<style>
  :root { color-scheme: dark; }
  html, body { height: 100%; margin: 0; }
  body {
    background: #151517;
    color: #e8e8ea;
    font-family: "Segoe UI", system-ui, -apple-system, sans-serif;
    display: flex;
    align-items: center;
    justify-content: center;
    -webkit-user-select: none;
    user-select: none;
  }
  .stage { display: flex; flex-direction: column; align-items: center; gap: 20px; }
  .mark { font-size: 32px; font-weight: 600; letter-spacing: 0.18em; color: #f2f2f4; }
  .mark span { color: #7aaaff; }
  .rule { width: 200px; height: 1px; background: #26262b; }
  .track { width: 200px; height: 2px; background: #232327; overflow: hidden; border-radius: 1px; }
  .track i {
    display: block;
    width: 40%;
    height: 100%;
    background: #7aaaff;
    animation: slide 1.15s ease-in-out infinite;
  }
  .hint { font-size: 12.5px; letter-spacing: 0.08em; color: #8a8a92; }
  @keyframes slide {
    0% { transform: translateX(-100%); }
    100% { transform: translateX(350%); }
  }
</style>
</head>
<body>
  <main class="stage">
    <div class="mark">DEEP<span>PYRO</span></div>
    <div class="rule"></div>
    <div class="track"><i></i></div>
    <div class="hint">starting local session&hellip;</div>
  </main>
</body>
</html>
"""

_ERROR_TEMPLATE = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<title>DeepPyro</title>
<style>
  :root { color-scheme: dark; }
  html, body { height: 100%; margin: 0; }
  body {
    background: #151517;
    color: #e8e8ea;
    font-family: "Segoe UI", system-ui, -apple-system, sans-serif;
    display: flex;
    align-items: center;
    justify-content: center;
    padding: 48px;
    box-sizing: border-box;
  }
  .stage { max-width: 640px; }
  h1 { font-size: 18px; font-weight: 600; margin: 0 0 8px; color: #f2f2f4; }
  p { font-size: 13px; line-height: 1.6; color: #8a8a92; margin: 0 0 16px; }
  pre {
    margin: 0;
    padding: 14px 16px;
    border: 1px solid #2a2a2e;
    border-radius: 6px;
    background: #19191c;
    color: #d6a4a4;
    font-size: 12px;
    white-space: pre-wrap;
    word-break: break-word;
  }
</style>
</head>
<body>
  <main class="stage">
    <h1>DeepPyro could not start</h1>
    <p>The local session host failed to boot. Close this window and run
      <code>python -m deeppyro.desktop --debug</code> from a terminal for details.</p>
    <pre>{{DETAIL}}</pre>
  </main>
</body>
</html>
"""


def splash_html() -> str:
    """Return the first-paint splash page shown before the host is ready."""
    return _SPLASH


def _error_html(exc: BaseException) -> str:
    """Return a dark error page describing a failed host boot."""
    detail = html.escape(f"{type(exc).__name__}: {exc}")
    return _ERROR_TEMPLATE.replace("{{DETAIL}}", detail)


def _load_webview() -> Any:
    """Import pywebview lazily so the desktop extra stays optional."""
    import webview  # pyright: ignore[reportMissingImports]

    return webview


class _HostSlot:
    """Handles shared between the GUI thread and the asyncio host thread."""

    def __init__(self) -> None:
        self.host: WebHost | None = None
        self.loop: asyncio.AbstractEventLoop | None = None
        self.error: BaseException | None = None
        self.shutdown = threading.Event()


async def _run_host(
    slot: _HostSlot,
    gui_ready: threading.Event,
    window: Any,
    *,
    cwd: str | Path | None,
    session_id: str | None,
    provider: str | None,
    model: str | None,
    port: int,
) -> None:
    """Start the loopback host, hand its URL to the window, then serve."""
    slot.loop = asyncio.get_running_loop()
    host = await WebHost.start(
        port=port,
        cwd=cwd,
        session_id=session_id,
        provider=provider,
        model=model,
        ui=True,
    )
    slot.host = host
    while not gui_ready.is_set():
        if slot.shutdown.is_set():
            await host.stop()
            return
        await asyncio.sleep(STARTUP_POLL)
    if slot.shutdown.is_set():
        await host.stop()
        return
    try:
        window.load_url(host.url)
    except Exception:  # noqa: BLE001 - the window may close while the host boots
        await host.stop()
        return
    await host.serve_forever()


def _host_main(
    slot: _HostSlot,
    gui_ready: threading.Event,
    window: Any,
    *,
    cwd: str | Path | None,
    session_id: str | None,
    provider: str | None,
    model: str | None,
    port: int,
) -> None:
    """Thread body: boot the host, or paint an error page if it fails."""
    try:
        asyncio.run(
            _run_host(
                slot,
                gui_ready,
                window,
                cwd=cwd,
                session_id=session_id,
                provider=provider,
                model=model,
                port=port,
            )
        )
    except BaseException as exc:  # noqa: BLE001 - paint any boot failure in the window
        slot.error = exc
        with contextlib.suppress(Exception):
            window.load_html(_error_html(exc))


def _shutdown(slot: _HostSlot, thread: threading.Thread) -> None:
    """Stop the loopback host after the window closed, then join its thread."""
    slot.shutdown.set()
    deadline = time.monotonic() + SHUTDOWN_TIMEOUT
    while time.monotonic() < deadline:
        host, loop = slot.host, slot.loop
        if host is not None and loop is not None and not loop.is_closed():
            # Cleanup must not mask the window close: a loop that dies mid-stop
            # (or a coroutine cancelled by asyncio.run teardown) is not an error.
            with contextlib.suppress(BaseException):
                asyncio.run_coroutine_threadsafe(host.stop(), loop).result(timeout=5)
            break
        if not thread.is_alive():
            break
        thread.join(0.05)
    thread.join(timeout=SHUTDOWN_TIMEOUT)


def run(
    *,
    cwd: str | Path | None = None,
    session_id: str | None = None,
    provider: str | None = None,
    model: str | None = None,
    port: int = 0,
    debug: bool = False,
) -> int:
    """Open the desktop window and serve until it is closed; return 0."""
    try:
        webview = _load_webview()
    except ImportError:
        print(
            "deeppyro.desktop: pywebview is not installed; "
            'install the desktop extra: pip install "deeppyro-harness[desktop]"',
            file=sys.stderr,
        )
        return 1

    slot = _HostSlot()
    gui_ready = threading.Event()
    _enable_dpi_awareness()
    window = webview.create_window(
        TITLE,
        html=splash_html(),
        width=WINDOW_SIZE[0],
        height=WINDOW_SIZE[1],
        min_size=MIN_WINDOW_SIZE,
        background_color=WINDOW_BACKGROUND,
    )
    thread = threading.Thread(
        target=_host_main,
        args=(slot, gui_ready, window),
        kwargs={
            "cwd": cwd,
            "session_id": session_id,
            "provider": provider,
            "model": model,
            "port": port,
        },
        name="deeppyro-desktop-host",
        daemon=True,
    )
    thread.start()
    try:
        webview.start(gui_ready.set, debug=debug, icon=_window_icon())
    finally:
        _shutdown(slot, thread)
    return 0


def probe(
    *,
    cwd: str | Path | None = None,
    session_id: str | None = None,
    provider: str | None = None,
    model: str | None = None,
    port: int = 0,
) -> int:
    """Boot the loopback host without a GUI, print its URL and stop."""

    async def _probe() -> int:
        host = await WebHost.start(
            port=port,
            cwd=cwd,
            session_id=session_id,
            provider=provider,
            model=model,
            ui=True,
        )
        try:
            print(f"URL: {host.url}", flush=True)
        finally:
            await host.stop()
        return 0

    try:
        return asyncio.run(_probe())
    except KeyboardInterrupt:
        return 130
    except Exception as exc:  # noqa: BLE001 - a probe failure is reported, not raised
        print(f"error: desktop probe failed: {exc}", file=sys.stderr)
        return 1


__all__ = ["probe", "run", "splash_html"]
