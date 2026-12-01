"""Testy trybu auto na lokalnej stronie udającej formularz Gmaila.

Nie łączą się z prawdziwym Gmailem i niczego nie wysyłają. Wymagają Playwright
oraz zainstalowanego Chrome/Edge - bez nich są pomijane.
"""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from mailer.auto_sender import AccountUnavailable, AutoSendError, playwright_available, send_in_page
from mailer.browser_launcher import _chrome_candidates

FAKE_COMPOSE = """<!doctype html><html lang="pl"><meta charset="utf-8"><body>
<div id="send" role="button" tabindex="0" aria-label="Wyślij ‪(Ctrl+Enter)‬">Wyślij</div>
<script>
document.getElementById('send').addEventListener('click', () => {
  %s
});
</script></body></html>"""

SUCCESS = """document.getElementById('send').remove();
  const t = document.createElement('div'); t.textContent = 'Wiadomość została wysłana.'; document.body.append(t);"""
REJECTED = """const d = document.createElement('div'); d.setAttribute('role', 'alertdialog');
  d.textContent = 'Błąd: adres "zly@" w polu Do nie został rozpoznany.'; document.body.append(d);"""


class _Settings:
    chrome_path = ""


class LogSafetyTests(unittest.TestCase):
    def test_console_error_never_breaks_sending(self) -> None:
        """Błąd wypisania do konsoli po wysyłce nie może oznaczyć wysłanej wiadomości jako błędnej."""
        from unittest import mock

        from mailer.auto_sender import AutoSender
        from mailer.database import Database

        with tempfile.TemporaryDirectory() as directory:
            sender = AutoSender(Database(Path(directory) / "t.sqlite3"), lambda: None)  # type: ignore[arg-type]
            with mock.patch("builtins.print", side_effect=UnicodeEncodeError("cp1250", "→", 0, 1, "test")):
                sender._log("wysłano → a@example.com")  # nie może rzucić wyjątku


def _browser_path():
    return next((path for path in _chrome_candidates(_Settings()) if path.is_file()), None)  # type: ignore[arg-type]


@unittest.skipUnless(playwright_available() and _browser_path(), "brak Playwright lub Chrome/Edge")
class SendInPageTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        from playwright.sync_api import sync_playwright

        cls.directory = tempfile.TemporaryDirectory()
        cls.playwright = sync_playwright().start()
        cls.browser = cls.playwright.chromium.launch(executable_path=str(_browser_path()), headless=True)

    @classmethod
    def tearDownClass(cls) -> None:
        cls.browser.close()
        cls.playwright.stop()
        cls.directory.cleanup()

    def _page_url(self, name: str, script: str) -> str:
        path = Path(self.directory.name) / f"{name}.html"
        path.write_text(FAKE_COMPOSE % script, encoding="utf-8")
        return path.as_uri()

    def test_clicks_send_and_confirms(self) -> None:
        page = self.browser.new_page()
        send_in_page(page, self._page_url("ok", SUCCESS), pause=lambda _: None)
        self.assertIn("wysłana", page.inner_text("body"))
        page.close()

    def test_gmail_error_dialog_is_reported(self) -> None:
        page = self.browser.new_page()
        with self.assertRaisesRegex(AutoSendError, "nie został rozpoznany"):
            send_in_page(page, self._page_url("blad", REJECTED), pause=lambda _: None)
        page.close()

    def test_missing_send_button(self) -> None:
        page = self.browser.new_page()
        path = Path(self.directory.name) / "pusta.html"
        path.write_text("<html><body>Brak formularza</body></html>", encoding="utf-8")
        with self.assertRaisesRegex(AutoSendError, "Nie znaleziono przycisku"):
            send_in_page(page, path.as_uri(), pause=lambda _: None, timeout_ms=1500)
        page.close()

    def test_login_redirect_blocks_account(self) -> None:
        page = self.browser.new_page()
        page.route("https://accounts.google.com/**", lambda route: route.fulfill(body="<html>login</html>", content_type="text/html"))
        with self.assertRaises(AccountUnavailable):
            send_in_page(page, "https://accounts.google.com/ServiceLogin", pause=lambda _: None)
        page.close()


if __name__ == "__main__":
    unittest.main()
