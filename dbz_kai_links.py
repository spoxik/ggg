#!/usr/bin/env python3
"""
Zbiera linki do pobrania odcinków z:
    https://nedds24.pl/series.php?slug=dragon-ball-z-kai

Co robi:
  1. Otwiera stronę serii i zbiera wszystkie linki do odcinków.
  2. Wchodzi w każdy odcinek, próbuje uruchomić odtwarzacz i szuka adresu wideo:
       - <video src> / <source src> (też wewnątrz iframe'ów),
       - linki .mp4/.mkv/.m3u8 w kodzie strony,
       - żądania sieciowe przeglądarki (logi wydajności Chrome),
       - adresy iframe'ów z odtwarzaczami (jako zapas - JDownloader zwykle je obsługuje).
  3. Zapisuje wyniki do:
       - linki.txt  -> jeden link na linię (Dodaj linki / "Import" w JDownloader, IDM, FDM),
       - linki.csv  -> odcinek; strona odcinka; link; typ źródła.

Wymagania:
    pip install selenium
    (Selenium 4.6+ sam pobierze chromedriver; wymagany zainstalowany Chrome/Chromium)

Użycie:
    python dbz_kai_links.py
    python dbz_kai_links.py --headless
    python dbz_kai_links.py --episode-selector "a.episode-link"   # gdy automat nie trafi w linki
    python dbz_kai_links.py --limit 3                              # test na 3 odcinkach
"""

import argparse
import csv
import json
import re
import time
from urllib.parse import urljoin, urlparse

from selenium import webdriver
from selenium.common.exceptions import (
    JavascriptException,
    NoSuchElementException,
    TimeoutException,
    WebDriverException,
)
from selenium.webdriver.common.by import By
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.support.ui import WebDriverWait

SERIES_URL = "https://nedds24.pl/series.php?slug=dragon-ball-z-kai"

# Wzorce adresów, które wyglądają na stronę odcinka.
EPISODE_HREF_RE = re.compile(
    r"(episode|odcinek|watch|play|film|movie|video|ep=|e=|\bs\d+e\d+\b)", re.I
)
# Bezpośrednie pliki wideo / playlisty.
MEDIA_RE = re.compile(
    r"https?://[^\s\"'<>\\]+?\.(?:mp4|mkv|webm|avi|m3u8)(?:\?[^\s\"'<>\\]*)?", re.I
)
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


def make_driver(headless: bool) -> webdriver.Chrome:
    opts = webdriver.ChromeOptions()
    if headless:
        opts.add_argument("--headless=new")
    opts.add_argument("--no-sandbox")
    opts.add_argument("--disable-dev-shm-usage")
    opts.add_argument("--mute-audio")
    opts.add_argument("--autoplay-policy=no-user-gesture-required")
    opts.add_argument("--window-size=1366,900")
    # Włącza logi sieciowe, z których wyciągniemy adresy plików wideo.
    opts.set_capability("goog:loggingPrefs", {"performance": "ALL"})
    driver = webdriver.Chrome(options=opts)
    driver.set_page_load_timeout(60)
    return driver


def collect_episode_links(driver, series_url: str, selector: str | None):
    driver.get(series_url)
    WebDriverWait(driver, 20).until(
        EC.presence_of_element_located((By.TAG_NAME, "a"))
    )
    time.sleep(2)  # na wypadek listy ładowanej JS-em

    host = urlparse(series_url).netloc
    anchors = driver.find_elements(By.CSS_SELECTOR, selector or "a[href]")

    episodes, seen = [], set()
    for a in anchors:
        try:
            href = a.get_attribute("href")
            title = (a.text or a.get_attribute("title") or "").strip()
        except WebDriverException:
            continue
        if not href or href.startswith(("javascript:", "mailto:", "#")):
            continue
        href = urljoin(series_url, href)
        if href in seen or href.rstrip("/") == series_url.rstrip("/"):
            continue
        if not selector:
            # Bez selektora: tylko ta sama domena i adres wyglądający na odcinek.
            if urlparse(href).netloc != host:
                continue
            if "series.php" in href or not EPISODE_HREF_RE.search(href):
                continue
        seen.add(href)
        episodes.append((title or f"Odcinek {len(episodes) + 1}", href))
    return episodes


def try_click_play(driver):
    for sel in PLAY_SELECTORS:
        try:
            el = driver.find_element(By.CSS_SELECTOR, sel)
            if el.is_displayed():
                driver.execute_script("arguments[0].click();", el)
                return True
        except (NoSuchElementException, WebDriverException):
            continue
    return False


def video_sources_in_current_frame(driver):
    try:
        return driver.execute_script(
            """
            const out = [];
            document.querySelectorAll('video, video source, source').forEach(v => {
                const s = v.currentSrc || v.src || v.getAttribute('src');
                if (s) out.push(s);
            });
            document.querySelectorAll('a[href]').forEach(a => {
                if (/\\.(mp4|mkv|webm|avi|m3u8)(\\?|$)/i.test(a.href) ||
                    /download|pobierz/i.test(a.textContent)) out.push(a.href);
            });
            return out;
            """
        ) or []
    except JavascriptException:
        return []


def scan_frames(driver, depth=0, max_depth=3):
    """Szuka <video> w bieżącym dokumencie i rekurencyjnie w iframe'ach."""
    found, iframes = [], []
    found += [("video", s) for s in video_sources_in_current_frame(driver)]
    found += [("html", m) for m in MEDIA_RE.findall(driver.page_source)]

    if depth >= max_depth:
        return found, iframes

    frames = driver.find_elements(By.TAG_NAME, "iframe")
    for i in range(len(frames)):
        try:
            frame = driver.find_elements(By.TAG_NAME, "iframe")[i]
            src = frame.get_attribute("src")
            if src and src.startswith("http"):
                iframes.append(src)
            driver.switch_to.frame(frame)
            try_click_play(driver)
            time.sleep(1)
            f, ifr = scan_frames(driver, depth + 1, max_depth)
            found += f
            iframes += ifr
        except WebDriverException:
            pass
        finally:
            driver.switch_to.parent_frame()
    return found, iframes


def media_from_network_log(driver):
    urls = []
    try:
        logs = driver.get_log("performance")
    except WebDriverException:
        return urls
    for entry in logs:
        try:
            msg = json.loads(entry["message"])["message"]
        except (KeyError, ValueError):
            continue
        if msg.get("method") != "Network.responseReceived":
            continue
        resp = msg["params"]["response"]
        url, mime = resp.get("url", ""), resp.get("mimeType", "")
        if mime.startswith("video/") or "mpegurl" in mime.lower() or MEDIA_RE.match(url):
            urls.append(url)
    return urls


def is_junk(url: str) -> bool:
    u = url.lower()
    return (
        u.startswith("blob:")
        or u.startswith("data:")
        or any(x in u for x in ("doubleclick", "googlesyndication", "/ads", "preroll"))
    )


def best_link(candidates):
    """Kolejność: mp4/mkv > m3u8 > reszta."""
    def score(item):
        _, url = item
        u = url.lower()
        if re.search(r"\.(mp4|mkv|webm|avi)(\?|$)", u):
            return 0
        if ".m3u8" in u:
            return 1
        return 2
    return sorted(candidates, key=score)[0] if candidates else None


def process_episode(driver, url, wait):
    driver.get_log("performance")  # wyczyść stare wpisy
    driver.get(url)
    time.sleep(wait)
    try_click_play(driver)
    time.sleep(wait)

    found, iframes = scan_frames(driver)
    found += [("network", u) for u in media_from_network_log(driver)]

    # unikalne, bez śmieci
    seen, media = set(), []
    for kind, u in found:
        u = urljoin(url, u)
        if u not in seen and not is_junk(u):
            seen.add(u)
            media.append((kind, u))

    best = best_link(media)
    if best:
        return best
    if iframes:
        # Brak bezpośredniego pliku: zwracamy adres odtwarzacza (hosting).
        # JDownloader / yt-dlp potrafią z niego wyciągnąć wideo.
        return ("iframe", iframes[0])
    return None


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--url", default=SERIES_URL)
    p.add_argument("--episode-selector", help="CSS selektor linków do odcinków")
    p.add_argument("--headless", action="store_true")
    p.add_argument("--wait", type=float, default=4, help="sekundy czekania na odtwarzacz")
    p.add_argument("--limit", type=int, default=0, help="przetwórz tylko N odcinków")
    p.add_argument("--txt", default="linki.txt")
    p.add_argument("--csv", default="linki.csv")
    args = p.parse_args()

    driver = make_driver(args.headless)
    main_window = None
    try:
        episodes = collect_episode_links(driver, args.url, args.episode_selector)
        if not episodes:
            print("Nie znaleziono linków do odcinków. Podaj --episode-selector "
                  "(np. sprawdź w DevTools klasę linków odcinków).")
            return
        if args.limit:
            episodes = episodes[: args.limit]
        print(f"Znaleziono {len(episodes)} odcinków.\n")

        main_window = driver.current_window_handle
        rows, links = [], []
        for i, (title, ep_url) in enumerate(episodes, 1):
            print(f"[{i}/{len(episodes)}] {title}")
            try:
                result = process_episode(driver, ep_url, args.wait)
            except (TimeoutException, WebDriverException) as e:
                print(f"    błąd: {e.__class__.__name__}")
                result = None

            # zamknij ewentualne wyskakujące okna reklam
            for h in driver.window_handles:
                if h != main_window:
                    driver.switch_to.window(h)
                    driver.close()
            driver.switch_to.window(main_window)

            if result:
                kind, link = result
                print(f"    [{kind}] {link}")
                links.append(link)
                rows.append([title, ep_url, link, kind])
            else:
                print("    nie znaleziono linku")
                rows.append([title, ep_url, "", "brak"])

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
    finally:
        driver.quit()


if __name__ == "__main__":
    main()
