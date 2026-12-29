# Сгенерировано tools/sync_plugins.py из hooks/mast_plan.py — правь там, здесь затрётся
"""`STATUS.md` пункта для `mast merge`: раздел «Требования» и открытые задачи.

Требование — строка `- R1. <что должно быть> — <проверка>`. Проверка — команда в обратных кавычках
до конца строки или `глазами: <что открыть и что увидеть>`: такое вливание не держит, но доходит до
человека. Задача — чекбокс; отпавшая — `- [ ] ~~задача~~ — причина`. Блоки кода не читаются.

`mast` не импортирует: тот запущен как `__main__`, второй экземпляр получил бы язык по
умолчанию. `say` приходит параметром.
"""
import re
from collections import namedtuple

from prod import hit

Requirement = namedtuple("Requirement", "id text cmd eyes")
# Незакрытый блок не совпадёт, и задачи после него останутся на виду: лишний отказ лучше пропуска
FENCE = re.compile(r"^[ \t]*(`{3,}(?=[^`\n]*$)|~{3,})[^\n]*\n(?:.*\n)*?[ \t]*\1[`~]*[ \t]*$", re.M)
HEADING = re.compile(r"^(#{1,6})\s+(.*?)[\s#]*$")
ENTRY = re.compile(r"^([\s>]*)(?:[-*+]|\d+[.)])\s+(.*)$")
# `[-]`, `[~]`, `[/]` и `[]` — не отметка «сделано»: без причины задача открыта
BOX = re.compile(r"^\[([ xX~/-]?)\]\s+(.*)$")
DROPPED = re.compile(r"^[*_]*~~.+~~[*_]*\s*[—–:-]+\s*\w")
SECTION = re.compile(r"^(?:требования|requirements)\W*$", re.I)
NUMBER = re.compile(r"^[*_]*(R\d+)\b[*_.:)\s]*(.*)$")
# Код посреди текста — не проверка: команда стоит после тире и до конца строки
COMMAND = re.compile(r"^(.*\S)\s+[—–-]+\s+`([^`]*[^`\s][^`]*)`\.?$")
EYES = re.compile(r"^(.*\S)\s+[—–-]+\s+(?:глазами|by eye)\s*:\s*(\S.*)$", re.I)
# Заголовков с открытыми задачами в отказе: он ложится в контекст диспетчера
GROUPS = 10


def entries(text):
    """[(номер строки, заголовки над ней, отступ, текст с продолжением)] — пункты списков вне блоков кода."""
    found, heads, cur = [], [], None
    for n, line in enumerate(FENCE.sub(lambda m: "\n" * m[0].count("\n"), text).splitlines(), 1):
        h, m = HEADING.match(line), ENTRY.match(line)
        if h:
            heads, cur = [x for x in heads if x[0] < len(h[1])] + [(len(h[1]), h[2])], None
        elif m:
            cur = [n, [name for _, name in heads], m[1], m[2].strip()]
            found.append(cur)
        elif cur and line.strip():
            cur[3] += " " + line.strip()
        else:
            cur = None
    return found


def requirement(text):
    """Требование; нет номера — пустой `id`, нет проверки — пустые `cmd` и `eyes`."""
    m = NUMBER.match(text)
    rid, body = m.groups() if m else (None, text)
    # «глазами» раньше: команда в пояснении — для человека, а не для запуска
    if eyes := EYES.match(body):
        return Requirement(rid, eyes[1], None, eyes[2])
    cmd = COMMAND.match(body)
    return Requirement(rid, cmd[1], cmd[2].strip(), None) if cmd else Requirement(rid, body, None, None)


def parse(text):
    """(требования, открытые задачи); задача — (заголовок над ней, номер строки). Вложенная строка без
    номера — пояснение к требованию, а не требование."""
    reqs, tasks = [], []
    for n, heads, indent, body in entries(text):
        box = BOX.match(body)
        if box and box[1] not in ("x", "X") and not DROPPED.match(box[2]):
            tasks.append((heads[-1] if heads else "", n))
        # Заголовки `### Task N` под разделом — уже план: там требование — только строка с номером и без чекбокса
        here, r = heads and SECTION.match(heads[-1]), requirement(box[2] if box else body)
        if here and (r.id or not indent) or r.id and not box and any(SECTION.match(h) for h in heads):
            reqs.append(r)
    return reqs, tasks


def defects(text, pats, where, say):
    """(требования, недочёты плана): всё, что видно без запуска. `pats` и `where` — шаблоны `Прод:` и
    worktree пункта: `bash <файл>` читается с диска."""
    reqs, tasks = parse(text)
    out = [] if reqs else [say("plan_empty")]
    odd = [f"«{r.text[:60]}»" for r in reqs if not r.id]
    bare = [r.id for r in reqs if r.id and not r.cmd and not r.eyes]
    out += [say("plan_odd", l=", ".join(odd))] if odd else []
    out += [say("plan_no_check", l=", ".join(bare))] if bare else []
    out += [say("plan_prod", r=r.id, c=found) for r in reqs if r.cmd and (found := hit(r.cmd, pats, where))]
    if tasks:
        by = {}
        for head, n in tasks:
            by.setdefault(head, []).append(str(n))
        groups = [say("plan_lines", h=head[:60], l=", ".join(lines)) for head, lines in by.items()]
        out.append(say("plan_tasks", n=len(tasks), l="; ".join(groups[:GROUPS] + ["…"] * (len(groups) > GROUPS))))
    return reqs, out


def commands(reqs):
    """{команда: номера требований} — одинаковая команда запускается один раз."""
    by = {}
    for r in reqs:
        if r.cmd:
            by.setdefault(r.cmd, []).append(r.id)
    return {cmd: ", ".join(ids) for cmd, ids in by.items()}


def proven(reqs, ran, say):
    """Строки о требованиях для вывода и коммита закрытия; `ran` — {команда: секунды}."""
    out = [say("reqs", n=len(reqs)) + "".join(f"\n- {ids} — `{cmd}`, {say('green', s=ran[cmd])}"
                                              for cmd, ids in commands(reqs).items())] if reqs else []
    eyes = [f"- {r.id}. {r.text} — {r.eyes}" for r in reqs if r.eyes]
    return out + ([say("reqs_eyes", l="\n".join(eyes))] if eyes else [])
