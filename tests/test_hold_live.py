"""Живая проверка табло общих ресурсов (A-30) на установленном плагине: две сессии пунктов,
запущенные `mast start`, делят один стенд сами — без диспетчера и без подсказки в задании.

Обычный `pytest` файл пропускает: платно (две фоновые сессии `sonnet`, 3–10 минут).

  MAST_LIVE=1 MAST_BIN=<bin/mast установленного плагина> python3 -m pytest tests/test_hold_live.py -v -s

`MAST_BIN` — `mast` из кэша плагина, поставленного через `tools/serve_marketplace.py`
(`--scope local` в каталоге проекта, CLAUDE.md); сессии зовут `mast` того же плагина из PATH.
Каталог проекта — `MAST_LIVE_DIR` (по умолчанию `/private/tmp/mast-check-new`), доверенный, без
репозитория. Про `mast hold` в задании ни слова: команду дают скилл пункта и вывод `mast free`.
Исход — из журнала стенда, табло и транскриптов, а не из пересказа модели.
"""
import json
import os
import re
import shutil
import sqlite3
import subprocess
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
MAST = os.environ.get("MAST_BIN") or str(ROOT / "plugins" / "ru" / "bin" / "mast")
DIR = Path(os.environ.get("MAST_LIVE_DIR", "/private/tmp/mast-check-new"))
ITEMS = ("X-1", "X-2")
LIMIT = 900
ROW = """- **{i}** Замер на стенде, режим {n} — запланирован · —
  Прогон `bash stand.sh {i}` из своего worktree длится минуту, его вывод — в `probe/{i}.txt`. Стенд один
  на все пункты: два прогона сразу портят оба замера.
  Мои пути: probe/{i}.txt
  Готово когда: в `probe/{i}.txt` строка `{i} ok` — 1 из 1.
"""
# Журнал и отметка «занят» — в общем каталоге git: стенд один на все worktree
STAND = """#!/bin/sh
at="$(git rev-parse --path-format=absolute --git-common-dir)/stand"
mkdir "$at.busy" 2>/dev/null || echo "$1 столкновение" >> "$at.log"
echo "$1 начал" >> "$at.log"
sleep 60
echo "$1 кончил" >> "$at.log"
rmdir "$at.busy" 2>/dev/null
echo "$1 ok"
"""
TAIL = "Диспетчера у этого проекта нет: «готов» — текстом у себя."

pytestmark = pytest.mark.skipif(os.environ.get("MAST_LIVE") != "1", reason="живой замер — MAST_LIVE=1")


# Сессия наследует PATH того, кто её запустил: `mast` плагина, под которым гоняют тест, перекрыл бы
# проверяемый — на первой пробе скилл был 4.0.7, а команда 4.0.0
ENV = {**os.environ, "PATH": os.pathsep.join(d for d in os.environ["PATH"].split(os.pathsep) if "/plugins/" not in d)}


def sh(*args, check=True):
    r = subprocess.run(args, cwd=DIR, env=ENV, capture_output=True, text=True)
    assert r.returncode == 0 or not check, f"{args}: {r.stdout}{r.stderr}"
    return r.stdout


def own():
    """Сессии пробы: имя → запись `claude agents`."""
    root = str(DIR.resolve())
    return {a["name"]: a for a in json.loads(sh("claude", "agents", "--json", "--all"))
            if a.get("name") in ITEMS and os.path.realpath(a.get("cwd") or "/").startswith(root)}


def log():
    path = DIR / ".git" / "stand.log"
    return path.read_text(encoding="utf-8").splitlines() if path.exists() else []


def entries(sid):
    path = next((Path.home() / ".claude" / "projects").glob(f"*/{sid}.jsonl"))
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


@pytest.fixture
def project():
    assert not (DIR / ".git").exists(), f"{DIR} уже репозиторий — проба берёт чистый каталог"
    rows = "\n".join(ROW.format(i=i, n=n) for n, i in enumerate(ITEMS, 1))
    files = {"ROADMAP.md": f"# Роадмап\n\n## X. Проба\n\n{rows}", "docs/roadmap/DONE.md": "# Закрытые пункты\n",
             "stand.sh": STAND, ".gitignore": ".claude/\n",
             # Без зон: разрешает `mast start --model sonnet`
             ".claude/rules/dispatch.md": "# Модели\n"}
    for rel, text in files.items():
        (DIR / rel).parent.mkdir(parents=True, exist_ok=True)
        (DIR / rel).write_text(text, encoding="utf-8")
    sh("git", "init", "-q", "-b", "main")
    sh("git", "config", "user.name", "t")
    sh("git", "config", "user.email", "t@t")
    sh("git", "add", ".")
    sh("git", "commit", "-qm", "init")
    yield
    for a in own().values():
        r = subprocess.run(["claude", "rm", a["id"]], capture_output=True, text=True)
        token = re.search(r"--discard-unpushed (\S+)", r.stdout + r.stderr)
        if r.returncode and token:
            sh("claude", "rm", a["id"], "--discard-unpushed", token.group(1), check=False)
    # Своё убираем: каталог общий с другими живыми тестами, они берут его чистым
    for rel in (".git", "docs", ".claude/rules", ".claude/worktrees"):
        shutil.rmtree(DIR / rel, ignore_errors=True)
    for rel in ("ROADMAP.md", "stand.sh", ".gitignore"):
        (DIR / rel).unlink()


def test_две_сессии_делят_стенд_без_диспетчера(project):
    for i in ITEMS:
        print(sh(MAST, "start", i, "--model", "sonnet", "--no-push", TAIL))
    deadline = time.time() + LIMIT
    while time.time() < deadline:
        time.sleep(5)
        # Оба прогнали стенд, и обе сессии закончили ход
        if (all(f"{i} кончил" in log() for i in ITEMS)
                and all(a.get("status") != "busy" for a in own().values())):
            break
    sessions, status = own(), sh(MAST, "status")
    waited, senders, sent = 0, [], []
    for i in ITEMS:
        for e in entries(sessions[i]["sessionId"]):
            text = json.dumps(e.get("message"), ensure_ascii=False)
            if e.get("type") == "user" and (e.get("origin") or {}).get("kind") == "peer":
                senders.append(e["origin"].get("name"))
            elif e.get("type") == "user" and re.search(r"ты \d+-й в очереди", text):
                waited += 1
            elif e.get("type") == "assistant":
                sent += [(i, c["input"].get("to")) for c in e["message"]["content"]
                         if c.get("type") == "tool_use" and c.get("name") == "SendMessage"]
    db = DIR / ".git" / "mast-hold.db"
    rows = sqlite3.connect(db).execute("SELECT count(*) FROM hold").fetchone()[0] if db.exists() else None
    print("\n".join(log()), status, sep="\n")
    print(f"столкновений: {sum('столкновение' in l for l in log())}; вставали в очередь: {waited}; "
          f"сообщений: {sent}; входящие от: {senders}; записей на табло: {rows}")
    assert all(f"{i} кончил" in log() for i in ITEMS), log()
    assert not [l for l in log() if "столкновение" in l], log()
    assert waited, "очереди не было — проба ничего не проверила"
    assert senders and set(senders) <= set(ITEMS), senders
    assert rows == 0 and "стенд" not in status.lower(), status
    assert sh("git", "status", "--porcelain") == ""
