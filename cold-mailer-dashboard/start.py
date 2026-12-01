"""Punkt startowy: uruchamia lokalny serwer panelu i otwiera go w przeglądarce."""

import sys

# Polskie znaki w konsoli Windows (domyślnie cp1250/cp852).
for stream in (sys.stdout, sys.stderr):
    try:
        stream.reconfigure(encoding="utf-8")
    except (AttributeError, ValueError):
        pass

from server import run  # noqa: E402

if __name__ == "__main__":
    run(open_browser="--bez-przegladarki" not in sys.argv)
