"""Табло общих ресурсов (A-30): `mast hold`, `mast free` и его строки в `mast status`.

Команды идут через обёртку `bin/mast` настоящими процессами, как у сессий. Окружение и заглушка
`claude` — из `test_mast_merge.py`. Кто зовёт — видно по `CLAUDE_CODE_SESSION_ID`, поэтому тест
ставит её каждому процессу сам: иначе все получили бы сессию того, кто гоняет тесты.
"""
import json
import re
import sqlite3
import subprocess
import time
from pathlib import Path

import pytest

from test_mast_merge import BIN, Project, env  # noqa: F401 — env нужен как фикстура

RES = "стенд"


def agent(name, cwd, live=True):
    """Запись `claude agents --json`; у остановленной сессии нет `pid` и `status`, а cwd — корень."""
    a = {"cwd": str(cwd), "kind": "background", "name": name, "sessionId": f"{name}-uuid", "startedAt": 0}
    return {**a, "pid": 1, "status": "busy"} if live else a


class Board(Project):
    def sessions(self, *names, dead=()):
        Path(self.env["FAKE_AGENTS"]).write_text(json.dumps(
            [agent(n, self.root) for n in names] + [agent(n, self.root, live=False) for n in dead]))

    def popen(self, name, *args, lang="ru", cwd=None):
        return subprocess.Popen([str(BIN[lang]), *args], cwd=cwd or self.root, text=True,
                                env={**self.env, "CLAUDE_CODE_SESSION_ID": f"{name}-uuid"},
                                stdout=subprocess.PIPE, stderr=subprocess.PIPE)

    def call(self, name, *args, code=0, **kw):
        """Вывод команды от имени сессии; код возврата — ожидаемый."""
        r = self.popen(name, *args, **kw)
        out = "".join(r.communicate())
        assert r.returncode == code, out
        return out

    def rows(self):
        db = sqlite3.connect(self.root / ".git" / "mast-hold.db")
        try:
            return db.execute("SELECT count(*) FROM hold").fetchone()[0]
        finally:
            db.close()

    def age(self, minutes):
        """Срок держателей пошёл на `minutes` минут раньше."""
        db = sqlite3.connect(self.root / ".git" / "mast-hold.db")
        db.execute("UPDATE hold SET since = since - ?", (minutes * 60,))
        db.commit()
        db.close()


@pytest.fixture
def p(tmp_path, env):  # noqa: F811
    return Board(tmp_path, env)


def clock(minutes):
    """Срок через `minutes` минут: тест мог перейти через минуту, а срок — за полночь, тогда с датой."""
    return r"(?:\d\d\.\d\d )?(?:" + "|".join(time.strftime("%H:%M", time.localtime(time.time() + minutes * 60 - s)) for s in (0, 60)) + ")"


def test_двадцать_разом_держатель_один(p):
    """Критерий: 20 одновременных `mast hold` из разных worktree — держатель 1, в очереди 19."""
    names = [f"W-{i}" for i in range(20)]
    p.sessions(*names)
    for n in names:
        p.git("worktree", "add", "-q", "--detach", str(p.worktree(n)))
    for round_ in range(3):
        res = f"{RES}{round_}"
        started = [p.popen(n, "hold", res, "30", "замер", cwd=p.worktree(n)) for n in names]
        outs = [r.communicate() for r in started]
        assert [r.returncode for r in started] == [0] * 20, outs
        places = sorted(int(m[1]) for out, _ in outs if (m := re.search(r"ты (\d+)-й в очереди", out)))
        assert places == list(range(1, 20)), outs
        assert sum("твой до" in out for out, _ in outs) == 1, outs
        board = [l for l in p.call("W-0", "status").splitlines() if f"`{res}`" in l]
        assert len(board) == 20 and sum("держит" in l for l in board) == 1, board


@pytest.mark.parametrize("lang, free, busy, called", [
    ("ru", "твой до {t}", r"держит `A-3` до {t} — миграции.*\nты 1-й в очереди", "Следующий — `A-5`, его срок — до {t}"),
    ("en", "yours until {t}", r"held by `A-3` until {t} — миграции.*\nyou are #1 in the queue",
     "Next is `A-5`, its time runs until {t}"),
])
def test_занят_держатель_срок_место_и_следующий(p, lang, free, busy, called):
    p.sessions("A-3", "A-5")
    assert re.search(free.format(t=clock(30)), p.call("A-3", "hold", RES, "30", "миграции", lang=lang))
    assert re.search(busy.format(t=clock(30)), p.call("A-5", "hold", RES, "20", "замер", lang=lang))
    out = p.call("A-3", "free", RES, lang=lang)
    # Срок следующего — от минуты, когда ресурс достался ему, а не от записи в очередь
    assert re.search(called.format(t=clock(20)), out) and "SendMessage" in out, out
    p.call("A-5", "free", RES, lang=lang)


def test_после_последнего_free_пусто(p):
    p.sessions("A-3", "A-5")
    p.call("A-3", "hold", RES, "30", "миграции")
    p.call("A-5", "hold", RES, "20", "замер")
    p.call("A-3", "free", RES)
    assert "Следующий" not in p.call("A-5", "free", RES)
    assert p.rows() == 0
    assert p.git("status", "--porcelain") == ""
    assert RES not in p.call("A-3", "status")


@pytest.mark.parametrize("lang, overdue, fallen", [
    ("ru", r"срок вышел 1[56] мин назад", "сессии больше нет"),
    ("en", r"overdue by 1[56] min", "its session is gone"),
])
def test_status_отмечает_просроченную_и_упавшую(p, lang, overdue, fallen):
    p.sessions("A-3", "A-5", "A-7")
    p.call("A-3", "hold", RES, "30", "миграции")
    p.call("A-5", "hold", "gpu", "90", "обучение")
    p.call("A-7", "hold", "gpu", "10", "замер")
    p.age(45)
    p.sessions("A-3", "A-7", dead=["A-5"])
    lines = p.call("A-3", "status", lang=lang).splitlines()
    line = {n: next(l for l in lines if l.startswith("`") and f"`{n}`" in l) for n in ("A-3", "A-5", "A-7")}
    assert re.search(overdue, line["A-3"]) and fallen not in line["A-3"], lines
    assert fallen in line["A-5"] and "`mast free gpu A-5`" in line["A-5"], lines
    assert not re.search(overdue, line["A-5"]), lines
    assert fallen not in line["A-7"] and not re.search(overdue, line["A-7"]), lines
    assert p.rows() == 3, "сверка ничего не стирает"


def test_status_без_claude_не_зовёт_упавшими(p):
    """Список сессий недоступен — о живых ничего не известно, а не «все упали»."""
    p.sessions("A-3")
    p.call("A-3", "hold", RES, "30", "миграции")
    Path(p.env["FAKE_AGENTS"]).write_text("не JSON")
    out = p.call("A-3", "status")
    assert f"`{RES}`" in out and "сессии больше нет" not in out, out


def test_повторный_hold_продлевает_и_сохраняет_место(p):
    p.sessions("A-3", "A-5", "A-7")
    p.call("A-3", "hold", RES, "30", "миграции")
    p.call("A-5", "hold", RES, "20", "замер")
    p.call("A-7", "hold", RES, "20", "замер")
    p.age(45)
    assert re.search(f"твой до {clock(60)}", p.call("A-3", "hold", RES, "60", "миграции"))
    assert "ты 1-й в очереди" in p.call("A-5", "hold", RES, "40", "замер подольше")
    assert p.rows() == 3


def test_имя_ресурса_без_регистра_и_лишних_пробелов(p):
    p.sessions("A-3", "A-5")
    p.call("A-3", "hold", "Тестовая  база", "30", "миграции")
    assert "держит `A-3`" in p.call("A-5", "hold", "тестовая база", "20", "замер")
    p.call("A-3", "free", "ТЕСТОВАЯ БАЗА")


@pytest.mark.parametrize("lang, hint", [("ru", "займи под тем именем"), ("en", "take it under that name")])
def test_чужой_ресурс_под_другим_именем_виден(p, lang, hint):
    """Живая проба: одна сессия заняла `stand`, другая — «стенд», и обе получили бы «твой»."""
    p.sessions("A-3", "A-5")
    assert hint not in p.call("A-3", "hold", "gpu", "30", "обучение", lang=lang)
    assert hint not in p.call("A-3", "hold", "stand", "30", "миграции", lang=lang), "своя запись — не подсказка"
    out = p.call("A-5", "hold", RES, "20", "замер", lang=lang)
    assert hint in out and "`stand`" in out and "`A-3`" in out and f"`mast free '{RES}'`" in out, out


def test_вышел_из_очереди_держатель_прежний(p):
    p.sessions("A-3", "A-5")
    p.call("A-3", "hold", RES, "30", "миграции")
    p.call("A-5", "hold", RES, "20", "замер")
    out = p.call("A-5", "free", RES)
    assert "держит `A-3`" in out and "Следующий" not in out, out
    assert p.rows() == 1


def test_запись_упавшей_сессии_снимает_другая_живой_нет(p):
    """Упавшая свою запись не сотрёт, и очередь встала бы навсегда. По живой — отказ: ей пишут."""
    p.sessions("A-3", "A-5")
    p.call("A-3", "hold", RES, "30", "миграции")
    p.call("A-5", "hold", RES, "20", "замер")
    out = p.call("A-5", "free", RES, "A-3", code=1)
    assert "SendMessage" in out and p.rows() == 2, out
    # список сессий недоступен — живую от упавшей не отличить
    Path(p.env["FAKE_AGENTS"]).write_text("не JSON")
    p.call("A-5", "free", RES, "A-3", code=1)
    p.sessions("A-5", dead=["A-3"])
    assert "твой до" in p.call("A-5", "free", RES, "A-3")
    assert p.rows() == 1


def test_следующий_упал_команда_вместо_сообщения(p):
    """Упавшей писать некому: `free` даёт команду, которая снимет её и назовёт следующего за ней."""
    p.sessions("A-3", "A-5", "A-7")
    for n in ("A-3", "A-5", "A-7"):
        p.call(n, "hold", RES, "30", "замер")
    p.sessions("A-3", "A-7", dead=["A-5"])
    out = p.call("A-3", "free", RES)
    assert "SendMessage" not in out and f"`mast free '{RES}' A-5`" in out, out
    out = p.call("A-3", "free", RES, "A-5")
    assert "Следующий — `A-7`" in out and "SendMessage" in out, out


def test_отказы(p):
    p.sessions("A-3")
    assert "такой записи нет" in p.call("A-3", "free", RES, code=1)
    p.env = {**p.env, "CLAUDE_CODE_SESSION_ID": ""}
    r = subprocess.run([str(BIN["ru"]), "hold", RES, "30", "зачем"], cwd=p.root, env=p.env,
                       capture_output=True, text=True)
    assert r.returncode == 1 and "CLAUDE_CODE_SESSION_ID" in r.stderr, r.stderr


def test_запись_упавшей_снимает_и_человек_из_терминала(p):
    """Без сессии Claude: чья запись — сказано именем. Свою без имени — отказ, она неизвестна."""
    p.sessions("A-3", "A-5")
    p.call("A-3", "hold", RES, "30", "миграции")
    p.call("A-5", "hold", RES, "20", "замер")
    p.sessions("A-5", dead=["A-3"])
    env = {k: v for k, v in p.env.items() if k != "CLAUDE_CODE_SESSION_ID"}
    r = subprocess.run([str(BIN["ru"]), "free", RES], cwd=p.root, env=env, capture_output=True, text=True)
    assert r.returncode == 1 and "CLAUDE_CODE_SESSION_ID" in r.stderr, r.stderr
    r = subprocess.run([str(BIN["ru"]), "free", RES, "A-3"], cwd=p.root, env=env, capture_output=True, text=True)
    assert r.returncode == 0 and "Следующий — `A-5`" in r.stdout and p.rows() == 1, r.stdout + r.stderr


@pytest.mark.parametrize("args", [("hold", RES), ("hold", RES, "полчаса", "зачем"), ("hold", RES, "0", "зачем"),
                                  ("hold", RES, "30", " "), ("free",), ("free", RES, "A-3", "ещё")])
def test_не_разобрать_подсказка(p, args):
    assert "mast hold" in p.call("A-3", *args, code=2)
