#!/usr/bin/env python3
"""Build a narrow editorial release. Never push, delete or stage files here."""
from pathlib import Path
import os
import re
import shutil
import subprocess
import sys
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
os.chdir(ROOT)
sys.path.insert(0, str(ROOT))
import build
from tools import editorial_quality


def run(*args):
    subprocess.run(args, check=True)


def cover_changed(md, base):
    diff = subprocess.check_output(["git", "diff", "-U0", base, "HEAD", "--", str(md)], text=True)
    return bool(re.search(r"^[+-]cover_(image|title|kicker):", diff, re.M))


def prepare(slugs, base):
    if not slugs:
        editorial_quality.check([], set())
        run(sys.executable, "tools/audit_index.py")
        return
    hubs = set()
    missing = []
    for slug in sorted(slugs):
        if not re.fullmatch(r"[a-z0-9-]+", slug):
            raise SystemExit(f"Неверный адрес {slug}")
        md = Path("content/articles") / (slug + ".md")
        article = build.parse(str(md))
        if article.get("status") != "published":
            raise SystemExit(f"Материал не готов к выходу {slug}")
        hubs.add(build.hub_of(article))
        if not (Path("content/covers") / (slug + ".png")).is_file() or cover_changed(md, base):
            missing.append(slug)
    if missing:
        run(sys.executable, "tools/covers.py", *missing)
    # Keep the existing stylesheet URL for content-only releases.
    version = re.search(r'style\.css\?v=([0-9]+)', Path("docs/index.html").read_text(encoding="utf-8"))
    if version:
        build.BUILD_V = version.group(1)
    articles = build.build()
    if not slugs.issubset({a["slug"] for a in articles}):
        raise SystemExit("Статья не попала в сборку. Проверьте дату и часовой пояс.")
    editorial_quality.check(articles, slugs)
    run(sys.executable, "tools/check.py", "pre", "dist")
    for filename in ("sitemap.xml", "feed.xml"):
        ET.parse(Path("dist") / filename)
    # Pages with just the auto-generated recommendations left unchanged
    # should not trigger dozens of unneeded IndexNow notifications.
    files = [Path(s) / "index.html" for s in sorted(slugs | hubs)]
    files += [Path(s) / "cover.png" for s in sorted(slugs)]
    files += [Path(f) for f in ("index.html", "sitemap.xml", "feed.xml")]
    for rel in files:
        dest = Path("docs") / rel
        src = Path("dist") / rel
        if not dest.is_file() or dest.read_bytes() != src.read_bytes():
            print("docs/", rel, sep="")
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(src, dest)


if __name__ == "__main__":
    base = sys.argv[1]
    diff = subprocess.check_output(["git", "diff", "--name-only", "--no-renames", base, "HEAD", "--", "content/articles"], text=True)
    slugs = {Path(p).stem for p in diff.splitlines() if p.endswith(".md")}
    prepare(slugs, base)
