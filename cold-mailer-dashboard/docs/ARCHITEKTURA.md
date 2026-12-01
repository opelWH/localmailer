# Architektura

Dokument opisuje, jak zbudowana jest aplikacja: z jakich warstw się składa, co robi każdy moduł, jak płyną dane i dlaczego wybrano takie rozwiązania.

## Widok z góry

```mermaid
flowchart TB
    subgraph Przegladarka["Przeglądarka użytkownika (panel)"]
        UI[static/index.html<br/>static/style.css<br/>static/app.js]
    end

    subgraph Serwer["Python: server.py (127.0.0.1:8765)"]
        H[RequestHandler<br/>routing, CSRF, Host, nagłówki]
        A[MailerApplication<br/>logika biznesowa]
    end

    subgraph Pakiet["Pakiet mailer/"]
        CFG[config.py]
        DB[database.py]
        XR[xlsx_reader.py]
        XW[xlsx_writer.py]
        GS[gmail_service.py]
        BL[browser_launcher.py]
        AS[auto_sender.py<br/>wątek wysyłki]
    end

    UI -- "fetch() JSON + X-CSRF-Token" --> H
    H --> A
    A --> CFG & DB & XR & XW & GS & BL & AS
    AS -- "Playwright (DevTools)" --> CHROME
    DB --> SQL[(data/mailer.sqlite3)]
    XR --> XLSX[data/wiadomosci.xlsx]
    XW --> XLSX
    CFG --> ENV[.env]
    GS -- "IMAP 993 (TLS), opcjonalnie SMTP 465" --> GOOGLE[(Gmail)]
    BL -- "subprocess: chrome --user-data-dir" --> CHROME[Chrome / Edge<br/>3 profile]
    CHROME --> GOOGLE
```

Warstwy są rozdzielone w ten sposób:

- **`RequestHandler`** obsługuje tylko HTTP: parsuje żądanie, sprawdza bezpieczeństwo i zamienia wyjątki na odpowiedzi JSON.
- **`MailerApplication`** wie, *co* zrobić (import, otwarcie, potwierdzenie, odpowiedzi), ale nie wie nic o HTTP.
- **`mailer/*`** to niezależne moduły, które można testować bez serwera (zob. `tests/test_core.py`).

## Moduły

### `start.py`

Punkt startowy. Przełącza konsolę na UTF-8 (polskie znaki w Windowsie) i wywołuje `server.run()`. Flaga `--bez-przegladarki` uruchamia serwer bez otwierania karty.

### `server.py`

- **`MailerApplication`** to jeden obiekt (`APP`) na cały czas działania serwera.
  - `__init__`: wczytuje ustawienia, otwiera bazę, generuje token CSRF (`secrets.token_urlsafe(32)`) i tworzy szablon Excela, jeśli go nie ma.
  - `state()`: komplet danych dla panelu (konta, wiadomości, statystyki, tryb, następne konto w rotacji).
  - `import_workbook()`: parsowanie Excela i zapis do bazy.
  - `open_compose()` / `mark_browser_sent()`: obsługa trybu `browser`.
  - `send()`: tryb `smtp` z blokadą `SEND_LOCK`, żeby dwie wysyłki nie biegły równolegle.
  - `check_replies()`: dla każdego konta wywołuje `find_replies()`. Błąd jednego konta nie przerywa sprawdzania pozostałych.
- **`RequestHandler(BaseHTTPRequestHandler)`**
  - `_host_allowed()`: przepuszcza tylko nagłówek `Host` równy `127.0.0.1:<port>` lub `localhost:<port>`, inaczej odpowiada 421.
  - `_require_csrf()`: porównanie tokena w stałym czasie (`secrets.compare_digest`).
  - `_static()`: serwuje 3 pliki z białej listy `STATIC_FILES` z nagłówkami CSP, `X-Frame-Options` i `nosniff`. Inne ścieżki do plików nie istnieją, więc nie ma ryzyka path traversal.
  - `_body()`: limit 2 MB na żądanie.
  - Wyjątki są mapowane tak: `PermissionError` → 403, `ValueError`/`RuntimeError` → 400 z polskim komunikatem, inne → 500 i traceback w konsoli.
- **`ThreadingHTTPServer`**: każde żądanie dostaje osobny wątek, więc długie sprawdzanie IMAP nie blokuje odświeżania panelu.

### `mailer/auto_sender.py` (tryb auto)

Serce trybu `auto`: przeglądarka sama wysyła wiadomości.

- **`send_in_page(page, url)`** obsługuje jedną wiadomość w jednej karcie:
  1. `page.goto(url)`, czyli formularz `view=cm` z wypełnionymi polami,
  2. wykrycie przekierowania na `accounts.google.com` (rzuca `AccountUnavailable`),
  3. `page.get_by_role("button", name=re.compile(r"^\s*(Wyślij|Send)\b"))`, czyli przycisk szukany po roli ARIA, a nie po klasach CSS Gmaila,
  4. losowa pauza 2–5 s, potem `click()`,
  5. sukces, gdy przycisk zniknie (`wait_for(state="hidden")`) i nie ma `role="alertdialog"`; w przeciwnym razie `AutoSendError` z treścią komunikatu Gmaila.

  Funkcja nie zna bazy ani wątków, więc testy wywołują ją na lokalnej stronie HTML udającej Gmaila.
- **`AutoSender`** to zadanie w tle:
  - `start(ids)` sprawdza warunki, pobiera wiadomości i uruchamia `threading.Thread(daemon=True)`,
  - `_run()` w jednym wątku otwiera `sync_playwright()` (synchroniczne API Playwright nie może być używane z wielu wątków) i przechodzi po wiadomościach: limit dzienny, przerwa, okno konta, `send_in_page`, zapis statusu,
  - jedno okno na konto (`launch_persistent_context(profil, executable_path=Chrome)`), otwarte do końca zadania; zamknięte w trakcie jest uruchamiane ponownie (`_page_for`),
  - `AccountUnavailable` (niezalogowany, profil zajęty) blokuje tylko to konto do końca zadania, a inny błąd dotyczy tylko jednej wiadomości,
  - status `sent` jest zapisywany w gałęzi `else` bloku `try`, czyli **tylko** po udanym kliknięciu i poza zasięgiem `except`. Żaden późniejszy błąd (np. przy wypisywaniu logu) nie może oznaczyć wysłanej wiadomości jako błędnej,
  - przerwy to `threading.Event.wait(delay)`, więc **Zatrzymaj** (`stop()`) przerywa je natychmiast,
  - `snapshot()` zwraca kopię postępu chronioną `threading.Lock`, którą odczytuje `GET /api/state`.

### `mailer/config.py`

- `ensure_env_file()` kopiuje `.env.example` do `.env`, jeśli `.env` nie istnieje.
- `_load_env_file()` to minimalny parser `.env` (bez biblioteki python-dotenv).
- `Account` (dataclass, `frozen=True`) zawiera `id`, `label`, `email`, `app_password` i `chrome_profile`. Metoda `public()` zwraca dane dla frontendu **bez hasła**.
- `Settings` (dataclass, `frozen=True`) zawiera wszystkie ustawienia. Wartości liczbowe są przycinane do bezpiecznych zakresów (`_int(value, default, min, max)`).

### `mailer/database.py`

SQLite w trybie **WAL** (`PRAGMA journal_mode=WAL`), żeby odczyty z panelu nie blokowały zapisów. Każda operacja otwiera krótkie połączenie w bloku `with connection:`, więc jest automatycznie zatwierdzana albo wycofywana.

Schemat:

```sql
CREATE TABLE messages (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    fingerprint TEXT NOT NULL UNIQUE,      -- SHA-256(email ␟ temat ␟ treść), małe litery
    company     TEXT NOT NULL DEFAULT '',
    recipient   TEXT NOT NULL,
    subject     TEXT NOT NULL,
    body        TEXT NOT NULL,
    account_id  INTEGER NOT NULL CHECK(account_id BETWEEN 1 AND 3),
    status      TEXT NOT NULL DEFAULT 'pending',  -- pending|opened|sent|replied|test|error
    source_row  INTEGER,                   -- numer wiersza w Excelu
    created_at  TEXT NOT NULL,             -- ISO 8601 ze strefą czasową
    updated_at  TEXT NOT NULL,
    sent_at     TEXT,
    replied_at  TEXT,
    message_id  TEXT,                      -- Message-ID (tylko SMTP)
    error       TEXT NOT NULL DEFAULT ''   -- max 1000 znaków
);
CREATE INDEX idx_messages_status  ON messages(status);
CREATE INDEX idx_messages_account ON messages(account_id);
```

Najważniejsze reguły są zapisane bezpośrednio w zapytaniach SQL (warunki `WHERE status IN (...)`), więc nie da się ich obejść z panelu:

| Operacja | Dozwolona dla statusów |
|---|---|
| `mark_opened` | `pending`, `error`, `test`, `opened` |
| `mark_browser_sent` | tylko `opened` |
| `reset_message` (↺) | `error`, `test`, `opened` (nigdy `sent`/`replied`) |
| `set_replied` | tylko `sent` |
| `import_records(replace_queue=True)` usuwa | `pending`, `error`, `test` |

**Rotacja:** `account_id = (index % 3) + 1`, gdzie `index` to pozycja wśród poprawnych wierszy. Kolumna `konto` akceptuje `1`, `konto 1`, `konto1` itd.

**Duplikaty:** `INSERT OR IGNORE` w połączeniu z `fingerprint UNIQUE`. Separator `␟` (U+241F) nie występuje w normalnym tekście, więc `("a", "bc")` i `("ab", "c")` dają różne odciski.

### `mailer/xlsx_reader.py`

Plik `.xlsx` to archiwum ZIP. Parser czyta z niego:

1. `xl/workbook.xml`, żeby znaleźć pierwszy arkusz i jego `r:id`,
2. `xl/_rels/workbook.xml.rels`, żeby zamienić `r:id` na ścieżkę pliku arkusza,
3. `xl/sharedStrings.xml`, czyli wspólną tabelę tekstów (Excel trzyma w niej większość komórek tekstowych),
4. sam arkusz, komórka po komórce. Obsługuje typy `s` (shared string), `inlineStr` i liczby. Puste kolumny w środku wiersza są odtwarzane z adresu komórki (`C5` → kolumna 2).

Nagłówki są normalizowane (`_normalize_header`): małe litery, usunięte polskie znaki (w tym `ł`, które nie rozkłada się w Unicode NFKD), a każdy ciąg znaków niebędących literą lub cyfrą jest zamieniany na `_`. Dzięki temu `"Treść wiadomości"`, `"E-mail"` i `"adres email"` trafiają do tych samych aliasów.

Walidacja e-maila (`^[^\s@]+@[^\s@]+\.[^\s@]+$`) jest celowo prosta: odrzuca oczywiste błędy (brak `@`, spacje, brak domeny), a resztę zostawia Gmailowi.

### `mailer/xlsx_writer.py`

Lustrzane odbicie readera: składa minimalny, poprawny plik `.xlsx` (`[Content_Types].xml`, relacje, `workbook.xml`, `styles.xml`, arkusze). Komórki są zapisywane jako `inlineStr`, więc nie trzeba budować tabeli shared strings. Tekst jest escapowany (`xml.sax.saxutils.escape`), a znaki sterujące niedozwolone w XML są usuwane. Plik powstaje najpierw jako `*.tmp.xlsx` i dopiero potem jest podmieniany (`Path.replace`), więc przerwany zapis nie uszkodzi istniejącego pliku.

Zgodność jest sprawdzana testami (zapis, a potem odczyt własnym parserem) oraz biblioteką openpyxl.

### `mailer/gmail_service.py`

- `send_email()`: `EmailMessage` (UTF-8, zwykły tekst) z własnym `Message-ID` (`make_msgid(domain=…)`), zapamiętanym w bazie do późniejszego dopasowania odpowiedzi. Połączenie przez `SMTP_SSL` z domyślnym kontekstem TLS (weryfikacja certyfikatu).
- `find_replies()`: opis algorytmu jest w README, w sekcji [Wykrywanie odpowiedzi](../README.md#wykrywanie-odpowiedzi-imap).
- `imap_date()`: data `01-Dec-2026` budowana ręcznie, bo `strftime("%b")` zależy od języka systemu.
- `normalize_subject()`: dekoduje nagłówki MIME (`=?utf-8?q?…?=`), zamienia na małe litery, w pętli usuwa przedrostki `re`, `fw`, `fwd`, `odp`, `sv`, `aw` i scala białe znaki.

### `mailer/browser_launcher.py`

- `find_chromium()` szuka przeglądarki według listy z [KONFIGURACJA.md](KONFIGURACJA.md#profile-przeglądarki).
- `gmail_compose_url()` buduje adres `https://mail.google.com/mail/u/0/?view=cm&fs=1&to=…&su=…&body=…` (`urlencode`, więc polskie znaki i nowe linie są bezpieczne).
- `open_gmail_compose()` sprawdza długość adresu (`MAX_COMPOSE_URL_LENGTH = 30 000`, przez limit linii poleceń Windows) **przed** uruchomieniem przeglądarki, a potem wywołuje `subprocess.Popen([...])` z listą argumentów (bez `shell=True`, więc treść maila nie może wstrzyknąć polecenia).
- `open_config_file()` otwiera `.env` w domyślnym edytorze (`os.startfile`, `open -t` albo `xdg-open`).

### `static/app.js` (frontend)

- Stan aplikacji to jeden obiekt `app` (`state`, `csrf`, `filter`, `browserQueue`, `currentBrowserMessage`).
- Po każdej akcji panel woła `refresh()`, czyli `GET /api/state`, i rysuje widok od nowa (`render()`). Źródłem prawdy jest zawsze serwer.
- **Kolejka przeglądarkowa:** `sendSelected()` zapisuje identyfikatory w `browserQueue`, a `openNextCompose()` otwiera pierwszy z nich i pokazuje dialog. `resolveCompose(true/false)` zapisuje wynik i otwiera następny. Kolejka żyje tylko w pamięci karty: zamknięcie dialogu ją czyści, a status `opened` w bazie zostaje (↺ cofa go do kolejki).
- Wszystkie elementy powstają przez `document.createElement` i `textContent`, nigdy przez `innerHTML`, co chroni przed XSS z treści Excela.
- `<dialog>` + `showModal()` to natywne okna modalne.

## Przepływ: wysyłka automatyczna

```mermaid
sequenceDiagram
    actor U as Użytkownik
    participant P as Panel (app.js)
    participant S as server.py
    participant W as AutoSender (wątek)
    participant D as SQLite
    participant C as Chrome (profil konta)
    participant G as Gmail

    U->>P: „Wyślij automatycznie” + potwierdzenie
    P->>S: POST /api/auto-start
    S->>W: start(ids)
    S-->>P: {started, total}
    loop każda wiadomość
        W->>D: limit dzienny konta?
        W->>C: launch_persistent_context (raz na konto)
        W->>D: status = opened
        W->>C: goto(formularz view=cm)
        C->>G: formularz z wypełnionymi polami
        W->>C: pauza 2–5 s, klik „Wyślij”
        C->>G: wysyłka z sesji użytkownika
        W->>C: przycisk zniknął? brak alertdialog?
        W->>D: status = sent (lub error z opisem)
        W->>W: losowa przerwa MIN–MAX
    end
    P->>S: GET /api/state co 2 s (pasek postępu, log)
```

## Przepływ: tryb ręczny (`browser`)

```mermaid
sequenceDiagram
    actor U as Użytkownik
    participant P as Panel (app.js)
    participant S as server.py
    participant D as SQLite
    participant C as Chrome (profil konta)
    participant G as Gmail

    U->>P: „Otwórz w Gmailu”
    P->>S: POST /api/open-compose {id}
    S->>D: SELECT wiadomość, sprawdź status
    S->>C: Popen(chrome --user-data-dir=… URL formularza)
    S->>D: status = opened
    S-->>P: {recipient, subject, account}
    P->>U: dialog „Sprawdź i wyślij w Gmailu”
    C->>G: formularz z wypełnionymi polami
    U->>G: klik „Wyślij”
    U->>P: „Wysłane - następna”
    P->>S: POST /api/mark-browser-sent {id}
    S->>D: status = sent (tylko jeśli opened)
    P->>S: POST /api/open-compose {następne id}
```

## Decyzje projektowe

| Decyzja | Alternatywa | Powód |
|---|---|---|
| Wysyłka przez interfejs Gmaila w przeglądarce | SMTP / Gmail API | Mail wychodzi z sesji, w której użytkownik normalnie pracuje, bez haseł aplikacji i OAuth do wysyłki. Trafia do „Wysłanych” jak każdy inny. |
| Playwright + zainstalowany Chrome | Selenium / przeglądarka pobierana przez Playwright | `launch_persistent_context` z `executable_path` używa istniejących profili z zalogowanym Gmailem. Locatory po rolach ARIA są odporne na zmiany klas CSS. |
| Losowe przerwy i limit dzienny | stałe tempo / brak limitu | Tempo zbliżone do ręcznej pracy i ochrona konta przed zbyt dużą wysyłką jednego dnia. |
| Rdzeń bez zależności | Flask + openpyxl + python-dotenv | Jedyna zależność to Playwright, i tylko do trybu auto. Tryb ręczny i IMAP działają na samej bibliotece standardowej. |
| SQLite zamiast zapisu do Excela | aktualizacja kolumny „status” w xlsx | Transakcje, brak konfliktu z otwartym Excelem, historia przetrwa podmianę pliku. |
| Hasło aplikacji zamiast OAuth | OAuth 2.0 (Gmail API) | OAuth wymaga projektu w Google Cloud i ekranu zgody. Dla narzędzia lokalnego hasło aplikacji jest wystarczające, a w razie potrzeby można je unieważnić. |
| 3 konta na sztywno | dowolna liczba | Prostszy interfejs (3 karty, pasek rotacji) i schemat bazy. Rozszerzenie wymaga zmiany w `config.py`, `database.py` (CHECK) i CSS. |
| Serwer tylko na 127.0.0.1 | 0.0.0.0 | Panel ma dostęp do skrzynek pocztowych, więc nie może być widoczny w sieci lokalnej. |

## Możliwe rozszerzenia

- Zmienne w treści (`{firma}`, `{imie}`) podstawiane z dodatkowych kolumn Excela.
- Eksport historii do CSV lub XLSX (`xlsx_writer` jest gotowy).
- Dowolna liczba kont i inny dostawca SMTP/IMAP (stałe w `gmail_service.py` przeniesione do `.env`).
- Okno godzin wysyłki (np. tylko 9:00–17:00) i automatyczne wznawianie następnego dnia po limicie.
- OAuth 2.0 zamiast haseł aplikacji.
