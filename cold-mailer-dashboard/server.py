from __future__ import annotations

import json
import mimetypes
import secrets
import shutil
import threading
import time
import traceback
import webbrowser
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse

from mailer.auto_sender import AutoSender, playwright_available
from mailer.browser_launcher import find_chromium, open_config_file, open_gmail_compose, open_gmail_profile
from mailer.config import Settings, load_settings
from mailer.database import Database
from mailer.gmail_service import find_replies, send_email
from mailer.xlsx_reader import parse_messages
from mailer.xlsx_writer import ensure_template


STATIC_FILES = {
    "/": "index.html",
    "/index.html": "index.html",
    "/style.css": "style.css",
    "/app.js": "app.js",
}
SEND_LOCK = threading.Lock()


class MailerApplication:
    """Logika aplikacji niezależna od HTTP: kolejka, import, wysyłka, odpowiedzi."""

    def __init__(self) -> None:
        self.settings = load_settings()
        self.db = Database(self.settings.database_path)
        # Losowy token na czas działania serwera. Każde żądanie POST musi go odesłać
        # w nagłówku X-CSRF-Token, więc obca strona nie wywoła akcji panelu.
        self.csrf_token = secrets.token_urlsafe(32)
        # Świeży klon repozytorium nie ma pliku data/wiadomosci.xlsx - tworzymy pusty szablon.
        if ensure_template(self.settings.workbook_path):
            print(f"Utworzono pusty szablon: {self.settings.workbook_path}")
        self.auto = AutoSender(self.db, self._fresh_settings)

    def _fresh_settings(self) -> Settings:
        return load_settings()

    def allowed_hosts(self) -> set[str]:
        port = self.settings.port
        return {f"127.0.0.1:{port}", f"localhost:{port}"}

    def reload_settings(self) -> None:
        self.settings = load_settings()

    def state(self) -> dict[str, object]:
        self.reload_settings()
        messages = self.db.messages()
        pending = next((item for item in reversed(messages) if item["status"] in {"pending", "error", "test"}), None)
        return {
            "csrf": self.csrf_token,
            "dry_run": self.settings.dry_run,
            "send_mode": self.settings.send_mode,
            "delay_seconds": self.settings.delay_seconds,
            "auto": self.auto.snapshot(),
            "auto_ready": playwright_available() and find_chromium(self.settings) is not None,
            "auto_min_delay": self.settings.auto_min_delay,
            "auto_max_delay": self.settings.auto_max_delay,
            "daily_limit": self.settings.daily_limit,
            "workbook_exists": self.settings.workbook_path.exists(),
            "workbook_path": str(self.settings.workbook_path),
            "accounts": [account.public() for account in self.settings.accounts],
            "messages": messages,
            "stats": self.db.stats(),
            "next_account": int(pending["account_id"]) if pending else 1,
        }

    def import_workbook(self, replace_queue: bool) -> dict[str, object]:
        records, errors = parse_messages(self.settings.workbook_path)
        result = self.db.import_records(records, replace_queue=replace_queue)
        return {**result, "validation_errors": errors, "valid_rows": len(records)}

    def send(self, ids: list[int] | None) -> dict[str, object]:
        self.reload_settings()
        if self.settings.send_mode != "smtp":
            raise RuntimeError("Bezpośrednia wysyłka SMTP jest wyłączona. Użyj przycisku Otwórz w Gmailu.")
        if not SEND_LOCK.acquire(blocking=False):
            raise RuntimeError("Wysyłanie już trwa. Poczekaj na jego zakończenie.")
        try:
            messages = self.db.selected_sendable(ids)
            if not messages:
                return {"sent": 0, "tested": 0, "failed": 0, "errors": []}
            sent = tested = failed = 0
            errors: list[str] = []
            accounts = {account.id: account for account in self.settings.accounts}
            for index, message in enumerate(messages):
                if self.settings.dry_run:
                    fake_id = f"<test-{message['id']}@lokalny-mailer>"
                    self.db.set_result(int(message["id"]), "test", mail_message_id=fake_id)
                    tested += 1
                    continue
                account = accounts[int(message["account_id"])]
                try:
                    mail_message_id = send_email(account, message)
                    self.db.set_result(int(message["id"]), "sent", mail_message_id=mail_message_id)
                    sent += 1
                    if index < len(messages) - 1 and self.settings.delay_seconds:
                        time.sleep(self.settings.delay_seconds)
                except Exception as exc:  # network/auth errors need to remain visible in the queue
                    failed += 1
                    description = f"#{message['id']} / {account.label}: {exc}"
                    errors.append(description)
                    self.db.set_result(int(message["id"]), "error", error=str(exc))
            return {"sent": sent, "tested": tested, "failed": failed, "errors": errors}
        finally:
            SEND_LOCK.release()

    def auto_start(self, ids: list[int] | None) -> dict[str, object]:
        self.reload_settings()
        if self.settings.send_mode != "auto":
            raise RuntimeError("Tryb auto nie jest aktywny. Ustaw MAILER_SEND_MODE=auto w pliku .env.")
        return self.auto.start(ids)

    def open_compose(self, message_id: int) -> dict[str, object]:
        self.reload_settings()
        if self.settings.send_mode != "browser":
            raise RuntimeError("Tryb ręczny nie jest aktywny (MAILER_SEND_MODE=browser).")
        if self.auto.running:
            raise RuntimeError("Trwa wysyłka automatyczna. Zatrzymaj ją przed ręczną pracą.")
        message = self.db.message(message_id)
        if message is None:
            raise ValueError("Nie znaleziono wiadomości.")
        if str(message["status"]) not in {"pending", "error", "test", "opened"}:
            raise ValueError("Ta wiadomość nie może zostać ponownie otwarta.")
        account = self.settings.accounts[int(message["account_id"]) - 1]
        result = open_gmail_compose(self.settings, account, message)
        self.db.mark_opened(message_id)
        return {
            "message": result,
            "opened_id": message_id,
            "recipient": message["recipient"],
            "subject": message["subject"],
            "account": account.label,
        }

    def mark_browser_sent(self, message_id: int) -> bool:
        self.reload_settings()
        if self.settings.send_mode != "browser":
            raise RuntimeError("Tryb przeglądarkowy nie jest aktywny.")
        return self.db.mark_browser_sent(message_id)

    def check_replies(self) -> dict[str, object]:
        self.reload_settings()
        sent = self.db.messages(("sent",))
        found = 0
        errors: list[str] = []
        for account in self.settings.accounts:
            account_messages = [item for item in sent if int(item["account_id"]) == account.id]
            if not account_messages:
                continue
            try:
                for message_id, replied_at in find_replies(account, account_messages):
                    self.db.set_replied(message_id, replied_at)
                    found += 1
            except Exception as exc:
                errors.append(f"{account.label}: {exc}")
        return {"found": found, "checked": len(sent), "errors": errors}


APP = MailerApplication()


class RequestHandler(BaseHTTPRequestHandler):
    server_version = "LokalnyMailer/1.1"

    def log_message(self, fmt: str, *args: object) -> None:
        print(f"[{self.log_date_time_string()}] {fmt % args}")

    def _json(self, payload: dict[str, object], status: int = HTTPStatus.OK) -> None:
        body = json.dumps(payload, ensure_ascii=False, default=str).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(body)

    def _error(self, message: str, status: int = HTTPStatus.BAD_REQUEST) -> None:
        self._json({"ok": False, "error": message}, status)

    def _static(self, filename: str) -> None:
        path = APP.settings.root / "static" / filename
        if not path.is_file():
            self.send_error(HTTPStatus.NOT_FOUND)
            return
        content = path.read_bytes()
        mime = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", f"{mime}; charset=utf-8" if mime.startswith("text/") else mime)
        self.send_header("Content-Length", str(len(content)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Security-Policy", "default-src 'self'; style-src 'self'; script-src 'self'; img-src 'self' data:; connect-src 'self'; frame-ancestors 'none'")
        self.end_headers()
        self.wfile.write(content)

    def _body(self, max_bytes: int = 2_000_000) -> bytes:
        try:
            length = int(self.headers.get("Content-Length", "0"))
        except ValueError as exc:
            raise ValueError("Nieprawidłowa długość żądania.") from exc
        if length < 0 or length > max_bytes:
            raise ValueError("Plik jest zbyt duży (maksymalnie 2 MB).")
        return self.rfile.read(length)

    def _json_body(self) -> dict[str, object]:
        if "application/json" not in self.headers.get("Content-Type", ""):
            raise ValueError("Oczekiwano danych JSON.")
        try:
            result = json.loads(self._body().decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise ValueError("Nieprawidłowe dane JSON.") from exc
        if not isinstance(result, dict):
            raise ValueError("Oczekiwano obiektu JSON.")
        return result

    def _require_csrf(self) -> None:
        if not secrets.compare_digest(self.headers.get("X-CSRF-Token", ""), APP.csrf_token):
            raise PermissionError("Nieprawidłowy token bezpieczeństwa. Odśwież stronę.")

    def _host_allowed(self) -> bool:
        """Ochrona przed DNS rebinding: akceptujemy tylko żądania adresowane do 127.0.0.1/localhost."""
        if self.headers.get("Host", "").lower() in APP.allowed_hosts():
            return True
        self.send_error(HTTPStatus.MISDIRECTED_REQUEST, "Invalid Host header")  # linia statusu HTTP musi być w ASCII
        return False

    def do_GET(self) -> None:
        if not self._host_allowed():
            return
        path = urlparse(self.path).path
        if path in STATIC_FILES:
            self._static(STATIC_FILES[path])
            return
        if path == "/api/state":
            self._json({"ok": True, **APP.state()})
            return
        if path == "/api/template":
            workbook = APP.settings.workbook_path
            ensure_template(workbook)
            content = workbook.read_bytes()
            self.send_response(HTTPStatus.OK)
            self.send_header("Content-Type", "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
            self.send_header("Content-Disposition", 'attachment; filename="wiadomosci.xlsx"')
            self.send_header("Content-Length", str(len(content)))
            self.end_headers()
            self.wfile.write(content)
            return
        if path == "/api/health":
            self._json({"ok": True, "status": "ready"})
            return
        self.send_error(HTTPStatus.NOT_FOUND)

    def do_POST(self) -> None:
        if not self._host_allowed():
            return
        path = urlparse(self.path).path
        try:
            self._require_csrf()
            if path == "/api/upload":
                if "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet" not in self.headers.get("Content-Type", ""):
                    raise ValueError("Wybierz plik .xlsx.")
                payload = self._body()
                temporary = APP.settings.data_dir / "upload.tmp.xlsx"
                temporary.write_bytes(payload)
                try:
                    parse_messages(temporary)
                    shutil.move(str(temporary), str(APP.settings.workbook_path))
                finally:
                    temporary.unlink(missing_ok=True)
                replace = self.headers.get("X-Replace-Queue", "true").lower() == "true"
                self._json({"ok": True, **APP.import_workbook(replace)})
                return
            if path == "/api/import-disk":
                data = self._json_body()
                if ensure_template(APP.settings.workbook_path):
                    raise ValueError("Nie było pliku data/wiadomosci.xlsx - utworzono pusty szablon. Uzupełnij go i wczytaj ponownie.")
                self._json({"ok": True, **APP.import_workbook(bool(data.get("replace", True)))})
                return
            if path == "/api/send":
                data = self._json_body()
                raw_ids = data.get("ids")
                ids = [int(value) for value in raw_ids] if isinstance(raw_ids, list) and raw_ids else None
                self._json({"ok": True, **APP.send(ids)})
                return
            if path == "/api/auto-start":
                data = self._json_body()
                raw_ids = data.get("ids")
                ids = [int(value) for value in raw_ids] if isinstance(raw_ids, list) and raw_ids else None
                self._json({"ok": True, **APP.auto_start(ids)})
                return
            if path == "/api/auto-stop":
                self._json_body()
                APP.auto.stop()
                self._json({"ok": True})
                return
            if path == "/api/check-replies":
                self._json({"ok": True, **APP.check_replies()})
                return
            if path == "/api/open-account":
                data = self._json_body()
                account_id = int(data.get("account_id", 0))
                account = next((item for item in APP.settings.accounts if item.id == account_id), None)
                if account is None:
                    raise ValueError("Nieznane konto.")
                message = open_gmail_profile(APP.settings, account)
                self._json({"ok": True, "message": message})
                return
            if path == "/api/open-compose":
                data = self._json_body()
                self._json({"ok": True, **APP.open_compose(int(data.get("id", 0)))})
                return
            if path == "/api/mark-browser-sent":
                data = self._json_body()
                changed = APP.mark_browser_sent(int(data.get("id", 0)))
                if not changed:
                    raise ValueError("Wiadomość nie była oznaczona jako otwarta w Gmailu.")
                self._json({"ok": True, "changed": True})
                return
            if path == "/api/open-config":
                self._json_body()
                open_config_file(APP.settings)
                self._json({"ok": True, "message": "Otwarto plik .env."})
                return
            if path == "/api/reset":
                data = self._json_body()
                changed = APP.db.reset_message(int(data.get("id", 0)))
                self._json({"ok": True, "changed": changed})
                return
            self.send_error(HTTPStatus.NOT_FOUND)
        except PermissionError as exc:
            self._error(str(exc), HTTPStatus.FORBIDDEN)
        except (ValueError, RuntimeError) as exc:
            self._error(str(exc))
        except Exception as exc:
            traceback.print_exc()
            self._error(f"Nieoczekiwany błąd: {exc}", HTTPStatus.INTERNAL_SERVER_ERROR)


def run(open_browser: bool = True) -> None:
    address = (APP.settings.host, APP.settings.port)
    server = ThreadingHTTPServer(address, RequestHandler)
    url = f"http://{APP.settings.host}:{APP.settings.port}"
    print(f"Lokalny Mailer działa: {url}")
    print("Zatrzymanie: Ctrl+C")
    if open_browser:
        threading.Timer(0.8, lambda: webbrowser.open(url)).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nZatrzymano.")
    finally:
        server.server_close()


if __name__ == "__main__":
    run()
