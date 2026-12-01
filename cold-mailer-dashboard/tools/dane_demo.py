"""Generuje przykładowy plik Excela z fikcyjnymi firmami (adresy w domenie example.com).

Domena example.com jest zarezerwowana do przykładów (RFC 2606) - wiadomości na te
adresy nigdy nikomu nie zostaną doręczone. Plik służy do pokazania panelu i do testów.

Użycie:
    python tools/dane_demo.py                       -> examples/przyklad_wiadomosci.xlsx
    python tools/dane_demo.py data/wiadomosci.xlsx  -> od razu jako plik roboczy panelu
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from mailer.xlsx_writer import TEMPLATE_HEADERS, write_workbook  # noqa: E402

FIRMY = [
    ("Piekarnia Pod Lipą", "biuro@piekarnia-pod-lipa.example.com", ""),
    ("Studio Urody Aurora", "kontakt@aurora-studio.example.com", ""),
    ("Warsztat Kowalski", "serwis@warsztat-kowalski.example.com", ""),
    ("Biuro Rachunkowe Bilans", "office@bilans.example.com", "1"),
    ("Kwiaciarnia Bukiet", "zamowienia@bukiet.example.com", ""),
    ("Fizjoterapia Ruch", "rejestracja@ruch.example.com", "3"),
]

TRESC = """Dzień dobry,

trafiłem na {firma} i mam krótkie pytanie: czy obecnie szukają Państwo sposobu na pozyskanie nowych klientów przez internet?

Przygotowałem bezpłatny, krótki audyt strony - mogę go przesłać bez żadnych zobowiązań.

Pozdrawiam
Jan Przykładowy"""


def main() -> None:
    target = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "examples" / "przyklad_wiadomosci.xlsx"
    rows: list[list[object]] = [TEMPLATE_HEADERS]
    for firma, email, konto in FIRMY:
        rows.append([firma, email, f"Pytanie do {firma}", TRESC.format(firma=firma), konto])
    write_workbook(target, rows)
    print(f"Zapisano {len(FIRMY)} przykładowych wiadomości: {target}")


if __name__ == "__main__":
    main()
