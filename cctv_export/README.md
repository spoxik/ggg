# CCTV Export — inwentaryzacja kamer Dahua / BCS

Narzędzie administracyjne, które łączy się z rejestratorami (NVR/DVR) w sieci
firmowej i eksportuje do pliku **Excel** listę skonfigurowanych kamer wraz z
ustawieniami logowania: adres, port, protokół, login i — o ile firmware je
udostępnia — hasło.

Działa z urządzeniami **Dahua** oraz **BCS** (BCS to marka oparta na OEM Dahua,
więc korzysta z tego samego API CGI).

## Jak to działa

Dla każdego rejestratora z listy program loguje się **Twoimi danymi
administratora** przez oficjalny interfejs CGI Dahua i odczytuje konfigurację
zdalnych urządzeń:

```
/cgi-bin/configManager.cgi?action=getConfig&name=RemoteDevice
```

To są te same dane, które widzisz w panelu rejestratora w sekcji
„Zdalne urządzenia / Remote Device”. Program je tylko zbiera i układa w Excelu.

> To nie jest skaner sieci ani łamacz haseł. Program **niczego nie zgaduje i
> nie łamie** — wymaga, żebyś sam podał adresy rejestratorów i konta
> administratora. Używaj go wyłącznie do systemów, którymi zarządzasz.

## Instalacja

```bash
cd cctv_export
python3 -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt
```

## Użycie

1. Skopiuj szablon konfiguracji i uzupełnij własne dane:

   ```bash
   cp recorders.example.yaml recorders.yaml
   ```

   Wpisz adresy IP rejestratorów oraz loginy/hasła administratora.

2. Uruchom eksport:

   ```bash
   python3 cctv_export.py -c recorders.yaml -o kamery.xlsx
   ```

## Wersja graficzna (okno)

Zamiast pliku YAML i wiersza poleceń możesz użyć okienka:

```bash
python3 cctv_export_gui.py
```

W oknie dodajesz rejestratory (Dodaj / Edytuj / Usuń), możesz wczytać lub
zapisać listę do YAML, a przycisk **„Pobierz i eksportuj do Excela"** łączy się
ze wszystkimi urządzeniami i zapisuje plik `.xlsx` (ścieżkę wybierasz w oknie
zapisu). Postęp i ewentualne błędy widać na bieżąco w logu.

GUI korzysta z Tkintera, który na Windowsie jest częścią Pythona (nic nie
trzeba doinstalowywać). Na Linuksie może być potrzebny pakiet `python3-tk`.

   Opcje:

   | flaga | znaczenie | domyślnie |
   |-------|-----------|-----------|
   | `-c, --config` | plik YAML z listą rejestratorów | `recorders.yaml` |
   | `-o, --output` | plik wynikowy Excel | `kamery.xlsx` |
   | `--timeout` | timeout połączenia w sekundach | `8` |
   | `--workers` | liczba równoległych połączeń | `8` |

## Budowanie do .exe (Windows)

Aby odpalać program bez instalowania Pythona, zbuduj plik `.exe`. Są dwa sposoby:

**A. Automatycznie na GitHub (bez własnego Windowsa).**
Workflow `.github/workflows/build-cctv-exe.yml` buduje `.exe` na windowsowym
runnerze GitHuba. Uruchom go ręcznie (zakładka *Actions → Build CCTV Export EXE
→ Run workflow*) albo po prostu wypchnij zmiany w `cctv_export/`. Gotowe pliki
pobierzesz z artefaktu **CCTV-Export-windows** (a dla tagu `cctv-v*` trafiają do
Release):

- `CCTV-Export-GUI.exe` — wersja z oknem,
- `cctv-export.exe` — wersja konsolowa (CLI).

**B. Lokalnie na swoim Windowsie.**
W folderze `cctv_export` uruchom:

```bat
build_exe.bat
```

Skrypt sam utworzy środowisko, zainstaluje zależności i zbuduje oba pliki do
folderu `dist\`. (Pod spodem używa PyInstallera — Windowsowy `.exe` powstaje
tylko na Windowsie, nie da się go zbudować na Linuksie/Macu.)

## Wynik

Plik `kamery.xlsx` z kolumnami:

`Rejestrator · Adres rejestratora · Model · Kanał · Nazwa kamery · Adres kamery ·
Port · Protokół · Login · Hasło · Aktywna · Status`

Każdy wiersz = jedna kamera. Rejestratory niedostępne lub z błędnym hasłem
trafiają do pliku z opisem w kolumnie **Status**.

## Ważne ograniczenie dotyczące haseł

Nowsze firmware'y Dahua/BCS ze względów bezpieczeństwa **nie zwracają hasła
kamery w postaci jawnej** przez API — pole `Password` bywa puste lub
zamaskowane. Program eksportuje to, co urządzenie faktycznie udostępnia:
na starszych firmware'ach hasła zwykle są widoczne, na nowszych kolumna
„Hasło” może pozostać pusta. To ograniczenie samych rejestratorów, nie
programu.

Gdy nowy firmware ukrywa hasło, właściwa droga administratora to nie
„wyciągać”, tylko **ustawić na znane**:

* NVR → *Kamera → Rejestracja / Remote Device → Edytuj* — wpisz nowe hasło
  połączenia (stare jest ukryte, ale można je nadpisać);
* funkcja zbiorczej zmiany hasła kamer w NVR („Modify Device Password”);
* oficjalny reset utraconego hasła kamery: *Zapomniałeś hasła?* → kod QR +
  e-mail resetujący lub pytania bezpieczeństwa, ostatecznie fizyczny reset
  kamery i ponowna inicjalizacja.

## Bezpieczeństwo pliku

Plik `recorders.yaml` oraz wygenerowany `kamery.xlsx` zawierają hasła.
Trzymaj je w bezpiecznym miejscu i nie commituj do repozytorium
(oba są wykluczone w `.gitignore`).
