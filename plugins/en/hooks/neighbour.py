# Сгенерировано tools/sync_plugins.py из hooks/neighbour.py — правь там, здесь затрётся
"""Замок основной копии (A-29): `git commit`, `stash`, `checkout`, `rebase` — отказ, пока в той же
копии работает другая сессия: команда унесёт, спрячет или откатит её незакоммиченные файлы.

Своих файлов-отметок нет: живые сессии с папкой и `busy`/`idle` отдаёт `claude agents --json` —
интерактивные, фоновые и `claude -p`; после EnterWorktree папка там — уже worktree. Копия — ближайший
вверх каталог с `.git`, поэтому сосед в подкаталоге найден, а сессия в worktree не мешает. Список
недоступен — команда проходит: замок страхует, а не держит работу.

После договорённости команду пропускает `MAST_AGREED=<начало sessionId соседа>` перед ней: отметка
видна в самой команде и не подходит к другому соседу.

Зовёт медленный путь `roadmap_watch.py`: `ask` до линта, `refusal` после — список (~48 мс) приходит,
пока линт работает, иначе `git commit` не уложился бы в 100 мс. Отдельным модулем, а не в
`dispatcher.py`: тот компилируется на каждый Edit/Write.
"""
import json
import os
import re
import subprocess
from pathlib import Path

from prod import segments, split_heredocs

LOCKED = ("commit", "stash", "checkout", "rebase")
# Перед командой, через `export` или `$env:` у PowerShell. Ищется в начале сегмента: та же строка
# в сообщении коммита — не отметка
AGREED = re.compile(r"(?:\w+=\S*\s+)*(?:export\s+|\$env:)?MAST_AGREED\s*=\s*[\"']?([\w,]+)")
# Обычный ответ — 50 мс; зависший `claude` не должен держать команду
TIMEOUT = 5

REFUSAL = {
    "ru": "MAST: в этой копии сейчас работает другая сессия — {n}, а `git {v}` может унести, спрятать "
          "или откатить её незакоммиченные файлы. Напиши ей (`SendMessage`), что собираешься сделать, и "
          "дождись ответа. Она закончит ход — команда пройдёт сама; согласится, но работает дальше — "
          "повтори с отметкой `{m}` перед `git`. Без её согласия отметку не ставь.",
    "en": "MAST: another session is working in this copy right now — {n}, and `git {v}` may sweep up, hide "
          "or roll back its uncommitted files. Tell it (`SendMessage`) what you are about to do and wait "
          "for a reply. Once it finishes its turn, the command goes through as is; if it agrees but keeps "
          "working, repeat with the mark `{m}` before `git`. Don't put the mark without its consent.",
}


def copy_root(path):
    """Корень копии — ближайший вверх каталог с `.git` (у worktree это файл) или None."""
    path = Path(os.path.realpath(path))
    return next((p for p in (path, *path.parents) if (p / ".git").exists()), None)


def parse(command, cwd):
    """([(корень копии, подкоманда)] git-команд замка, отметки договорённости) по тексту команды.
    Копия — по `cd <путь>` и `git -C <путь>`, а не только по `cwd`: диспетчер из основной копии
    правит историю в worktree субагента."""
    calls, agreed = [], ""
    for word, args, _, text in segments(split_heredocs(command.replace("\\\n", " "))[0]):
        mark = AGREED.match(text)
        agreed += f"{mark[1]}," if mark else ""
        if word == "cd" and args:
            cwd = os.path.join(cwd, os.path.expanduser(args[0]))
        if word != "git":
            continue
        where = cwd
        while args and args[0].startswith("-"):
            opt = args.pop(0)
            if opt in ("-C", "-c") and args:
                value = args.pop(0)
                where = os.path.join(where, value) if opt == "-C" else where
        # `stash list` и `stash show` только читают
        if args and args[0] in LOCKED and not (args[0] == "stash" and args[1:2] in (["list"], ["show"])):
            root = copy_root(where)
            if root and (root / "ROADMAP.md").is_file():  # проект без роадмапа — не наш
                calls.append((root, args[0]))
    return calls, agreed


def ask(payload):
    """Запущенный `claude agents --json` и разбор команды; проверять нечего или `claude` нет — None."""
    calls, agreed = parse(payload["tool_input"].get("command", ""), payload["cwd"])
    if not calls:
        return None
    try:
        return subprocess.Popen(["claude", "agents", "--json"], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                stderr=subprocess.DEVNULL), calls, agreed
    except OSError:
        return None


def refusal(asked, payload, lang):
    """Причина отказа или None. Мешает только `busy`: простаивающая и ждущая человека сессия файлов
    не пишет, а у сессии без процесса статуса нет и папка — корень проекта."""
    if not asked:
        return None
    process, calls, agreed = asked
    try:
        listed = json.loads(process.communicate(timeout=TIMEOUT)[0])
    except subprocess.TimeoutExpired:
        process.kill()
        return None
    except ValueError:
        return None
    busy = [(a, copy_root(a["cwd"])) for a in listed
            if a.get("status") == "busy" and a["sessionId"] != payload["session_id"]]
    for root, verb in calls:
        # Ревьюер `mast merge` — тоже `claude -p` в основной копии, но без инструментов и с
        # `--no-session-persistence`: транскрипта нет, писать ему незачем
        near = [a for a, copy in busy if copy == root
                and any(Path(payload["transcript_path"]).parent.parent.glob(f"*/{a['sessionId']}.jsonl"))]
        names = [f"«{a.get('name') or a['sessionId'][:8]}»" for a in near if a["sessionId"][:8] not in agreed]
        if names:
            mark = "MAST_AGREED=" + ",".join(a["sessionId"][:8] for a in near)
            if payload["tool_name"] == "PowerShell":
                mark = '$env:MAST_AGREED="{}";'.format(mark.partition("=")[2])
            return REFUSAL[lang].format(n=", ".join(names), v=verb, m=mark)
    return None
