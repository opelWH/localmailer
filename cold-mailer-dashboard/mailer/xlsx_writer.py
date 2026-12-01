"""Tworzenie plików .xlsx bez zewnętrznych bibliotek.

Plik .xlsx to zwykłe archiwum ZIP z kilkoma plikami XML (format Office Open XML).
Ten moduł składa takie archiwum ręcznie, dzięki czemu projekt nie potrzebuje
openpyxl ani Node.js. Komórki zapisujemy jako "inline strings" (t="inlineStr"),
które czyta Excel, LibreOffice, Google Sheets oraz nasz własny xlsx_reader.
"""

from __future__ import annotations

import zipfile
from pathlib import Path
from xml.sax.saxutils import escape

TEMPLATE_HEADERS = ["firma", "email", "temat", "tresc", "konto"]

INSTRUCTIONS = [
    "LOKALNY MAILER - JAK PRZYGOTOWAĆ PLIK",
    "",
    "1. Przejdź do arkusza Wiadomosci (pierwszy arkusz - tylko on jest czytany).",
    "2. Każdy e-mail wpisz w osobnym wierszu, zaczynając od wiersza 2.",
    "3. Wymagane kolumny: email, temat, tresc.",
    "4. Kolumna firma jest opcjonalna - pokazuje się w panelu zamiast adresu.",
    "5. Kolumna konto może zawierać 1, 2 lub 3. Pusta = automatyczna rotacja 1 → 2 → 3.",
    "6. Nazwy kolumn mogą mieć aliasy, np. company / mail / subject / body.",
    "7. Zapisz i ZAMKNIJ Excela, potem w panelu kliknij 'Wczytaj plik z folderu'.",
    "",
    "Przykład wiersza:",
    "firma: Przykładowa Sp. z o.o. | email: kontakt@example.com | temat: Krótkie pytanie | tresc: Dzień dobry, ... | konto: 2",
]

_COLUMN_WIDTHS = [26, 32, 40, 80, 9]


def _column_letter(index: int) -> str:
    letters = ""
    index += 1
    while index:
        index, remainder = divmod(index - 1, 26)
        letters = chr(65 + remainder) + letters
    return letters


def _clean(value: object) -> str:
    text = "" if value is None else str(value)
    # Znaki sterujące (poza tab/nową linią) są niedozwolone w XML.
    return "".join(ch for ch in text if ch in "\t\n\r" or ord(ch) >= 32)


def _sheet_xml(rows: list[list[object]], widths: list[int] | None = None, header_style: bool = True) -> str:
    parts = [
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>',
        '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">',
    ]
    if header_style:
        parts.append(
            '<sheetViews><sheetView workbookViewId="0"><pane ySplit="1" topLeftCell="A2" '
            'activePane="bottomLeft" state="frozen"/></sheetView></sheetViews>'
        )
    if widths:
        parts.append("<cols>")
        for number, width in enumerate(widths, start=1):
            parts.append(f'<col min="{number}" max="{number}" width="{width}" customWidth="1"/>')
        parts.append("</cols>")
    parts.append("<sheetData>")
    for row_number, row in enumerate(rows, start=1):
        parts.append(f'<row r="{row_number}">')
        for column, value in enumerate(row):
            text = _clean(value)
            if text == "":
                continue
            reference = f"{_column_letter(column)}{row_number}"
            style = ' s="1"' if header_style and row_number == 1 else (' s="2"' if not header_style and row_number == 1 else "")
            parts.append(
                f'<c r="{reference}" t="inlineStr"{style}><is><t xml:space="preserve">{escape(text)}</t></is></c>'
            )
        parts.append("</row>")
    parts.append("</sheetData></worksheet>")
    return "".join(parts)


_STYLES = (
    '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
    '<styleSheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
    '<fonts count="3">'
    '<font><sz val="11"/><name val="Calibri"/></font>'
    '<font><b/><sz val="11"/><color rgb="FFFFFFFF"/><name val="Calibri"/></font>'
    '<font><b/><sz val="14"/><color rgb="FF315EFB"/><name val="Calibri"/></font>'
    "</fonts>"
    '<fills count="3">'
    '<fill><patternFill patternType="none"/></fill>'
    '<fill><patternFill patternType="gray125"/></fill>'
    '<fill><patternFill patternType="solid"><fgColor rgb="FF172033"/><bgColor indexed="64"/></patternFill></fill>'
    "</fills>"
    '<borders count="1"><border><left/><right/><top/><bottom/><diagonal/></border></borders>'
    '<cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs>'
    '<cellXfs count="3">'
    '<xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0"/>'
    '<xf numFmtId="0" fontId="1" fillId="2" borderId="0" xfId="0" applyFont="1" applyFill="1"/>'
    '<xf numFmtId="0" fontId="2" fillId="0" borderId="0" xfId="0" applyFont="1"/>'
    "</cellXfs>"
    '<cellStyles count="1"><cellStyle name="Normal" xfId="0" builtinId="0"/></cellStyles>'
    "</styleSheet>"
)


def write_workbook(path: Path, rows: list[list[object]], *, with_instructions: bool = True) -> Path:
    """Zapisuje plik .xlsx: arkusz 'Wiadomosci' z podanymi wierszami (+ opcjonalnie 'Instrukcja')."""
    sheets = [("Wiadomosci", _sheet_xml(rows, _COLUMN_WIDTHS, header_style=True))]
    if with_instructions:
        sheets.append(("Instrukcja", _sheet_xml([[line] for line in INSTRUCTIONS], [120], header_style=False)))

    content_types = [
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>',
        '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">',
        '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>',
        '<Default Extension="xml" ContentType="application/xml"/>',
        '<Override PartName="/xl/workbook.xml" '
        'ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>',
        '<Override PartName="/xl/styles.xml" '
        'ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.styles+xml"/>',
    ]
    workbook_sheets = []
    workbook_rels = [
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>',
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">',
    ]
    for number, (name, _) in enumerate(sheets, start=1):
        content_types.append(
            f'<Override PartName="/xl/worksheets/sheet{number}.xml" '
            'ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
        )
        workbook_sheets.append(f'<sheet name="{name}" sheetId="{number}" r:id="rId{number}"/>')
        workbook_rels.append(
            f'<Relationship Id="rId{number}" '
            'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" '
            f'Target="worksheets/sheet{number}.xml"/>'
        )
    styles_id = len(sheets) + 1
    workbook_rels.append(
        f'<Relationship Id="rId{styles_id}" '
        'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/>'
    )
    workbook_rels.append("</Relationships>")
    content_types.append("</Types>")

    workbook_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
        'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
        f'<sheets>{"".join(workbook_sheets)}</sheets></workbook>'
    )
    root_rels = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" '
        'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" '
        'Target="xl/workbook.xml"/></Relationships>'
    )

    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(".tmp.xlsx")
    with zipfile.ZipFile(temporary, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("[Content_Types].xml", "".join(content_types))
        archive.writestr("_rels/.rels", root_rels)
        archive.writestr("xl/workbook.xml", workbook_xml)
        archive.writestr("xl/_rels/workbook.xml.rels", "".join(workbook_rels))
        archive.writestr("xl/styles.xml", _STYLES)
        for number, (_, xml) in enumerate(sheets, start=1):
            archive.writestr(f"xl/worksheets/sheet{number}.xml", xml)
    temporary.replace(path)
    return path


def write_template(path: Path) -> Path:
    """Pusty szablon: tylko nagłówki + arkusz z instrukcją."""
    return write_workbook(path, [TEMPLATE_HEADERS])


def ensure_template(path: Path) -> bool:
    """Tworzy szablon, jeśli pliku jeszcze nie ma. Zwraca True, gdy plik został utworzony."""
    if path.exists():
        return False
    write_template(path)
    return True
