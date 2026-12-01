# Historia zmian

## 1.1.0 (2026-12-01)

### Najważniejsze: tryb auto
- Nowy domyślny tryb `MAILER_SEND_MODE=auto`: przeglądarka (Playwright + zainstalowany Chrome/Edge z profilem konta) sama otwiera formularz Gmaila, klika „Wyślij” i sprawdza wynik. Wysyłka bez SMTP.
- Losowe przerwy między wiadomościami (`MAILER_AUTO_MIN_DELAY`, `MAILER_AUTO_MAX_DELAY`) i dzienny limit na konto (`MAILER_DAILY_LIMIT`).
- Panel: przycisk **Wyślij automatycznie**, pasek postępu, log na żywo, **Zatrzymaj**.
- API: `POST /api/auto-start`, `POST /api/auto-stop`, pole `auto` w `/api/state`.
- Testy kliknięcia na lokalnej stronie udającej Gmaila.

### Naprawione
- Świeży klon repozytorium nie miał pliku `data/wiadomosci.xlsx`, więc „Pobierz szablon” zwracał 404, a „Wczytaj plik z folderu” kończył się błędem. Szablon tworzy się teraz automatycznie przy starcie.
- Nagłówek `E-mail` (z myślnikiem) i inne nagłówki ze znakami interpunkcyjnymi nie były rozpoznawane. Normalizacja zamienia teraz każdy znak niebędący literą lub cyfrą na `_` i obsługuje literę `ł`.
- Data w zapytaniu IMAP `SINCE` nie zależy już od języka systemu (`strftime("%b")`).
- Polskie znaki w konsoli Windows (`uruchom.bat` ustawia UTF-8, `start.py` przełącza strumienie).

### Dodane
- `mailer/xlsx_writer.py`: generator plików `.xlsx` bez zależności. Zastępuje skrypt Node.js, który używał niepublicznej paczki.
- `tools/utworz_szablon.py` i `tools/dane_demo.py` oraz `examples/przyklad_wiadomosci.xlsx`.
- Ochrona przed DNS rebinding: sprawdzanie nagłówka `Host` (HTTP 421).
- Czytelny błąd dla zbyt długiej treści w trybie `browser` (limit linii poleceń Windows), sprawdzany przed uruchomieniem przeglądarki.
- Wykrywanie Chrome/Chromium/Edge na macOS i Linuksie oraz `uruchom.sh`.
- Flaga `python start.py --bez-przegladarki`.
- Dokumentacja w `docs/` (architektura, konfiguracja, API, rozwiązywanie problemów) i zrzuty ekranu.
- Nowe testy (łącznie 18) oraz GitHub Actions (Windows + Ubuntu, Python 3.10 i 3.13).
- Licencja MIT.

### Zmienione
- `.gitignore` wyklucza cały folder `data/` (lista odbiorców to dane osobowe).

## 1.0.0 (2026-08-09)

- Pierwsza wersja: import z Excela, rotacja 3 kont Gmail, tryb przeglądarkowy z ręcznym potwierdzeniem, opcjonalny SMTP z trybem testowym, wykrywanie odpowiedzi przez IMAP, historia w SQLite.
