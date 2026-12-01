# Lokalny Mailer: przeglądarka sama wysyła spersonalizowane maile z kilku kont Gmail

![Python](https://img.shields.io/badge/Python-3.10%2B-3776AB?logo=python&logoColor=white)
![Playwright](https://img.shields.io/badge/Playwright-prawdziwy_Chrome-2EAD33?logo=playwright&logoColor=white)
![Bez SMTP](https://img.shields.io/badge/wysy%C5%82ka-bez_SMTP-orange)
![SQLite](https://img.shields.io/badge/SQLite-baza_lokalna-003B57?logo=sqlite&logoColor=white)
![Licencja](https://img.shields.io/badge/licencja-MIT-blue)

Lokalna aplikacja (działa tylko na `127.0.0.1`), która wysyła serię **indywidualnych** maili z **trzech kont Gmail na zmianę**, **przez prawdziwą przeglądarkę, a nie przez SMTP**.

Wiadomości wpisujesz do Excela. Po kliknięciu **Wyślij automatycznie** program dla każdej wiadomości:

1. uruchamia **Twojego Chrome (albo Edge)** z profilem, w którym jesteś zalogowany do danego Gmaila,
2. otwiera formularz **„Nowa wiadomość”** z wpisanym adresatem, tematem i treścią,
3. czeka kilka sekund i **sam klika „Wyślij”**, tak jak zrobiłby to człowiek,
4. sprawdza, czy formularz zniknął bez błędu, i zapisuje wynik,
5. robi **losową przerwę** (domyślnie 45–120 s) i przechodzi do następnej wiadomości, **na kolejnym koncie** (rotacja 1 → 2 → 3).

Dla Gmaila wygląda to jak zwykła wysyłka z interfejsu webowego. Mail wychodzi z Twojej przeglądarki i Twojej sesji, ląduje w folderze „Wysłane” jak każdy inny, a nie ma logowania przez SMTP ani masowej wysyłki w tle. Panel prowadzi kolejkę, pilnuje dziennego limitu na konto, zapisuje historię w SQLite i przez IMAP sprawdza, kto odpisał.

![Panel - wysyłka automatyczna w toku](docs/screenshots/panel.png)

<sub>Zrzut ekranu z danymi demonstracyjnymi (domena `example.com`, wygenerowane przez `tools/dane_demo.py`).</sub>

---

## Spis treści

1. [Co potrafi](#co-potrafi)
2. [Technologie: co i dlaczego](#technologie-co-i-dlaczego)
3. [Szybki start](#szybki-start)
4. [Jak działa automatyczna wysyłka](#jak-działa-automatyczna-wysyłka)
5. [Tryby pracy](#tryby-pracy)
6. [Statusy wiadomości](#statusy-wiadomości)
7. [Format pliku Excel](#format-pliku-excel)
8. [Wykrywanie odpowiedzi (IMAP)](#wykrywanie-odpowiedzi-imap)
9. [Struktura projektu](#struktura-projektu)
10. [Bezpieczeństwo i prywatność](#bezpieczeństwo-i-prywatność)
11. [Testy](#testy)
12. [Ograniczenia](#ograniczenia)
13. [Odpowiedzialne użycie](#odpowiedzialne-użycie)

Szczegóły są w folderze [`docs/`](docs/):

| Dokument | Zawartość |
|---|---|
| [docs/ARCHITEKTURA.md](docs/ARCHITEKTURA.md) | moduły, przepływ danych, schemat bazy, decyzje projektowe |
| [docs/KONFIGURACJA.md](docs/KONFIGURACJA.md) | wszystkie zmienne `.env`, profile przeglądarki, hasła aplikacji |
| [docs/API.md](docs/API.md) | opis każdego endpointu HTTP z przykładami |
| [docs/ROZWIAZYWANIE_PROBLEMOW.md](docs/ROZWIAZYWANIE_PROBLEMOW.md) | typowe błędy i ich rozwiązania |

---

## Co potrafi

- **Wysyłka przez przeglądarkę, bez SMTP:** sterowany przez Playwright prawdziwy Chrome/Edge z Twoim zalogowanym profilem sam wypełnia formularz Gmaila i klika „Wyślij”.
- **Trzy konta Gmail na zmianę:** każde konto ma osobny profil przeglądarki, więc trzy sesje są zalogowane jednocześnie i się nie mieszają. Kolejne wiersze Excela trafiają do kolejnych kont, a w kolumnie `konto` możesz też wskazać konto ręcznie.
- **Ludzkie tempo:** losowa przerwa kilka sekund przed kliknięciem i losowa przerwa między wiadomościami (`MAILER_AUTO_MIN_DELAY`–`MAILER_AUTO_MAX_DELAY`).
- **Dzienny limit na konto** (`MAILER_DAILY_LIMIT`, domyślnie 30). Wiadomości ponad limit są pomijane i czekają w kolejce na następny dzień.
- **Sprawdzanie wyniku:** sukces jest zapisywany dopiero, gdy formularz zniknie bez komunikatu o błędzie. Błąd Gmaila (np. nierozpoznany adres) trafia do kolumny błędu przy wiadomości.
- **Postęp na żywo w panelu:** pasek postępu, licznik wysłanych, błędów i pominiętych, czas do następnej wiadomości, log i przycisk **Zatrzymaj**.
- **Odporność:** niezalogowane konto albo zajęty profil wyłącza tylko to konto, a pozostałe wysyłają dalej. Zamknięte w trakcie okno przeglądarki zostaje otwarte ponownie.
- **Import z Excela (.xlsx)** z walidacją (błędny e-mail, brak tematu lub treści) i **ochroną przed duplikatami**.
- **Sprawdzanie odpowiedzi przez IMAP:** tylko do odczytu, bez oznaczania maili jako przeczytanych.
- **Historia w SQLite:** status, data wysyłki, data odpowiedzi i treść błędu dla każdej wiadomości.
- **Tryb ręczny** (przeglądarka wypełnia formularz, a „Wyślij” klikasz Ty) i opcjonalny **tryb SMTP**.
- Działa na **Windows, macOS i Linux**. Na Windows są gotowe pliki `.bat`.

## Technologie: co i dlaczego

| Warstwa | Użyte | Dlaczego |
|---|---|---|
| Automatyzacja przeglądarki | **Playwright** (`launch_persistent_context` + `executable_path`) | Steruje **zainstalowanym** Chrome/Edge z Twoim profilem, więc działa tam, gdzie już jesteś zalogowany do Gmaila. Nie trzeba pobierać osobnej przeglądarki (`playwright install`). |
| Wyszukiwanie przycisku | `get_by_role("button", name=/^(Wyślij\|Send)/)` | Szuka przycisku po roli i nazwie dostępności (ARIA), a nie po klasach CSS Gmaila, które często się zmieniają. Działa w polskim i angielskim Gmailu. |
| Wypełnianie formularza | adres `mail.google.com/mail/u/0/?view=cm&to=…&su=…&body=…` | Oficjalny sposób otwierania nowej wiadomości z wypełnionymi polami. Gmail sam wpisuje adresata, temat i treść. |
| Wątek wysyłki | `threading.Thread` + `threading.Event` | Wysyłka trwa minuty, więc działa w tle. Panel odczytuje postęp, a „Zatrzymaj” przerywa nawet trwającą przerwę. |
| Serwer HTTP | `http.server.ThreadingHTTPServer` (biblioteka standardowa) | Aplikacja jest lokalna i jednoosobowa, więc framework byłby zbędną zależnością. |
| Baza danych | `sqlite3`, tryb WAL | Jeden plik, transakcje, zapis po każdej zmianie statusu. |
| Excel | `zipfile` + `xml.etree` (własny parser i generator) | Plik `.xlsx` to ZIP z XML-ami, więc openpyxl nie jest potrzebny. |
| Odpowiedzi | `imaplib.IMAP4_SSL` → `imap.gmail.com:993` | Tylko nagłówki (`BODY.PEEK`), skrzynka w trybie `readonly`. |
| Frontend | HTML + CSS + vanilla JavaScript | Trzy pliki bez kroku budowania. |
| Testy / CI | `unittest`, GitHub Actions (Windows + Ubuntu) | Testy kliknięcia działają na lokalnej stronie udającej Gmaila, więc nic nie jest wysyłane. |

Jedyna zewnętrzna biblioteka to **Playwright** (tylko do trybu auto). Reszta to biblioteka standardowa Pythona.

## Szybki start

### Wymagania

- **Python 3.10 lub nowszy** (`python --version`). Na Windows przy instalacji zaznacz „Add python.exe to PATH”.
- **Google Chrome albo Microsoft Edge.**
- 1 do 3 kont Gmail.

### Windows

1. Pobierz repozytorium (**Code → Download ZIP**) i rozpakuj je.
2. Zainstaluj Playwright (jednorazowo). Wpisz w PowerShellu w folderze projektu:
   ```powershell
   pip install -r requirements.txt
   ```
3. Dwuklik na **`konfiguruj.bat`**. W Notatniku wpisz adresy kont (`ACCOUNT_1_EMAIL` itd.), zapisz i zamknij.
4. Dwuklik na **`uruchom.bat`**. Panel otworzy się pod adresem `http://127.0.0.1:8765`.
5. **Zaloguj konta (jednorazowo).** Przy każdym koncie kliknij **Otwórz Gmail**, zaloguj się w nowym oknie i **zamknij to okno**. Profil zapamięta logowanie, a zamknięcie jest potrzebne, bo profil nie może być otwarty w dwóch oknach naraz.
6. Kliknij **Pobierz szablon** albo otwórz `data/wiadomosci.xlsx`, wpisz wiadomości, zapisz i **zamknij Excela**.
7. Kliknij **Wczytaj plik z folderu**.
8. Kliknij **Wyślij automatycznie** i potwierdź. Przeglądarka zacznie wysyłać, a postęp zobaczysz w panelu.

> Zanim wyślesz do prawdziwych odbiorców, zrób próbę: wpisz do Excela 2–3 wiadomości na **własne adresy**.

### macOS / Linux

```bash
git clone https://github.com/patrykolech/cold-mailer-dashboard.git
cd cold-mailer-dashboard
pip install -r requirements.txt
cp .env.example .env && nano .env      # adresy kont
./uruchom.sh                            # albo: python3 start.py
```

### Podgląd panelu na danych testowych

```bash
python tools/dane_demo.py data/wiadomosci.xlsx   # 6 fikcyjnych firm w domenie example.com
python start.py
```

## Jak działa automatyczna wysyłka

```mermaid
flowchart LR
    X[data/wiadomosci.xlsx] -->|import + walidacja| DB[(SQLite)]
    DB -->|rotacja kont 1→2→3| Q[Kolejka]
    Q -->|Wyślij automatycznie| W[Wątek AutoSender]
    W -->|Playwright| C[Twój Chrome<br/>profil konta]
    C -->|formularz view=cm<br/>pola wypełnione| G[(Gmail)]
    C -->|klik „Wyślij”<br/>+ sprawdzenie| W
    W -->|sent / error| DB
    G -->|IMAP, tylko nagłówki| R[Sprawdź odpowiedzi]
    R -->|replied| DB
```

Krok po kroku (`mailer/auto_sender.py`):

1. **Start zadania.** `POST /api/auto-start` sprawdza, czy jest Playwright i Chrome/Edge, pobiera z bazy wiadomości do wysłania (`pending`, `error`, `test`) i uruchamia wątek roboczy. Serwer od razu odpowiada, a wysyłka idzie w tle.
2. **Limit dzienny.** Przed każdą wiadomością liczy, ile to konto wysłało dziś (`sent_today`). Po osiągnięciu `MAILER_DAILY_LIMIT` wiadomości tego konta są pomijane.
3. **Okno konta.** Przy pierwszej wiadomości danego konta uruchamia Chrome z katalogiem profilu tego konta (`launch_persistent_context`). Okno zostaje otwarte do końca zadania i jest używane ponownie.
4. **Formularz.** Otwiera `https://mail.google.com/mail/u/0/?view=cm&fs=1&to=…&su=…&body=…`. Jeśli Gmail przekieruje do logowania, konto jest oznaczane jako niezalogowane, a jego pozostałe wiadomości są pomijane.
5. **Kliknięcie.** Czeka na przycisk o roli `button` i nazwie zaczynającej się od „Wyślij” lub „Send”, odczekuje losowo 2–5 s i klika.
6. **Weryfikacja.** Sukces jest zapisywany, gdy przycisk „Wyślij” zniknie w ciągu 20 s i nie pojawi się okno błędu (`role="alertdialog"`). Treść takiego okna trafia do kolumny błędu.
7. **Zapis.** Wiadomość przechodzi `pending → opened → sent`. Status `sent` jest zapisywany od razu po potwierdzonym kliknięciu, a żaden późniejszy krok (np. log) nie może go zmienić na błąd.
8. **Przerwa.** Losowa liczba sekund z zakresu `MAILER_AUTO_MIN_DELAY`–`MAILER_AUTO_MAX_DELAY`. **Zatrzymaj** przerywa przerwę natychmiast, a trwające kliknięcie zostaje dokończone.

**Czego program nie robi:** nie porusza kursorem myszy, nie wpisuje tekstu znak po znaku i nie ukrywa, że przeglądarka jest sterowana automatycznie. Treść wpisuje Gmail z adresu URL, a program tylko klika „Wyślij”.

## Tryby pracy

Tryb ustawiasz w `.env` zmienną `MAILER_SEND_MODE`.

| | `auto` (domyślny) | `browser` (ręczny) | `smtp` (opcjonalny) |
|---|---|---|---|
| Kto klika „Wyślij” | **przeglądarka, automatycznie** | Ty, w Gmailu | brak przeglądarki, serwer SMTP |
| Przez co idzie mail | interfejs Gmaila w Chrome | interfejs Gmaila w Chrome | `smtp.gmail.com:465` |
| Wymaga | Playwright + zalogowany profil | zalogowany profil | hasło aplikacji Google |
| Przycisk w panelu | **Wyślij automatycznie** | **Otwórz w Gmailu** | brak (tylko API `/api/send`) |
| Przerwy | losowe, `MAILER_AUTO_MIN/MAX_DELAY` | Ty decydujesz | stała, `MAILER_DELAY_SECONDS` |
| Limit dzienny | `MAILER_DAILY_LIMIT` | brak | brak |

W trybie **`browser`** panel otwiera wypełniony formularz, Ty klikasz „Wyślij”, a potem w panelu **Wysłane - następna**. Przydaje się, gdy chcesz przejrzeć każdą wiadomość przed wysyłką.

## Statusy wiadomości

```mermaid
stateDiagram-v2
    [*] --> pending: import z Excela
    pending --> opened: formularz otwarty
    opened --> sent: kliknięto „Wyślij” (auto) / potwierdzenie (ręczny)
    opened --> error: Gmail zgłosił błąd / brak potwierdzenia
    opened --> pending: ↺
    error --> pending: ↺
    sent --> replied: IMAP znalazł odpowiedź
```

| Status | W panelu | Znaczenie |
|---|---|---|
| `pending` | W kolejce | Czeka na wysłanie (także pominięta przez limit dzienny). |
| `opened` | Otwarte w Gmailu | Formularz jest właśnie otwarty. |
| `sent` | Wysłano | Wysłane. Nie da się tego cofnąć do kolejki, co chroni przed podwójną wysyłką. |
| `replied` | Odpowiedź | IMAP znalazł odpowiedź adresata. |
| `error` | Błąd | Opis po najechaniu na status. Przy „nie udało się potwierdzić wysyłki” **sprawdź folder Wysłane** przed przywróceniem (↺). |
| `test` | Test OK | Tylko tryb SMTP z `MAILER_DRY_RUN=true`. |

## Format pliku Excel

Czytany jest **tylko pierwszy arkusz**. Pierwszy wiersz to nagłówki:

| firma | email | temat | tresc | konto |
|---|---|---|---|---|
| opcjonalnie | **wymagane** | **wymagane** | **wymagane** | opcjonalnie: `1`, `2`, `3` |

- Aliasy nagłówków (wielkość liter i polskie znaki nie mają znaczenia): `firma`/`nazwa`/`company`, `email`/`e-mail`/`mail`, `temat`/`subject`/`tytuł`, `tresc`/`treść`/`wiadomość`/`body`, `konto`/`account`.
- Treść może mieć wiele linii (Alt+Enter w komórce).
- Wiersze z błędami są pomijane, a panel podaje ich numery.
- Wczytanie pliku **zastępuje** niewysłane wiadomości (`pending`, `test`, `error`). Historia wysłanych zostaje.

## Wykrywanie odpowiedzi (IMAP)

Przycisk **Sprawdź odpowiedzi** (wymaga hasła aplikacji, zob. [KONFIGURACJA.md](docs/KONFIGURACJA.md)):

1. łączy się z `imap.gmail.com:993` i otwiera `INBOX` **tylko do odczytu**,
2. pobiera **same nagłówki** (`BODY.PEEK`) wiadomości od dnia pierwszej wysyłki (ostatnie 500),
3. uznaje za odpowiedź mail od Twojego adresata, z tym samym tematem (bez `Re:`, `Odp:`, `Fwd:` itd.), który nie jest starszy niż wysyłka,
4. zmienia status na `replied`.

## Struktura projektu

```text
cold-mailer-dashboard/
├── start.py                  # punkt startowy
├── server.py                 # serwer HTTP + logika aplikacji + routing API
├── mailer/
│   ├── auto_sender.py        # TRYB AUTO: Playwright, klik „Wyślij”, przerwy, limity, postęp
│   ├── browser_launcher.py   # wykrywanie Chrome/Edge, profile, adres formularza Gmail
│   ├── config.py             # .env → Settings i Account
│   ├── database.py           # SQLite: kolejka, statusy, statystyki, limit dzienny
│   ├── xlsx_reader.py        # parser .xlsx
│   ├── xlsx_writer.py        # generator .xlsx (szablon, dane demo)
│   └── gmail_service.py      # IMAP (odpowiedzi) i opcjonalny SMTP
├── static/                   # panel: index.html, style.css, app.js
├── tests/
│   ├── test_core.py          # baza, Excel, IMAP, adresy
│   └── test_auto_sender.py   # kliknięcie „Wyślij” na fałszywej stronie Gmaila
├── tools/                    # utworz_szablon.py, dane_demo.py
├── examples/                 # przykładowy Excel
├── docs/                     # dokumentacja + zrzuty ekranu
├── data/                     # dane lokalne (ignorowane przez Git)
├── .env.example · requirements.txt · konfiguruj.bat · uruchom.bat · uruchom.sh
└── .github/workflows/testy.yml
```

## Bezpieczeństwo i prywatność

- **Brak haseł do wysyłki:** tryb auto korzysta z sesji zapisanej w profilu przeglądarki na Twoim dysku, a program nie zna hasła do Gmaila.
- **Serwer słucha tylko na `127.0.0.1`**, każdy `POST` wymaga losowego **tokena CSRF**, a nagłówek `Host` jest sprawdzany (ochrona przed DNS rebinding).
- **Nagłówki bezpieczeństwa** (`Content-Security-Policy`, `X-Frame-Options: DENY`, `nosniff`), frontend bez `innerHTML` (ochrona przed XSS).
- `.gitignore` wyklucza `.env`, `data/` (lista odbiorców to dane osobowe) i profile przeglądarki (zalogowane sesje).

## Testy

```bash
python -m unittest discover -s tests -t . -v
```

18 testów, między innymi:

- **kliknięcie „Wyślij”** na lokalnej stronie udającej Gmaila (sukces, błąd adresu, brak przycisku, przekierowanie do logowania),
- odporność na błąd konsoli po wysyłce (wysłana wiadomość nie może trafić do błędów),
- rotacja kont, duplikaty, przejścia statusów,
- Excel z polskimi znakami, aliasy nagłówków, data IMAP, zbyt długa treść.

Testy przeglądarkowe są pomijane, jeśli nie ma Playwright albo Chrome/Edge.

## Ograniczenia

- **Gmail w języku polskim lub angielskim** (nazwa przycisku „Wyślij” / „Send”). Inny język wymaga dopisania nazwy w `SEND_BUTTON_NAME` w `auto_sender.py`.
- **Zmiany w interfejsie Gmaila** mogą wymagać poprawki sposobu szukania przycisku.
- **Komputer musi być włączony** i nie może usypiać w trakcie wysyłki. Okna przeglądarki są widoczne.
- **Jedno konto Google na profil** (formularz otwiera się na `mail/u/0`).
- **Maksymalnie 3 konta**, treść jako zwykły tekst (bez HTML i załączników), długość treści ograniczona długością adresu URL (kilka tysięcy znaków).

## Odpowiedzialne użycie

To narzędzie do **niewielkiej liczby przemyślanych, indywidualnych wiadomości**, nie do spamu. Wysyłaj tylko wiadomości, do których masz podstawę prawną (RODO, a w Polsce także ustawa o świadczeniu usług drogą elektroniczną i Prawo komunikacji elektronicznej), i szanuj prośby o brak kontaktu.

Automatyczne sterowanie interfejsem Gmaila może być niezgodne z warunkami korzystania z usług Google, a zbyt szybka lub zbyt duża wysyłka może skończyć się zablokowaniem konta. Używasz programu na własną odpowiedzialność. Trzymaj rozsądne limity i przestrzegaj [zasad dla nadawców Gmaila](https://support.google.com/a/answer/81126).

---

## English summary

**Local Mailer** sends personalised e-mails from up to three Gmail accounts **through a real browser instead of SMTP**. Using Playwright, it drives your installed Chrome/Edge with each account's logged-in profile, opens a pre-filled Gmail compose form, clicks *Send*, verifies the result and waits a random delay before the next message (rotating accounts 1→2→3, with a per-account daily limit). Messages come from an `.xlsx` file, history is kept in SQLite, replies are detected over IMAP (read-only, headers only). A manual mode (you click *Send*) and an optional SMTP mode are included. Run with `pip install -r requirements.txt` and `python start.py`.

---

**Autor:** Patryk Olech · AI Automation & GTM Engineer · [inne projekty](https://github.com/patrykolech) · Licencja [MIT](LICENSE)
