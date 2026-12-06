#!/usr/bin/env python3
"""
cctv_export - inwentaryzacja kamer z rejestratorów Dahua / BCS.

Narzędzie administracyjne. Łączy się z rejestratorami (NVR/DVR), do których
PODAJESZ własne dane administratora, i przez oficjalne API CGI firmy Dahua
pobiera listę skonfigurowanych kamer wraz z ustawieniami połączenia
(adres, port, protokół, login i — jeśli firmware je udostępnia — hasło),
a następnie zapisuje wszystko do pliku Excel.

BCS to marka oparta na OEM Dahua, więc to samo API obsługuje oba urządzenia.

To NIE jest skaner ani łamacz haseł: nie wyszukuje urządzeń, nie zgaduje
i nie łamie haseł. Używasz go wyłącznie do systemów, którymi zarządzasz.
"""

from __future__ import annotations

import argparse
import concurrent.futures
import dataclasses
import ipaddress
import re
import sys
from pathlib import Path
from typing import Any

import requests
import urllib3
import yaml
from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from requests.auth import HTTPBasicAuth, HTTPDigestAuth

# Rejestratory używają często samopodpisanych certyfikatów na https.
urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)


# --------------------------------------------------------------------------- #
# Model danych
# --------------------------------------------------------------------------- #
@dataclasses.dataclass
class Camera:
    channel: int
    name: str = ""
    address: str = ""
    port: str = ""
    protocol: str = ""
    username: str = ""
    password: str = ""
    enabled: str = ""


@dataclasses.dataclass
class RecorderResult:
    name: str
    host: str
    status: str = "OK"
    error: str = ""
    model: str = ""
    cameras: list[Camera] = dataclasses.field(default_factory=list)


# --------------------------------------------------------------------------- #
# Klient Dahua / BCS CGI
# --------------------------------------------------------------------------- #
class DahuaClient:
    """Minimalny klient oficjalnego interfejsu CGI Dahua/BCS."""

    def __init__(
        self,
        host: str,
        username: str,
        password: str,
        port: int = 80,
        use_https: bool = False,
        timeout: float = 8.0,
    ) -> None:
        self.host = host
        self.port = port
        self.timeout = timeout
        scheme = "https" if use_https else "http"
        self.base = f"{scheme}://{host}:{port}"
        self.session = requests.Session()
        self.session.verify = False
        # Dahua używa HTTP Digest; część starszych firmware'ów - Basic.
        self._auths = [
            HTTPDigestAuth(username, password),
            HTTPBasicAuth(username, password),
        ]
        self._auth = None  # ustalony po pierwszym udanym żądaniu

    def _get(self, path: str) -> str:
        url = f"{self.base}{path}"
        last_exc: Exception | None = None
        auths = [self._auth] if self._auth else self._auths
        for auth in auths:
            try:
                resp = self.session.get(url, auth=auth, timeout=self.timeout)
            except requests.RequestException as exc:  # sieć / timeout
                last_exc = exc
                continue
            if resp.status_code == 401:
                last_exc = RuntimeError("401 - błędny login lub hasło")
                continue
            resp.raise_for_status()
            self._auth = auth  # zapamiętaj działającą metodę
            return resp.text
        if last_exc:
            raise last_exc
        raise RuntimeError("Brak odpowiedzi")

    def device_model(self) -> str:
        try:
            txt = self._get("/cgi-bin/magicBox.cgi?action=getDeviceType")
            # odpowiedź: "type=NVR4208-8P-4KS2"
            return txt.strip().split("=", 1)[-1].strip()
        except Exception:
            return ""

    def remote_devices(self) -> dict[int, dict[str, str]]:
        """Pobiera konfigurację kamer (zdalnych urządzeń)."""
        txt = self._get(
            "/cgi-bin/configManager.cgi?action=getConfig&name=RemoteDevice"
        )
        return _parse_table(txt, "RemoteDevice")

    def channel_titles(self) -> dict[int, str]:
        try:
            txt = self._get(
                "/cgi-bin/configManager.cgi?action=getConfig&name=ChannelTitle"
            )
        except Exception:
            return {}
        tbl = _parse_table(txt, "ChannelTitle")
        return {idx: row.get("Name", "") for idx, row in tbl.items()}


# --------------------------------------------------------------------------- #
# Parser odpowiedzi CGI
# --------------------------------------------------------------------------- #
#   table.RemoteDevice[0].UserName=admin
#   table.RemoteDevice[0].Password=xxxx
_LINE_RE = re.compile(
    r"^table\.(?P<name>\w+)\[(?P<idx>\d+)\]\.(?P<key>[\w.\[\]]+)=(?P<val>.*)$"
)


def _parse_table(text: str, name: str) -> dict[int, dict[str, str]]:
    out: dict[int, dict[str, str]] = {}
    for raw in text.splitlines():
        m = _LINE_RE.match(raw.strip())
        if not m or m.group("name") != name:
            continue
        idx = int(m.group("idx"))
        key = m.group("key")
        val = m.group("val")
        out.setdefault(idx, {})[key] = val
    return out


# --------------------------------------------------------------------------- #
# Pobranie jednego rejestratora
# --------------------------------------------------------------------------- #
def fetch_recorder(cfg: dict[str, Any], timeout: float) -> RecorderResult:
    host = str(cfg["host"]).strip()
    name = str(cfg.get("name") or host)
    result = RecorderResult(name=name, host=host)

    client = DahuaClient(
        host=host,
        username=str(cfg.get("username", "admin")),
        password=str(cfg.get("password", "")),
        port=int(cfg.get("port", 80)),
        use_https=bool(cfg.get("https", False)),
        timeout=timeout,
    )

    try:
        result.model = client.device_model()
        devices = client.remote_devices()
        titles = client.channel_titles()
    except Exception as exc:
        result.status = "BŁĄD"
        result.error = str(exc)
        return result

    for idx in sorted(devices):
        row = devices[idx]
        cam = Camera(
            channel=idx + 1,
            name=row.get("Name") or titles.get(idx, ""),
            address=row.get("Address", ""),
            port=row.get("Port", ""),
            protocol=row.get("ProtocolType", ""),
            username=row.get("UserName", ""),
            password=row.get("Password", ""),
            enabled=row.get("Enable", ""),
        )
        # pomiń całkiem puste wpisy (nieużywane sloty)
        if cam.address or cam.username or cam.name:
            result.cameras.append(cam)

    if not result.cameras:
        result.status = "OK (brak skonfigurowanych kamer)"
    return result


# --------------------------------------------------------------------------- #
# Zapis do Excela
# --------------------------------------------------------------------------- #
HEADERS = [
    "Rejestrator",
    "Adres rejestratora",
    "Model",
    "Kanał",
    "Nazwa kamery",
    "Adres kamery",
    "Port",
    "Protokół",
    "Login",
    "Hasło",
    "Aktywna",
    "Status",
]


def write_excel(results: list[RecorderResult], path: Path) -> None:
    wb = Workbook()
    ws = wb.active
    ws.title = "Kamery"

    header_fill = PatternFill("solid", fgColor="1F4E78")
    header_font = Font(bold=True, color="FFFFFF")
    for col, title in enumerate(HEADERS, start=1):
        c = ws.cell(row=1, column=col, value=title)
        c.fill = header_fill
        c.font = header_font
        c.alignment = Alignment(horizontal="center", vertical="center")

    row_i = 2
    for res in results:
        if res.cameras:
            for cam in res.cameras:
                ws.cell(row=row_i, column=1, value=res.name)
                ws.cell(row=row_i, column=2, value=res.host)
                ws.cell(row=row_i, column=3, value=res.model)
                ws.cell(row=row_i, column=4, value=cam.channel)
                ws.cell(row=row_i, column=5, value=cam.name)
                ws.cell(row=row_i, column=6, value=cam.address)
                ws.cell(row=row_i, column=7, value=cam.port)
                ws.cell(row=row_i, column=8, value=cam.protocol)
                ws.cell(row=row_i, column=9, value=cam.username)
                ws.cell(row=row_i, column=10, value=cam.password)
                ws.cell(row=row_i, column=11, value=cam.enabled)
                ws.cell(row=row_i, column=12, value=res.status)
                row_i += 1
        else:
            ws.cell(row=row_i, column=1, value=res.name)
            ws.cell(row=row_i, column=2, value=res.host)
            ws.cell(row=row_i, column=3, value=res.model)
            ws.cell(row=row_i, column=12, value=f"{res.status} {res.error}".strip())
            row_i += 1

    # szerokości kolumn
    widths = [22, 18, 20, 7, 22, 16, 7, 12, 16, 20, 9, 30]
    for col, w in enumerate(widths, start=1):
        ws.column_dimensions[get_column_letter(col)].width = w
    ws.freeze_panes = "A2"

    path.parent.mkdir(parents=True, exist_ok=True)
    wb.save(path)


# --------------------------------------------------------------------------- #
# CLI
# --------------------------------------------------------------------------- #
def load_config(path: Path) -> list[dict[str, Any]]:
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    if isinstance(data, dict):
        data = data.get("recorders", [])
    if not isinstance(data, list) or not data:
        raise SystemExit(f"Brak listy 'recorders' w pliku {path}")
    return data


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(
        description="Eksport danych logowania kamer z rejestratorów Dahua/BCS do Excela."
    )
    ap.add_argument(
        "-c", "--config", default="recorders.yaml",
        help="plik YAML z listą rejestratorów (domyślnie: recorders.yaml)",
    )
    ap.add_argument(
        "-o", "--output", default="kamery.xlsx",
        help="plik wynikowy Excel (domyślnie: kamery.xlsx)",
    )
    ap.add_argument("--timeout", type=float, default=8.0, help="timeout połączenia [s]")
    ap.add_argument("--workers", type=int, default=8, help="liczba równoległych połączeń")
    args = ap.parse_args(argv)

    cfg_path = Path(args.config)
    if not cfg_path.exists():
        print(f"Nie znaleziono pliku konfiguracji: {cfg_path}", file=sys.stderr)
        print("Skopiuj recorders.example.yaml -> recorders.yaml i uzupełnij dane.",
              file=sys.stderr)
        return 2

    recorders = load_config(cfg_path)
    print(f"Wczytano {len(recorders)} rejestrator(ów). Łączę...\n")

    results: list[RecorderResult] = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=args.workers) as ex:
        futs = {
            ex.submit(fetch_recorder, r, args.timeout): r for r in recorders
        }
        for fut in concurrent.futures.as_completed(futs):
            res = fut.result()
            results.append(res)
            tag = "✓" if res.status.startswith("OK") else "✗"
            extra = f" ({len(res.cameras)} kamer)" if res.cameras else ""
            err = f" — {res.error}" if res.error else ""
            print(f"  {tag} {res.name} [{res.host}]{extra}{err}")

    # zachowaj kolejność z pliku konfiguracji
    order = {str(r.get("host")): i for i, r in enumerate(recorders)}
    results.sort(key=lambda r: order.get(r.host, 999))

    out = Path(args.output)
    write_excel(results, out)
    total = sum(len(r.cameras) for r in results)
    print(f"\nZapisano {total} kamer z {len(results)} rejestratorów do: {out.resolve()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
