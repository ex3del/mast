"""Остановленная сессия закрытого пункта: `mast merge` даёт команду вопроса, уборка ждёт час.

Заглушка повторяет живой Claude Code 2.1.355 и 2.1.356: у сессии без процесса `claude agents --json --all`
отдаёт `cwd` — корень проекта, замок на её worktree остаётся, а `claude rm` снимает его вместе
с worktree и веткой. Живьём это проверяет `tests/test_hot_hour_live.py`.
"""
import json

import pytest

from test_mast_merge import SID, Project, calls, env, ready, session  # noqa: F401 — env нужен как фикстура

STUB = """#!/bin/sh
[ "$1" = rm ] || exec claude-base "$@"
echo "$@" >> "$FAKE_LOG"
[ -z "$FAKE_RM_FAIL" ] || { echo "$FAKE_RM_FAIL" >&2; exit 1; }
[ "$3" = --discard-unpushed ] || { echo "2 unpushed commits: claude rm $2 --discard-unpushed abc@123" >&2; exit 1; }
git worktree remove -f -f .claude/worktrees/B-1 && git branch -qD worktree-B-1
"""


@pytest.fixture
def p(tmp_path, env):  # noqa: F811
    """Проект с готовой веткой B-1, чей worktree заперт завершившейся сессией."""
    stub = tmp_path / "fakebin" / "claude"
    stub.rename(stub.with_name("claude-base"))
    stub.write_text(STUB, encoding="utf-8")
    stub.chmod(0o755)
    p = Project(tmp_path, env)
    p.branch("B-1", ({"reports/pdf.py": "1\n"}, ready("B-1")))
    p.git("worktree", "lock", "--reason", "claude session B-1 (pid 1 start x)", str(p.worktree("B-1")))
    return p


def agents(p, tmp_path, *listed, age=0):
    """Список сессий; последнее сообщение сессии `SID` — age минут назад."""
    session(p, tmp_path, age=age)
    (tmp_path / "agents.json").write_text(json.dumps(listed))


def stopped(cwd, sid="abcd1234", name="B-1"):
    """Сессия без процесса — ни `pid`, ни `status`."""
    return {"id": sid, "cwd": str(cwd), "kind": "background", "startedAt": 1, "name": name, "state": "done",
            "sessionId": SID if sid == "abcd1234" else f"{sid}-uuid"}


def merge(p, item):
    r = p.mast("merge", item, "--no-push")
    assert r.returncode == 0, r.stdout + r.stderr
    return r.stdout


def next_command(p, cmd="merge"):
    """Следующая успешная команда — она и убирает закрытые пункты."""
    if cmd == "merge":
        p.branch("B-2", ({"csv/x.py": "1\n"}, ready("B-2")))
        return merge(p, "B-2")
    r = p.mast("start", "B-3", "--no-push")
    assert r.returncode == 0, r.stdout + r.stderr
    return r.stdout


def left(p):
    """Что осталось от B-1: (worktree, ветка)."""
    return p.worktree("B-1").exists(), bool(p.git("branch", "--list", "worktree-B-1"))


def test_команда_вопроса(p, tmp_path):
    agents(p, tmp_path, stopped(p.root))
    out = merge(p, "B-1")
    ask = f"claude --resume {SID} --fork-session"
    assert ask in out and ask in p.git("log", "-1", "--format=%b"), out
    assert "Сессии пункта нет" not in out


@pytest.mark.parametrize("cmd", ["merge", "start"])
@pytest.mark.parametrize("age, swept", [(59, False), (61, True)])
def test_уборка_через_час(p, tmp_path, cmd, age, swept):
    agents(p, tmp_path, stopped(p.root))
    merge(p, "B-1")
    agents(p, tmp_path, stopped(p.root), age=age)
    out = next_command(p, cmd)
    assert left(p) == (not swept, not swept), out
    assert ("rm abcd1234 --discard-unpushed abc@123" in calls(tmp_path)) == swept, calls(tmp_path)
    assert ("B-1: час после вливания прошёл" in out) == swept and "уборка B-1" not in out, out


def test_чужие_сессии_не_тронуты(p, tmp_path):
    """`claude rm` — только сессии этого пункта: не одноимённой другого проекта, не соседней
    с похожим именем и не живой в корне — это вопрос к пункту, его форк носит то же имя."""
    fork = {**stopped(p.root, "aaaa0001"), "pid": 1, "status": "idle"}
    others = [stopped(tmp_path / "other", "aaaa0002"), stopped(p.root, "aaaa0003", "B-10"), fork]
    agents(p, tmp_path, *others, stopped(p.root))
    merge(p, "B-1")
    agents(p, tmp_path, *others, stopped(p.root), age=61)
    next_command(p)
    assert {c.split()[1] for c in calls(tmp_path)} == {"abcd1234"}
    assert left(p) == (False, False)


def test_своей_сессии_нет_а_чужая_есть(p, tmp_path):
    p.git("worktree", "unlock", str(p.worktree("B-1")))
    agents(p, tmp_path, stopped(tmp_path / "other", "aaaa0002"))
    assert "Сессии пункта нет" in merge(p, "B-1")
    next_command(p)
    assert calls(tmp_path) == [] and left(p) == (False, False)


def test_уборка_не_удалась_не_названа_сделанной(p, tmp_path):
    """`claude rm` отказал — причина одна строкой, а не «убраны» и не ошибки git вслед:
    worktree остаётся сессии."""
    agents(p, tmp_path, stopped(p.root))
    merge(p, "B-1")
    agents(p, tmp_path, stopped(p.root), age=61)
    p.env = {**p.env, "FAKE_RM_FAIL": "The worktree has uncommitted changes"}
    out = next_command(p)
    assert "уборка B-1: claude rm abcd1234: The worktree has uncommitted changes" in out, out
    assert "час после вливания прошёл" not in out and "fatal" not in out, out
    assert left(p) == (True, True)


def test_status_даёт_команду_вопроса(p, tmp_path):
    agents(p, tmp_path, stopped(p.root))
    merge(p, "B-1")
    out = p.mast("status").stdout
    line = next(line for line in out.splitlines() if line.startswith("B-1 закрыт, сессия остановлена"))
    assert f"claude --resume {SID} --fork-session" in line and "claude rm abcd1234" in line, out
