# Ewidencja Terminów

Aplikacja dla Windows do ewidencjonowania:

- **terminów przeglądów pojazdów** (badanie techniczne, OC/AC, tachograf, UDT, serwis…),
- **terminów badań lekarskich** pracowników (medycyna pracy, badania kierowców, psychotesty, sanepid…),
- **uprawnień** pracowników z danymi dokumentu (wózki widłowe UDT, suwnice, podesty, SEP, spawanie, prawo jazdy, ADR, BHP…).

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
| Kopia zapasowa | Plik → Kopia zapasowa (ZIP z bazą i skanami) |

## Instalacja / uruchomienie

### Opcja 1 – gotowy plik .exe (zalecane)
Po wypchnięciu kodu na GitHub, akcja **Build Windows EXE** (zakładka *Actions*) buduje `EwidencjaTerminow.exe`
– do pobrania jako artefakt `EwidencjaTerminow-windows`. Po utworzeniu tagu `v1.0.0` plik trafia też do *Releases*.

### Opcja 2 – zbudowanie .exe samodzielnie
1. Zainstaluj Python 3.10+ ze strony python.org (zaznacz „Add Python to PATH”).
2. Uruchom `build.bat` – plik pojawi się w `dist\EwidencjaTerminow.exe`.

### Opcja 3 – uruchomienie bez budowania
Uruchom `start.bat` (przy pierwszym starcie zainstaluje zależności).

## Gdzie są dane
- Domyślnie: `%APPDATA%\EwidencjaTerminow` (baza `ewidencja.db` + folder `skany`).
- **Tryb przenośny** (np. pendrive / dysk sieciowy): utwórz pusty plik `portable.txt` obok `EwidencjaTerminow.exe` –
  dane będą zapisywane w podfolderze `dane` obok programu.

## Wskazówki
- Zamknięcie okna chowa program do zasobnika (obok zegara) – dzięki temu dalej przypomina. Pełne zamknięcie:
  prawy przycisk na ikonie → *Zakończ* (lub wyłącz tę opcję w Ustawieniach).
- Eksport uprawnień jednego pracownika: zakładka *Uprawnienia* → wybierz pracownika w filtrze → *Eksport do PDF*.
- Polskie znaki w PDF wymagają czcionki Arial/Calibri (standardowo jest w Windows).
