#!/usr/bin/env python3
"""
Zbiera linki do pobrania odcinków z:
    https://nedds24.pl/series.php?slug=dragon-ball-z-kai
(wersja na Playwright)

Co robi:
  1. Otwiera stronę serii i zbiera wszystkie linki do odcinków.
  2. Wchodzi w każdy odcinek, klika "play" i szuka adresu wideo:
       - nasłuchuje ruchu sieciowego (odpowiedzi video/* i playlisty .m3u8),
         także z iframe'ów odtwarzaczy na innych domenach,
       - <video src> / <source src> we wszystkich ramkach strony,
       - linki .mp4/.mkv/.m3u8 w kodzie strony,
       - jako zapas: adres iframe'u z odtwarzaczem (JDownloader / yt-dlp go obsłużą).
  3. Zapisuje wyniki do:
       - linki.txt  -> jeden link na linię (JDownloader, IDM, FDM),
       - linki.csv  -> odcinek; strona odcinka; link; typ źródła.

Wymagania:
    pip install playwright
    playwright install chromium

Użycie:
    python dbz_kai_links.py --limit 3                              # test na 3 odcinkach
    python dbz_kai_links.py                                        # wszystkie, bez okna
    python dbz_kai_links.py --show                                 # z widocznym oknem
    python dbz_kai_links.py --episode-selector "a.episode-link"    # gdy automat nie trafi w linki
"""

import argparse
import csv
import re
from urllib.parse import urljoin, urlparse

from playwright.sync_api import Error as PWError
from playwright.sync_api import TimeoutError as PWTimeout
from playwright.sync_api import sync_playwright

SERIES_URL = "https://nedds24.pl/series.php?slug=dragon-ball-z-kai"

# Adresy, które wyglądają na stronę odcinka.
EPISODE_HREF_RE = re.compile(
    r"(episode|odcinek|watch|play|film|movie|video|ep=|e=|\bs\d+e\d+\b)", re.I
)
# Bezpośrednie pliki wideo / playlisty.
MEDIA_RE = re.compile(
    r"https?://[^\s\"'<>\\]+?\.(?:mp4|mkv|webm|avi|m3u8)(?:\?[^\s\"'<>\\]*)?", re.I
)
FILE_RE = re.compile(r"\.(mp4|mkv|webm|avi)(\?|$)", re.I)
JUNK_RE = re.compile(r"doubleclick|googlesyndication|/ads|preroll|vast", re.I)

# Przyciski "play" typowych odtwarzaczy.
PLAY_SELECTORS = [
    ".vjs-big-play-button",
    ".jw-icon-display",
    ".plyr__control--overlaid",
    "button[aria-label*='Play' i]",
    "button[class*='play' i]",
    "div[class*='play' i]",
    "video",
]

JS_VIDEO_SOURCES = r"""
() => {
    const out = [];
    document.querySelectorAll('video, video source, source').forEach(v => {
        const s = v.currentSrc || v.src || v.getAttribute('src');
        if (s) out.push(s);
    });
    document.querySelectorAll('a[href]').forEach(a => {
        if (/\.(mp4|mkv|webm|avi|m3u8)(\?|$)/i.test(a.href) ||
            /download|pobierz/i.test(a.textContent)) out.push(a.href);
    });
    return out;
}
"""


def collect_episode_links(page, series_url, selector):
    page.goto(series_url, wait_until="domcontentloaded")
    try:
        page.wait_for_load_state("networkidle", timeout=10_000)
    except PWTimeout:
        pass  # lista mogła się już załadować

    items = page.eval_on_selector_all(
        selector or "a[href]",
        "els => els.map(a => [(a.innerText || a.title || '').trim(), a.href])",
    )

    host = urlparse(series_url).netloc
    episodes, seen = [], set()
    for title, href in items:
        if not href or href.startswith(("javascript:", "mailto:")):
            continue
        href = urljoin(series_url, href).split("#")[0]
        if href in seen or href.rstrip("/") == series_url.rstrip("/"):
            continue
        if not selector:
            # Bez selektora: ta sama domena i adres wyglądający na odcinek.
            if urlparse(href).netloc != host:
                continue
            if "series.php" in href or not EPISODE_HREF_RE.search(href):
                continue
        seen.add(href)
        episodes.append((title or f"Odcinek {len(episodes) + 1}", href))
    return episodes


def try_click_play(page):
    """Klika pierwszy widoczny przycisk play w dowolnej ramce."""
    for frame in page.frames:
        for sel in PLAY_SELECTORS:
            try:
                loc = frame.locator(sel).first
                if loc.count() and loc.is_visible():
                    loc.click(timeout=2_000, force=True)
                    return True
            except PWError:
                continue
    return False


def scan_frames(page):
    found, iframes = [], []
    for frame in page.frames:
        try:
            for s in frame.evaluate(JS_VIDEO_SOURCES):
                found.append(("video", urljoin(frame.url, s)))
            found += [("html", m) for m in MEDIA_RE.findall(frame.content())]
        except PWError:
            continue
        if frame != page.main_frame and frame.url.startswith("http"):
            iframes.append(frame.url)
    return found, iframes


def best_link(candidates):
    """Kolejność: mp4/mkv > m3u8 > reszta."""
    def score(item):
        u = item[1]
        if FILE_RE.search(u):
            return 0
        if ".m3u8" in u.lower():
            return 1
        return 2
    return min(candidates, key=score) if candidates else None


def process_episode(page, url, wait_ms):
    network = []

    def on_response(resp):
        ct = (resp.headers.get("content-type") or "").lower()
        if ct.startswith("video/") or "mpegurl" in ct or MEDIA_RE.match(resp.url):
            network.append(("network", resp.url))

    page.on("response", on_response)
    try:
        page.goto(url, wait_until="domcontentloaded")
        page.wait_for_timeout(wait_ms)
        try_click_play(page)
        page.wait_for_timeout(wait_ms)
        found, iframes = scan_frames(page)
    finally:
        page.remove_listener("response", on_response)

    # sieć na początek - to jest to, co odtwarzacz naprawdę pobiera
    seen, media = set(), []
    for kind, u in network + found:
        if u.startswith(("blob:", "data:")) or JUNK_RE.search(u) or u in seen:
            continue
        seen.add(u)
        media.append((kind, u))

    best = best_link(media)
    if best:
        return best
    if iframes:
        return ("iframe", iframes[0])
    return None


def main():
    p = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    p.add_argument("--url", default=SERIES_URL)
    p.add_argument("--episode-selector", help="CSS selektor linków do odcinków")
    p.add_argument("--show", action="store_true", help="pokaż okno przeglądarki")
    p.add_argument("--chrome-path", help="ścieżka do własnego Chrome/Chromium (zamiast pobranego przez Playwright)")
    p.add_argument("--wait", type=float, default=4, help="sekundy czekania na odtwarzacz")
    p.add_argument("--limit", type=int, default=0, help="przetwórz tylko N odcinków")
    p.add_argument("--txt", default="linki.txt")
    p.add_argument("--csv", default="linki.csv")
    args = p.parse_args()

    with sync_playwright() as pw:
        browser = pw.chromium.launch(
            headless=not args.show,
            executable_path=args.chrome_path,
            args=["--autoplay-policy=no-user-gesture-required", "--mute-audio"],
        )
        context = browser.new_context(
            viewport={"width": 1366, "height": 900},
            user_agent=(
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
            ),
        )
        context.set_default_timeout(60_000)
        page = context.new_page()
        # zamykaj od razu wyskakujące okna reklam
        context.on("page", lambda popup: popup.close() if popup != page else None)

        episodes = collect_episode_links(page, args.url, args.episode_selector)
        if not episodes:
            print("Nie znaleziono linków do odcinków. Podaj --episode-selector "
                  "(sprawdź w DevTools klasę linków odcinków).")
            browser.close()
            return
        if args.limit:
            episodes = episodes[: args.limit]
        print(f"Znaleziono {len(episodes)} odcinków.\n")

        rows, links = [], []
        for i, (title, ep_url) in enumerate(episodes, 1):
            print(f"[{i}/{len(episodes)}] {title}")
            try:
                result = process_episode(page, ep_url, int(args.wait * 1000))
            except PWError as e:
                print(f"    błąd: {str(e).splitlines()[0]}")
                result = None

            if result:
                kind, link = result
                print(f"    [{kind}] {link}")
                links.append(link)
                rows.append([title, ep_url, link, kind])
            else:
                print("    nie znaleziono linku")
                rows.append([title, ep_url, "", "brak"])

        browser.close()

    with open(args.txt, "w", encoding="utf-8") as f:
        f.write("\n".join(links) + ("\n" if links else ""))
    with open(args.csv, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f, delimiter=";")
        w.writerow(["odcinek", "strona", "link", "typ"])
        w.writerows(rows)

    print(f"\nGotowe: {len(links)}/{len(episodes)} linków -> {args.txt}, {args.csv}")
    if any(r[3] == "iframe" for r in rows) or any(".m3u8" in l for l in links):
        print("Uwaga: linki .m3u8 i adresy odtwarzaczy (typ 'iframe') pobierzesz "
              "przez JDownloader 2 lub: yt-dlp -a linki.txt")


if __name__ == "__main__":
    main()
