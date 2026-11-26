"""Definicje rodzajów wpisów: przeglądy, badania, uprawnienia, umowy, przelewy."""
from __future__ import annotations

from dataclasses import dataclass, field

KIND_INSPECTION = "przeglad"
KIND_MEDICAL = "badanie"
KIND_PERMIT = "uprawnienie"
KIND_CONTRACT = "umowa"
KIND_PAYMENT = "przelew"

# Etykiety ogólne (gdy w zestawieniu są różne rodzaje)
GENERIC_LABELS = {
    "type": "Rodzaj / tytuł",
    "category": "Kategoria / zakres",
    "number": "Numer dokumentu",
    "issuer": "Wystawca",
    "extra": "Dodatkowe",
    "recipient": "Odbiorca",
    "account": "Nr konta",
    "amount": "Kwota",
    "issue_date": "Data wydania",
    "start_date": "Data rozpoczęcia",
    "expiry_date": "Ważne do / termin",
    "paid_date": "Data przelewu",
}

DATE_FIELDS = {"issue_date", "start_date", "expiry_date", "paid_date"}


@dataclass
class KindDef:
    key: str
    label: str                    # pojedynczy wpis
    tab: str                      # tytuł zakładki
    owner: str                    # employee / vehicle / any
    owner_required: bool
    fields: list                  # [(klucz, etykieta)] w kolejności formularza
    presets: dict = field(default_factory=dict)        # klucz -> lista podpowiedzi
    placeholders: dict = field(default_factory=dict)
    required: tuple = ("type",)
    no_expiry_text: str = "bezterminowe"
    quick: list = field(default_factory=list)          # [(etykieta, ("m"|"d", n))]
    quick_minus_day: bool = False
    default_remind: int = 30
    renew_label: str = "🔄 Odnów"
    renew_archives: bool = True
    export_title: str = ""
    pdf_defaults: list = field(default_factory=list)
    status_words: dict = field(default_factory=dict)

    def label_for(self, key: str) -> str:
        for k, lbl in self.fields:
            if k == key:
                return lbl
        return GENERIC_LABELS.get(key, key)

    def field_keys(self) -> list[str]:
        return [k for k, _ in self.fields]


KINDS: dict[str, KindDef] = {}


def _add(k: KindDef):
    KINDS[k.key] = k


_add(KindDef(
    KIND_INSPECTION, "Przegląd pojazdu", "🚗 Przeglądy pojazdów", "vehicle", True,
    [("type", "Rodzaj *"), ("category", "Szczegóły"), ("number", "Numer dokumentu"), ("issuer", "Wystawca"),
     ("issue_date", "Data wykonania"), ("expiry_date", "Ważne do")],
    presets={"type": ["Okresowe badanie techniczne", "Ubezpieczenie OC", "Ubezpieczenie AC",
                      "Legalizacja tachografu", "Przegląd serwisowy", "Badanie UDT (wózek / dźwig)",
                      "Przegląd gaśnicy"]},
    placeholders={"category": "np. stacja kontroli, przebieg km…", "issuer": "np. SKP, UDT, ubezpieczyciel…"},
    quick=[("+1 rok", ("m", 12)), ("+2 lata", ("m", 24))], default_remind=14,
    export_title="Ewidencja przeglądów pojazdów",
    pdf_defaults=["vehicle", "type", "number", "issuer", "issue_date", "expiry_date", "status"]))

_add(KindDef(
    KIND_MEDICAL, "Badanie lekarskie", "🩺 Badania lekarskie", "employee", True,
    [("type", "Rodzaj badania *"), ("category", "Wynik / orzeczenie"), ("number", "Numer orzeczenia"),
     ("issuer", "Lekarz / placówka"), ("issue_date", "Data badania"), ("expiry_date", "Ważne do")],
    presets={"type": ["Badanie okresowe (medycyna pracy)", "Badanie wstępne", "Badanie kontrolne",
                      "Badanie kierowcy", "Psychotesty kierowcy", "Orzeczenie sanitarno-epidemiologiczne",
                      "Badanie do pracy na wysokości"]},
    placeholders={"category": "np. zdolny do pracy, z ograniczeniami…"},
    quick=[("+1 rok", ("m", 12)), ("+2 lata", ("m", 24)), ("+3 lata", ("m", 36)), ("+5 lat", ("m", 60))],
    default_remind=30, export_title="Ewidencja badań lekarskich",
    pdf_defaults=["employee", "position", "type", "issuer", "issue_date", "expiry_date", "status"]))

_add(KindDef(
    KIND_PERMIT, "Uprawnienie", "🎓 Uprawnienia", "employee", True,
    [("type", "Uprawnienie *"), ("category", "Kategoria / zakres"), ("number", "Numer dokumentu"),
     ("issuer", "Wystawca"), ("issue_date", "Data wydania"), ("expiry_date", "Ważne do")],
    presets={"type": ["Wózki jezdniowe podnośnikowe (UDT)", "Suwnice / wciągniki (UDT)", "Podesty ruchome (UDT)",
                      "Żurawie (UDT)", "Świadectwo kwalifikacyjne SEP – E (eksploatacja)",
                      "Świadectwo kwalifikacyjne SEP – D (dozór)", "Uprawnienia spawalnicze", "Prawo jazdy",
                      "Kwalifikacja wstępna / szkolenie okresowe kierowców", "Karta kierowcy",
                      "Szkolenie BHP okresowe", "Pierwsza pomoc", "Praca na wysokości", "ADR"]},
    placeholders={"category": "np. I WJO, II WJO, grupa 1 do 1 kV, kat. C+E…",
                  "issuer": "np. UDT, SEP, ośrodek szkoleniowy…"},
    quick=[("+1 rok", ("m", 12)), ("+2 lata", ("m", 24)), ("+3 lata", ("m", 36)), ("+5 lat", ("m", 60)),
           ("+10 lat", ("m", 120))],
    default_remind=60, export_title="Ewidencja uprawnień",
    pdf_defaults=["employee", "type", "category", "number", "issuer", "issue_date", "expiry_date", "status"]))

_add(KindDef(
    KIND_CONTRACT, "Umowa", "📝 Umowy", "employee", True,
    [("type", "Rodzaj umowy *"), ("number", "Numer umowy"), ("category", "Stanowisko"),
     ("extra", "Wymiar czasu pracy"), ("amount", "Wynagrodzenie brutto"), ("issue_date", "Data zawarcia"),
     ("start_date", "Data rozpoczęcia"), ("expiry_date", "Data zakończenia")],
    presets={"type": ["Umowa o pracę na okres próbny", "Umowa o pracę na czas określony",
                      "Umowa o pracę na czas nieokreślony", "Umowa o pracę na zastępstwo", "Umowa zlecenie",
                      "Umowa o dzieło", "Umowa B2B / kontrakt", "Aneks do umowy", "Porozumienie zmieniające"],
             "extra": ["pełny etat", "1/2 etatu", "3/4 etatu", "1/4 etatu", "nie dotyczy"]},
    no_expiry_text="na czas nieokreślony",
    quick=[("+1 mies.", ("m", 1)), ("+3 mies.", ("m", 3)), ("+6 mies.", ("m", 6)), ("+1 rok", ("m", 12)),
           ("+2 lata", ("m", 24))],
    quick_minus_day=True, default_remind=30, renew_label="🔄 Nowa umowa / przedłużenie",
    export_title="Ewidencja umów pracowników",
    pdf_defaults=["employee", "type", "number", "category", "extra", "start_date", "expiry_date", "status"],
    status_words={"expired": "Zakończona", "due": "Kończy się", "ok": "Obowiązuje"}))

_add(KindDef(
    KIND_PAYMENT, "Przelew", "💸 Przelewy", "any", False,
    [("type", "Tytułem (za co) *"), ("recipient", "Odbiorca *"), ("account", "Nr konta odbiorcy"),
     ("amount", "Kwota"), ("category", "Kategoria"), ("number", "Nr faktury / dokumentu"),
     ("issue_date", "Data wystawienia"), ("expiry_date", "Termin płatności"),
     ("paid_date", "Data przelewu (zapłacono)")],
    presets={"category": ["Badania lekarskie", "Szkolenia / uprawnienia", "Przegląd / serwis pojazdu",
                          "Ubezpieczenie", "Paliwo", "Wynagrodzenie", "Podatki / ZUS", "Czynsz", "Media",
                          "Materiały", "Inne"]},
    placeholders={"recipient": "nazwa i adres odbiorcy", "account": "26 cyfr, np. 12 3456 7890 …"},
    required=("type", "recipient"), no_expiry_text="bez terminu",
    quick=[("+7 dni", ("d", 7)), ("+14 dni", ("d", 14)), ("+21 dni", ("d", 21)), ("+30 dni", ("d", 30))],
    default_remind=3, renew_label="📑 Powiel (kolejna płatność)", renew_archives=False,
    export_title="Zestawienie przelewów",
    pdf_defaults=["type", "recipient", "account", "amount", "number", "expiry_date", "paid_date", "status"],
    status_words={"expired": "Po terminie", "due": "Do zapłaty", "ok": "Do zapłaty"}))

KIND_LABELS = {k: d.label for k, d in KINDS.items()}
