"""Cross-check search targets and the media used in an editorial release."""
from collections import Counter, defaultdict
import csv
from pathlib import Path
import re
import unicodedata


def normalize(text):
    text = unicodedata.normalize("NFKC", text).casefold().replace("ё", "е")
    return " ".join(re.findall(r"[a-zа-я0-9]+", text))


def owners(rows):
    by_query = defaultdict(set)
    for row in rows:
        if row["status"] not in {"planned", "published"} or not row["slug"]:
            continue
        for phrase in [row["main_query"], *row["queries"].split("|")]:
            key = normalize(phrase)
            if key:
                by_query[key].add(row["slug"])
    return by_query


def review(articles, rows, changed, new):
    errors, warnings = [], []
    targets = owners(rows)
    for phrase, pages in sorted(targets.items()):
        if len(pages) > 1:
            (errors if pages & changed else warnings).append(
                f"Запрос «{phrase}» закреплён за несколькими URL: {', '.join(sorted(pages))}")
    headings = defaultdict(set)
    frames = {}
    for a in articles:
        slug = a["slug"]
        for title in [a["title"], a.get("h1", ""), *re.findall(r"^#{2,3} (.+)", a["md"], re.M)]:
            if normalize(title):
                headings[normalize(title)].add(slug)
        frames[slug] = re.findall(r"\{\{frame:([\w-]+)", a["md"])
    recent = sorted((a for a in articles if a["slug"] not in new),
                    key=lambda a: a["date"], reverse=True)[:10]
    covers = {a.get("cover_image") for a in recent}
    usage = Counter(img for a in recent for img in [a.get("cover_image"), *frames[a["slug"]]])
    mains = defaultdict(list)
    for row in rows:
        if row["status"] in {"planned", "published"}:
            mains[row["slug"]].append(normalize(row["main_query"]))
    for a in articles:
        slug = a["slug"]
        if slug not in changed:
            continue
        for phrase in mains[slug]:
            for heading, found in headings.items():
                other = found - {slug}
                if phrase and other and f" {phrase} " in f" {heading} ":
                    warnings.append(f"{slug}: проверьте границы темы «{phrase}» и заголовок «{heading}» в {', '.join(sorted(other))}")
        if slug not in new:
            continue
        cover = a.get("cover_image")
        content = frames[slug]
        if not any(mains[slug]):
            errors.append(f"{slug}: нет утверждённого запроса в реестре")
        if not cover or not content or cover in content or len(set(content)) != len(content):
            errors.append(f"{slug}: нужна обложка и разные кадры внутри")
        if cover in covers:
            errors.append(f"{slug}: кадр обложки {cover} недавно использован, подберите другой")
        covers.add(cover)
        if len(content) < 2:
            warnings.append(f"{slug}: проверьте, достаточно ли наглядных примеров")
        for img in set(content):
            if usage[img] >= 2:
                warnings.append(f"{slug}: кадр {img} уже встречался {usage[img]} раз в последних 10 статьях")
        if not all(token in a["md"] for token in ("{{cta_course}}", "{{cta_tg}}")):
            errors.append(f"{slug}: пропущен переход к программе курса или бесплатному уроку")
        if not a.get("cta_title") or not a.get("cta_text"):
            warnings.append(f"{slug}: свяжите приглашение на курс с упражнением статьи")
    return errors, warnings


def check(articles, changed):
    with Path("semantics/registry.csv").open(encoding="utf-8-sig", newline="") as stream:
        rows = list(csv.DictReader(stream, delimiter=";"))
    new = {s for s in changed if not (Path("docs") / s / "index.html").exists()}
    errors, warnings = review(articles, rows, changed, new)
    for message in sorted(set(warnings)):
        print("WARN", message)
    if errors:
        raise SystemExit("\n".join(sorted(set(errors))))
    print(f"Проверено целевых формулировок: {len(owners(rows))}. Предупреждений: {len(set(warnings))}.")
