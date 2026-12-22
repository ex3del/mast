#!/usr/bin/env python3
# Сгенерировано tools/sync_plugins.py из hooks/mast.py — правь там, здесь затрётся
"""CLI метода поверх roadmap_lint: запуск и вливание пункта одной командой, сверка сессий.

  mast start X-N [--model opus|sonnet] [--advisor M] [--force "причина"] [--no-push] ["хвост"]
                               — из основной копии; по умолчанию opus с советником fable
  mast merge X-N [--no-push] [--review-timeout <с>]
                               — из основной копии, на ветке по умолчанию; лимит ревью
                                 без флага — `MAST_REVIEW_TIMEOUT`, без неё — 600 с
  mast status                  — из любой копии; ничего не меняет
  mast hold <ресурс> <минуты> "<зачем>"
                               — из любой копии: занять общий ресурс или встать в очередь
  mast free <ресурс> [имя]     — стереть свою запись, по имени — запись упавшей сессии;
                                 вывод называет следующего

Первым аргументом обёртка `bin/mast` передаёт язык своего плагина (`ru`/`en`).
Всё проверяется до мерджа, отказ ничего не меняет. Последняя проверка — ревью
с чистым контекстом (`review.py`): `отказ` — отказ с причинами для сессии,
`не уверен` — слот «ждёт человека» коммитом, без вердикта — отказ; дифф, которому
лимита может не хватить, — предупреждение до ревью. Ответ человека
`решил человек` вливает без ревьюера, только пока дифф тот же, о котором спрашивали:
отпечаток диффа — в теле коммита слота. Потом ff-мердж, тезис в
DONE.md, удаление строки из ROADMAP.md, записи долга и сегодняшняя дата в `checked:`
правил, чьи `paths:` задел дифф, — одним коммитом; в его теле и
в выводе — справка сессии, `git diff --stat` и команда вопроса к сессии. Потом push.
Сессия влитого пункта живёт час — срок кэша: её, worktree и ветку убирают следующие
`mast merge` и `mast start` после успеха, когда час прошёл. Вливается ровно названная ветка: для веток
других пунктов «в работе», которые сдвинул мердж, в выводе — текст для их сессий.
Сбой после мерджа — не отказ: вывод говорит, что сделано и что доделать.

`mast start` отказывает до любых изменений: пункт не готов к взятию, «Мои пути»
пересекаются с пунктом «в работе» без `--force`, `sonnet` на opus-зоне или с
советником `fable`, хвост промпта длиннее предела. Потом строка «в работе», коммит,
push и `claude --bg` с промптом из шаблона; последняя строка вывода —
`claude attach <id>`. Worktree — всегда от локального HEAD: в нём строка пункта,
даже если push не было.

`mast status` сверяет пункты «в работе» основной копии, её worktree и сессии из
`claude agents --json --all`: брошен, сирота, лишняя; закрытый пункт с worktree —
до какого часа его сессия отвечает из кэша и чем её спросить потом. Сессия пункта без коммита
дольше порога — пометка, а не отказ: ложная тревога дороже медленного обнаружения. Ещё —
правила `.claude/rules/`, чьи файлы менялись после `checked:`, и `paths:` без файлов, и
табло общих ресурсов (`hold.py`): держатель, срок, очередь, просроченные и упавшие.
"""
import datetime
import json
import os
import re
import shutil
import subprocess
import sys
import shlex
import textwrap
import time
from fnmatch import fnmatchcase
from pathlib import Path

import hold
from mast_texts import T
from plugin_names import PLUGIN
from prod import patterns
from review import BIG_DIFF, TIMEOUT, NoVerdict, TimedOut, ask
from roadmap_lint import ITEM, STATUS, WAITING, criterion, detect_lang, lint, parse, ready, split_ledger, waiting

ROADMAP, DONE, DEBT = "ROADMAP.md", "docs/roadmap/DONE.md", "TECH_DEBT.md"
ID = re.compile(r"^[A-Z]-\d+$")
# Блоки тела последнего коммита. Разбор терпит старую форму: «Готово когда
# (дословно из origin/main):», «Черновик тезиса для DONE.md:» с шапкой строки
CRIT_LINE = re.compile(r"^\s*(?:готово когда|done when)[^:\n]*:", re.I | re.M)
THESIS = re.compile(r"^\s*(?:черновик\s+)?(?:тезис|(?:draft\s+)?thesis)[^:\n]*:(.*)$", re.I)
DEBT_HEAD = re.compile(r"^\s*[^:\n]*TECH_DEBT\.md`?\s*:\s*$")
BRIEF = re.compile(r"^\s*(?:справка|brief)[^:\n]*:(.*)$", re.I)
# Справка человеку — беглый взгляд, а не отчёт: предел — текст блока без заголовка
BRIEF_LIMIT = 800
# Срок кэша Claude Code от последнего сообщения: столько живёт сессия закрытого пункта
HOUR = 3600
PREFIX = re.compile(r"(?:\[[A-Z]-\d+\]\s*)+")
# Коммиты пункта в main, которые делает диспетчер по скиллу (завёл, взял, поменял
# критерий, перенёс находку с её тестом) или сессия находкой, — не часть работы пункта
BOOKKEEPING = re.compile(r"завед|взят|критерий изменён|находк|opened|taken into work|criterion changed|finding", re.I)
# Слот сессии в строке пункта и порог тишины в настройках проекта — на обоих языках
SESSION = re.compile(r"(?:сессия|session)\s+`([^`]+)`")
SILENCE = re.compile(r"(?:порог тишины|silence threshold)\s*:\s*(\d+)", re.I)
SILENCE_DEFAULT = 30
# Имя сессии пункта; `B-2-<слово>` движок выдаёт, когда имя `B-2` занято
ITEM_NAME = re.compile(r"^([A-Z]-\d+)(?:-|$)")
DISPATCH = ".claude/rules/dispatch.md"
# Настройки проекта: пороги диспетчера, прод-команды. Читают только скрипты, в контекст не грузится
SETTINGS = ".claude/mast.md"
PATHS = re.compile(r"^[ \t]*(?:мои пути|my paths)\s*:(.*)$", re.I | re.M)
# Строка зоны в dispatch.md: пути перед «— только opus»
ZONE = re.compile(r"^[-*\t ]*(.+?)\s+[—–-]\s+(?:только opus|opus only)", re.I | re.M)
# Файлы, которые агенты читают как правила, — opus в любом проекте
ALWAYS_OPUS = ["CLAUDE.md", ".claude/**"]
# Правка этих файлов меняет каждую будущую сессию — планка ревью строже
RULE_FILES = [".claude/**", "**/CLAUDE.md", "**/skills/**"]
# Память сессии для ревьюера: проектный CLAUDE.md там, где его ищет площадка, правила
# `.claude/rules/` и глобальный CLAUDE.md — `CLAUDE_CONFIG_DIR` переносит `~/.claude` целиком
PROJECT_MEMORY = ["CLAUDE.md", ".claude/CLAUDE.md", ".claude/rules"]
CLAUDE_HOME = Path(os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude")
FRONT = re.compile(r"---\n(.*?)\n---", re.S)
RULE_PATHS = re.compile(r"^paths:[ \t]*(.*)((?:\n[ \t]*-.*)*)", re.M)
# Дата последней сверки правила с файлами его `paths:` — поле шапки, ставит `mast merge`
CHECKED = re.compile(r"^checked:[ \t]*([^\s#]*)", re.M)
# Дифф для ревьюера: без истории пункта и сгенерированного (`linguist-generated`
# без значения или `=true`) — проверять в нём нечего
REVIEWED = [".", ":(exclude)docs/roadmap", ":(exclude,attr:linguist-generated)",
            ":(exclude,attr:linguist-generated=true)"]
# Для сверки дат — ещё и без того, что меняют сами вливания: учёт роадмапа и даты в правилах
DATED = REVIEWED + [f":(exclude){f}" for f in (ROADMAP, DEBT, ".claude/rules")]
# Имена файлов для сверки с `paths:`: без первой настройки не-ASCII приходит восьмеричными
# кодами, без второй у переехавшего файла видно только новое имя, а правило — под старым
NAMES = ("-c", "core.quotepath=off", "-c", "diff.renames=false")
# Ответ человека на «не уверен» — слот вместо «ждёт человека»; вопрос и отпечаток
# диффа — в теле коммита слота, который ставит скрипт
DECIDED = re.compile(r"(?:—|·)\s*(?:решил человек|human decided)\s*:(.*)$", re.I)
ASKED = re.compile(r"^(?:вопрос ревью|review question):\s*(.*)$", re.M)
PRINT = re.compile(r"^(?:отпечаток диффа|diff fingerprint):\s*(\S+)$", re.M)
# Свободный хвост промпта старта: координация, а не контекст пункта — тот в строке
TAIL_LIMIT = 300
BASE_HEAD = '{"worktree":{"baseRef":"head"}}'
# `claude --bg` красит id, даже когда stdout не терминал
ANSI = re.compile(r"\x1b\[[0-9;]*m")
ATTACH = re.compile(r"claude attach (\S+)")

LANG = "ru"


class Refusal(Exception):
    pass


def say(key, **kw):
    return T[key][LANG == "en"].format(**kw)


def run(*args, cwd=None):
    return subprocess.run(args, cwd=cwd, capture_output=True, text=True, encoding="utf-8")


def git(*args):
    """stdout git-команды; ошибка git — отказ с её текстом."""
    r = run("git", *args)
    if r.returncode:
        raise Refusal(f"git {' '.join(args)}: {(r.stderr or r.stdout).strip()}")
    return r.stdout.strip()


def ok(*args):
    return run("git", *args).returncode == 0


def read(rel):
    path = Path(rel)
    return path.read_text(encoding="utf-8") if path.is_file() else ""


def write(rel, text):
    # Байтами: на Windows write_text превратил бы каждый \n в \r\n
    Path(rel).parent.mkdir(parents=True, exist_ok=True)
    Path(rel).write_bytes(text.encode("utf-8"))


def norm(text):
    return " ".join(text.split())


def paragraph(lines, first):
    """Строки блока до пустой строки или заголовка другого блока."""
    para = [first]
    for nxt in lines:
        if not nxt.strip() or any(h.match(nxt) for h in (THESIS, BRIEF, DEBT_HEAD, CRIT_LINE)):
            break
        para.append(nxt)
    return para


def blocks(body):
    """Тезис одной строкой, записи долга и справка из тела коммита; нет тезиса или справки — None."""
    lines, thesis, debt, brief = body.splitlines(), None, [], None
    for i, line in enumerate(lines):
        m, b = THESIS.match(line), BRIEF.match(line)
        if m and thesis is None:
            # Шапку строки DONE.md строит скрипт — из черновика берём только текст
            thesis = " ".join(p.strip() for p in paragraph(lines[i + 1:], m.group(1))
                              if p.strip() and not ITEM.match(p.strip()))
        elif b and brief is None:
            brief = textwrap.dedent("\n".join(paragraph(lines[i + 1:], b.group(1)))).strip()
        elif DEBT_HEAD.match(line):
            for nxt in lines[i + 1:]:
                if nxt.strip() and not nxt.startswith((" ", "\t", "- ")):
                    break
                debt.append(nxt)
    # Записи в TECH_DEBT.md разделены пустой строкой, а сессия пишет их в коммит подряд
    debt = re.sub(r"\s*\n(?=- )", "\n\n", textwrap.dedent("\n".join(debt)).strip())
    return thesis or None, debt, brief or None


def check(item, base, tip, crit):
    """Отказы по ветке: диапазон, файлы роадмапа, последний коммит. Возвращает (тезис, долг, справка)."""
    b = f"worktree-{item}"
    subjects = git("log", "--format=%h %s", f"{base}..{tip}").splitlines()
    if not subjects:
        raise Refusal(say("empty", b=b))
    foreign = [s for s in subjects if not s.split(" ", 1)[1].startswith(f"[{item}]")]
    if foreign:
        raise Refusal(say("foreign", c="; ".join(foreign)))
    touched = sorted(set(git("diff", "--name-only", base, tip).splitlines()) & {ROADMAP, DONE, DEBT})
    if touched:
        raise Refusal(say("touched", f=", ".join(touched)))
    body = git("log", "-1", "--format=%B", tip)
    if not CRIT_LINE.search(body):
        raise Refusal(say("no_crit", b=b))
    if norm(crit or "") not in norm(body):
        raise Refusal(say("not_verbatim", b=b, c=crit))
    # Форма замера, не его правдивость: цифры смотрит диспетчер
    if "→" not in body and "->" not in body:
        raise Refusal(say("no_measure", b=b))
    thesis, debt, brief = blocks(body)
    if not thesis:
        raise Refusal(say("no_thesis", b=b))
    if not brief:
        raise Refusal(say("no_brief", b=b))
    if len(brief) > BRIEF_LIMIT:
        raise Refusal(say("long_brief", b=b, n=len(brief), t=BRIEF_LIMIT))
    return thesis, debt, brief


def earlier_work(item):
    """Коммиты пункта в main вне файлов роадмапа: второй заход или работа в основной копии.
    Эвристика по теме коммита: учётные коммиты диспетчера и находки заходом не считаются."""
    out = git("log", "-F", f"--grep=[{item}]", "--format=%x00%h %s", "--name-only", "HEAD")
    hits = []
    for chunk in out.split("\x00")[1:]:
        head, *files = chunk.strip().splitlines()
        subject = head.split(" ", 1)[1]
        prefix = PREFIX.match(subject)
        if (prefix and f"[{item}]" in prefix.group(0) and not BOOKKEEPING.search(subject)
                and any(f and f not in (ROADMAP, DEBT) and not f.startswith("docs/roadmap/") for f in files)):
            hits.append(head)
    return hits


def thesis_entry(item, row, base, tip, thesis):
    """Строка тезиса для DONE.md: шапка по строке пункта и дереву ветки, текст — из коммита."""
    s = STATUS.search(row["head"])
    title = (row["head"][:s.start()] if s else row["head"]).strip()
    files = git("ls-tree", "-r", "--name-only", tip).splitlines()
    links = [f"[STATUS](done/{item}/STATUS.md)"] if f"docs/roadmap/done/{item}/STATUS.md" in files else []
    links += [f"[ADR](../adr/{Path(f).name})" for f in files if f.startswith(f"docs/adr/{item}-")]
    date = datetime.date.today().strftime("%d.%m")
    head = f"- **{item}** {title} — {date} · `{base[:7]}..{tip[:7]}`" + "".join(f" · {l}" for l in links)
    return f"{head}\n  {thesis}\n"


def section(roadmap, item):
    """Заголовок раздела `## …`, под которым стоит пункт."""
    header = None
    for line in roadmap.splitlines():
        if line.startswith("## "):
            header = line
        m = ITEM.match(line)
        if m and m.group(1) == item:
            return header
    return None


def add_thesis(done, header, entry):
    """Тезис — первым под заголовком своего раздела; раздела нет — новый в конце."""
    if not done:
        done = "# Закрытые пункты\n" if LANG == "ru" else "# Closed items\n"
    m = header and re.search(rf"^{re.escape(header)}\n", done, re.M)
    if not m:
        return done.rstrip("\n") + (f"\n\n{header}" if header else "") + f"\n\n{entry}"
    return done[:m.end()] + "\n" + entry + "\n" + done[m.end():].lstrip("\n")


def drop_row(roadmap, item):
    """Строка пункта с продолжением и одна пустая строка рядом."""
    lines = roadmap.split("\n")
    start = next(i for i, line in enumerate(lines) if (m := ITEM.match(line)) and m.group(1) == item)
    end = start + 1
    while end < len(lines) and lines[end].startswith((" ", "\t")):
        end += 1
    if end < len(lines) and not lines[end].strip():
        end += 1
    elif start and not lines[start - 1].strip():
        start -= 1
    return "\n".join(lines[:start] + lines[end:])


def ask_human(roadmap, item, question):
    """Слот «ждёт человека» последним в шапке строки пункта; прежний слот и устаревший ответ уходят."""
    lines = roadmap.split("\n")
    n = next(k for k, line in enumerate(lines) if (m := ITEM.match(line)) and m.group(1) == item)
    lines[n] = f"{DECIDED.sub('', WAITING.sub('', lines[n])).rstrip()} · {say('slot', q=question)}"
    return "\n".join(lines)


def fingerprint(diff):
    """Отпечаток диффа: rebase его не меняет, любая правка кода — меняет."""
    r = subprocess.run(["git", "patch-id", "--stable"], input=diff + "\n", capture_output=True, text=True,
                       encoding="utf-8")
    return (r.stdout.split() or [""])[0]


def asked(item):
    """(вопрос, отпечаток) из последнего коммита слота ревью этого пункта; нет — None."""
    body = git("log", "-1", "--format=%B", "-E", "--all-match", f"--grep=^\\[{item}\\] ",
               "--grep=^(отпечаток диффа|diff fingerprint): ", "HEAD")
    q, fp = ASKED.search(body), PRINT.search(body)
    return (q.group(1).strip(), fp.group(1)) if q and fp else None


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


def memory(tip, files):
    """[(путь, текст)] — что получила бы сессия, тронувшая `files`: проектный CLAUDE.md и
    правила из дерева `tip` без `paths:` или с задевающими `files`, глобальный CLAUDE.md."""
    found = []
    for f in git(*NAMES, "ls-tree", "-r", "--name-only", tip, "--", *PROJECT_MEMORY).splitlines():
        if f.startswith(".claude/rules/") and not f.endswith(".md"):
            continue
        text = git("show", f"{tip}:{f}")
        paths = rule_paths(text) if f.startswith(".claude/rules/") else None
        if paths is None or touches(paths, files):
            found.append((f, text))
    glob = CLAUDE_HOME / "CLAUDE.md"
    if glob.is_file():
        found.append(("~/.claude/CLAUDE.md", glob.read_text(encoding="utf-8")))
    return found


def verdict(item, base, tip, body, head, do_push, limit, roadmap, done, shown, rules):
    """Ревью с чистым контекстом. `ок` — строка вердикта; `отказ` или нет вердикта — отказ;
    `не уверен` — слот «ждёт человека» коммитом и выход. `решил человек` в ответ на вопрос
    ревью о том же диффе — вливание без ревьюера."""
    files = git("-c", "core.quotepath=off", "diff", "--name-only", base, tip).splitlines()
    strict = [f for f in files if any(meet(segments(z), f.split("/")) for z in RULE_FILES)]
    # STATUS.md, находки и промежуточные коммиты пункта — его история: до ревьюера не доходит.
    # Строка пункта — задание, сообщение последнего коммита — заявления автора
    diff = git("diff", "--no-color", base, tip, "--", *REVIEWED)
    fp = fingerprint(diff)
    decided = DECIDED.search(head)
    if decided:
        was = asked(item)
        # Дифф изменился после вопроса или вопрос был не от ревью — ответ не про этот дифф
        if was and was[1] == fp:
            return say("decided", q=was[0], a=decided.group(1).strip())
    elif WAITING.search(head):
        raise Refusal(say("no_answer", i=item))
    size = len(diff.encode("utf-8"))
    slow = {"i": item, "t": limit, "m": f"{size / 1e6:.2f}".replace(".", "," if LANG == "ru" else ".")}
    if size > BIG_DIFF:
        print(say("big_diff", **slow), file=sys.stderr, flush=True)
    try:
        v, reasons, question, tokens = ask(LANG, diff, body, git("log", "-1", "--format=%B", tip),
                                           rules, strict, sorted(set(files) - set(shown)), limit)
    except TimedOut:
        raise Refusal(say("timed_out", **slow))
    except NoVerdict as e:
        raise Refusal(say("no_verdict", e=e))
    line, why = say("review", v=say(f"v_{v}"), t=f"{tokens:,}".replace(",", " ")), "; ".join(reasons)
    if v == "ok":
        return line
    if v == "refuse":
        raise Refusal(say("review_refused", r=line, w=why, i=item))
    question = " ".join((question or why).split())
    new = ask_human(roadmap, item, question)
    old = set(lint(roadmap, done, LANG))
    errors = [e for e in lint(new, done, LANG) if e not in old]
    if errors:
        raise Refusal(say("lint", e="; ".join(errors)))
    write(ROADMAP, new)
    r = run("git", "commit", "-q", "-m", say("slot_commit", i=item),
            "-m", say("slot_body", r=line, w=why, q=question, p=fp), "--", ROADMAP)
    if r.returncode:
        write(ROADMAP, roadmap)
        raise Refusal(f"git commit: {(r.stderr or r.stdout).strip()}")
    notes = push([]) if do_push else [say("no_push", w="--no-push")]
    sys.exit("\n".join([say("unsure", r=line, w=why, i=item, h=git("rev-parse", "--short=7", "HEAD"),
                            q=question)] + notes))


def close(item, tip, do_push, limit, a):
    """Отказы и ревью, затем ff-мердж и одна правка трёх файлов одним коммитом. В его теле —
    справка, файлы и команда вопроса к сессии `a`. Возвращает диапазон, вердикт ревью и
    справку с файлами."""
    base = git("rev-parse", "HEAD")
    roadmap, done, debt_text = read(ROADMAP), read(DONE), read(DEBT)
    row = parse(roadmap)[0][item]
    crit = criterion(row["body"])
    thesis, debt, brief = check(item, base, tip, crit)
    # Список файлов — от git, а не пересказ модели
    told = [say("brief", b=brief), say("files", s=run("git", "diff", "--stat", "--no-color", base, tip).stdout.rstrip())]
    # Второй заход или работа в основной копии: диапазон ветки — не вся работа, архив называет остальное
    earlier = earlier_work(item)
    tail = [say("earlier", c="; ".join(earlier))] if earlier else []
    new_roadmap = drop_row(roadmap, item)
    new_done = add_thesis(done, section(roadmap, item), thesis_entry(item, row, base, tip, " ".join([thesis] + tail)))
    old = set(lint(roadmap, done, LANG))
    errors = [e for e in lint(new_roadmap, new_done, LANG) if e not in old]
    if errors:
        raise Refusal(say("lint", e="; ".join(errors)))
    shown = git(*NAMES, "diff", "--name-only", base, tip, "--", *REVIEWED).splitlines()
    rules = memory(tip, shown)
    # Дату сверки получают правила, которые ревьюер читал рядом с диффом их файлов. Поля
    # `checked:` нет — файл не трогаем; незакоммиченную правку унёс бы коммит закрытия
    due = [f for f, text in rules if f.startswith(".claude/rules/") and rule_paths(text) and checked(text)
           and checked(text)[1] != datetime.date.today()]
    dirty = due and git(*NAMES, "diff", "--name-only", "HEAD", "--", *due)
    if dirty:
        raise Refusal(say("dirty", f=", ".join(dirty.splitlines())))
    review = verdict(item, base, tip, row["body"], row["head"], do_push, limit, roadmap, done, shown, rules)

    git("merge", "-q", "--ff-only", tip)
    for f in due:
        stamp(f)
    told += [say("dated", f=", ".join(due))] if due else []
    changed = [ROADMAP, DONE] + ([DEBT] if debt else []) + due
    write(ROADMAP, new_roadmap)
    write(DONE, new_done)
    if debt:
        write(DEBT, (debt_text.rstrip("\n") + "\n\n" if debt_text else "") + debt + "\n")
    # В коммит — команда, которая переживёт уборку сессии: полный sessionId
    ask = [say("resume", c=resume(a))] if a and a.get("sessionId") else []
    # Файлом, а не `-m`: список файлов большой ветки не влезает в командную строку Windows
    msg = git("rev-parse", "--git-path", "MAST_CLOSE_MSG")
    write(msg, "\n\n".join([say("closed", i=item), review] + tail + told + ask))
    r = run("git", "add", "--", *changed)
    r = r if r.returncode else run("git", "commit", "-q", "-F", msg, "--", *changed)
    if r.returncode:
        # Мердж уже сделан: не «отказ, ничего не изменено», а выход с тем, что доделать
        sys.exit(say("commit_failed", e=(r.stderr or r.stdout).strip(), m=msg, f=" ".join(changed)))
    Path(msg).unlink()
    return f"{base[:7]}..{tip[:7]}", review, told


def worktree_path(item):
    return Path.cwd() / ".claude" / "worktrees" / item


def agents():
    """Сессии из `claude agents --json --all`; нет `claude` или вывод не JSON — None."""
    if not shutil.which("claude"):
        return None
    try:
        return json.loads(run("claude", "agents", "--json", "--all").stdout)
    except ValueError:
        return None


def session(item, listed):
    """Сессия пункта из `listed`: её cwd — worktree пункта, а у остановленной — корень проекта, и
    узнаётся она по имени. Живая раньше, свежая раньше; нет — None."""
    wt, root = os.path.realpath(worktree_path(item)), os.path.realpath(os.getcwd())
    own = sorted((a for a in listed or [] if (cwd := os.path.realpath(a.get("cwd") or "/")) == wt
                  or cwd == root and a.get("name") == item and not alive(a)),
                 key=lambda a: (not alive(a), -a.get("startedAt", 0)))
    return own[0] if own else None


def resume(a):
    """Вопрос сессии после часа: работает и после `claude rm`, и при живой `--bg` сессии —
    её саму `--resume` не поднимает, форк получает всю историю."""
    return f"claude --resume {a['sessionId']} --fork-session"


def last_message(a):
    """Время последней записи транскрипта сессии — от него живёт её кэш; сессии или
    транскрипта нет — 0. Пинга «влит» нет: на установленном плагине форк попал в кэш на 59%."""
    sid = a and a.get("sessionId")
    found = (CLAUDE_HOME / "projects").glob(f"*/{sid}.jsonl") if sid else []
    return max((f.stat().st_mtime for f in found), default=0)


def clock(ts):
    return time.strftime("%H:%M", time.localtime(ts))


def ask_line(a):
    """Чем спросить сессию влитого пункта: в горячий час — `claude attach`, потом — форк."""
    if not a or not a.get("sessionId"):
        return say("no_session")
    until = last_message(a) + HOUR
    if alive(a) and a.get("id") and until > time.time():
        return say("ask_hot", id=a["id"], t=clock(until), c=resume(a))
    return say("resume", c=resume(a))


def item_trees():
    """Пункты с worktree в `.claude/worktrees/`; worktree субагентов (`agent-…`) — не пункты."""
    trees = os.path.realpath(os.path.join(os.getcwd(), ".claude", "worktrees"))
    paths = (os.path.realpath(line[9:]) for line in git("worktree", "list", "--porcelain").splitlines()
             if line.startswith("worktree "))
    return {Path(p).name for p in paths if os.path.dirname(p) == trees and ID.match(Path(p).name)}


def closed_items():
    """Закрытые пункты: в DONE.md вне «Снято» и не в ROADMAP.md."""
    archived, dropped = split_ledger(read(DONE))
    return set(archived) - set(dropped) - set(parse(read(ROADMAP))[0])


def closed_trees(listed):
    """[(пункт, его сессия или None)] — закрытые пункты, чей worktree ещё на месте."""
    return [(i, session(i, listed)) for i in sorted(item_trees() & closed_items())]


def sweep(merged=None):
    """Уборка закрытых пунктов, чей час прошёл, кроме только что влитого. Зовут `mast merge`
    и `mast start` после успеха: отказ ничего не меняет, а `mast status` только сверяет."""
    notes, listed = [], agents()
    # Без списка сессий час не проверить — не убираем вслепую
    for item, a in closed_trees(listed) if listed is not None else []:
        if item != merged and last_message(a) + HOUR < time.time():
            notes += [say("cleanup", i=item, w=n) for n in cleanup(item, a)] or [say("swept", i=item)]
    return notes


def cleanup(item, a):
    """Сессия `a`, worktree и ветка пункта. Сбой уборки не отменяет вливание — он в вывод."""
    path, branch, notes = worktree_path(item), f"worktree-{item}", []
    if a and a.get("id"):
        r = run("claude", "rm", a["id"])
        # Пока main не запушен, коммитов влитой ветки нет на удалённом, и `claude rm` просит
        # подтвердить их потерю. Потери нет, если ветка уже в HEAD, а worktree чистый
        token = re.search(r"--discard-unpushed (\S+)", r.stdout + r.stderr)
        if (r.returncode and token and ok("merge-base", "--is-ancestor", branch, "HEAD")
                and not run("git", "-C", str(path), "status", "--porcelain").stdout.strip()):
            r = run("claude", "rm", a["id"], "--discard-unpushed", token.group(1))
        if r.returncode:
            # Сессия осталась — и worktree с веткой при ней: под её замком git всё равно откажет
            return [f"claude rm {a['id']}: {(r.stderr or r.stdout).strip()}"]
    listed = [os.path.realpath(line[9:]) for line in git("worktree", "list", "--porcelain").splitlines()
              if line.startswith("worktree ")]
    if os.path.realpath(path) in listed:
        r = run("git", "worktree", "remove", str(path))
        if r.returncode:
            notes.append(r.stderr.strip())
    # `claude rm` удаляет сессию вместе с её worktree и веткой — ветки может уже не быть.
    # `-d`, а не `-D`: ветка, ушедшая вперёд после вливания, остаётся с причиной в выводе
    if ok("rev-parse", "-q", "--verify", branch):
        r = run("git", "branch", "-d", branch)
        if r.returncode:
            notes.append(r.stderr.strip())
    return notes


def moved(old_head, item):
    """Текст для сессий пунктов «в работе», чьи ветки сдвинул этот мердж: их база — old_head."""
    return [say("rebase", i=other, m=item) for other, row in parse(read(ROADMAP))[0].items()
            if row["status"] == "в работе" and ok("merge-base", "--is-ancestor", old_head, f"worktree-{other}")]


def push(branches):
    """push ветки по умолчанию и удаление влитых веток на удалённом."""
    if not ok("rev-parse", "-q", "--verify", "@{u}"):
        return [say("no_push", w=say("no_upstream"))]
    remote = git("config", f"branch.{git('symbolic-ref', '--short', 'HEAD')}.remote")
    r = run("git", "push", "-q")
    if r.returncode:
        return [say("push_failed", e=r.stderr.strip())]
    gone = [b for b in branches if run("git", "ls-remote", "--heads", remote, b).stdout.strip()]
    if gone:
        run("git", "push", "-q", remote, "--delete", *gone)
    return [say("pushed", r=", ".join([git("rev-parse", "--short=7", "HEAD")] + gone))]


def main_copy(cmd):
    """Переход в корень основной копии; из worktree или без роадмапа — отказ."""
    os.chdir(git("rev-parse", "--show-toplevel"))
    if os.path.realpath(git("rev-parse", "--git-dir")) != os.path.realpath(git("rev-parse", "--git-common-dir")):
        raise Refusal(say("main_copy", c=cmd))
    if not Path(ROADMAP).is_file():
        raise Refusal(say("no_roadmap"))


def merge(item, do_push, limit):
    main_copy("merge")
    row = parse(read(ROADMAP))[0].get(item)
    if not row:
        raise Refusal(say("no_item", i=item))
    if row["status"] != "в работе":
        raise Refusal(say("not_in_work", i=item))
    branch = f"worktree-{item}"
    if not ok("rev-parse", "-q", "--verify", branch):
        raise Refusal(say("no_branch", i=item, b=branch))
    dirty = git("status", "--porcelain", "--", ROADMAP, DONE, DEBT)
    if dirty:
        raise Refusal(say("dirty", f=", ".join(line[3:] for line in dirty.splitlines())))
    tip = git("rev-parse", branch)
    if not ok("merge-base", "--is-ancestor", "HEAD", tip):
        raise Refusal(say("not_ff", b=branch))

    old_head = git("rev-parse", "HEAD")
    a = session(item, agents())
    span, review, told = close(item, tip, do_push, limit, a)
    out = [say("merged", i=item, r=span), review] + told + [ask_line(a)]
    # Прод диспетчеру закрыт хуком (`prod.py`): выкладку поручают сессии пункта
    if patterns(Path.cwd()):
        out.append(say("deploy", i=item))
    # Коммит закрытия сделан: «отказ, ничего не изменено» отсюда — ложь, сбой идёт строкой вывода
    try:
        out += push([branch]) if do_push else [say("no_push", w="--no-push")]
        out += sweep(item)
        out += moved(old_head, item)
    except Refusal as e:
        out.append(str(e))
    waited = [j for j, r in parse(read(ROADMAP))[0].items() if item in r["deps"]]
    if waited:
        out.append(say("waited", i=item, l=", ".join(waited)))
    free = ready(read(ROADMAP), read(DONE))
    if free:
        out.append(say("ready", l=", ".join(free)))
    inbox = [p for p in Path("docs/roadmap/inbox").glob("*") if p.is_file()]
    if inbox:
        out.append(say("inbox", n=len(inbox)))
    print("\n".join(out))
    return 0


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


def paths_of(row):
    m = PATHS.search(row["body"])
    return [p.strip() for p in m.group(1).split(",") if p.strip()] if m else []


def zones():
    """Пути, которые ведёт только opus: из dispatch.md проекта и правила агента."""
    found = [z for m in ZONE.finditer(read(DISPATCH)) for z in re.split(r"[\s·,`]+", m.group(1)) if z]
    return found + ALWAYS_OPUS


def mark(roadmap, item):
    """Строка пункта «в работе»: слоты где, сессия и дата — на месте статуса и прочерка."""
    lines = roadmap.split("\n")
    n = next(k for k, line in enumerate(lines) if (m := ITEM.match(line)) and m.group(1) == item)
    s = STATUS.search(lines[n])
    rest = re.sub(r"^\s*·\s*—(?=\s*(?:·|$))", "", lines[n][s.end():])
    lines[n] = f"{lines[n][:s.start() + 1]} {say('row', i=item, d=datetime.date.today().strftime('%d.%m'))}{rest}"
    return "\n".join(lines)


def start(item, model, advisor, force, tail, do_push):
    """Отказы, затем строка «в работе» коммитом, push и фоновая сессия пункта."""
    main_copy("start")
    roadmap, done = read(ROADMAP), read(DONE)
    items = parse(roadmap)[0]
    row = items.get(item)
    if not row:
        raise Refusal(say("no_item", i=item))
    if item not in ready(roadmap, done):
        raise Refusal(say("not_ready", i=item, s=row["status"], d=", ".join(row["deps"]) or "—"))
    mine = paths_of(row)
    if not mine:
        raise Refusal(say("no_paths", i=item))
    near = {}
    for other, r in items.items():
        hit = r["status"] == "в работе" and next((q for q in paths_of(r) if any(overlap(q, p) for p in mine)), None)
        if hit:
            m = SESSION.search(r["head"])
            near[other] = (hit, m.group(1) if m else other)
    if near and not force:
        raise Refusal(say("overlap", l=", ".join(f"{i} (`{q}`)" for i, (q, _) in near.items())))
    if model != "opus":
        if not Path(DISPATCH).is_file():
            raise Refusal(say("no_dispatch", m=model))
        hot = [z for z in zones() if any(overlap(z, p) for p in mine)]
        if hot:
            raise Refusal(say("opus_zone", m=model, z=", ".join(hot)))
        if advisor == "fable":
            raise Refusal(say("fable_sonnet", m=model))
    if len(tail) > TAIL_LIMIT:
        raise Refusal(say("tail", n=len(tail), t=TAIL_LIMIT))
    root = os.path.realpath(os.getcwd()) + os.sep
    holder = next((a for a in agents() or [] if a.get("name") == item and alive(a)
                   and (os.path.realpath(a.get("cwd") or "/") + os.sep).startswith(root)), None)
    if holder:
        raise Refusal(say("name_taken", i=item, id=holder.get("id") or f"pid {holder.get('pid')}"))
    branch = f"worktree-{item}"
    if ok("rev-parse", "-q", "--verify", branch):
        raise Refusal(say("branch_taken", b=branch))
    if git("status", "--porcelain", "--", ROADMAP):
        raise Refusal(say("dirty", f=ROADMAP))
    base = git("symbolic-ref", "--short", "HEAD")
    new = mark(roadmap, item)
    old = set(lint(roadmap, done, LANG))
    errors = [e for e in lint(new, done, LANG) if e not in old]
    if errors:
        raise Refusal(say("lint", e="; ".join(errors)))

    write(ROADMAP, new)
    msg = say("taken", i=item, m=model) + (f"\n\n--force: {force}" if force else "")
    r = run("git", "commit", "-q", "-m", msg, "--", ROADMAP)
    if r.returncode:
        write(ROADMAP, roadmap)
        raise Refusal(f"git commit: {(r.stderr or r.stdout).strip()}")
    head = git("rev-parse", "HEAD")
    out = [say("started", i=item, m=model, h=head[:7])]
    out += push([]) if do_push else [say("no_push", w="--no-push")]
    pushed = run("git", "rev-parse", "-q", "--verify", "@{u}").stdout.strip() == head

    prompt = [say("prompt", i=item, p=PLUGIN[LANG])]
    prompt.append(say("neighbors", l=", ".join(say("neighbor", i=i, n=n) for i, (_, n) in near.items()))
                  if near else say("alone"))
    prompt += [] if pushed else [say("dont_push", b=base)]
    prompt += [tail] if tail else []
    cmd = ["claude", "--bg", "--worktree", item, "--name", item, "--model", model, "--advisor", advisor,
           "--settings", BASE_HEAD, " ".join(prompt)]
    r = run(*cmd) if shutil.which("claude") else None
    sid = r and ATTACH.search(ANSI.sub("", r.stdout))
    out += sweep() if sid else []
    print("\n".join(out))
    if not sid:
        # Коммит уже сделан: не «отказ, ничего не изменено», а что сделано и как запустить
        sys.exit(say("start_failed", i=item, h=head[:7], e=(r.stderr or r.stdout).strip() if r else "no claude",
                     c=shlex.join(cmd)))
    print(f"claude attach {sid.group(1)}")
    return 0


def alive(a):
    """Процесс сессии жив — у него есть `pid` или `status`. `state` не в счёт: `claude stop`
    оставляет `done`, обрыв API — `blocked`, а процесса нет; `done` с живым процессом — ход
    кончен, сессия ждёт промпта."""
    return a.get("pid") is not None or a.get("status") is not None


def live(listed):
    """Имена живых сессий по sessionId; список сессий недоступен — None."""
    return None if listed is None else {a.get("sessionId"): a.get("name") for a in listed if alive(a)}


def share(cmd, args):
    """`mast hold` и `mast free` — из любой копии, от имени сессии, которая их зовёт. Запись
    упавшей, по имени, снимает и человек из терминала: чья она, известно без сессии."""
    me = os.environ.get("CLAUDE_CODE_SESSION_ID")
    if not me and (cmd == "hold" or not args[1]):
        raise Refusal(say("no_sid", c=cmd))
    call = hold.hold if cmd == "hold" else hold.free
    try:
        return call(git("rev-parse", "--git-common-dir"), args, me, live(agents()), say)
    except hold.Denied as e:
        raise Refusal(str(e))


def silence_threshold():
    m = SILENCE.search(read(SETTINGS))
    return int(m.group(1)) if m else SILENCE_DEFAULT


def quiet_minutes(item, started_ms):
    """Минуты с последнего коммита `[X-N]` или старта сессии — что позже: после
    перезапуска старый коммит ветки тишиной не считается."""
    branch = f"worktree-{item}"
    ref = branch if ok("rev-parse", "-q", "--verify", branch) else "HEAD"
    last = run("git", "log", "-1", "--format=%ct", "-F", f"--grep=[{item}]", ref).stdout.strip()
    return int((time.time() - max(int(last or 0), started_ms / 1000)) // 60)


def rule_notes():
    """Строки о правилах, которые отстали от кода: файлы под `paths:` менялись после даты
    `checked:` или под шаблон не подходит ни один файл. Поля нет — дату не проверяем."""
    rules = [(f, rule_paths(read(f)), checked(read(f)))
             for f in git(*NAMES, "ls-files", "--", ".claude/rules").splitlines() if f.endswith(".md")]
    dated, out, last = [(f, p, c) for f, p, c in rules if p and c], [], {}
    if dated:
        since = min(c[1] for _, _, c in dated)
        # Файл → день, когда его последняя правка попала в main: у мерджа это день мерджа
        log = git(*NAMES, "log", "--first-parent", "-m", "--format=%x00%cs", "--name-only",
                  *([f"--since={since}"] if since > datetime.date.min else []), "--", *DATED)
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


def status():
    """Текст сверки. Корень — основная копия: из worktree пункта сверяется то же самое."""
    tree = git("worktree", "list", "--porcelain").splitlines()
    root = os.path.realpath(tree[0][len("worktree "):])
    os.chdir(root)
    if not Path(ROADMAP).is_file():
        raise Refusal(say("no_roadmap"))
    in_work = {i: r for i, r in parse(read(ROADMAP))[0].items() if r["status"] == "в работе"}
    trees = os.path.join(root, ".claude", "worktrees")
    listed = agents()
    # Сессии других проектов на машине сверку не касаются
    mine = [a for a in listed or [] if (os.path.realpath(a.get("cwd") or "/") + os.sep).startswith(root + os.sep)]
    threshold, out, bad, taken = silence_threshold(), [], [], set()
    for item, row in in_work.items():
        if listed is None:
            break
        m = SESSION.search(row["head"])
        name, wt = m.group(1) if m else item, os.path.join(trees, item)
        # Живая раньше мёртвой, по имени раньше, чем по cwd, свежая раньше старой
        own = sorted((a for a in mine if a.get("name") == name or os.path.realpath(a.get("cwd") or "/") == wt),
                     key=lambda a: (not alive(a), a.get("name") != name, -a.get("startedAt", 0)))
        if not own or not alive(own[0]):
            dead = own[0].get("id") if own else None
            bad.append(say("abandoned", i=item, n=name) + (say("respawn", id=dead) if dead else ""))
            continue
        a = own[0]
        taken.add(a.get("sessionId"))
        state = "/".join(filter(None, (a.get("state"), a.get("status"))))
        out.append(say("live", i=item, n=a.get("name"), s=state) + (say("attach", id=a["id"]) if a.get("id") else ""))
        quiet = quiet_minutes(item, a.get("startedAt", 0))
        if quiet > threshold:
            out.append(say("quiet", i=item, m=quiet, t=threshold))
    closed = closed_trees(mine)
    for item, a in closed if listed is not None else []:
        taken |= {a.get("sessionId")} if a else set()
        out.append(closed_line(item, a))
    bad += [say("orphan", i=i) for i in sorted(item_trees() - set(in_work) - {i for i, _ in closed})]
    # Имя закрытого пункта держать незачем: его не возьмут снова — сессия вопроса к нему не лишняя
    done = closed_items()
    bad += [say("stray", n=a["name"], id=a.get("id") or f"pid {a.get('pid')}") for a in mine
            if alive(a) and (m := ITEM_NAME.match(a.get("name") or "")) and m.group(1) not in done
            and a.get("sessionId") not in taken]
    out += bad
    if listed is None:
        out.append(say("no_agents"))
    elif not bad:
        out.append(say("clean"))
    out += hold.board(git("rev-parse", "--git-common-dir"), live(listed), say)
    out += [say("waiting", w=w) for w in waiting(read(ROADMAP))]
    out += rule_notes()
    inbox = [p for p in Path("docs/roadmap/inbox").glob("*") if p.is_file()]
    if inbox:
        out.append(say("inbox", n=len(inbox)))
    return "\n".join(out)


def closed_line(item, a):
    """Строка сверки закрытого пункта: до какого часа сессия отвечает из кэша, потом — чем спросить."""
    until = last_message(a) + HOUR
    if a and alive(a) and a.get("id") and until > time.time():
        return say("hot", i=item, t=clock(until), id=a["id"])
    line = say("cold" if a and alive(a) else "gone", i=item)
    line += say("cold_ask", c=resume(a)) if a and a.get("sessionId") else ""
    return line + (say("cold_rm", id=a["id"]) if a and a.get("id") else "")


def start_args(args):
    """(модель, советник, причина --force, хвост) из аргументов после X-N; не разобрать — None."""
    opts, tail, it = {}, [], iter(args)
    for a in it:
        if a in ("--model", "--advisor", "--force"):
            opts[a] = next(it, None)
            if opts[a] is None:
                return None
        elif a.startswith("--"):
            return None
        else:
            tail.append(a)
    model = opts.get("--model", "opus")
    if model not in ("opus", "sonnet"):
        return None
    advisor = opts.get("--advisor") or ("fable" if model == "opus" else "opus")
    return model, advisor, opts.get("--force"), " ".join(tail).strip()


def merge_args(args):
    """Лимит ревью в секундах: флаг после X-N, `MAST_REVIEW_TIMEOUT`, умолчание; не разобрать — None."""
    if args and (len(args) != 2 or args[0] != "--review-timeout"):
        return None
    limit = args[1] if args else os.environ.get("MAST_REVIEW_TIMEOUT") or str(TIMEOUT)
    return int(limit) if limit.isdecimal() and int(limit) else None


def main():
    global LANG
    args = sys.argv[1:]
    lang = args.pop(0) if args[:1] and args[0] in PLUGIN else None
    do_push = "--no-push" not in args
    args = [a for a in args if a != "--no-push"]
    LANG = lang or detect_lang(read(ROADMAP))
    started = args[:1] == ["start"] and len(args) > 1 and ID.match(args[1]) and start_args(args[2:])
    limit = args[:1] == ["merge"] and len(args) > 1 and ID.match(args[1]) and merge_args(args[2:])
    shared = hold.parse(args)
    if args != ["status"] and not started and not limit and not shared:
        print(say("usage"), file=sys.stderr)
        return 2
    try:
        if args == ["status"]:
            print(status())
            return 0
        if shared:
            print(share(args[0], shared))
            return 0
        if started:
            return start(args[1], *started, do_push)
        return merge(args[1], do_push, limit)
    except Refusal as e:
        print(say("refused") + str(e), file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
