# Сгенерировано tools/sync_plugins.py из hooks/mast_rules.py — правь там, здесь затрётся
"""Правила `.claude/rules/` и шаблоны путей для `mast`: какие правила задел дифф, дата сверки
`checked:`, отставшие правила для `mast status`, пересечение «Мои пути».

`mast` не импортирует: тот запущен как `__main__`, второй экземпляр получил бы язык по
умолчанию. `git` и `say` приходят параметрами.
"""
import datetime
import re
from fnmatch import fnmatchcase
from pathlib import Path

FRONT = re.compile(r"---\n(.*?)\n---", re.S)
RULE_PATHS = re.compile(r"^paths:[ \t]*(.*)((?:\n[ \t]*-.*)*)", re.M)
# Дата последней сверки правила с файлами его `paths:` — поле шапки, ставит `mast merge`
CHECKED = re.compile(r"^checked:[ \t]*([^\s#]*)", re.M)
# Имена файлов для сверки с `paths:`: без первой настройки не-ASCII приходит восьмеричными
# кодами, без второй у переехавшего файла видно только новое имя, а правило — под старым
NAMES = ("-c", "core.quotepath=off", "-c", "diff.renames=false")


def braces(pattern):
    """`db/*.{sql,md}` → `db/*.sql`, `db/*.md`."""
    m = re.search(r"\{([^{}]*)\}", pattern)
    if not m:
        return [pattern]
    return [p for alt in m.group(1).split(",") for p in braces(pattern[:m.start()] + alt + pattern[m.end():])]


def segments(pattern):
    """Сегменты шаблона; путь без маски и расширения — каталог, `reports` = `reports/**`."""
    segs = pattern.strip().strip("`").strip("/").split("/")
    return segs + ["**"] if not re.search(r"[*?\[]|.\.", segs[-1]) else segs


def meet(a, b):
    """Есть путь, подходящий под оба списка сегментов; `**` — любое их число."""
    if a and a[0] == "**":
        return meet(a[1:], b) or bool(b) and meet(a, b[1:])
    if b and b[0] == "**":
        return meet(b, a)
    if not a or not b:
        return not a and not b
    return (fnmatchcase(a[0], b[0]) or fnmatchcase(b[0], a[0])) and meet(a[1:], b[1:])


def overlap(a, b):
    """Два шаблона путей задевают общий файл — по самим шаблонам, без файлов на диске:
    пересечение с ещё не созданными файлами тоже пересечение."""
    return any(meet(segments(x), segments(y)) for x in braces(a) for y in braces(b))


def rule_paths(text):
    """Шаблоны `paths:` правила — списком, `[…]` или через запятую; поля нет — None: грузится всегда."""
    front = FRONT.match(text)
    m = front and RULE_PATHS.search(front.group(1))
    if not m:
        return None
    line = re.sub(r"^\[(.*)\]$", r"\1", m.group(1).strip())
    items = re.findall(r"-[ \t]*(.+)", m.group(2)) or re.findall(r"(?:\{[^{}]*\}|[^,{}])+", line)
    items = [re.sub(r"\s#.*", "", x).strip().strip("\"'") for x in items]
    return [x for x in items if x]


def touches(patterns, files):
    """Шаблоны `paths:` задевают хоть один файл — как у площадки, по правилам gitignore: без `/`
    внутри — на любой глубине, каталог — со всем содержимым. «Мои пути» читает `segments()`."""
    globs = [([] if "/" in z.rstrip("/") else ["**"]) + z.strip("/").split("/") + ["**"]
             for p in patterns for z in braces(p)]
    return any(meet(g, x.split("/")) for x in files for g in globs)


def checked(text):
    """Поле `checked:` правила: (как записано, дата); поля нет — None, не дата — сверки не было."""
    front = FRONT.match(text)
    m = front and CHECKED.search(front.group(1))
    if not m:
        return None
    raw = m.group(1).strip("\"'")
    try:
        return raw, datetime.date.fromisoformat(raw)
    except ValueError:
        return raw, datetime.date.min


def stamp(rel):
    """Сегодняшняя дата в `checked:` шапки; остальные байты файла те же, вместе с CRLF и комментарием."""
    text = Path(rel).read_bytes().decode("utf-8")
    text = re.sub(r"\A(---\r?\n(?:.*\n)*?checked:)(?:[ \t]*[^\s#]+|[ \t]*(?=\r?\n))?",
                  rf"\1 {datetime.date.today()}", text, count=1)
    Path(rel).write_bytes(text.encode("utf-8"))


def rule_notes(git, say, dated_paths):
    """Строки о правилах, которые отстали от кода: файлы под `paths:` менялись после даты
    `checked:` или под шаблон не подходит ни один файл. Поля нет — дату не проверяем.
    `dated_paths` — pathspec правок, которые сверяются с датой."""
    texts = [(f, Path(f).read_text(encoding="utf-8")) for f in
             git(*NAMES, "ls-files", "--", ".claude/rules").splitlines() if f.endswith(".md") and Path(f).is_file()]
    rules = [(f, rule_paths(text), checked(text)) for f, text in texts]
    dated, out, last = [(f, p, c) for f, p, c in rules if p and c], [], {}
    if dated:
        since = min(c[1] for _, _, c in dated)
        # Файл → день, когда его последняя правка попала в main: у мерджа это день мерджа
        log = git(*NAMES, "log", "--first-parent", "-m", "--format=%x00%cs", "--name-only",
                  # Время явно: без него git берёт текущее, и вечером правка следующего дня из
                  # восточного пояса выпадает из сверки
                  *([f"--since={since}T00:00:00"] if since > datetime.date.min else []), "--", *dated_paths)
        for day, *files in (c.split("\n") for c in log.split("\x00")[1:]):
            for x in filter(None, files):
                last.setdefault(x, day)
    for f, paths, (raw, date) in dated:
        newer = [x for x, day in last.items() if day > str(date) and touches(paths, [x])]
        if newer:
            out.append(say("stale", r=f, c=raw, f=newer[0], d=last[newer[0]], n=len(newer)))
    files = git(*NAMES, "ls-files").splitlines() if any(p for _, p, _ in rules) else []
    for f, p in ((f, p) for f, paths, _ in rules for p in paths or [] if not touches([p], files)):
        # Файлы вне git правилу тоже подходят: данные, сборка, `.env`
        globs = [g for z in braces(p) for g in (z.strip("/"), z.strip("/") + "/**")]
        deep = "" if "/" in p.rstrip("/") else "**/"
        if not git("ls-files", "-o", "--", *(f":(glob){deep}{g}" for g in globs)):
            out.append(say("dead", r=f, p=p))
    return out
