# API HTTP

Panel (`static/app.js`) komunikuje się z serwerem wyłącznie przez poniższe endpointy. Możesz je też wywoływać sam, np. z `curl` albo skryptu.

## Zasady wspólne

- Adres bazowy: `http://127.0.0.1:8765` (port z `MAILER_PORT`).
- Nagłówek `Host` musi mieć wartość `127.0.0.1:<port>` albo `localhost:<port>`. Inna wartość daje **421 Misdirected Request**.
- Każdy `POST` wymaga nagłówka **`X-CSRF-Token`** z wartością pola `csrf` z `GET /api/state`. Bez niego serwer zwraca **403**. Token zmienia się przy każdym restarcie serwera.
- Większość `POST` przyjmuje `Content-Type: application/json` i obiekt JSON. Dla `/api/check-replies` treść nie jest wymagana.
- Odpowiedzi to JSON w UTF-8:
  - sukces: `{"ok": true, ...}`,
  - błąd: `{"ok": false, "error": "komunikat po polsku"}` z kodem 400 (błąd danych lub stanu), 403 (CSRF) albo 500 (nieoczekiwany wyjątek, którego traceback jest w konsoli serwera).
- Maksymalny rozmiar treści żądania to 2 MB.

Przykład pobrania tokena w bashu:

```bash
U=http://127.0.0.1:8765
T=$(curl -s $U/api/state | python -c "import json,sys; print(json.load(sys.stdin)['csrf'])")
```

## GET

### `GET /` , `/index.html`, `/style.css`, `/app.js`

Pliki panelu. Inne ścieżki zwracają 404.

### `GET /api/health`

```json
{"ok": true, "status": "ready"}
```

### `GET /api/state`

Cały stan potrzebny panelowi.

```json
{
  "ok": true,
  "csrf": "t2Wc…",
  "dry_run": true,
  "send_mode": "auto",
  "delay_seconds": 5,
  "auto": {"running": true, "total": 4, "done": 2, "sent": 2, "failed": 0, "skipped": 0,
           "current": "", "account": "", "next_in": 64, "started_at": "2026-12-01T10:00:00",
           "finished_at": null, "log": ["10:00:03 #4 wysłano -> office@bilans.example.com (Konto 1)"]},
  "auto_ready": true,
  "auto_min_delay": 45,
  "auto_max_delay": 120,
  "daily_limit": 30,
  "workbook_exists": true,
  "workbook_path": "C:\\…\\data\\wiadomosci.xlsx",
  "accounts": [
    {"id": 1, "label": "Sprzedaż", "email": "jan.sprzedaz@example.com", "configured": true, "profile": "C:\\…\\profile\\Sprzedaż"}
  ],
  "messages": [
    {"id": 6, "company": "ACME", "recipient": "a@example.com", "subject": "…", "body": "…",
     "account_id": 3, "status": "pending", "source_row": 7, "created_at": "2026-12-01T21:41:00+01:00",
     "updated_at": "…", "sent_at": null, "replied_at": null, "message_id": null, "error": ""}
  ],
  "stats": {"all": 6, "pending": 2, "opened": 0, "sent": 2, "replied": 1, "error": 0, "test": 1},
  "next_account": 3
}
```

`auto` to postęp zadania wysyłki automatycznej (`next_in` to sekundy do następnej wiadomości, `log` to ostatnie 40 wpisów). `auto_ready` jest `true`, gdy zainstalowano Playwright i znaleziono Chrome/Edge.

`accounts[].configured` jest `true`, gdy konto ma adres **i** hasło aplikacji. Hasło nigdy nie jest zwracane. `messages` są posortowane od najnowszych.

### `GET /api/template`

Pobiera `data/wiadomosci.xlsx` jako załącznik. Jeśli pliku nie ma, najpierw tworzy pusty szablon.

## POST

### `POST /api/import-disk`

Wczytuje `data/wiadomosci.xlsx`.

Żądanie: `{"replace": true}`. Przy `true` usuwa niewysłane wiadomości (`pending`, `test`, `error`) przed importem.

```json
{"ok": true, "added": 6, "skipped": 0, "valid_rows": 6, "validation_errors": ["Wiersz 9: nieprawidłowy e-mail"]}
```

`skipped` to duplikaty, które już są w bazie.

### `POST /api/upload`

Przesyła nowy plik Excela, który **zastępuje** `data/wiadomosci.xlsx`, i od razu go importuje.

- `Content-Type: application/vnd.openxmlformats-officedocument.spreadsheetml.sheet`
- Treść to surowe bajty pliku `.xlsx`.
- `X-Replace-Queue: true|false` (domyślnie `true`).

Plik jest najpierw zapisywany jako `data/upload.tmp.xlsx` i parsowany. Dopiero gdy jest poprawny, podmienia `wiadomosci.xlsx`, więc uszkodzony plik nie nadpisze dobrego.

```bash
curl -X POST $U/api/upload -H "X-CSRF-Token: $T" \
  -H "Content-Type: application/vnd.openxmlformats-officedocument.spreadsheetml.sheet" \
  --data-binary @moje_wiadomosci.xlsx
```

### `POST /api/auto-start` (tryb `auto`)

Żądanie: `{"ids": [1, 2, 3]}` albo `{}`, czyli wszystkie wiadomości możliwe do wysłania (`pending`, `error`, `test`), od najstarszej. Uruchamia wysyłkę w tle i od razu odpowiada:

```json
{"ok": true, "started": true, "total": 12}
```

Postęp odczytujesz z pola `auto` w `GET /api/state`. Błędy: tryb inny niż `auto`, brak Playwright lub przeglądarki, brak wiadomości, wysyłka już trwa.

```bash
curl -X POST $U/api/auto-start -H "X-CSRF-Token: $T" -H "Content-Type: application/json" -d '{}'
```

### `POST /api/auto-stop`

Żądanie: `{}`. Zatrzymuje wysyłkę automatyczną: trwająca przerwa jest przerywana od razu, a wiadomość w trakcie wysyłania zostaje dokończona.

### `POST /api/open-compose` (tryb `browser`)

Żądanie: `{"id": 5}`. Otwiera formularz Gmail w profilu przypisanego konta i ustawia status `opened`.

```json
{"ok": true, "message": "Otwarto wiadomość w profilu Sprzedaż. …", "opened_id": 5,
 "recipient": "a@example.com", "subject": "…", "account": "Sprzedaż"}
```

Błędy: tryb inny niż `browser`, trwa wysyłka automatyczna, wiadomość nie istnieje, jest już `sent`/`replied`, brak przeglądarki albo zbyt długa treść.

### `POST /api/mark-browser-sent` (tryb `browser`)

Żądanie: `{"id": 5}`. Zmienia `opened` na `sent` i ustawia `sent_at`. Jeśli wiadomość nie była `opened`, zwraca błąd 400.

### `POST /api/reset`

Żądanie: `{"id": 5}`. Cofa `error`, `test` albo `opened` do `pending`. Dla innych statusów zwraca `{"ok": true, "changed": false}`.

### `POST /api/send` (tylko tryb `smtp`)

Żądanie: `{"ids": [1, 2, 3]}` albo `{}`, czyli wszystkie wiadomości możliwe do wysłania (`pending`, `error`, `test`), od najstarszej.

- `MAILER_DRY_RUN=true`: nic nie jest wysyłane, status zmienia się na `test`.
- `MAILER_DRY_RUN=false`: każda wiadomość idzie przez SMTP z konta przypisanego w bazie, z przerwą `MAILER_DELAY_SECONDS` między mailami. Błędy są zapisywane per wiadomość i nie przerywają reszty.
- W trybie `browser` endpoint zwraca błąd, a drugie równoległe wywołanie też kończy się błędem.

```json
{"ok": true, "sent": 2, "tested": 0, "failed": 1, "errors": ["#3 / Sprzedaż: (535, b'Username and Password not accepted')"]}
```

> Żądanie trwa, dopóki wszystkie maile nie zostaną wysłane (np. 50 maili × 5 s to ponad 4 minuty).

### `POST /api/check-replies`

Sprawdza przez IMAP odpowiedzi na wszystkie wiadomości `sent`.

```json
{"ok": true, "found": 1, "checked": 12, "errors": ["Marketing: konto nie jest skonfigurowane."]}
```

### `POST /api/open-account`

Żądanie: `{"account_id": 2}`. Otwiera Gmaila w profilu konta (np. żeby się zalogować).

### `POST /api/open-config`

Żądanie: `{}`. Otwiera `.env` w edytorze tekstu na komputerze, na którym działa serwer.
