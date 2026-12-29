#!/usr/bin/env python3
# Сгенерировано tools/sync_plugins.py из hooks/roadmap_lint.py — правь там, здесь затрётся
"""Проверка формата ROADMAP.md и очередь готовых к взятию пунктов.

  roadmap_lint.py ROADMAP.md          — список нарушений, код 1 если есть
  roadmap_lint.py --ready ROADMAP.md  — пункты, которые можно брать в работу
  roadmap_lint.py --waiting ROADMAP.md — пункты, которые ждут ответа человека
  без аргументов                      — режим хука: JSON на stdin, при новых
                                        (относительно HEAD) нарушениях код 2 и
                                        текст в stderr. PostToolUse — после
                                        Edit/Write роадмапа и после Bash, если
                                        роадмап изменился; PreToolUse — перед
                                        `git commit` (отказ)

Первым аргументом может стоять язык (`ru` или `en`) — его передаёт разводка
хуков того плагина, который позвал линт; остальные аргументы разбираются как
обычно.
"""
import json
import os
import re
import subprocess
import sys
from pathlib import Path

import roadmap_watch
from plugin_names import PLUGIN

ITEM = re.compile(r"^- \*\*([A-Z]-\d+)\*\*(.*)$")
# Статус стоит после разделителя «—» или «·», поэтому слово «готов» в названии не считается.
# Оба языка равноправны: русские и английские метки статуса разобраны в одном месте.
STATUS = re.compile(
    r"(?:—|·)\s*(запланирован|planned|(?:🔨\s*)?(?:в работе|in progress)|готов|done|снят|dropped)"
    r"(?=\s*(?:·|$|\()|\s+\d)"
)
# Внутреннее представление статуса — всегда русское каноническое слово,
# поэтому вся остальная логика lint()/ready() не знает про язык файла
STATUS_ALIASES = {
    "planned": "запланирован", "in progress": "в работе",
    "done": "готов", "dropped": "снят",
}
# Вопрос человеку — последний слот шапки строки: `grep` по нему печатает и номер
# пункта, а вопрос тянется до конца строки. Тело пункта не читаем — там вопрос
# слился бы с продолжением «Готово когда»
WAITING = re.compile(r"(?:—|·)\s*(?:жд[её]т человека|waiting on human)\s*:(.*)$", re.IGNORECASE)
DEPS = re.compile(r"(?:зависит от|depends on):\s*([A-Z]-\d+(?:\s*,\s*[A-Z]-\d+)*)", re.IGNORECASE)
# Подраздел архива со снятыми пунктами — на любом уровне заголовка. Заголовок
# пишет сессия прозой, поэтому хвост («Снято (архив)», «Dropped items») и эмодзи
# перед словом допустимы: не узнать подраздел дороже, чем узнать лишний.
DROPPED_HEADER = re.compile(r"^#+[\s\W]*(снят|dropped)", re.IGNORECASE)
# Заголовок критерия — только в начале своей строки, иначе фраза в прозе («Переводим
# заголовок «Done when»…») ложно засчитывается за настоящий критерий
CRIT_HEADER = re.compile(r"^[ \t]*(?:готово когда|done when)\s*:(.*)$", re.IGNORECASE | re.MULTILINE)
# Другие поля пункта — на них продолжение критерия кончается
FIELD = re.compile(r"^[ \t]*(?:зависит от|мои пути|не меняется|depends on|my paths|unchanged)\s*:", re.IGNORECASE)
# Граница поведения: что после пункта работает как раньше. Необязательна, линт её не требует
UNCHANGED = re.compile(r"^[ \t]*(?:не меняется|unchanged)\s*:", re.IGNORECASE)
# Критерий, помеченный незаданным при переносе, незадан при любых цифрах ниже
NOT_SET = ("не задан", "not set")


def criterion(body):
    """Текст «Готово когда» с продолжением, или None, если критерия нет.

    Проекты переносят критерий по ширине строки, и число уезжает на следующую строку:
    читать одну первую — значит ругаться на заданный критерий. Продолжение — строки
    пункта до следующего поля.
    """
    lines = body.splitlines()
    for i, line in enumerate(lines):
        m = CRIT_HEADER.match(line)
        if m:
            tail = [m.group(1)]
            for nxt in lines[i + 1:]:
                if FIELD.match(nxt):
                    break
                tail.append(nxt)
            return " ".join(t.strip() for t in tail).strip()
    return None


def parse(text):
    """Пункты роадмапа: {id: {status, head, body, deps}}, плюс список дублей."""
    items, dups, cur = {}, [], None
    for line in text.splitlines():
        m = ITEM.match(line)
        if m:
            cur = m.group(1)
            if cur in items:
                dups.append(cur)
            s = STATUS.search(m.group(2))
            raw = s and s.group(1).replace("🔨", "").strip()
            w = WAITING.search(m.group(2))
            items[cur] = {"status": STATUS_ALIASES.get(raw, raw),
                          "head": m.group(2), "body": line,
                          "waiting": w and w.group(1).strip()}
        elif cur and line.startswith((" ", "\t")):
            items[cur]["body"] += "\n" + line
        else:
            cur = None
    for it in items.values():
        it["deps"] = [d.strip() for m in DEPS.finditer(it["body"]) for d in m.group(1).split(",")]
    return items, dups


def split_ledger(text):
    """ID из архива (docs/roadmap/DONE.md): (все, снятые).

    Снятые лежат под заголовком «Снято»/«Dropped». Их номер занят навсегда, как и
    у закрытых, но зависимость на снятый пункт не выполнена — работу бросили.
    """
    all_ids, dropped, in_dropped = [], [], False
    for line in text.splitlines():
        if line.startswith("#"):
            in_dropped = bool(DROPPED_HEADER.match(line.strip()))
        m = ITEM.match(line)
        if m:
            all_ids.append(m.group(1))
            if in_dropped:
                dropped.append(m.group(1))
    return all_ids, dropped


def ledger_ids(text):
    """ID всех пунктов архива — и закрытых, и снятых: номер занят теми и другими."""
    return split_ledger(text)[0]


def detect_lang(text):
    """Язык жалоб: русский, если в файле есть хоть один русский токен формата
    (смешанный файл считается русским), иначе английский."""
    lowered = text.lower()
    if any(t in lowered for t in ("запланирован", "в работе", "готов", "снят", "зависит от", "мои пути")):
        return "ru"
    if any(t in lowered for t in ("planned", "in progress", "done", "dropped", "depends on", "my paths")):
        return "en"
    return "ru"


def msg(lang, ru, en):
    return ru if lang == "ru" else en


DONE_WHEN_MISSING_EN = 'no "Done when"'
DONE_WHEN_NO_NUMBER_EN = '"Done when" has no number'
WAITING_EMPTY_EN = '"waiting on human" slot has no question'
NO_LOCATION_EN ='in progress, but location not specified — `worktree-…` or "main copy"'


def lint(text, ledger="", lang=None):
    """`lang` приходит от плагина, который позвал линт; из CLI его нет — тогда
    язык жалоб определяется по самому роадмапу."""
    items, dups = parse(text)
    all_archived, dropped_list = split_ledger(ledger)
    archived, dropped = set(all_archived), set(dropped_list)
    lang = lang or detect_lang(text)
    errors = [f"{i}: {msg(lang, 'номер занят дважды', 'item number used twice')}" for i in dups]
    errors += [f"{i}: {msg(lang, 'номер занят, пункт уже в DONE.md', 'item number taken, already in DONE.md')}"
               for i in items if i in archived]
    for i, it in items.items():
        if not it["status"]:
            errors.append(f"{i}: {msg(lang, 'нет статуса', 'no status')}")
        crit = criterion(it["body"])
        if crit is None:
            errors.append(f"{i}: {msg(lang, 'нет «Готово когда»', DONE_WHEN_MISSING_EN)}")
        elif crit.lower().startswith(NOT_SET) or not re.search(r"\d", crit):
            errors.append(f"{i}: {msg(lang, 'в «Готово когда» нет числа', DONE_WHEN_NO_NUMBER_EN)}")
        if it["waiting"] == "":
            errors.append(f"{i}: {msg(lang, 'слот «ждёт человека» без вопроса', WAITING_EMPTY_EN)}")
        if it["status"] == "в работе":
            if ("worktree-" not in it["head"] and "основная копия" not in it["head"]
                    and "main copy" not in it["head"]):
                errors.append(f"{i}: {msg(lang, 'в работе, но не указано где — `worktree-…` или «основная копия»', NO_LOCATION_EN)}")
            if "сессия" not in it["head"] and "session" not in it["head"]:
                errors.append(f"{i}: {msg(lang, 'в работе, но нет сессии', 'in progress, but no session')}")
            waiting = [d for d in it["deps"] if d in items and items[d]["status"] != "готов"]
            if waiting:
                w = ", ".join(waiting)
                errors.append(f"{i}: {msg(lang, f'взят в работу, но не готовы зависимости: {w}', f'taken into work, but dependencies not ready: {w}')}")
        if it["status"] == "готов" and f"worktree-{i}" in it["head"]:
            errors.append(f"{i}: {msg(lang, f'готов, но осталась пометка `worktree-{i}`', f'done, but still has the `worktree-{i}` mark')}")
        errors += [f"{i}: {msg(lang, f'зависит от несуществующего {d}', f'depends on nonexistent {d}')}"
                   for d in it["deps"] if d not in items and d not in archived]
        for d in it["deps"]:
            if d in dropped:
                errors.append(f"{i}: " + msg(
                    lang,
                    f"зависит от снятого {d} — убери зависимость или сними пункт",
                    f"depends on dropped {d} — remove the dependency or drop the item"))
    errors += [f"{msg(lang, 'цикл зависимостей', 'dependency cycle')}: {c}" for c in cycles(items)]
    return errors


def cycles(items):
    """Циклы в графе зависимостей, каждый — строкой «A-1 → B-2 → A-1»."""
    found, state = [], {}

    def visit(i, path):
        state[i] = "open"
        for d in items[i]["deps"]:
            if d not in items:
                continue
            if state.get(d) == "open":
                found.append(" → ".join(path[path.index(d):] + [d]))
            elif d not in state:
                visit(d, path + [d])
        state[i] = "done"

    for i in items:
        if i not in state:
            visit(i, [i])
    return found


def ready(text, ledger=""):
    """Запланированные пункты, у которых все зависимости готовы или уже в архиве."""
    items, _ = parse(text)
    all_archived, dropped = split_ledger(ledger)
    closed = set(all_archived) - set(dropped)

    def done(d):
        return d in closed or items.get(d, {}).get("status") == "готов"

    return [i for i, it in items.items()
            if it["status"] == "запланирован" and all(done(d) for d in it["deps"])]


def waiting(text):
    """Пункты, которые ждут ответа человека: «A-2: <вопрос>»."""
    items, _ = parse(text)
    return [f"{i}: {it['waiting']}" for i, it in items.items() if it["waiting"]]


def orphans(ledger, base, lang="ru"):
    """Битые ссылки тезисов на слой подробностей. base — папка, где лежит DONE.md.

    Ссылки нет — это норма: пункт закрылся в одну сессию и STATUS.md не заводил.
    Язык приходит снаружи: по самому архиву его не угадать — слово `done` в нём
    стоит в каждой ссылке `done/<пункт>/`, и русский файл сошёл бы за английский.
    """
    errors = []
    for line in ledger.splitlines():
        m = ITEM.match(line)
        if m:
            errors += [f"{m.group(1)}: " + msg(lang, f"ссылка {link} никуда не ведёт",
                                               f"link {link} leads nowhere")
                       for link in re.findall(r"\]\((done/[^)\s]+)\)", line)
                       if not (Path(base) / link).exists()]
    return errors


def read_ledger(roadmap):
    """Верхний слой архива лежит рядом с роадмапом: docs/roadmap/DONE.md."""
    path = Path(roadmap).parent / "docs/roadmap/DONE.md"
    return path.read_text(encoding="utf-8") if path.is_file() else ""


def hooked_roadmap(path):
    """Какой роадмап проверять по правке файла `path`, или None.

    Архив проверяется вместе с роадмапом: занятые номера, снятые пункты и ссылки
    на `done/` живут в `DONE.md`, а хук видит правку только одного файла.
    """
    if path.name == "ROADMAP.md":
        return path
    if path.name == "DONE.md" and path.parent.name == "roadmap":
        return path.parent.parent.parent / "ROADMAP.md"
    return None


def from_git(project, rel, rev="HEAD"):
    """Содержимое файла в ревизии, `rev=""` — в индексе; файла нет или это не
    репозиторий — пустая строка."""
    r = subprocess.run(["git", "-C", str(project), "show", f"{rev}:./{rel}"],
                       capture_output=True, text=True, encoding="utf-8")
    return r.stdout if r.returncode == 0 else ""


def new_errors(project, content, ledger, lang, old):
    """Нарушения пары «роадмап + архив», которых нет в `old`: старые вносила не эта правка."""
    errors = lint(content, ledger, lang) + orphans(ledger, project / "docs/roadmap", lang)
    return [e for e in errors if e not in old]


def pick_language(argv):
    """Язык жалоб — первым аргументом от того плагина, чья разводка вызвала хук
    (так же, как у `core.py`): код линта общий на оба плагина. Вручную из
    командной строки язык не передают — тогда его угадывает `detect_lang`."""
    if argv[:1] and argv[0] in PLUGIN:
        return argv[0], argv[1:]
    return None, argv


def main():
    lang, args = pick_language(sys.argv[1:])
    if args[:1] == ["--ready"]:
        print("\n".join(ready(Path(args[1]).read_text(encoding="utf-8"), read_ledger(args[1]))))
        return 0
    if args[:1] == ["--waiting"]:
        print("\n".join(waiting(Path(args[1]).read_text(encoding="utf-8"))))
        return 0
    if args:
        ledger = read_ledger(args[0])
        content = Path(args[0]).read_text(encoding="utf-8")
        lang = lang or detect_lang(content)
        errors = lint(content, ledger, lang)
        errors += orphans(ledger, Path(args[0]).parent / "docs/roadmap", lang)
        print("\n".join(errors))
        return 1 if errors else 0
    return hook(json.load(sys.stdin), lang)


def hook(payload, lang):
    """Режим хука: код 2 и жалобы в stderr, если в роадмапе или архиве есть нарушения,
    которых не было в HEAD. Вызовы оболочки сюда приходят через `roadmap_watch.py`."""
    tool_input = payload.get("tool_input", {})
    # Правку через оболочку видно только по состоянию файла, а не по команде: переписать
    # роадмап может что угодно — `sed -i`, `perl -i`, скрипт. На Windows без Git Bash
    # оболочка Claude Code — инструмент PowerShell
    shell = payload.get("tool_name") in ("Bash", "PowerShell")
    roadmap = (Path(os.environ.get("CLAUDE_PROJECT_DIR", ".")) / "ROADMAP.md" if shell
               else hooked_roadmap(Path(tool_input.get("file_path", ""))))
    if roadmap is None or not roadmap.is_file():
        return 0
    if not shell:
        # Правку через Edit/Write заносим в отпечаток сразу: иначе следующий Bash примет
        # её за новую и повторит эту же жалобу
        roadmap_watch.changed(os.environ.get("CLAUDE_PROJECT_DIR", "."))
    project = roadmap.parent
    commit = payload.get("hook_event_name") == "PreToolUse"
    command = tool_input.get("command", "")
    # `if: Bash(git *)` пропускает сюда любую git-команду
    if commit and "commit" not in command:
        return 0
    content = roadmap.read_text(encoding="utf-8")
    # Язык один на весь вывод: считай жалобы «до» и «после» на разных языках — ни одна
    # старая не совпадёт с новой, и правка одной строки покажет весь файл как ошибку
    lang = lang or detect_lang(content)
    # Правка и коммит одной командой: PreToolUse видел роадмап до правки, а сейчас она
    # уже в HEAD — сравниваем с тем, что было до команды, по reflog
    base = "HEAD@{1}" if not commit and "commit" in command else "HEAD"
    # Один раз на обе проверки коммита, рабочей копии и индекса: каждый `git show` — ~7 мс
    old = set(lint(from_git(project, "ROADMAP.md", base),
                   from_git(project, "docs/roadmap/DONE.md", base), lang))
    errors = new_errors(project, content, read_ledger(roadmap), lang, old)
    if commit:
        # Закоммитят индекс, а после `git add … &&` в той же команде — рабочую копию
        errors += [e for e in new_errors(project, from_git(project, "ROADMAP.md", ""),
                                         from_git(project, "docs/roadmap/DONE.md", ""), lang, old)
                   if e not in errors]
    if errors:
        # Имя скилла зависит от плагина, а не от языка файла: русский роадмап
        # под английским плагином должен отсылать к скиллу этого плагина
        skill = f"{PLUGIN[lang]}:managing-roadmap-items"
        header = msg(lang,
                     f"Роадмап нарушает формат (скилл `{skill}`), исправь:",
                     f"The roadmap violates the format (skill `{skill}`), fix:")
        if commit:
            header = msg(lang, "Коммит отклонён. ", "Commit refused. ") + header
        print(header + "\n" + "\n".join(f"- {e}" for e in errors), file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
