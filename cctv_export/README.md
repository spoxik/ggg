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

   Opcje:

   | flaga | znaczenie | domyślnie |
   |-------|-----------|-----------|
   | `-c, --config` | plik YAML z listą rejestratorów | `recorders.yaml` |
   | `-o, --output` | plik wynikowy Excel | `kamery.xlsx` |
   | `--timeout` | timeout połączenia w sekundach | `8` |
   | `--workers` | liczba równoległych połączeń | `8` |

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

## Bezpieczeństwo pliku

Plik `recorders.yaml` oraz wygenerowany `kamery.xlsx` zawierają hasła.
Trzymaj je w bezpiecznym miejscu i nie commituj do repozytorium
(oba są wykluczone w `.gitignore`).
