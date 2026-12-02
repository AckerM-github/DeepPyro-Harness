"""PyInstaller entry script for the windowed desktop build.

PyInstaller needs a script rather than a console-script entry point.  The
contract matches the wheel's ``dpyro-desktop`` entry point: no arguments opens
the pywebview window around the local host, ``--debug`` opens DevTools and
``--probe`` starts the loopback host without a window, prints the URL and exits
0 -- that last mode is what ``build.ps1``'s self-test reads.

The exe is built windowed (``console=False``), so a crash has no terminal to
report to: ``deeppyro.desktop`` owns the error dialog and the log file.
"""

from __future__ import annotations

import sys

if __name__ == "__main__":
    from deeppyro.desktop.__main__ import main

    sys.exit(main())
