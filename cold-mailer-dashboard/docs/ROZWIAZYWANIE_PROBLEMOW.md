# Rozwiązywanie problemów

### `uruchom.bat` od razu się zamyka / „python nie jest rozpoznawany…”

Python nie jest zainstalowany albo nie ma go w `PATH`. Zainstaluj go z <https://www.python.org/downloads/> i zaznacz **Add python.exe to PATH**. Skrypt próbuje też polecenia `py -3`. Sprawdzenie w PowerShellu:

```powershell
python --version
```

### `OSError: [WinError 10048]` / port jest zajęty

Na porcie 8765 działa już inny program, najczęściej drugi, wcześniej uruchomiony panel. Zamknij stare okno konsoli albo ustaw w `.env` inny port, np. `MAILER_PORT=8766`.

## Tryb auto

### „Tryb auto wymaga biblioteki Playwright” / w panelu „Automat - brak Playwright/Chrome”

Zainstaluj zależności w folderze projektu i uruchom panel ponownie:

```powershell
pip install -r requirements.txt
```

`playwright install` nie jest potrzebne, bo program używa Chrome/Edge zainstalowanego na komputerze.

### „Nie można uruchomić profilu … Zamknij okno Chrome tego konta”

Profil przeglądarki nie może być otwarty dwa razy. Zamknij okno otwarte wcześniej przyciskiem **Otwórz Gmail** (albo poczekaj, aż się zamknie po poprzedniej wysyłce) i uruchom wysyłkę ponownie. Pierwsza wiadomość tego konta ma status „Błąd” (przywróć ją przyciskiem ↺), a pozostałe zostały pominięte i czekają w kolejce.

### „Profil nie jest zalogowany do Gmaila”

Kliknij **Otwórz Gmail** przy koncie, zaloguj się, **zamknij okno** i spróbuj ponownie. Google czasem wylogowuje profil (np. po zmianie hasła albo długim czasie bez używania).

### „Nie znaleziono przycisku 'Wyślij' w formularzu Gmaila”

- Gmail jest w innym języku niż polski lub angielski. Zmień język Gmaila albo dopisz nazwę przycisku w `SEND_BUTTON_NAME` w `mailer/auto_sender.py`.
- Gmail pokazał dodatkowe okno (np. zgodę albo komunikat bezpieczeństwa). Otwórz konto przyciskiem **Otwórz Gmail**, zamknij komunikat i spróbuj ponownie.
- Google zmienił interfejs. Zgłoś problem w repozytorium.

### „Nie udało się potwierdzić wysyłki (formularz nadal otwarty)”

Kliknięcie nastąpiło, ale formularz nie zniknął w ciągu 20 s (wolny internet, okno Gmaila z pytaniem). **Najpierw sprawdź folder Wysłane** tego konta. Przywróć wiadomość do kolejki (↺) tylko wtedy, gdy jej tam nie ma, inaczej adresat dostanie ją dwa razy.

### Część wiadomości jest „pominięta”

Konto osiągnęło dzienny limit (`MAILER_DAILY_LIMIT`). Wiadomości zostają w kolejce i wyślesz je następnego dnia. Limit zmienisz w `.env` (0 oznacza brak limitu).

### Wysyłka zatrzymała się po zamknięciu laptopa

Program działa tylko, gdy komputer jest włączony i nie śpi. Uruchom **Wyślij automatycznie** ponownie: wysłane wiadomości nie zostaną powtórzone.

## Ogólne

### „Nie znaleziono Chrome, Chromium ani Edge”

Wpisz w `.env` pełną ścieżkę, np.:

```ini
CHROME_PATH=C:\Program Files\Google\Chrome\Application\chrome.exe
```

### Formularz Gmail otwiera się na złym koncie albo prosi o logowanie

Każde konto ma własny profil. Kliknij **Otwórz Gmail** przy danym koncie i zaloguj się w tym oknie **właściwym** adresem. Jeśli w jednym profilu zalogujesz kilka kont Google, formularz otworzy się na pierwszym (`mail/u/0`). Wyloguj zbędne konta z tego profilu.

Po zmianie `ACCOUNT_n_LABEL` powstaje nowy, pusty profil (zob. [KONFIGURACJA.md](KONFIGURACJA.md#profile-przeglądarki)).

### „Brakuje kolumn: email, temat”

Pierwszy wiersz **pierwszego arkusza** musi zawierać nagłówki. Sprawdź, czy dane nie są na drugim arkuszu i czy nagłówki nie zaczynają się od 2. wiersza. Listę akceptowanych nazw znajdziesz w README, w sekcji „Format pliku Excel”.

### „To nie jest prawidłowy plik .xlsx”

Plik jest w starym formacie `.xls`, jest plikiem CSV ze zmienionym rozszerzeniem albo jest zaszyfrowany hasłem. Zapisz go w Excelu przez *Plik → Zapisz jako → Skoroszyt programu Excel (.xlsx)*.

### Po kliknięciu „Wczytaj plik z folderu” nic się nie zmienia

Excel blokuje plik, dopóki jest otwarty, albo nie zapisałeś zmian. Zapisz i **zamknij** Excela. Pamiętaj, że duplikaty (ten sam adres, temat i treść) są pomijane, a w komunikacie liczą się jako „pominięto”.

### „Sprawdź odpowiedzi”: `[AUTHENTICATIONFAILED] Invalid credentials`

- W `ACCOUNT_n_APP_PASSWORD` musi być **hasło aplikacji**, a nie zwykłe hasło do konta Google.
- Konto musi mieć włączoną weryfikację dwuetapową.
- Konta Google Workspace mogą mieć IMAP wyłączony przez administratora.

### Odpowiedź przyszła, ale panel jej nie wykrył

W trybie `browser` dopasowanie opiera się na **adresie nadawcy i temacie**. Odpowiedź nie zostanie wykryta, jeśli:

- odpisano z innego adresu niż ten, na który wysłałeś (np. z prywatnej skrzynki),
- odbiorca zmienił temat,
- odpowiedź trafiła do spamu albo do innego folderu niż `INBOX` (np. przez filtr),
- odpowiedź jest starsza niż ostatnie 500 wiadomości od dnia wysyłki.

### Treść jest „zbyt długa, aby przekazać ją do Gmaila adresem URL”

Skróć treść. W adresie każda polska litera zajmuje 6 znaków. W ostateczności przełącz się na tryb `smtp` (zob. README).

### Polskie znaki w konsoli wyglądają jak `Å‚` lub `�`

Uruchamiaj przez `uruchom.bat` (ustawia stronę kodową UTF-8) albo w PowerShellu wykonaj najpierw `chcp 65001`. Na dane w bazie i w Gmailu nie ma to wpływu.

### Chcę zacząć od zera

Zamknij panel i usuń pliki `data/mailer.sqlite3`, `data/mailer.sqlite3-wal` oraz `data/mailer.sqlite3-shm`. Pusty szablon utworzysz poleceniem `python tools/utworz_szablon.py --nadpisz`.
