from __future__ import annotations

import re
import unicodedata
import zipfile
from pathlib import Path
from xml.etree import ElementTree as ET


MAIN_NS = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
REL_NS = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
PACKAGE_REL_NS = "http://schemas.openxmlformats.org/package/2006/relationships"
EMAIL_RE = re.compile(r"^[^\s@]+@[^\s@]+\.[^\s@]+$")


def _normalize_header(value: str) -> str:
    """'Treść wiadomości' -> 'tresc_wiadomosci', 'E-mail' -> 'e_mail'.

    Usuwa polskie znaki diakrytyczne (ł nie rozkłada się w NFKD, więc jest zamieniane osobno),
    a każdy ciąg znaków innych niż litery/cyfry zamienia na pojedynczy '_'.
    """
    value = unicodedata.normalize("NFKD", value.strip().lower().replace("ł", "l"))
    value = "".join(ch for ch in value if not unicodedata.combining(ch))
    return re.sub(r"[^a-z0-9]+", "_", value).strip("_")


HEADER_ALIASES = {
    "firma": {"firma", "nazwa_firmy", "nazwa", "company"},
    "email": {"email", "e_mail", "adres_email", "mail"},
    "temat": {"temat", "subject", "tytul"},
    "tresc": {"tresc", "wiadomosc", "body", "message", "tekst"},
    "konto": {"konto", "account", "konto_wysylkowe"},
}


def _column_index(reference: str) -> int:
    letters = "".join(ch for ch in reference if ch.isalpha()).upper()
    result = 0
    for letter in letters:
        result = result * 26 + ord(letter) - 64
    return max(0, result - 1)


def _shared_strings(archive: zipfile.ZipFile) -> list[str]:
    if "xl/sharedStrings.xml" not in archive.namelist():
        return []
    root = ET.fromstring(archive.read("xl/sharedStrings.xml"))
    return ["".join(item.itertext()) for item in root.findall(f"{{{MAIN_NS}}}si")]


def _first_sheet_path(archive: zipfile.ZipFile) -> str:
    workbook = ET.fromstring(archive.read("xl/workbook.xml"))
    first_sheet = workbook.find(f".//{{{MAIN_NS}}}sheet")
    if first_sheet is None:
        raise ValueError("Plik Excel nie zawiera arkusza.")
    rel_id = first_sheet.attrib.get(f"{{{REL_NS}}}id", "")
    rels = ET.fromstring(archive.read("xl/_rels/workbook.xml.rels"))
    for relation in rels.findall(f"{{{PACKAGE_REL_NS}}}Relationship"):
        if relation.attrib.get("Id") == rel_id:
            target = relation.attrib.get("Target", "")
            if target.startswith("/"):
                return target.lstrip("/")
            return "xl/" + target.lstrip("/")
    raise ValueError("Nie można odnaleźć pierwszego arkusza.")


def read_first_sheet(path: Path) -> list[list[str]]:
    try:
        with zipfile.ZipFile(path) as archive:
            strings = _shared_strings(archive)
            sheet_path = _first_sheet_path(archive)
            root = ET.fromstring(archive.read(sheet_path))
    except (zipfile.BadZipFile, KeyError, ET.ParseError) as exc:
        raise ValueError("To nie jest prawidłowy plik .xlsx.") from exc

    rows: list[list[str]] = []
    for row in root.findall(f".//{{{MAIN_NS}}}sheetData/{{{MAIN_NS}}}row"):
        cells: dict[int, str] = {}
        for cell in row.findall(f"{{{MAIN_NS}}}c"):
            index = _column_index(cell.attrib.get("r", "A1"))
            cell_type = cell.attrib.get("t", "")
            value_node = cell.find(f"{{{MAIN_NS}}}v")
            if cell_type == "inlineStr":
                inline = cell.find(f"{{{MAIN_NS}}}is")
                value = "" if inline is None else "".join(inline.itertext())
            elif value_node is None:
                value = ""
            elif cell_type == "s":
                try:
                    value = strings[int(value_node.text or "0")]
                except (ValueError, IndexError):
                    value = ""
            else:
                value = value_node.text or ""
            cells[index] = value
        if cells:
            width = max(cells) + 1
            rows.append([cells.get(index, "") for index in range(width)])
    return rows


def parse_messages(path: Path) -> tuple[list[dict[str, object]], list[str]]:
    rows = read_first_sheet(path)
    if not rows:
        raise ValueError("Pierwszy arkusz jest pusty.")
    normalized = [_normalize_header(value) for value in rows[0]]
    mapping: dict[str, int] = {}
    for canonical, aliases in HEADER_ALIASES.items():
        for index, header in enumerate(normalized):
            if header in aliases:
                mapping[canonical] = index
                break
    missing = [name for name in ("email", "temat", "tresc") if name not in mapping]
    if missing:
        raise ValueError("Brakuje kolumn: " + ", ".join(missing) + ".")

    records: list[dict[str, object]] = []
    errors: list[str] = []
    for source_row, row in enumerate(rows[1:], start=2):
        def value(name: str) -> str:
            index = mapping.get(name)
            return row[index].strip() if index is not None and index < len(row) else ""

        email = value("email")
        subject = value("temat")
        body = value("tresc")
        if not any((email, subject, body)):
            continue
        row_errors = []
        if not EMAIL_RE.match(email):
            row_errors.append("nieprawidłowy e-mail")
        if not subject:
            row_errors.append("brak tematu")
        if not body:
            row_errors.append("brak treści")
        if row_errors:
            errors.append(f"Wiersz {source_row}: {', '.join(row_errors)}")
            continue
        records.append(
            {
                "firma": value("firma"),
                "email": email,
                "temat": subject,
                "tresc": body,
                "konto": value("konto"),
                "source_row": source_row,
            }
        )
    return records, errors
