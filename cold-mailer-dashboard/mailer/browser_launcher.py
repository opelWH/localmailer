"""Uruchamianie Chrome / Chromium / Edge w osobnych profilach i otwieranie formularza Gmail.

Każde konto Gmail ma własny katalog profilu przeglądarki (--user-data-dir), więc
trzy konta są zalogowane jednocześnie i nie mieszają się ciasteczka ani sesje.
Formularz nowej wiadomości otwieramy adresem https://mail.google.com/mail/?view=cm&...,
który Gmail wypełnia polami to / su (temat) / body (treść).
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import webbrowser
from pathlib import Path
from urllib.parse import urlencode

from .config import Account, Settings

# Windows ogranicza długość linii poleceń do 32 767 znaków. Adres z treścią maila
# (zakodowany procentowo, polskie znaki zajmują po 6 znaków) musi się w tym zmieścić.
MAX_COMPOSE_URL_LENGTH = 30_000

_LINUX_COMMANDS = (
    "google-chrome",
    "google-chrome-stable",
    "chromium",
    "chromium-browser",
    "microsoft-edge",
    "microsoft-edge-stable",
)
_MAC_APPS = (
    "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
    "/Applications/Chromium.app/Contents/MacOS/Chromium",
    "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge",
)


def _chrome_candidates(settings: Settings) -> list[Path]:
    values: list[Path] = []
    if settings.chrome_path:
        values.append(Path(settings.chrome_path).expanduser())
    # Windows: typowe katalogi instalacji
    for variable in ("PROGRAMFILES", "PROGRAMFILES(X86)", "LOCALAPPDATA"):
        base = os.environ.get(variable)
        if base:
            values.extend(
                [
                    Path(base) / "Google" / "Chrome" / "Application" / "chrome.exe",
                    Path(base) / "Chromium" / "Application" / "chrome.exe",
                    Path(base) / "Microsoft" / "Edge" / "Application" / "msedge.exe",
                ]
            )
    # macOS
    if sys.platform == "darwin":
        values.extend(Path(item) for item in _MAC_APPS)
    # Linux i inne systemy z przeglądarką w PATH
    for command in _LINUX_COMMANDS:
        found = shutil.which(command)
        if found:
            values.append(Path(found))
    return values


def find_chromium(settings: Settings) -> Path | None:
    return next((path for path in _chrome_candidates(settings) if path.is_file()), None)


def _launch(executable: Path, profile: Path, url: str) -> None:
    profile.mkdir(parents=True, exist_ok=True)
    subprocess.Popen(
        [
            str(executable),
            f"--user-data-dir={profile}",
            "--no-first-run",
            "--no-default-browser-check",
            url,
        ],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        creationflags=getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0),
    )


def open_gmail_profile(settings: Settings, account: Account) -> str:
    executable = find_chromium(settings)
    if not executable:
        webbrowser.open("https://mail.google.com/")
        return "Nie znaleziono Chromium; Gmail otwarto w domyślnej przeglądarce."
    _launch(executable, account.chrome_profile, "https://mail.google.com/")
    return f"Otwarto osobny profil: {account.label}."


def gmail_compose_url(message: dict[str, object]) -> str:
    query = urlencode(
        {
            "view": "cm",
            "fs": "1",
            "to": str(message.get("recipient", "")),
            "su": str(message.get("subject", "")),
            "body": str(message.get("body", "")),
        }
    )
    return f"https://mail.google.com/mail/u/0/?{query}"


def open_gmail_compose(settings: Settings, account: Account, message: dict[str, object]) -> str:
    url = gmail_compose_url(message)
    if len(url) > MAX_COMPOSE_URL_LENGTH:
        raise ValueError(
            "Treść wiadomości jest zbyt długa, aby przekazać ją do Gmaila adresem URL "
            f"({len(url)} > {MAX_COMPOSE_URL_LENGTH} znaków po zakodowaniu). Skróć treść."
        )
    executable = find_chromium(settings)
    if not executable:
        raise RuntimeError("Nie znaleziono Chrome, Chromium ani Edge. Ustaw CHROME_PATH w pliku .env.")
    _launch(executable, account.chrome_profile, url)
    return f"Otwarto wiadomość w profilu {account.label}. Sprawdź ją i kliknij Wyślij w Gmailu."


def open_config_file(settings: Settings) -> None:
    path = settings.root / ".env"
    if os.name == "nt":
        os.startfile(path)  # type: ignore[attr-defined]
    elif sys.platform == "darwin":
        subprocess.Popen(["open", "-t", str(path)])
    else:
        opener = shutil.which("xdg-open")
        if opener:
            subprocess.Popen([opener, str(path)])
        else:
            webbrowser.open(path.as_uri())
