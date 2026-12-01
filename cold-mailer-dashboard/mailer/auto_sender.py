"""Tryb auto: przeglądarka sama wypełnia formularz Gmaila i klika "Wyślij".

Jak to działa:
  1. Dla konta przypisanego do wiadomości uruchamiamy prawdziwego Chrome/Edge (zainstalowanego
     na komputerze) z TYM SAMYM profilem, w którym użytkownik zalogował się do Gmaila
     przyciskiem "Otwórz Gmail". Sterowanie odbywa się przez Playwright (protokół DevTools).
  2. Otwieramy formularz nowej wiadomości adresem mail.google.com/...?view=cm&to=&su=&body=,
     więc Gmail sam wpisuje adresata, temat i treść.
  3. Czekamy chwilę (losowo kilka sekund), klikamy przycisk "Wyślij" / "Send" i sprawdzamy,
     czy formularz zniknął bez komunikatu o błędzie.
  4. Między kolejnymi wiadomościami czekamy losowy czas (MAILER_AUTO_MIN_DELAY..MAX_DELAY)
     i pilnujemy dziennego limitu na konto (MAILER_DAILY_LIMIT).

Cała praca z Playwright odbywa się w jednym wątku roboczym, bo synchroniczne API Playwright
nie może być używane z wielu wątków. Serwer HTTP tylko uruchamia zadanie, odczytuje jego
postęp (snapshot) i może poprosić o zatrzymanie.
"""

from __future__ import annotations

import random
import re
import threading
import time
from collections import deque
from datetime import datetime
from typing import Callable

from .browser_launcher import MAX_COMPOSE_URL_LENGTH, find_chromium, gmail_compose_url
from .config import Account, Settings
from .database import Database

SEND_BUTTON_NAME = re.compile(r"^\s*(Wyślij|Send)\b", re.IGNORECASE)
SENT_TOAST = re.compile(r"(wiadomość (została )?wysłana|message sent)", re.IGNORECASE)


class AutoSendError(RuntimeError):
    """Błąd jednej wiadomości (zapisywany przy wiadomości, zadanie idzie dalej)."""


class AccountUnavailable(AutoSendError):
    """Konto nie nadaje się do wysyłki (niezalogowane, profil zajęty) - pomijamy jego wiadomości."""


def playwright_available() -> bool:
    try:
        import playwright.sync_api  # noqa: F401
    except ImportError:
        return False
    return True


def send_in_page(page, url: str, *, pause: Callable[[float], None] = time.sleep,
                 human_pause: tuple[float, float] = (2.0, 5.0), timeout_ms: int = 45_000) -> None:
    """Otwiera formularz w podanej karcie, klika "Wyślij" i potwierdza wysyłkę.

    Rzuca AccountUnavailable, gdy Gmail przekierował do logowania, albo AutoSendError,
    gdy nie udało się kliknąć lub potwierdzić wysyłki.
    """
    from playwright.sync_api import TimeoutError as PlaywrightTimeout

    page.goto(url, wait_until="domcontentloaded", timeout=timeout_ms)
    if "accounts.google.com" in page.url or "ServiceLogin" in page.url:
        raise AccountUnavailable("Profil nie jest zalogowany do Gmaila. Kliknij 'Otwórz Gmail' przy koncie i zaloguj się.")

    button = page.get_by_role("button", name=SEND_BUTTON_NAME).first
    try:
        button.wait_for(state="visible", timeout=timeout_ms)
    except PlaywrightTimeout as exc:
        if "accounts.google.com" in page.url:
            raise AccountUnavailable("Profil nie jest zalogowany do Gmaila.") from exc
        raise AutoSendError("Nie znaleziono przycisku 'Wyślij' w formularzu Gmaila.") from exc

    # Krótka, losowa przerwa: strona kończy się ładować, a użytkownik widzi, co zostanie wysłane.
    pause(random.uniform(*human_pause))
    button.click()

    # Sukces = przycisk "Wyślij" znika i nie pojawia się okno z błędem (np. nieprawidłowy adres).
    try:
        button.wait_for(state="hidden", timeout=20_000)
    except PlaywrightTimeout:
        dialog = page.get_by_role("alertdialog")
        if dialog.count() and dialog.first.is_visible():
            raise AutoSendError("Gmail odrzucił wiadomość: " + " ".join(dialog.first.inner_text().split())[:300])
        raise AutoSendError(
            "Nie udało się potwierdzić wysyłki (formularz nadal otwarty). "
            "Sprawdź folder Wysłane, zanim przywrócisz wiadomość do kolejki."
        )
    dialog = page.get_by_role("alertdialog")
    if dialog.count() and dialog.first.is_visible():
        raise AutoSendError("Gmail zgłosił problem: " + " ".join(dialog.first.inner_text().split())[:300])
    # Komunikat "Wiadomość została wysłana" - tylko informacyjnie, nie każdy widok Gmaila go pokazuje.
    try:
        page.get_by_text(SENT_TOAST).first.wait_for(state="visible", timeout=5_000)
    except PlaywrightTimeout:
        pass


class AutoSender:
    """Zadanie wysyłki w tle z postępem do podglądu w panelu."""

    def __init__(self, db: Database, settings_provider: Callable[[], Settings]):
        self.db = db
        self.settings_provider = settings_provider
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._state = self._empty_state()

    @staticmethod
    def _empty_state() -> dict[str, object]:
        return {
            "running": False, "total": 0, "done": 0, "sent": 0, "failed": 0, "skipped": 0,
            "current": "", "account": "", "next_at": None, "started_at": None, "finished_at": None,
            "log": [],
        }

    # ---------- interfejs dla serwera ----------

    @property
    def running(self) -> bool:
        with self._lock:
            return bool(self._state["running"])

    def snapshot(self) -> dict[str, object]:
        with self._lock:
            state = dict(self._state)
            state["log"] = list(self._state["log"])
        if state["next_at"]:
            state["next_in"] = max(0, round(float(state["next_at"]) - time.time()))
        return state

    def start(self, ids: list[int] | None) -> dict[str, object]:
        if not playwright_available():
            raise RuntimeError("Tryb auto wymaga biblioteki Playwright: pip install playwright")
        settings = self.settings_provider()
        if not find_chromium(settings):
            raise RuntimeError("Nie znaleziono Chrome, Chromium ani Edge. Ustaw CHROME_PATH w pliku .env.")
        messages = self.db.selected_sendable(ids)
        if not messages:
            raise ValueError("Brak wiadomości do wysłania.")
        with self._lock:
            if self._state["running"]:
                raise RuntimeError("Wysyłka automatyczna już trwa.")
            self._state = self._empty_state()
            self._state.update(running=True, total=len(messages), started_at=datetime.now().isoformat(timespec="seconds"))
            self._state["log"] = deque(maxlen=40)
        self._stop.clear()
        self._thread = threading.Thread(target=self._run, args=([int(m["id"]) for m in messages],), daemon=True)
        self._thread.start()
        return {"started": True, "total": len(messages)}

    def stop(self) -> None:
        self._stop.set()
        self._log("Zatrzymywanie po bieżącej wiadomości…")

    # ---------- wątek roboczy ----------

    def _log(self, text: str) -> None:
        """Dopisuje wpis do logu panelu i konsoli. Nigdy nie rzuca wyjątku.

        To ważne: _log jest wołany już PO kliknięciu "Wyślij". Gdyby wypisanie do konsoli
        (np. znak spoza strony kodowej Windows) rzuciło błąd, wysłana wiadomość zostałaby
        oznaczona jako błąd i mogłaby pójść drugi raz.
        """
        line = f"{datetime.now():%H:%M:%S} {text}"
        with self._lock:
            log = self._state["log"]
            if isinstance(log, deque):
                log.append(line)
        try:
            print(f"[auto] {text}", flush=True)
        except Exception:
            pass

    def _update(self, **values: object) -> None:
        with self._lock:
            self._state.update(values)

    def _increment(self, key: str) -> None:
        with self._lock:
            self._state[key] = int(self._state[key]) + 1  # type: ignore[arg-type]

    def _run(self, ids: list[int]) -> None:
        from playwright.sync_api import sync_playwright

        contexts: dict[int, object] = {}
        blocked: dict[int, str] = {}
        first = True
        try:
            with sync_playwright() as playwright:
                for message_id in ids:
                    if self._stop.is_set():
                        break
                    settings = self.settings_provider()
                    message = self.db.message(message_id)
                    if not message or message["status"] not in {"pending", "error", "test"}:
                        self._increment("skipped")
                        self._increment("done")
                        continue
                    account = settings.accounts[int(message["account_id"]) - 1]
                    reason = blocked.get(account.id) or self._limit_reason(settings, account)
                    if reason:
                        self._log(f"#{message_id} pominięta: {reason}")
                        self._increment("skipped")
                        self._increment("done")
                        continue

                    if not first:
                        self._wait_between(settings)
                        if self._stop.is_set():
                            break
                    first = False

                    self._update(current=str(message["recipient"]), account=account.label, next_at=None)
                    try:
                        page = self._page_for(playwright, contexts, settings, account)
                        url = gmail_compose_url(message)
                        if len(url) > MAX_COMPOSE_URL_LENGTH:
                            raise AutoSendError("Treść jest zbyt długa, aby przekazać ją do Gmaila adresem URL.")
                        self.db.mark_opened(message_id)
                        send_in_page(page, url)
                    except AccountUnavailable as exc:
                        blocked[account.id] = str(exc)
                        self.db.set_result(message_id, "error", error=str(exc))
                        self._increment("failed")
                        self._log(f"#{message_id} błąd konta {account.label}: {exc}")
                    except Exception as exc:  # błąd jednej wiadomości nie zatrzymuje kolejki
                        self.db.set_result(message_id, "error", error=str(exc)[:1000])
                        self._increment("failed")
                        self._log(f"#{message_id} błąd: {str(exc)[:200]}")
                    else:
                        # Kliknięcie "Wyślij" się udało - od tej chwili nic nie może zmienić statusu na błąd.
                        self.db.mark_browser_sent(message_id)
                        self._increment("sent")
                        self._log(f"#{message_id} wysłano -> {message['recipient']} ({account.label})")
                    finally:
                        self._increment("done")
                for context in contexts.values():
                    try:
                        context.close()  # type: ignore[attr-defined]
                    except Exception:
                        pass
        except Exception as exc:
            self._log(f"Zadanie przerwane: {exc}")
        finally:
            self._update(running=False, current="", next_at=None, finished_at=datetime.now().isoformat(timespec="seconds"))
            self._log("Koniec wysyłki automatycznej.")

    def _limit_reason(self, settings: Settings, account: Account) -> str:
        if settings.daily_limit and self.db.sent_today(account.id) >= settings.daily_limit:
            return f"{account.label} osiągnęło dzienny limit {settings.daily_limit} wiadomości"
        return ""

    def _wait_between(self, settings: Settings) -> None:
        delay = random.uniform(settings.auto_min_delay, settings.auto_max_delay)
        self._update(next_at=time.time() + delay, current="")
        self._log(f"Przerwa {delay:.0f} s przed następną wiadomością")
        self._stop.wait(delay)

    def _launch(self, playwright, settings: Settings, account: Account):
        executable = find_chromium(settings)
        if not executable:
            raise AccountUnavailable("Nie znaleziono Chrome, Chromium ani Edge.")
        account.chrome_profile.mkdir(parents=True, exist_ok=True)
        try:
            return playwright.chromium.launch_persistent_context(
                str(account.chrome_profile),
                executable_path=str(executable),
                headless=False,
                no_viewport=True,
                args=["--no-first-run", "--no-default-browser-check"],
            )
        except Exception as exc:
            raise AccountUnavailable(
                f"Nie można uruchomić profilu {account.label}. Zamknij okno Chrome tego konta "
                f"(profil nie może być otwarty dwa razy) i spróbuj ponownie. Szczegóły: {str(exc)[:200]}"
            ) from exc

    def _page_for(self, playwright, contexts: dict[int, object], settings: Settings, account: Account):
        """Zwraca kartę w oknie danego konta. Jedno okno na konto, otwarte do końca zadania.

        Jeśli użytkownik zamknął okno w trakcie, uruchamiamy je ponownie.
        """
        for _ in range(2):
            context = contexts.get(account.id)
            if context is None:
                context = self._launch(playwright, settings, account)
                contexts[account.id] = context
            try:
                pages = [page for page in context.pages if not page.is_closed()]  # type: ignore[attr-defined]
                return pages[0] if pages else context.new_page()  # type: ignore[attr-defined]
            except Exception:
                contexts.pop(account.id, None)
                try:
                    context.close()  # type: ignore[attr-defined]
                except Exception:
                    pass
        raise AccountUnavailable(f"Nie udało się otworzyć okna przeglądarki dla {account.label}.")
