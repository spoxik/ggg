#!/usr/bin/env python3
"""
cctv_export_gui - graficzny interfejs do inwentaryzacji kamer Dahua/BCS.

Okno (Tkinter, bez dodatkowych zależności):
  * lista rejestratorów (dodaj / edytuj / usuń, wczytaj / zapisz YAML),
  * przycisk pobrania danych i eksportu do Excela,
  * log postępu i wynik.

Backend (łączenie, parsowanie, zapis XLSX) pochodzi z cctv_export.py.
"""

from __future__ import annotations

import queue
import threading
from pathlib import Path

import tkinter as tk
from tkinter import filedialog, messagebox, ttk

import yaml

import cctv_export as core

COLUMNS = [("name", "Nazwa", 160), ("host", "Host / IP", 130),
           ("port", "Port", 60), ("username", "Login", 110),
           ("https", "HTTPS", 60)]


class RecorderDialog(tk.Toplevel):
    """Okno dodawania / edycji rejestratora."""

    def __init__(self, master, data: dict | None = None):
        super().__init__(master)
        self.title("Rejestrator")
        self.resizable(False, False)
        self.result: dict | None = None
        data = data or {}

        self.vars = {
            "name": tk.StringVar(value=data.get("name", "")),
            "host": tk.StringVar(value=data.get("host", "")),
            "port": tk.StringVar(value=str(data.get("port", 80))),
            "username": tk.StringVar(value=data.get("username", "admin")),
            "password": tk.StringVar(value=data.get("password", "")),
        }
        self.https = tk.BooleanVar(value=bool(data.get("https", False)))

        rows = [
            ("Nazwa (etykieta)", "name", False),
            ("Host / IP", "host", False),
            ("Port", "port", False),
            ("Login administratora", "username", False),
            ("Hasło administratora", "password", True),
        ]
        for i, (label, key, secret) in enumerate(rows):
            ttk.Label(self, text=label).grid(row=i, column=0, sticky="e",
                                             padx=8, pady=4)
            e = ttk.Entry(self, textvariable=self.vars[key], width=32,
                          show="*" if secret else "")
            e.grid(row=i, column=1, padx=8, pady=4)
        ttk.Checkbutton(self, text="Połączenie HTTPS", variable=self.https)\
            .grid(row=len(rows), column=1, sticky="w", padx=8, pady=4)

        btns = ttk.Frame(self)
        btns.grid(row=len(rows) + 1, column=0, columnspan=2, pady=10)
        ttk.Button(btns, text="OK", command=self._ok).pack(side="left", padx=6)
        ttk.Button(btns, text="Anuluj", command=self.destroy).pack(side="left", padx=6)

        self.transient(master)
        self.grab_set()
        self.wait_window()

    def _ok(self):
        host = self.vars["host"].get().strip()
        if not host:
            messagebox.showwarning("Brak danych", "Podaj host / IP.", parent=self)
            return
        try:
            port = int(self.vars["port"].get() or 80)
        except ValueError:
            messagebox.showwarning("Błąd", "Port musi być liczbą.", parent=self)
            return
        self.result = {
            "name": self.vars["name"].get().strip() or host,
            "host": host,
            "port": port,
            "username": self.vars["username"].get().strip() or "admin",
            "password": self.vars["password"].get(),
            "https": self.https.get(),
        }
        self.destroy()


class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("CCTV Export — kamery Dahua / BCS")
        self.geometry("820x560")
        self.recorders: list[dict] = []
        self.queue: queue.Queue = queue.Queue()
        self._build()

    # ----- budowa UI ----------------------------------------------------- #
    def _build(self):
        # lista rejestratorów
        top = ttk.LabelFrame(self, text="Rejestratory")
        top.pack(fill="both", expand=False, padx=10, pady=(10, 6))

        self.tree = ttk.Treeview(
            top, columns=[c[0] for c in COLUMNS], show="headings", height=7
        )
        for key, title, width in COLUMNS:
            self.tree.heading(key, text=title)
            self.tree.column(key, width=width, anchor="w")
        self.tree.pack(side="left", fill="both", expand=True, padx=(8, 0), pady=8)
        self.tree.bind("<Double-1>", lambda e: self._edit())

        sb = ttk.Scrollbar(top, orient="vertical", command=self.tree.yview)
        sb.pack(side="left", fill="y", pady=8)
        self.tree.configure(yscrollcommand=sb.set)

        bbar = ttk.Frame(top)
        bbar.pack(side="left", fill="y", padx=8, pady=8)
        for text, cmd in [
            ("Dodaj", self._add), ("Edytuj", self._edit), ("Usuń", self._remove),
            ("—", None),
            ("Wczytaj YAML", self._load_yaml), ("Zapisz YAML", self._save_yaml),
        ]:
            if text == "—":
                ttk.Separator(bbar).pack(fill="x", pady=6)
                continue
            ttk.Button(bbar, text=text, width=14, command=cmd).pack(pady=2)

        # opcje + uruchomienie
        mid = ttk.Frame(self)
        mid.pack(fill="x", padx=10, pady=6)
        ttk.Label(mid, text="Timeout [s]:").pack(side="left")
        self.timeout = tk.StringVar(value="8")
        ttk.Entry(mid, textvariable=self.timeout, width=5).pack(side="left", padx=(2, 12))
        ttk.Label(mid, text="Wątki:").pack(side="left")
        self.workers = tk.StringVar(value="8")
        ttk.Entry(mid, textvariable=self.workers, width=5).pack(side="left", padx=(2, 12))
        self.run_btn = ttk.Button(mid, text="Pobierz i eksportuj do Excela",
                                  command=self._run)
        self.run_btn.pack(side="right")

        # log / wynik
        low = ttk.LabelFrame(self, text="Postęp")
        low.pack(fill="both", expand=True, padx=10, pady=(6, 10))
        self.log = tk.Text(low, height=12, state="disabled", wrap="word")
        self.log.pack(side="left", fill="both", expand=True, padx=(8, 0), pady=8)
        lsb = ttk.Scrollbar(low, orient="vertical", command=self.log.yview)
        lsb.pack(side="left", fill="y", pady=8)
        self.log.configure(yscrollcommand=lsb.set)

    # ----- obsługa listy ------------------------------------------------- #
    def _refresh(self):
        self.tree.delete(*self.tree.get_children())
        for i, r in enumerate(self.recorders):
            self.tree.insert("", "end", iid=str(i), values=(
                r.get("name", ""), r.get("host", ""), r.get("port", 80),
                r.get("username", ""), "tak" if r.get("https") else "nie",
            ))

    def _selected(self) -> int | None:
        sel = self.tree.selection()
        return int(sel[0]) if sel else None

    def _add(self):
        dlg = RecorderDialog(self)
        if dlg.result:
            self.recorders.append(dlg.result)
            self._refresh()

    def _edit(self):
        i = self._selected()
        if i is None:
            return
        dlg = RecorderDialog(self, self.recorders[i])
        if dlg.result:
            self.recorders[i] = dlg.result
            self._refresh()

    def _remove(self):
        i = self._selected()
        if i is None:
            return
        del self.recorders[i]
        self._refresh()

    def _load_yaml(self):
        path = filedialog.askopenfilename(
            title="Wczytaj listę rejestratorów",
            filetypes=[("YAML", "*.yaml *.yml"), ("Wszystkie", "*.*")])
        if not path:
            return
        try:
            data = yaml.safe_load(Path(path).read_text(encoding="utf-8"))
            if isinstance(data, dict):
                data = data.get("recorders", [])
            self.recorders = list(data or [])
            self._refresh()
            self._logln(f"Wczytano {len(self.recorders)} rejestratorów z {path}")
        except Exception as exc:
            messagebox.showerror("Błąd wczytywania", str(exc), parent=self)

    def _save_yaml(self):
        if not self.recorders:
            return
        path = filedialog.asksaveasfilename(
            title="Zapisz listę rejestratorów", defaultextension=".yaml",
            initialfile="recorders.yaml",
            filetypes=[("YAML", "*.yaml *.yml")])
        if not path:
            return
        Path(path).write_text(
            yaml.safe_dump({"recorders": self.recorders}, allow_unicode=True,
                           sort_keys=False), encoding="utf-8")
        self._logln(f"Zapisano listę do {path} (uwaga: zawiera hasła).")

    # ----- log ----------------------------------------------------------- #
    def _logln(self, text: str):
        self.log.configure(state="normal")
        self.log.insert("end", text + "\n")
        self.log.see("end")
        self.log.configure(state="disabled")

    # ----- uruchomienie eksportu ----------------------------------------- #
    def _run(self):
        if not self.recorders:
            messagebox.showinfo("Brak danych", "Dodaj co najmniej jeden rejestrator.",
                                parent=self)
            return
        out = filedialog.asksaveasfilename(
            title="Zapisz wynik Excel", defaultextension=".xlsx",
            initialfile="kamery.xlsx", filetypes=[("Excel", "*.xlsx")])
        if not out:
            return
        try:
            timeout = float(self.timeout.get())
            workers = int(self.workers.get())
        except ValueError:
            messagebox.showwarning("Błąd", "Timeout / wątki muszą być liczbami.",
                                   parent=self)
            return

        self.run_btn.configure(state="disabled")
        self._logln(f"\nŁączę z {len(self.recorders)} rejestratorami...")
        t = threading.Thread(
            target=self._worker,
            args=(list(self.recorders), out, timeout, workers),
            daemon=True)
        t.start()
        self.after(100, self._drain)

    def _worker(self, recorders, out, timeout, workers):
        import concurrent.futures
        results = []
        try:
            with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as ex:
                futs = {ex.submit(core.fetch_recorder, r, timeout): r
                        for r in recorders}
                for fut in concurrent.futures.as_completed(futs):
                    res = fut.result()
                    results.append(res)
                    tag = "OK " if res.status.startswith("OK") else "BŁĄD"
                    extra = f" ({len(res.cameras)} kamer)" if res.cameras else ""
                    err = f" — {res.error}" if res.error else ""
                    self.queue.put(("log", f"  [{tag}] {res.name} [{res.host}]{extra}{err}"))
            order = {str(r.get("host")): i for i, r in enumerate(recorders)}
            results.sort(key=lambda r: order.get(r.host, 999))
            core.write_excel(results, Path(out))
            total = sum(len(r.cameras) for r in results)
            self.queue.put(("log", f"\nGotowe: {total} kamer zapisanych do {out}"))
            self.queue.put(("done", out))
        except Exception as exc:
            self.queue.put(("log", f"\nBłąd: {exc}"))
            self.queue.put(("done", None))

    def _drain(self):
        try:
            while True:
                kind, payload = self.queue.get_nowait()
                if kind == "log":
                    self._logln(payload)
                elif kind == "done":
                    self.run_btn.configure(state="normal")
                    if payload:
                        messagebox.showinfo("Gotowe",
                                            f"Zapisano plik:\n{payload}", parent=self)
                    return
        except queue.Empty:
            pass
        self.after(100, self._drain)


if __name__ == "__main__":
    App().mainloop()
