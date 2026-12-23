"""Read-only live checks. No crawler submissions or private webmaster access."""
from concurrent.futures import ThreadPoolExecutor
from html.parser import HTMLParser
import json
from pathlib import Path
import re
import time
from urllib.request import Request, urlopen
from urllib.robotparser import RobotFileParser
import xml.etree.ElementTree as ET

ORIGIN = "https://blog.nmedia.pro"
DOCS = Path(__file__).resolve().parents[1] / "docs"


class Page(HTMLParser):
    def __init__(self):
        super().__init__()
        self.canonicals, self.directives = [], []
        self.course = False
        self.h1 = 0

    def handle_starttag(self, tag, attrs):
        d = {k: v or "" for k, v in attrs}
        if tag == "h1":
            self.h1 += 1
        if tag == "link" and "canonical" in d.get("rel", "").lower().split():
            self.canonicals.append(d.get("href"))
        if tag == "meta" and d.get("name", "").lower() in {"robots", "yandex", "yandexbot", "googlebot"}:
            self.directives.append(d.get("content", ""))
        if tag == "a" and d.get("href", "").split("?")[0].rstrip("/") == "https://nmedia.pro/academy":
            self.course = True


def get(path):
    req = Request(ORIGIN + path, headers={"User-Agent": "NmediaBlogAudit/1.0"})
    for n in range(3):
        try:
            with urlopen(req, timeout=12) as res:
                return res.status, res.url, res.headers.get_all("X-Robots-Tag", []), res.read()
        except OSError:
            if n == 2:
                raise
            time.sleep(2 ** n)


def audit(docs=DOCS, fetch=get):
    rules = RobotFileParser()
    rules.parse(fetch("/robots.txt")[3].decode("utf-8-sig").splitlines())
    sitemap = fetch("/sitemap.xml")[3]
    mapped = {node.text for node in ET.fromstring(sitemap).findall("{*}url/{*}loc")}
    print("SITEMAP", len(mapped), "matches docs:", sitemap.strip() == (docs / "sitemap.xml").read_bytes().strip())
    paths = sorted(p.relative_to(docs).parent.as_posix() for p in docs.glob("*/index.html")
                   if re.fullmatch("[a-z0-9-]+", p.parent.name))
    expected = {ORIGIN + "/" + s + "/" for s in paths} | {ORIGIN + "/"}
    for url in sorted(mapped ^ expected):
        print("SITEMAP mismatch", url)

    def inspect(slug):
        path = "/" + slug + "/" if slug else "/"
        url = ORIGIN + path
        flags = []
        if url not in mapped:
            flags.append("missing-sitemap")
        for bot in ("YandexBot", "Googlebot"):
            if not rules.can_fetch(bot, url):
                flags.append("robots-" + bot)
        try:
            status, final, headers, body = fetch(path)
        except OSError as exc:
            return [slug, getattr(exc, "code", 0), False, flags + [type(exc).__name__]]
        page = Page()
        page.feed(body.decode("utf-8", "replace"))
        if status != 200 or final != url:
            flags.append("http-or-redirect")
        if page.canonicals != [url]:
            flags.append("canonical")
        if re.search(r"\b(noindex|none)\b", " ".join(page.directives + headers), re.I):
            flags.append("noindex")
        if page.h1 != 1:
            flags.append("h1")
        if body.strip() != (docs / slug / "index.html").read_bytes().strip():
            flags.append("different-deployment")
        return [slug, status, page.course, flags]

    with ThreadPoolExecutor(max_workers=4) as pool:
        results = list(pool.map(inspect, [""] + paths))
    for row in results:
        print("PAGE_AUDIT", json.dumps(row))
    print("CHECKED", len(results), "WITH_FLAGS", sum(bool(r[3]) for r in results))
    return results


if __name__ == "__main__":
    audit()
