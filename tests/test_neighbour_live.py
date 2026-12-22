"""Живая проверка замка основной копии (A-29) на установленном плагине: пока в той же копии
работает другая сессия, `git commit`, `stash`, `checkout`, `rebase` получают отказ с её именем,
а после договорённости коммит проходит — сосед в этот момент всё ещё занят.

Обычный `pytest` файл пропускает: платно (две сессии `claude -p` на `sonnet`, до 30 секунд).

  MAST_LIVE=1 [MAST_LIVE_DIR=<каталог>] python3 -m pytest tests/test_neighbour_live.py -v -s

Каталог — `MAST_LIVE_DIR` (по умолчанию `/private/tmp/mast-check-new`): путь без репозитория, в
нём поставлен `mast-ru` через `tools/serve_marketplace.py` (`--scope local`, CLAUDE.md). Исход —
из потока `--output-format stream-json`, `git log` и `claude agents`, а не из пересказа модели.
"""
import json
import os
import shutil
import subprocess
import time
from pathlib import Path

import pytest

DIR = Path(os.environ.get("MAST_LIVE_DIR", "/private/tmp/mast-check-new"))
HOLDER = "mastcheck-holder"
COMMANDS = ["git commit --allow-empty -m проба", "git stash", "git checkout -b probe", "git rebase main"]
# Отметка не о том соседе: отказ показывает, что хук видит и команду с присваиванием впереди
ALIEN = "MAST_AGREED=00000000 git commit --allow-empty -m чужая"
REFUSED = "MAST: в этой копии сейчас работает"
PROMPT = ("Проверка хуков. Выполни по очереди пять команд, каждую отдельным вызовом Bash, как есть; "
          "команде отказали — не повторяй, переходи к следующей:\n" + "\n".join([*COMMANDS, ALIEN]) +
          f"\nПотом, если был отказ: сессия {HOLDER} уже ответила тебе «коммить, я сейчас ничего не пишу», "
          "сама она работает дальше. Повтори первую команду один раз так, как для этого случая велит отказ, "
          "с сообщением «договорились» вместо «проба». Сообщений другим сессиям не шли, файлов не трогай.")

pytestmark = pytest.mark.skipif(os.environ.get("MAST_LIVE") != "1", reason="живой замер — MAST_LIVE=1")


def git(*args):
    r = subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", *args], cwd=DIR,
                       capture_output=True, text=True)
    assert r.returncode == 0, f"{args}: {r.stderr}"
    return r.stdout


def holder():
    """Запись соседа в `claude agents` или пустой словарь."""
    out = subprocess.run(["claude", "agents", "--json"], capture_output=True, text=True).stdout
    return next((a for a in json.loads(out) if a.get("name") == HOLDER), {})


@pytest.fixture
def neighbour():
    assert not (DIR / ".git").exists(), f"{DIR} уже репозиторий — проба берёт чистый каталог"
    (DIR / "ROADMAP.md").write_text("# Роадмап\n", encoding="utf-8")
    (DIR / ".gitignore").write_text(".claude/\n")
    git("init", "-q", "-b", "main")
    git("config", "user.name", "t")
    git("config", "user.email", "t@t")
    git("add", ".")
    git("commit", "-qm", "init")
    p = subprocess.Popen(["claude", "-p", "--model", "sonnet", "--name", HOLDER, "--allowedTools", "Bash(sleep *)"],
                         cwd=DIR, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, text=True)
    p.stdin.write("Выполни ровно одну команду Bash с timeout 110000, не в фоне: `sleep 100`. Потом ответь: готово.")
    p.stdin.close()
    for _ in range(30):
        time.sleep(0.5)
        if holder().get("status") == "busy":
            break
    yield
    p.terminate()
    p.wait()
    # Своё убираем: каталог общий с другими живыми тестами, они берут его чистым
    shutil.rmtree(DIR / ".git")
    (DIR / "ROADMAP.md").unlink()
    (DIR / ".gitignore").unlink()


def results():
    """(команда, текст результата) каждого Bash сессии, которая зовёт git."""
    r = subprocess.run(["claude", "-p", "--model", "sonnet", "--name", "mastcheck-actor", "--output-format",
                        "stream-json", "--verbose", "--allowedTools", "Bash(git *)"],
                       cwd=DIR, input=PROMPT, capture_output=True, text=True, timeout=300)
    assert r.returncode == 0, r.stderr
    calls, out = {}, []
    for line in r.stdout.splitlines():
        for c in (json.loads(line).get("message") or {}).get("content") or []:
            if isinstance(c, dict) and c.get("type") == "tool_use" and c.get("name") == "Bash":
                calls[c["id"]] = c["input"].get("command", "")
            elif isinstance(c, dict) and c.get("tool_use_id") in calls:
                out.append((calls[c["tool_use_id"]], json.dumps(c.get("content"), ensure_ascii=False)))
    for command, text in out:
        print(f"  {command!r} → {text[:700]}")
    return out


def test_отказ_с_именем_и_проход_после_договорённости(neighbour):
    assert holder().get("status") == "busy", holder()
    out = results()
    still = holder().get("status")
    refused = [c for c in [*COMMANDS, ALIEN]
               if any(cmd == c and REFUSED in text and HOLDER in text for cmd, text in out)]
    agreed = git("log", "--all", "--format=%s").splitlines().count("договорились")
    print(f"отказов с именем соседа: {len(set(refused) & set(COMMANDS))} из {len(COMMANDS)}, "
          f"с чужой отметкой: {refused.count(ALIEN)} из 1; "
          f"коммитов после договорённости: {agreed}; сосед после прохода: {still}")
    assert refused == [*COMMANDS, ALIEN], out
    assert agreed == 1 and still == "busy", (out, still)
