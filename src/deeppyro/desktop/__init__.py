"""Desktop product: a native window that hosts the loopback web UI.

``main`` and ``run`` are exported lazily so that importing this package (or
importing it during ``python -m deeppyro.desktop``) never imports
``deeppyro.desktop.__main__`` eagerly: runpy warns when a module is imported
before it is executed, and the windowed launcher only needs ``main``.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from deeppyro.desktop.app import probe, run, splash_html

__all__ = ["main", "probe", "run", "splash_html"]


def __getattr__(name: str) -> Any:
    if name == "main":
        from deeppyro.desktop.__main__ import main

        return main
    if name in {"probe", "run", "splash_html"}:
        from deeppyro.desktop import app

        return getattr(app, name)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
