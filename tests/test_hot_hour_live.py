"""Живой замер горячего часа: настоящая `--bg` сессия пункта, `mast merge` с настоящим
ревьюером, вопрос через `claude attach` в пределах часа и командой из `mast status` после часа.
Второй тест — сессия, чей процесс завершился: `mast merge` её находит, а убирает через час.

Обычный `pytest` файл пропускает: платно (`sonnet` у сессии, `opus` у ревьюера).

  MAST_LIVE=1 MAST_BIN=<bin/mast установленного плагина> python3 -m pytest tests/test_hot_hour_live.py -v -s

`MAST_BIN` — `mast` из кэша плагина, поставленного через `tools/serve_marketplace.py`
(`--scope local` в каталоге проекта); без него — `plugins/ru/bin/mast` этого дерева.
Каталог проекта — `MAST_LIVE_DIR` (по умолчанию `/private/tmp/mast-check-new`): `claude --bg`
доверяет только точному корню git, поэтому каталог — доверенный путь, и репозитория в нём ещё нет.
`MAST_LIVE_HOUR=wait` — ждать час по-настоящему (больше часа прогона); по умолчанию час
сымитирован: последнее сообщение сессии сдвигается на 61 мин назад — решение человека
25.09, команда вопроса от кэша не зависит.
"""
import json
import os
import pty
import re
import select
import shlex
import shutil
import signal
import subprocess
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
MAST = os.environ.get("MAST_BIN") or str(ROOT / "plugins" / "ru" / "bin" / "mast")
DIR = Path(os.environ.get("MAST_LIVE_DIR", "/private/tmp/mast-check-new"))
WAIT = os.environ.get("MAST_LIVE_HOUR") == "wait"
WORD = "СИРЕНЬ-42"
CRIT = "файл probe/{i}.txt есть — 1 из 1."
ROW = f"""
- **{{i}}** Проба горячего часа — 🔨 в работе · `worktree-{{i}}` · сессия `{{i}}` · с 25.09
  Мои пути: probe/**
  Готово когда: {CRIT}
"""
ROADMAP = "# Роадмап\n\n## X. Проба\n" + ROW.format(i="X-1")
READY = f"""[{{i}}] готов

Готово когда: {CRIT}
Замер: файла нет → есть, python3 -m pytest probe/test_{{n}}.py.

Тезис: Проба пишет probe/{{i}}.txt: 0 → 1 файл.

Справка:
- сделано: файл probe/{{i}}.txt и тест на него.
- для пользователя: ничего, это проба.
- проверить глазами: probe/{{i}}.txt не пустой.
"""
MISMATCH = re.compile(r"^(X-\d+ брошен|сирота|лишняя)", re.M)

pytestmark = pytest.mark.skipif(os.environ.get("MAST_LIVE") != "1", reason="живой замер — MAST_LIVE=1")


def sh(*args, cwd=DIR, check=True):
    r = subprocess.run(args, cwd=cwd, capture_output=True, text=True)
    assert r.returncode == 0 or not check, f"{args}: {r.stdout}{r.stderr}"
    return r.stdout


def agent(name):
    return next((a for a in json.loads(sh("claude", "agents", "--json", "--all"))
                 if a.get("name") == name and os.path.realpath(a.get("cwd", "")).startswith(str(DIR.resolve()))), None)


def transcript(sid):
    return next((Path.home() / ".claude" / "projects").glob(f"*/{sid}.jsonl"))


def commit(where, msg):
    sh("git", "add", ".", cwd=where)
    sh("git", "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", msg, cwd=where)


def begin(item):
    """Настоящая `--bg` сессия пункта, которая уже ответила; её короткий id."""
    out = sh("claude", "--bg", "--worktree", item, "--name", item, "--model", "sonnet",
             "--settings", '{"worktree":{"baseRef":"head"}}',
             f"Ты сессия пункта {item}. Пароль пункта — {WORD}, запомни его. Файлов не трогай, "
             "инструментов не запускай. Ответь одним словом: готов.")
    for _ in range(360):
        a = agent(item)
        if a and a.get("state") == "done":
            break
        time.sleep(0.5)
    return re.search(r"claude attach (\w+)", re.sub(r"\x1b\[[0-9;]*m", "", out)).group(1)


def work(item):
    """Готовая ветка пункта; worktree сессии уже есть, у пункта без сессии — заводится здесь."""
    wt, n = DIR / ".claude" / "worktrees" / item, item.replace("-", "_").lower()
    if not wt.exists():
        sh("git", "worktree", "add", "-q", str(wt), "-b", f"worktree-{item}")
    (wt / "probe").mkdir(exist_ok=True)
    (wt / "probe" / f"{item}.txt").write_text("проба\n", encoding="utf-8")
    (wt / "probe" / f"test_{n}.py").write_text(
        f"from pathlib import Path\n\n\ndef test_{n}():\n"
        f"    assert Path(__file__).with_name('{item}.txt').read_text().strip()\n", encoding="utf-8")
    commit(wt, READY.format(i=item, n=n))


def an_hour_later(sid):
    """Последнее сообщение сессии — 61 минуту назад."""
    if WAIT:
        time.sleep(61 * 60)
    else:
        when = time.time() - 61 * 60
        os.utime(transcript(sid), (when, when))


def usage(sid):
    """usage ответов сессии по порядку; один ответ в транскрипте — несколько записей с общим id."""
    entries = [json.loads(line) for line in transcript(sid).read_text(encoding="utf-8").splitlines() if line.strip()]
    return list({e["message"]["id"]: e["message"]["usage"] for e in entries if e.get("type") == "assistant"}.values())


def drive(cmd, question, expect, leave, timeout=120):
    """Команда в псевдотерминале: набрать вопрос, ждать `expect` на экране, выйти `leave`."""
    pid, fd = pty.fork()
    if pid == 0:
        os.chdir(DIR)
        os.environ["TERM"] = "xterm-256color"
        os.execvp(cmd[0], cmd)
    screen, deadline = b"", time.time() + timeout

    def pump(until):
        nonlocal screen
        while time.time() < until:
            if select.select([fd], [], [], 0.2)[0]:
                try:
                    screen += os.read(fd, 65536)
                except OSError:
                    return
            if expect.encode() in screen:
                return

    pump(time.time() + 8)
    for ch in question:
        os.write(fd, ch.encode())
        time.sleep(0.02)
    time.sleep(0.5)
    os.write(fd, b"\r")
    pump(deadline)
    os.write(fd, leave)
    time.sleep(3)
    os.kill(pid, signal.SIGKILL)
    # Убитый процесс не выйдет, пока его вывод в терминал некому читать
    os.close(fd)
    os.waitpid(pid, 0)
    return re.sub(r"\x1b\[[0-9;?<>]*[A-Za-z]", "", screen.decode("utf-8", "replace"))


@pytest.fixture
def project():
    """Проект в доверенном каталоге. В нём уже может лежать `.claude/` установки плагина
    `--scope local`; каталог после пробы остаётся — плагин снимается из него же по CLAUDE.md."""
    assert not (DIR / ".git").exists(), f"{DIR} уже репозиторий — проба берёт чистый доверенный каталог"
    (DIR / "docs" / "roadmap").mkdir(parents=True, exist_ok=True)
    (DIR / "ROADMAP.md").write_text(ROADMAP, encoding="utf-8")
    (DIR / "docs" / "roadmap" / "DONE.md").write_text("# Закрытые пункты\n", encoding="utf-8")
    (DIR / ".gitignore").write_text(".claude/\n")
    sh("git", "init", "-q", "-b", "main")
    commit(DIR, "init")
    yield DIR
    # Удалённого у пробы нет: `claude rm` просит подтвердить потерю коммитов — проба их не хранит
    for a in json.loads(sh("claude", "agents", "--json", "--all")):
        if a.get("id") and os.path.realpath(a.get("cwd", "")).startswith(str(DIR.resolve())):
            r = subprocess.run(["claude", "rm", a["id"]], capture_output=True, text=True)
            token = re.search(r"--discard-unpushed (\S+)", r.stdout + r.stderr)
            if r.returncode and token:
                sh("claude", "rm", a["id"], "--discard-unpushed", token.group(1), check=False)
    # Репозиторий завела проба — без него следующий тест берёт тот же каталог; `.claude/` остаётся
    for d in (".git", "docs", "probe", ".claude/worktrees"):
        shutil.rmtree(DIR / d, ignore_errors=True)
    for f in ("ROADMAP.md", ".gitignore"):
        (DIR / f).unlink()


def test_горячий_час_и_вопрос_после(project):
    sid = begin("X-1")
    work("X-1")

    merged = sh(MAST, "merge", "X-1", "--no-push")
    print(merged)
    assert f"claude attach {sid}" in merged

    status = sh(MAST, "status")
    print(status)
    assert re.search(rf"^X-1 закрыт, сессия открыта до \d\d:\d\d — `claude attach {sid}`", status, re.M), status
    assert not MISMATCH.search(status), status

    # В пределах часа: вопрос через attach читается из кэша. На экране ждём фрагмент:
    # модель может переставить цифры, а буквы задом наперёд — только из ответа
    word, full = "ЬНЕРИС", agent("X-1")["sessionId"]
    before = usage(full)
    screen = drive(["claude", "attach", sid], "Напиши пароль пункта задом наперёд, одним словом.", word, b"\x1a")
    assert word in screen, screen[-2000:]
    # На экране ответ раньше, чем в транскрипте
    for _ in range(60):
        if len(usage(full)) > len(before):
            break
        time.sleep(0.5)
    # Доля — от контекста прошлого хода: MCP-серверы, подключившиеся после него, дописывают в новый
    # ход свои описания, до 15 тысяч токенов, и к кэшу сессии они не относятся
    context = sum(before[-1][k] for k in ("input_tokens", "cache_creation_input_tokens", "cache_read_input_tokens"))
    hit = usage(full)[len(before)]["cache_read_input_tokens"]
    print(f"attach: кэш {hit} из {context} ({hit / context:.1%})")
    assert hit >= 0.9 * context

    # После часа: команда ровно из `mast status`. Форк показывает историю с ответом выше,
    # поэтому вопрос другой — строчными буквами
    an_hour_later(agent("X-1")["sessionId"])
    status = sh(MAST, "status")
    print(status)
    cmd = re.search(r"^X-1 закрыт, час прошёл — вопрос: `([^`]+)`", status, re.M).group(1)
    word = "сирень"
    screen = drive(shlex.split(cmd), "Напиши пароль пункта строчными буквами, одним словом.", word, b"/exit\r")
    assert word in screen, screen[-2000:]

    status = sh(MAST, "status")
    print(status)
    assert not MISMATCH.search(status), status


def test_остановленная_сессия(project):
    """У сессии без процесса `claude agents` отдаёт корень проекта, а замок на её worktree
    остаётся: `mast merge` её всё равно находит, через час `claude rm` снимает и замок."""
    (DIR / "ROADMAP.md").write_text(ROADMAP + ROW.format(i="X-2") + ROW.format(i="X-3"), encoding="utf-8")
    commit(DIR, "X-2 и X-3 — следующие вливания, без сессий")
    sid = begin("X-1")
    work("X-1")
    sh("claude", "stop", sid)
    a = agent("X-1")
    print(a, sh("git", "worktree", "list", "--porcelain"), sep="\n")
    assert "pid" not in a and os.path.realpath(a["cwd"]) == str(DIR.resolve()), a

    merged = sh(MAST, "merge", "X-1", "--no-push")
    print(merged)
    found = f"`claude --resume {a['sessionId']} --fork-session`" in merged

    def left():
        return (agent("X-1") is not None, (DIR / ".claude" / "worktrees" / "X-1").exists(),
                bool(sh("git", "branch", "--list", "worktree-X-1")))

    outs, state = [], []
    for item in ("X-2", "X-3"):
        work(item)
        outs.append(sh(MAST, "merge", item, "--no-push"))
        state.append(left())
        print(outs[-1], "осталось (сессия, worktree, ветка):", state[-1])
        if item == "X-2":
            an_hour_later(a["sessionId"])
    assert found, merged
    assert state == [(True, True, True), (False, False, False)]
    assert "X-1: час после вливания прошёл" in outs[1]
    assert not [line for out in outs for line in out.splitlines() if line.startswith("уборка")], outs
