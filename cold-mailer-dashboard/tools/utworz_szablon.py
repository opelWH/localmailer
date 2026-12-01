"""Tworzy pusty szablon Excela (nagłówki + arkusz z instrukcją).

Użycie (z głównego folderu projektu):
    python tools/utworz_szablon.py                  -> data/wiadomosci.xlsx (nie nadpisuje istniejącego)
    python tools/utworz_szablon.py --nadpisz        -> wymusza nowy, pusty plik
    python tools/utworz_szablon.py sciezka.xlsx     -> zapis w innym miejscu
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from mailer.xlsx_writer import write_template  # noqa: E402


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("sciezka", nargs="?", default=str(ROOT / "data" / "wiadomosci.xlsx"))
    parser.add_argument("--nadpisz", action="store_true", help="nadpisz istniejący plik")
    args = parser.parse_args()
    target = Path(args.sciezka)
    if target.exists() and not args.nadpisz:
        raise SystemExit(f"{target} już istnieje. Użyj --nadpisz, aby utworzyć pusty szablon od nowa.")
    write_template(target)
    print(f"Zapisano szablon: {target}")


if __name__ == "__main__":
    main()
