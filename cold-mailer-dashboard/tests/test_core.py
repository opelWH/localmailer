from __future__ import annotations

import tempfile
import unittest
import zipfile
from pathlib import Path

from datetime import datetime

from mailer.database import Database
from mailer.browser_launcher import MAX_COMPOSE_URL_LENGTH, gmail_compose_url, open_gmail_compose
from mailer.config import Account
from mailer.gmail_service import imap_date, normalize_subject
from mailer.xlsx_reader import parse_messages
from mailer.xlsx_writer import TEMPLATE_HEADERS, write_template, write_workbook


class DatabaseTests(unittest.TestCase):
    def test_round_robin_and_duplicate_protection(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            db = Database(Path(directory) / "test.sqlite3")
            records = [
                {"firma": f"Firma {i}", "email": f"test{i}@example.com", "temat": "Temat", "tresc": f"Treść {i}"}
                for i in range(1, 5)
            ]
            result = db.import_records(records)
            self.assertEqual(result, {"added": 4, "skipped": 0})
            messages = list(reversed(db.messages()))
            self.assertEqual([item["account_id"] for item in messages], [1, 2, 3, 1])
            duplicate = db.import_records(records, replace_queue=False)
            self.assertEqual(duplicate, {"added": 0, "skipped": 4})

    def test_sent_message_cannot_be_reset(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            db = Database(Path(directory) / "test.sqlite3")
            db.import_records([{"email": "a@example.com", "temat": "T", "tresc": "B"}])
            message = db.messages()[0]
            db.set_result(message["id"], "sent", mail_message_id="<x@example.com>")
            self.assertFalse(db.reset_message(message["id"]))

    def test_browser_open_and_manual_confirmation(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            db = Database(Path(directory) / "test.sqlite3")
            db.import_records([{"email": "a@example.com", "temat": "T", "tresc": "B"}])
            message = db.messages()[0]
            self.assertTrue(db.mark_opened(message["id"]))
            self.assertEqual(db.message(message["id"])["status"], "opened")
            self.assertTrue(db.mark_browser_sent(message["id"]))
            self.assertEqual(db.message(message["id"])["status"], "sent")


class ParsingTests(unittest.TestCase):
    def test_gmail_compose_url_contains_message(self) -> None:
        url = gmail_compose_url({"recipient": "a@example.com", "subject": "Dzień dobry", "body": "Treść wiadomości"})
        self.assertIn("to=a%40example.com", url)
        self.assertIn("su=Dzie%C5%84+dobry", url)
        self.assertIn("body=Tre%C5%9B%C4%87+wiadomo%C5%9Bci", url)

    def test_reply_prefixes_are_removed(self) -> None:
        self.assertEqual(normalize_subject("Re: Odp: AW: Oferta dla firmy"), "oferta dla firmy")

    def test_reply_prefixes_with_encoded_header(self) -> None:
        self.assertEqual(normalize_subject("=?utf-8?q?Odp:_Pytanie_o_ofert=C4=99?="), "pytanie o ofertę")

    def test_imap_date_does_not_depend_on_locale(self) -> None:
        self.assertEqual(imap_date(datetime(2026, 12, 1, 9, 30)), "01-Dec-2026")
        self.assertEqual(imap_date(datetime(2026, 5, 17)), "17-May-2026")


class WorkbookTests(unittest.TestCase):
    def test_template_has_headers_and_no_messages(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = write_template(Path(directory) / "szablon.xlsx")
            records, errors = parse_messages(path)
            self.assertEqual((records, errors), ([], []))
            with zipfile.ZipFile(path) as archive:
                self.assertIn("xl/worksheets/sheet2.xml", archive.namelist())  # arkusz Instrukcja

    def test_writer_reader_round_trip_keeps_polish_characters_and_newlines(self) -> None:
        body = "Dzień dobry,\n\nżółć & <tag> \"cytat\""
        with tempfile.TemporaryDirectory() as directory:
            path = write_workbook(
                Path(directory) / "dane.xlsx",
                [TEMPLATE_HEADERS, ["Firma Ą", "a@example.com", "Zażółć", body, "3"], ["", "zly-adres", "", "", ""]],
            )
            records, errors = parse_messages(path)
            self.assertEqual(len(records), 1)
            self.assertEqual(records[0]["tresc"], body)
            self.assertEqual(records[0]["konto"], "3")
            self.assertEqual(records[0]["source_row"], 2)
            self.assertEqual(len(errors), 1)
            self.assertIn("Wiersz 3", errors[0])

    def test_header_aliases_are_recognised(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = write_workbook(
                Path(directory) / "aliasy.xlsx",
                [["Company", "E-mail", "Subject", "Wiadomość"], ["ACME", "b@example.com", "Hej", "Treść"]],
                with_instructions=False,
            )
            records, errors = parse_messages(path)
            self.assertEqual(errors, [])
            self.assertEqual(records[0]["firma"], "ACME")
            self.assertEqual(records[0]["email"], "b@example.com")

    def test_missing_required_column_is_reported(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = write_workbook(Path(directory) / "brak.xlsx", [["firma", "email"]], with_instructions=False)
            with self.assertRaisesRegex(ValueError, "temat, tresc"):
                parse_messages(path)


class BrowserTests(unittest.TestCase):
    def test_too_long_message_is_rejected_before_launching_browser(self) -> None:
        account = Account(1, "Test", "a@example.com", "", Path(tempfile.gettempdir()) / "mailer-test-profile")
        message = {"recipient": "x@example.com", "subject": "T", "body": "ą" * MAX_COMPOSE_URL_LENGTH}
        with self.assertRaisesRegex(ValueError, "zbyt długa"):
            open_gmail_compose(None, account, message)  # type: ignore[arg-type]  # długość jest sprawdzana przed użyciem ustawień

    def test_populated_inline_string_workbook(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "sample.xlsx"
            with zipfile.ZipFile(path, "w") as archive:
                archive.writestr(
                    "xl/workbook.xml",
                    '<?xml version="1.0"?><workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><sheets><sheet name="Wiadomosci" sheetId="1" r:id="rId1"/></sheets></workbook>',
                )
                archive.writestr(
                    "xl/_rels/workbook.xml.rels",
                    '<?xml version="1.0"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Target="worksheets/sheet1.xml" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet"/></Relationships>',
                )
                archive.writestr(
                    "xl/worksheets/sheet1.xml",
                    '<?xml version="1.0"?><worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetData>'
                    '<row r="1"><c r="A1" t="inlineStr"><is><t>firma</t></is></c><c r="B1" t="inlineStr"><is><t>email</t></is></c><c r="C1" t="inlineStr"><is><t>temat</t></is></c><c r="D1" t="inlineStr"><is><t>tresc</t></is></c><c r="E1" t="inlineStr"><is><t>konto</t></is></c></row>'
                    '<row r="2"><c r="A2" t="inlineStr"><is><t>Przykład</t></is></c><c r="B2" t="inlineStr"><is><t>kontakt@example.com</t></is></c><c r="C2" t="inlineStr"><is><t>Oferta</t></is></c><c r="D2" t="inlineStr"><is><t>Dzień dobry</t></is></c><c r="E2" t="inlineStr"><is><t>2</t></is></c></row>'
                    '</sheetData></worksheet>',
                )
            records, errors = parse_messages(path)
            self.assertEqual(errors, [])
            self.assertEqual(len(records), 1)
            self.assertEqual(records[0]["konto"], "2")
            self.assertEqual(records[0]["email"], "kontakt@example.com")


if __name__ == "__main__":
    unittest.main()
