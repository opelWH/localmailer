# Konfiguracja

Cała konfiguracja jest w pliku **`.env`** w głównym folderze projektu. Przy pierwszym uruchomieniu (`uruchom.bat`, `konfiguruj.bat` albo `python start.py`) plik jest kopiowany z `.env.example`.

- Format: `KLUCZ=wartość`, jedna zmienna w wierszu. Wiersze zaczynające się od `#` są komentarzami. **Komentarz na końcu wiersza nie jest obsługiwany** (stałby się częścią wartości). Wartość można ująć w cudzysłów.
- **Zmienne środowiskowe systemu mają pierwszeństwo przed `.env`.** Ułatwia to np. uruchomienie na innym porcie bez edycji pliku: `MAILER_PORT=9000 python start.py`.
- Ustawienia są wczytywane **przy każdym żądaniu**, więc po zmianie `.env` wystarczy odświeżyć panel, bez restartu serwera. Wyjątkiem jest `MAILER_PORT`, który wymaga restartu.
- W panelu przycisk **Konfiguruj** (prawy górny róg) otwiera `.env` w edytorze tekstu.

## Wszystkie zmienne

| Zmienna | Domyślnie | Zakres | Opis |
|---|---|---|---|
| `MAILER_SEND_MODE` | `auto` | `auto` / `browser` / `smtp` | `auto`: przeglądarka sama wypełnia formularz Gmaila i klika „Wyślij”. `browser`: przeglądarka otwiera wypełniony formularz, a „Wyślij” klikasz Ty. `smtp`: wysyłka bez przeglądarki, przez serwer SMTP. Inna wartość jest traktowana jak `auto`. |
| `MAILER_AUTO_MIN_DELAY` | `45` | 5–3600 | Tryb `auto`: najkrótsza przerwa między wiadomościami (sekundy). |
| `MAILER_AUTO_MAX_DELAY` | `120` | 5–3600 | Tryb `auto`: najdłuższa przerwa. Każda przerwa jest losowana z zakresu MIN–MAX. Wartość mniejsza niż MIN jest podnoszona do MIN. |
| `MAILER_DAILY_LIMIT` | `30` | 0–2000 | Tryb `auto`: ile wiadomości jedno konto może wysłać jednego dnia (czas lokalny). `0` oznacza brak limitu. Liczą się statusy `sent` i `replied` z dzisiejszą datą wysyłki. |
| `MAILER_DRY_RUN` | `true` | `true/false`, `tak`, `1`, `yes`, `on` | Działa **tylko w trybie `smtp`**. `true` oznacza, że nic nie jest wysyłane, a status zmienia się na `test`. |
| `MAILER_DELAY_SECONDS` | `5` | 0–60 | Przerwa między mailami w trybie `smtp`. |
| `MAILER_PORT` | `8765` | 1024–65535 | Port panelu. Wartość spoza zakresu jest przycinana do granicy. |
| `ACCOUNT_n_LABEL` | `Konto n` | tekst | Nazwa konta w panelu. Jest też nazwą folderu profilu przeglądarki, jeśli nie ustawisz `CHROME_PROFILE_n`. |
| `ACCOUNT_n_EMAIL` | (puste) | adres | Adres Gmail konta `n` (1, 2, 3). |
| `ACCOUNT_n_APP_PASSWORD` | (puste) | 16 znaków | Hasło aplikacji Google. Spacje są usuwane automatycznie, więc możesz wkleić `abcd efgh ijkl mnop`. |
| `CHROME_PATH` | (wykrywane) | ścieżka | Pełna ścieżka do `chrome.exe` / `msedge.exe` / `chromium`, jeśli automatyczne wykrywanie zawiedzie. |
| `CHROME_PROFILE_n` | (automatycznie) | ścieżka | Własny katalog profilu przeglądarki dla konta `n`. Ścieżka względna liczy się od folderu projektu. |

## Hasło aplikacji Google (do IMAP i SMTP)

Hasło aplikacji jest potrzebne **tylko** do:

- przycisku **Sprawdź odpowiedzi** (IMAP),
- trybu `smtp`.

Tryby `auto` i `browser` wysyłają bez niego, bo korzystają z zalogowanego profilu przeglądarki.

Jak je utworzyć (osobno dla każdego konta):

1. Wejdź na <https://myaccount.google.com/security> i włącz **weryfikację dwuetapową**. Bez niej opcja haseł aplikacji jest niedostępna.
2. Wejdź na <https://myaccount.google.com/apppasswords>.
3. Wpisz nazwę, np. `Lokalny Mailer`, i kliknij **Utwórz**.
4. Skopiuj 16-znakowe hasło do `ACCOUNT_n_APP_PASSWORD` w `.env`.

IMAP w Gmailu jest domyślnie włączony. Jeśli logowanie się nie udaje, sprawdź w Gmailu: *Ustawienia → Przekazywanie i POP/IMAP*.

> Hasło aplikacji daje pełny dostęp do poczty. Trzymaj je tylko w `.env`, nie wklejaj do kodu i nie commituj. Unieważnisz je w tym samym miejscu, w którym zostało utworzone.

Dokumentacja Google: [hasła aplikacji](https://support.google.com/accounts/answer/185833) · [IMAP/SMTP w Gmailu](https://developers.google.com/workspace/gmail/imap/imap-smtp).

## Profile przeglądarki

Każde konto ma własny katalog profilu (`--user-data-dir`). Dzięki temu trzy konta Gmail są zalogowane jednocześnie, a ich ciasteczka i sesje się nie mieszają. **Tryb `auto` używa dokładnie tych samych katalogów**: logujesz się raz przyciskiem **Otwórz Gmail**, a potem Playwright uruchamia Chrome z tym profilem.

> **Ważne w trybie `auto`:** Chrome nie pozwala otworzyć jednego profilu w dwóch procesach naraz. Przed kliknięciem **Wyślij automatycznie** zamknij okna otwarte przyciskiem **Otwórz Gmail**. Inaczej konto zostanie pominięte z komunikatem „Nie można uruchomić profilu…”.

Domyślne położenie:

| System | Katalog |
|---|---|
| Windows | `%LOCALAPPDATA%\LokalnyMailer\profile\<ACCOUNT_n_LABEL>` |
| macOS / Linux | `<projekt>/chromium_profiles/LokalnyMailer/profile/<ACCOUNT_n_LABEL>` |

Znaki niedozwolone w nazwach plików (`<>:"/\|?*`) w etykiecie są zamieniane na `_`.

> Jeśli zmienisz `ACCOUNT_n_LABEL`, powstanie **nowy, pusty profil** i trzeba będzie zalogować się ponownie. Żeby tego uniknąć, ustaw na stałe `CHROME_PROFILE_n`.

Kolejność wyszukiwania przeglądarki (`browser_launcher._chrome_candidates`):

1. `CHROME_PATH` z `.env`,
2. Windows: Chrome, Chromium i Edge w `Program Files`, `Program Files (x86)` oraz `%LOCALAPPDATA%`,
3. macOS: `/Applications/Google Chrome.app`, `Chromium.app`, `Microsoft Edge.app`,
4. Linux: `google-chrome`, `google-chrome-stable`, `chromium`, `chromium-browser`, `microsoft-edge` w `PATH`.

## Przykładowy `.env`

```ini
MAILER_SEND_MODE=auto
MAILER_AUTO_MIN_DELAY=60
MAILER_AUTO_MAX_DELAY=180
MAILER_DAILY_LIMIT=25

MAILER_DRY_RUN=true
MAILER_DELAY_SECONDS=5
MAILER_PORT=8765

ACCOUNT_1_LABEL=Sprzedaż
# W praktyce wpisz tu swoje adresy @gmail.com. Komentarz musi być w osobnym wierszu.
ACCOUNT_1_EMAIL=jan.sprzedaz@example.com
ACCOUNT_1_APP_PASSWORD=abcd efgh ijkl mnop

ACCOUNT_2_LABEL=Marketing
ACCOUNT_2_EMAIL=jan.marketing@example.com
ACCOUNT_2_APP_PASSWORD=

ACCOUNT_3_LABEL=Zapasowe
ACCOUNT_3_EMAIL=
ACCOUNT_3_APP_PASSWORD=
```

Konto bez adresu może dalej dostawać wiadomości z rotacji. Jeśli chcesz pracować na mniejszej liczbie kont, wpisz numer konta w kolumnie `konto` w Excelu.

## Pliki tworzone automatycznie

| Plik | Kiedy powstaje | W Git? |
|---|---|---|
| `.env` | pierwsze uruchomienie | nie (`.gitignore`) |
| `data/wiadomosci.xlsx` | pierwsze uruchomienie (pusty szablon) | nie |
| `data/mailer.sqlite3` (+ `-wal`, `-shm`) | pierwsze uruchomienie | nie |
| `data/upload.tmp.xlsx` | na chwilę przy przeciąganiu pliku | nie |

Żeby zacząć od zera, zamknij panel i usuń `data/mailer.sqlite3*`. Historia wysyłek zniknie.
