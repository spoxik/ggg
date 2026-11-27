# NOWEL Ewidencja + NOWEL Dziennik (Android)

![Okno główne](docs/screenshots/windows/02_okno_zlecenia.png)

Aplikacja dla Windows do ewidencjonowania:

- **zleceń** – klient (np. Czerniejewo), zestawienie materiałowe (co i w jakiej ilości zużyto), data rozpoczęcia/zakończenia, dziennik prac (ile osób, ile godzin, w które dni), skany faktur, zestawienie PDF,

- **terminów przeglądów pojazdów** (badanie techniczne, OC/AC, tachograf, UDT, serwis…),
- **terminów badań lekarskich** pracowników (medycyna pracy, badania kierowców, psychotesty, sanepid…),
- **uprawnień** pracowników z danymi dokumentu (wózki widłowe UDT, suwnice, podesty, SEP, spawanie, prawo jazdy, ADR, BHP…),
- **umów pracowników** (rodzaj umowy, numer, stanowisko, wymiar etatu, wynagrodzenie, daty zawarcia / rozpoczęcia / zakończenia),
- **przelewów do realizacji** (za co, odbiorca, nr konta z kontrolą poprawności, kwota, nr faktury, termin płatności, data przelewu).

Bazę można trzymać w **folderze sieciowym** i używać jej jednocześnie na kilku komputerach.

## Funkcje

| Funkcja | Opis |
|---|---|
| Kartoteki | Pracownicy oraz pojazdy / urządzenia (z możliwością oznaczenia jako nieaktywne) |
| Wpisy | Rodzaj (lista podpowiedzi + własny tekst), kategoria/zakres, nr dokumentu, wystawca, data wydania, data ważności lub „bezterminowe”, uwagi. Szybkie przyciski „+1 rok / +2 / +3 / +5 lat” |
| Przypomnienia ustawiane ręcznie | Dla **każdego wpisu osobno**: X dni przed upływem terminu (szybki wybór 7/14/30/60/90/180) **albo** konkretna data rozpoczęcia przypominania; można wyłączyć. Domyślne wyprzedzenie dla każdego rodzaju zmienia się w Ustawieniach |
| Powiadomienia | Lista przy starcie programu, dymki Windows z zasobnika systemowego (sprawdzanie co N godzin), opcjonalny autostart z Windows, „Odłóż przypomnienie” (jutro / 3 dni / tydzień / miesiąc / wybrana data) |
| Statusy | Kolory: czerwony – przeterminowane, żółty – do odnowienia, zielony – ważne, szary – bezterminowe/archiwalne |
| Odnawianie | „Odnów” tworzy nowy wpis na bazie starego (z wyliczoną nową datą), a stary trafia do archiwum – zachowuje się historia |
| Skany | Dołączanie dowolnej liczby skanów (PDF, JPG, PNG, TIFF…) do wpisu, podgląd, zapis kopii, usuwanie. Pliki kopiowane są do folderu danych programu |
| Eksport PDF | Wybór wpisów (zaznaczone lub wszystkie po filtrach, np. jednego pracownika), **wybór pól do ujęcia**, układ tabeli zbiorczej lub karty dla każdego uprawnienia, opcjonalnie dołączenie skanów (obrazy wstawiane, PDF-y doklejane na końcu), kolorowanie statusów, orientacja pozioma |
| Wyszukiwanie i filtry | Tekst, pracownik/pojazd, status, pokazywanie archiwalnych, sortowanie po kolumnach |
| Umowy | Przypomnienie o końcu umowy, „Nowa umowa / przedłużenie” (start = dzień po końcu poprzedniej), stanowisko podpowiadane z kartoteki, przyciski +1/+3/+6 mies., +1 rok |
| Przelewy | Statusy: do zapłaty / zbliża się termin / po terminie / zapłacono; „✅ Zapłacone” (wiele naraz), „📋 Kopiuj dane do przelewu” (do wklejenia w bankowości), „Powiel” dla płatności cyklicznych (termin +1 miesiąc), podsumowanie kwot, nr konta podpowiadany po nazwie odbiorcy, skan faktury |
| Karta pracownika / pojazdu | PDF ze wszystkimi wpisami danej osoby (umowa, badania, uprawnienia) lub pojazdu |
| Praca w sieci | Wspólna baza dla kilku komputerów, automatyczne odświeżanie zmian z innego komputera (co 15 s), ochrona przed nadpisaniem cudzej edycji, informacja kto i kiedy ostatnio zmienił wpis |
| Kopia zapasowa | Plik → Kopia zapasowa (ZIP z bazą i skanami) |

## Zlecenia (Windows)
- Zakładka **🏗 Zlecenia**: lista zleceń z liczbą pozycji, wartością materiałów, dniami pracy i roboczogodzinami.
- Okno zlecenia: **Materiały** (data, nazwa z podpowiedziami, ilość, j.m., opcjonalnie cena; widok sumy pozycji),
  **Dziennik prac** (data, pracownicy – wybór z kartoteki, liczba osób × godziny = roboczogodziny; podsumowanie dzienne),
  **Faktury / skany**.
- **Zestawienie PDF** z logo firmy: dane klienta i zlecenia, materiały (suma lub szczegółowo, z cenami lub bez),
  dziennik prac (dziennie lub wszystkie wpisy), opcjonalnie skany faktur.
- **📥 Import z telefonu** – wczytuje plik z aplikacji NOWEL Dziennik. Dopasowanie po identyfikatorach:
  ponowny import tego samego pliku nie tworzy duplikatów (zmienione na telefonie wpisy są aktualizowane).
- **📤 Eksport do telefonu** – lista klientów, otwartych zleceń, pracowników i nazw materiałów do wczytania w telefonie.

## Aplikacja na Androida – NOWEL Dziennik
Folder `android/` (Kotlin, Jetpack Compose, Android 8.0+). Dane trzymane w pamięci telefonu, działa bez internetu.
- zlecenia i klienci, dziennik prac (pracownicy, liczba osób, godziny, opis), zużyte materiały (podpowiedzi nazw, j.m.),
  podsumowanie „Razem zużyto”,
- **Wyślij na komputer** (e-mail, Dysk Google, WhatsApp…) lub **Zapisz plik eksportu** – całość albo jedno zlecenie,
- **Importuj z komputera** – plik z programu na Windows (klienci, zlecenia, pracownicy, nazwy materiałów).

Instalacja: pobierz `app-debug.apk` (GitHub → Actions → *Build Android APK* → artefakt `NowelDziennik-android`),
skopiuj na telefon i otwórz (zezwól na instalację z nieznanych źródeł). Kolejne wersje instalują się jako
aktualizacja bez utraty danych (stały klucz podpisu w `android/keystore`).

Budowanie lokalne: Android Studio → otwórz folder `android` → *Build APK*, lub `cd android && ./gradlew assembleDebug`.
Zrzuty ekranu: `./gradlew recordPaparazziDebug`.

## Zrzuty ekranu
W folderze [`docs/screenshots`](docs/screenshots) – osobno `windows/` i `android/`.

## Instalacja / uruchomienie

### Opcja 1 – gotowy plik .exe (zalecane)
Po wypchnięciu kodu na GitHub, akcja **Build Windows EXE** (zakładka *Actions*) buduje `EwidencjaTerminow.exe`
– do pobrania jako artefakt `EwidencjaTerminow-windows`. Po utworzeniu tagu `v1.0.0` plik trafia też do *Releases*.

### Opcja 2 – zbudowanie .exe samodzielnie
1. Zainstaluj Python 3.10+ ze strony python.org (zaznacz „Add Python to PATH”).
2. Uruchom `build.bat` – plik pojawi się w `dist\EwidencjaTerminow.exe`.

### Opcja 3 – uruchomienie bez budowania
Uruchom `start.bat` (przy pierwszym starcie zainstaluje zależności).

## Wspólna baza na 2 (lub kilku) komputerach
1. Utwórz folder na serwerze / NAS / jednym z komputerów i udostępnij go w sieci z prawem **odczytu i zapisu**
   dla użytkowników obu komputerów (np. `\\SERWER\Ewidencja`).
2. Komputer 1: *Plik → Lokalizacja bazy danych / baza w sieci…* → wskaż folder → **Tak** (skopiuj obecne dane).
3. Komputer 2: to samo menu → wskaż ten sam folder → program wykryje istniejącą bazę i się z nią połączy.
4. Program uruchomi się ponownie. Na pasku stanu widać `🌐 Baza sieciowa: …`.

Zasady i ograniczenia:
- Zmiany z drugiego komputera pojawiają się automatycznie w ciągu ok. 15 s.
- Jeśli dwie osoby edytują **ten sam wpis** jednocześnie, druga przy zapisie dostanie ostrzeżenie i wybierze,
  czy nadpisać zmiany.
- Rozwiązanie (SQLite w udziale sieciowym) jest przeznaczone dla małej liczby stanowisk (2–5) w sieci lokalnej.
  Nie używaj go przez VPN/Internet ani na dyskach synchronizowanych (OneDrive, Google Drive, Dropbox) – to grozi
  uszkodzeniem bazy. Przy większej liczbie użytkowników lepszy będzie serwer bazy danych (np. PostgreSQL).
- Gdy folder sieciowy jest niedostępny przy starcie, program zaproponuje ponowienie, wybór innego folderu
  lub pracę na bazie lokalnej.
- Rób regularnie kopie zapasowe (*Plik → Kopia zapasowa*).

## Gdzie są dane
- Domyślnie: `%APPDATA%\EwidencjaTerminow` (baza `ewidencja.db` + folder `skany`) – lub wskazany folder sieciowy.
- Ustawienia danego komputera (lokalizacja bazy, zasobnik, częstotliwość przypomnień) są w
  `%APPDATA%\EwidencjaTerminow\config.json`; ustawienia wspólne (nazwa firmy, domyślne wyprzedzenia) – w bazie.
- Baza z wersji 1.0 jest aktualizowana automatycznie przy pierwszym uruchomieniu.
- **Tryb przenośny** (np. pendrive / dysk sieciowy): utwórz pusty plik `portable.txt` obok `EwidencjaTerminow.exe` –
  dane będą zapisywane w podfolderze `dane` obok programu.

## Wskazówki
- Zamknięcie okna chowa program do zasobnika (obok zegara) – dzięki temu dalej przypomina. Pełne zamknięcie:
  prawy przycisk na ikonie → *Zakończ* (lub wyłącz tę opcję w Ustawieniach).
- Eksport uprawnień jednego pracownika: zakładka *Uprawnienia* → wybierz pracownika w filtrze → *Eksport do PDF*.
- Polskie znaki w PDF wymagają czcionki Arial/Calibri (standardowo jest w Windows).
- Logo w nagłówku okna i wydruków: wbudowane logo NOWEL; aby je podmienić, umieść plik `logo.png` w
  `%APPDATA%\EwidencjaTerminow`.
