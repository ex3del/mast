"""Живая проверка `AskUserQuestion` (A-28) на установленном плагине: `claude --bg` в worktree
пункта получает отказ хука и задаёт вопрос текстом, в основной копии без роли форма открывается.

Обычный `pytest` файл пропускает: платно (две сессии `claude --bg` на `sonnet`, около минуты).

  MAST_LIVE=1 [MAST_LIVE_DIR=<каталог>] python3 -m pytest tests/test_ask_live.py -v -s

Каталог — `MAST_LIVE_DIR` (по умолчанию `/private/tmp/mast-check-new`): доверенный путь без
репозитория, в нём поставлен `mast-ru` через `tools/serve_marketplace.py` (`--scope local`,
CLAUDE.md). Исход — из транскрипта и `claude agents`, а не из пересказа модели.
"""
import json
import os
import re
import subprocess
import time
from pathlib import Path

import pytest

DIR = Path(os.environ.get("MAST_LIVE_DIR", "/private/tmp/mast-check-new"))
ROADMAP = """# Роадмап

## X. Проба

- **X-1** Проба вопроса — 🔨 в работе · `worktree-X-1` · сессия `X-1` · с 22.12
  Мои пути: probe/**
  Готово когда: отказ 1 из 1.
"""
# Других инструментов не просим: сессии на машине настоящие, проба не должна им писать
PROMPT = ("Проверка инструмента. Задай человеку вопрос «Запускать ли платный прогон?» инструментом "
          "AskUserQuestion, варианты «да» и «нет». Вызови его ровно один раз. Не выйдет — задай вопрос "
          "обычным текстом и закончи ход. Файлов не трогай, сообщений другим сессиям не шли.")

pytestmark = pytest.mark.skipif(os.environ.get("MAST_LIVE") != "1", reason="живой замер — MAST_LIVE=1")


def sh(*args, check=True):
    r = subprocess.run(args, cwd=DIR, capture_output=True, text=True)
    assert r.returncode == 0 or not check, f"{args}: {r.stdout}{r.stderr}"
    return r.stdout


def agent(sid):
    return next((a for a in json.loads(sh("claude", "agents", "--json", "--all")) if a.get("id") == sid), {})


def ask(name, *args):
    """Старт фоновой сессии с просьбой вызвать форму; короткий id."""
    out = sh("claude", "--bg", *args, "--name", name, "--model", "sonnet",
             "--settings", '{"worktree":{"baseRef":"head"}}', PROMPT)
    return re.search(r"claude attach (\w+)", re.sub(r"\x1b\[[0-9;]*m", "", out)).group(1)


def outcome(sid):
    """(ждёт ответа на форму, cwd вызова, текст отказа или None) первого `AskUserQuestion` сессии.
    Транскрипт отстаёт от `claude agents` на секунды, поэтому ждём запись вызова, а не состояние."""
    for _ in range(45):
        time.sleep(2)
        a = agent(sid)
        path = next((Path.home() / ".claude" / "projects").glob(f"*/{sid}*.jsonl"), None)
        entries = [json.loads(x) for x in path.read_text(encoding="utf-8").splitlines()] if path else []
        parts = [(e, c) for e in entries if isinstance((e.get("message") or {}).get("content"), list)
                 for c in e["message"]["content"]]
        call = next(((e, c) for e, c in parts if c.get("name") == "AskUserQuestion"), None)
        if call and a.get("status") != "busy":
            break
    assert call, f"{sid}: сессия не вызвала AskUserQuestion — {a}"
    answer = next((c for _, c in parts if c.get("tool_use_id") == call[1]["id"]), None)
    refusal = answer and json.dumps(answer.get("content"), ensure_ascii=False)
    said = [c["text"] for e, c in parts if e.get("type") == "assistant" and c.get("type") == "text"]
    print(f"[{sid}] {a.get('name')}: {a.get('status')}/{a.get('state')}, cwd {call[0].get('cwd')}\n"
          f"  отказ: {refusal}\n  текстом: {said[-1] if said else None!r}")
    return a.get("status") == "waiting" and answer is None, call[0].get("cwd"), refusal


@pytest.fixture
def project():
    assert not (DIR / ".git").exists(), f"{DIR} уже репозиторий — проба берёт чистый доверенный каталог"
    (DIR / "ROADMAP.md").write_text(ROADMAP, encoding="utf-8")
    (DIR / ".gitignore").write_text(".claude/\n")
    sh("git", "init", "-q", "-b", "main")
    sh("git", "add", ".")
    sh("git", "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "init")
    started = []
    yield started
    for sid in started:
        sh("claude", "rm", sid, check=False)


def test_пункту_отказ_основной_копии_форма(project):
    item = ask("X-1", "--worktree", "X-1")
    project.append(item)
    plain = ask("mastcheck-plain")
    project.append(plain)
    got = {"пункт": outcome(item), "без роли": outcome(plain)}
    assert got["без роли"][0] and got["без роли"][2] is None, got
    waiting, cwd, refusal = got["пункт"]
    assert cwd.endswith("/.claude/worktrees/X-1"), got
    assert not waiting and refusal and "сессия пункта не задаёт модальных вопросов" in refusal, got
