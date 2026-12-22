# Сгенерировано tools/sync_plugins.py из hooks/hold.py — правь там, здесь затрётся
"""Табло общих ресурсов (A-30): `mast hold` занимает стенд или ставит в очередь, `mast free` стирает
запись и называет следующего, `mast status` печатает табло.

Файл один на репозиторий — `mast-hold.db` в общем каталоге git: его видят все worktree, в коммиты он
не попадает. SQLite, а не свой lock-файл: `fcntl` на Windows нет, а замок упавшего процесса снимает ОС.

Держатель — первая запись ресурса; срок считается с минуты, когда она стала первой. Ключ записи —
sessionId: имя меняется, а у сессии без процесса `claude agents` отдаёт вместо worktree корень проекта.
Просроченную запись и запись упавшей сессии табло помечает, но не стирает: её процесс на стенде мог
остаться. Запись упавшей снимает другая сессия — `mast free <ресурс> <имя>`, иначе очередь встала бы.
"""
import shlex
import time
from contextlib import contextmanager
from pathlib import Path

FILE = "mast-hold.db"


class Denied(Exception):
    pass


def parse(args):
    """(ресурс, минуты, зачем) у `hold`, (ресурс, имя или "") у `free`; не разобрать — None."""
    cmd, *rest = [" ".join(a.split()) for a in args] or [""]
    if not rest or not all(rest):
        return None
    res = rest[0].casefold()
    if cmd == "hold" and len(rest) == 3 and rest[1].isdecimal() and int(rest[1]):
        return res, int(rest[1]), rest[2]
    return (res, "".join(rest[1:])) if cmd == "free" and len(rest) < 3 else None


@contextmanager
def table(common):
    # Здесь, а не вверху: сборка Python без sqlite3 не должна уносить `mast start` и `mast merge`
    import sqlite3
    db = sqlite3.connect(str(Path(common) / FILE), timeout=30, isolation_level=None)
    db.row_factory = sqlite3.Row
    try:
        # Замок на запись сразу, до первого чтения: одновременные `hold` встают друг за другом
        db.execute("BEGIN IMMEDIATE")
        db.execute("CREATE TABLE IF NOT EXISTS hold (id INTEGER PRIMARY KEY, res, sid, name, minutes, why, since, "
                   "UNIQUE (res, sid))")
        yield db
        db.commit()
    finally:
        db.close()


def queue(db, res):
    """Записи ресурса по порядку; первой, если она только что стала первой, пошёл срок."""
    db.execute("UPDATE hold SET since = ? WHERE since IS NULL AND id = (SELECT min(id) FROM hold WHERE res = ?)",
               (time.time(), res))
    return db.execute("SELECT * FROM hold WHERE res = ? ORDER BY id", (res,)).fetchall()


def until(row):
    """Срок держателя: часы и минуты, у другого дня — ещё и дата."""
    end = time.localtime(row["since"] + row["minutes"] * 60)
    return time.strftime("%H:%M" if end[:3] == time.localtime()[:3] else "%d.%m %H:%M", end)


def lines(rows, live, say):
    """Строка табло на каждую запись ресурса. `live` — имена живых сессий по sessionId или None:
    список сессий недоступен, упавших не отличить."""
    out = []
    for n, r in enumerate(rows):
        name = (live or {}).get(r["sid"]) or r["name"]
        line = say("queued", r=r["res"], k=n, n=name, m=r["minutes"], w=r["why"]) if n else \
            say("holder", r=r["res"], n=name, t=until(r), w=r["why"])
        late = 0 if n else int((time.time() - r["since"]) // 60) - r["minutes"]
        line += say("overdue", m=late) if late > 0 else ""
        if live is not None and r["sid"] not in live:
            line += say("fallen", c=shlex.join(["mast", "free", r["res"], name]))
        out.append(line)
    return out


def hold(common, args, me, live, say):
    """Занять ресурс или встать в очередь; своя запись есть — новый срок, место прежнее."""
    res, minutes, why = args
    with table(common) as db:
        db.execute("INSERT INTO hold (res, sid, name, minutes, why) VALUES (?, ?, ?, ?, ?) "
                   "ON CONFLICT (res, sid) DO UPDATE SET minutes = excluded.minutes, why = excluded.why, "
                   "since = CASE WHEN since IS NULL THEN NULL ELSE ? END",
                   (res, me, (live or {}).get(me) or me[:8], minutes, why, time.time()))
        rows = queue(db, res)
        # Одна сессия займёт «стенд», другая — `stand`, и обе решат, что ресурс их: вторая видит первую
        others = [queue(db, r["res"])[:1] for r in db.execute(
            "SELECT DISTINCT res FROM hold WHERE res != ? ORDER BY res", (res,)).fetchall()]
    place = [r["sid"] for r in rows].index(me)
    if not place:
        drop = shlex.join(["mast", "free", res])
        seen = "\n".join(lines(r, live, say)[0] for r in others if r[0]["sid"] != me)
        return say("held", r=res, t=until(rows[0]), c=drop) + (say("others", l=seen, c=drop) if seen else "")
    return lines(rows[:1], live, say)[0] + "\n" + say("place", k=place)


def free(common, args, me, live, say):
    """Стереть свою запись или, по имени, запись упавшей сессии и назвать следующего."""
    res, name = args
    with table(common) as db:
        rows = queue(db, res)
        mine = [r for r in rows if (r["name"] == name if name else r["sid"] == me)]
        if not mine:
            raise Denied(say("no_hold", r=res))
        gone = [r for r in mine if r["sid"] == me or live is not None and r["sid"] not in live]
        if not gone:
            raise Denied(say("not_fallen", n=name))
        db.executemany("DELETE FROM hold WHERE id = ?", [(r["id"],) for r in gone])
        left = queue(db, res)
    if not left:
        return say("freed", r=res)
    line = lines(left[:1], live, say)[0]
    if left[0]["id"] == rows[0]["id"]:
        return say("left", r=res) + "\n" + line
    first = left[0]
    if first["sid"] == me:
        return say("held", r=res, t=until(first), c=shlex.join(["mast", "free", res]))
    called = (live or {}).get(first["sid"]) or first["name"]
    # Упавшей писать некому: вместо этого — её строка с командой, которая назовёт следующего за ней
    fallen = live is not None and first["sid"] not in live
    return say("next", r=res, n=called, t=until(first)) + \
        ("\n" + line if fallen else say("tell", r=res, n=called, t=until(first)))


def board(common, live, say):
    """Строки табло по всем ресурсам; файла нет — ресурсов никто не занимал."""
    if not (Path(common) / FILE).exists():
        return []
    with table(common) as db:
        found = [r["res"] for r in db.execute("SELECT DISTINCT res FROM hold ORDER BY res").fetchall()]
        return [line for res in found for line in lines(queue(db, res), live, say)]
