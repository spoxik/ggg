#!/usr/bin/env python3
"""
Zbiera linki do pobrania odcinków W WERSJI Z LEKTOREM (Playwright).

Co robi:
  1. Otwiera podaną stronę z listą odcinków i zbiera linki do odcinków.
  2. Na stronie każdego odcinka szuka wersji z lektorem (przycisk / zakładka /
     wiersz tabeli / opcja listy z napisem "Lektor"), wybiera ją i szuka adresu wideo:
       - ruch sieciowy (odpowiedzi video/* i playlisty .m3u8), także z iframe'ów,
       - <video src> / <source src> we wszystkich ramkach,
       - linki .mp4/.mkv/.m3u8 w kodzie strony,
       - jako zapas: adres odtwarzacza (iframe / atrybut data-*).
     Odcinki bez wersji z lektorem są pomijane (oznaczone w CSV jako "brak lektora").
  3. Zapisuje wyniki do:
       - linki.txt  -> jeden link na linię (JDownloader, IDM, FDM),
       - linki.csv  -> lista; odcinek; strona odcinka; link; typ źródła.

Wymagania:
    pip install playwright
    playwright install chromium

Użycie:
    python dbz_kai_links.py "https://nedds24.pl/series.php?slug=dragon-ball-z-kai"
    python dbz_kai_links.py LINK1 LINK2               # kilka list naraz
    python dbz_kai_links.py --list-file listy.txt     # linki do list z pliku (1 na linię)
    python dbz_kai_links.py                           # bez linku -> zapyta o niego
    python dbz_kai_links.py LINK --limit 3 --show     # test na 3 odcinkach z oknem
    python dbz_kai_links.py LINK --version dubbing    # inna wersja zamiast lektora
    python dbz_kai_links.py LINK --episode-selector "a.episode-link"
"""

import argparse
import csv
import re
from urllib.parse import urljoin, urlparse

from playwright.sync_api import Error as PWError
from playwright.sync_api import TimeoutError as PWTimeout
from playwright.sync_api import sync_playwright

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
# Nazwy innych wersji językowych - jeśli żadnej nie ma na stronie, a jest "lektor",
# to domyślnie załadowany odtwarzacz jest wersją z lektorem.
OTHER_VERSIONS_RE = re.compile(r"napisy|dubbing|oryginał|original|\bsub\b|\beng\b", re.I)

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
        if (/\.(mp4|mkv|webm|avi|m3u8)(\?|$)/i.test(a.href)) out.push(a.href);
    });
    return out;
}
"""

# Dla elementu z napisem "Lektor" wybiera, w co kliknąć, i zbiera adresy z atrybutów
# (np. <tr data-iframe="https://..."> albo <a data-src="...">).
JS_VERSION_TARGET = r"""
(el) => {
    const CLICKABLE = 'a, button, [onclick], [role=button], [role=tab], [data-src], ' +
                      '[data-url], [data-iframe], [data-link], [data-video], [data-embed]';
    const row = el.closest('tr, li, [role=row], [class*=player i], [class*=server i], ' +
                           '[class*=item i], [class*=row i]') || el.parentElement || el;
    let target = el.matches(CLICKABLE) ? el : (el.closest(CLICKABLE) || row.querySelector(CLICKABLE) || el);
    const urls = [];
    for (const node of [target, el, row, ...row.querySelectorAll('*')]) {
        for (const at of node.attributes || []) {
            const v = at.value || '';
            if (at.name.startsWith('data-') && /^(https?:)?\/\//.test(v)) urls.push(v);
        }
    }
    if (target.tagName === 'A' && target.href && !target.href.startsWith('javascript:')
        && target.getAttribute('href') !== '#') urls.push('PAGE:' + target.href);
    target.setAttribute('data-pw-version-target', '1');
    return {tag: el.tagName, urls};
}
"""


def collect_episode_links(page, list_url, selector):
    page.goto(list_url, wait_until="domcontentloaded")
    try:
        page.wait_for_load_state("networkidle", timeout=10_000)
    except PWTimeout:
        pass

    items = page.eval_on_selector_all(
        selector or "a[href]",
        "els => els.map(a => [(a.innerText || a.title || '').trim(), a.href])",
    )

    host = urlparse(list_url).netloc
    episodes, seen = [], set()
    for title, href in items:
        if not href or href.startswith(("javascript:", "mailto:")):
            continue
        href = urljoin(list_url, href).split("#")[0]
        if href in seen or href.rstrip("/") == list_url.rstrip("/"):
            continue
        if not selector:
            if urlparse(href).netloc != host:
                continue
            if "series.php" in href or not EPISODE_HREF_RE.search(href):
                continue
        seen.add(href)
        episodes.append((title or f"Odcinek {len(episodes) + 1}", href))
    return episodes


def try_click_play(page):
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


def clean(items, exclude=()):
    seen, out = set(exclude), []
    for kind, u in items:
        if u.startswith(("blob:", "data:")) or JUNK_RE.search(u) or u in seen:
            continue
        seen.add(u)
        out.append((kind, u))
    return out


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


def find_version_options(page, version_re):
    """Elementy (we wszystkich ramkach) z krótkim tekstem pasującym do wersji, np. 'Lektor PL'."""
    options = []
    for frame in page.frames:
        try:
            loc = frame.get_by_text(version_re)
            for i in range(min(loc.count(), 10)):
                el = loc.nth(i)
                text = (el.inner_text(timeout=1_000) or "").strip()
                if text and len(text) <= 60:
                    options.append((frame, el, text))
        except PWError:
            continue
    return options


def page_mentions_other_versions(page, version_re):
    try:
        body = page.inner_text("body", timeout=2_000)
    except PWError:
        return False
    other = [m for m in OTHER_VERSIONS_RE.findall(body) if not version_re.search(m)]
    return bool(other)


def process_episode(page, url, wait_ms, version_re, max_options):
    """Zwraca (typ, link), ('brak-wersji', '') albo None."""
    network = []

    def on_response(resp):
        ct = (resp.headers.get("content-type") or "").lower()
        if ct.startswith("video/") or "mpegurl" in ct or MEDIA_RE.match(resp.url):
            network.append(("network", resp.url))

    page.on("response", on_response)
    try:
        page.goto(url, wait_until="domcontentloaded")
        page.wait_for_timeout(wait_ms)

        options = find_version_options(page, version_re)
        if not options:
            return ("brak-wersji", "")

        # Co jest załadowane domyślnie (może to być np. wersja z napisami) - pomijamy to.
        base_found, base_iframes = scan_frames(page)
        baseline = {u for _, u in network + base_found} | set(base_iframes)
        only_version = not page_mentions_other_versions(page, version_re)

        for frame, el, text in options[:max_options]:
            network.clear()
            try:
                info = el.evaluate(JS_VERSION_TARGET)
                if info["tag"] == "OPTION":
                    value = el.get_attribute("value") or text
                    el.locator("xpath=ancestor::select").select_option(value)
                else:
                    frame.locator("[data-pw-version-target='1']").last.click(
                        timeout=3_000, force=True
                    )
            except PWError:
                info = {"urls": []}

            try:
                page.wait_for_load_state("domcontentloaded", timeout=10_000)
            except PWTimeout:
                pass
            page.wait_for_timeout(wait_ms)
            try_click_play(page)
            page.wait_for_timeout(wait_ms)

            found, iframes = scan_frames(page)
            media = clean(network + found, exclude=baseline)
            best = best_link(media)
            if best:
                return best

            new_iframes = [u for u in iframes if u not in baseline]
            if new_iframes:
                return ("iframe", new_iframes[0])

            players = [u for u in info["urls"] if not u.startswith("PAGE:")]
            if players:
                return ("player", urljoin(url, players[0]))

        # Kliknięcie nic nie zmieniło, a na stronie jest tylko wersja z lektorem
        # -> to, co było załadowane od początku, jest wersją z lektorem.
        if only_version:
            best = best_link(clean(base_found))
            if best:
                return best
            if base_iframes:
                return ("iframe", base_iframes[0])
        return None
    finally:
        page.remove_listener("response", on_response)


def read_list_urls(args):
    urls = list(args.urls)
    if args.list_file:
        with open(args.list_file, encoding="utf-8") as f:
            urls += [l.strip() for l in f if l.strip() and not l.startswith("#")]
    if not urls:
        url = input("Podaj link do listy odcinków: ").strip()
        if url:
            urls.append(url)
    for u in urls:
        if not u.startswith(("http://", "https://")):
            raise SystemExit(f"To nie wygląda na link: {u}")
    return urls


def main():
    p = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    p.add_argument("urls", nargs="*", help="link(i) do strony z listą odcinków")
    p.add_argument("--list-file", help="plik z linkami do list (jeden na linię)")
    p.add_argument("--version", default="lektor",
                   help="wersja do zebrania, wyrażenie regularne (domyślnie: lektor)")
    p.add_argument("--max-options", type=int, default=3,
                   help="ile odtwarzaczy z lektorem sprawdzić na odcinek (domyślnie 3)")
    p.add_argument("--episode-selector", help="CSS selektor linków do odcinków")
    p.add_argument("--show", action="store_true", help="pokaż okno przeglądarki")
    p.add_argument("--chrome-path", help="ścieżka do własnego Chrome/Chromium")
    p.add_argument("--wait", type=float, default=4, help="sekundy czekania na odtwarzacz")
    p.add_argument("--limit", type=int, default=0, help="przetwórz tylko N odcinków z każdej listy")
    p.add_argument("--txt", default="linki.txt")
    p.add_argument("--csv", default="linki.csv")
    args = p.parse_args()

    list_urls = read_list_urls(args)
    if not list_urls:
        raise SystemExit("Nie podano linku do listy.")
    version_re = re.compile(args.version, re.I)
    wait_ms = int(args.wait * 1000)

    rows, links = [], []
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
        context.on("page", lambda popup: popup.close() if popup != page else None)

        for list_url in list_urls:
            print(f"\n=== Lista: {list_url}")
            try:
                episodes = collect_episode_links(page, list_url, args.episode_selector)
            except PWError as e:
                print(f"    błąd otwierania listy: {str(e).splitlines()[0]}")
                continue
            if not episodes:
                print("    Nie znaleziono linków do odcinków. Podaj --episode-selector.")
                continue
            if args.limit:
                episodes = episodes[: args.limit]
            print(f"Znaleziono {len(episodes)} odcinków.\n")

            for i, (title, ep_url) in enumerate(episodes, 1):
                print(f"[{i}/{len(episodes)}] {title}")
                try:
                    result = process_episode(page, ep_url, wait_ms, version_re, args.max_options)
                except PWError as e:
                    print(f"    błąd: {str(e).splitlines()[0]}")
                    result = None

                if result and result[0] == "brak-wersji":
                    print(f"    pominięto - brak wersji '{args.version}'")
                    rows.append([list_url, title, ep_url, "", f"brak {args.version}"])
                elif result:
                    kind, link = result
                    print(f"    [{kind}] {link}")
                    links.append(link)
                    rows.append([list_url, title, ep_url, link, kind])
                else:
                    print("    jest wersja z lektorem, ale nie znaleziono linku")
                    rows.append([list_url, title, ep_url, "", "nie znaleziono"])

        browser.close()

    with open(args.txt, "w", encoding="utf-8") as f:
        f.write("\n".join(links) + ("\n" if links else ""))
    with open(args.csv, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f, delimiter=";")
        w.writerow(["lista", "odcinek", "strona", "link", "typ"])
        w.writerows(rows)

    print(f"\nGotowe: {len(links)}/{len(rows)} linków -> {args.txt}, {args.csv}")
    if any(r[4] in ("iframe", "player") for r in rows) or any(".m3u8" in l for l in links):
        print("Uwaga: linki .m3u8 i adresy odtwarzaczy (typ 'iframe'/'player') pobierzesz "
              "przez JDownloader 2 lub: yt-dlp -a linki.txt")


if __name__ == "__main__":
    main()
