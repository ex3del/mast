"""`mast merge` сам запускает тесты ветки (A-33): команда — строка `Тесты:` в `.claude/mast.md`
основной копии, прогон — в worktree пункта, до ревью.

Окружение и заглушка `claude` — из `test_mast_merge.py`.
"""
import time

import pytest

from test_mast_merge import ROADMAP, ROOT, Project, env, mast, ready, verdict  # noqa: F401 — env нужен как фикстура

KEY = {"ru": "Тесты", "en": "Tests"}
LIMIT = {"ru": "Лимит тестов: 1 с", "en": "Tests limit: 1 s"}


@pytest.fixture
def p(tmp_path, env):  # noqa: F811
    return Project(tmp_path, env)


def branch(p, cmd, lang="ru", more=""):
    """Готовая ветка B-1 в проекте, объявившем команду тестов."""
    p.commit({".claude/mast.md": f"# MAST\n\n{KEY[lang]}: `{cmd}`\n{more}\n"}, "настройки")
    p.branch("B-1", ({"reports/pdf.py": "1\n"}, ready("B-1")))


def refused(p, tmp_path, lang="ru"):
    """Отказ до ревью: `main` и три файла те же, ревьюера не звали. Возвращает текст отказа."""
    before = p.state()
    r = p.mast("merge", "B-1", "--no-push", lang=lang)
    assert r.returncode == 1, r.stdout + r.stderr
    assert p.state() == before and not (tmp_path / "claude.log.reviews").exists()
    return r.stderr


def merged(p, lang="ru"):
    """Вливание прошло. Возвращает (вывод, тело коммита закрытия)."""
    r = p.mast("merge", "B-1", "--no-push", lang=lang)
    assert r.returncode == 0, r.stdout + r.stderr
    return r.stdout, p.git("log", "-1", "--format=%b")


@pytest.mark.parametrize("lang, needle", [("ru", "красные, код 3"), ("en", "are red, exit code 3")])
def test_красная_ветка_отказ_до_ревью(p, tmp_path, lang, needle):
    branch(p, "echo первая; seq 1 5000; echo упал test_pdf >&2; exit 3", lang)
    err = refused(p, tmp_path, lang)
    assert needle in err and "seq 1 5000" in err and "упал test_pdf" in err, err
    # хвост, а не весь вывод: он ложится в контекст диспетчера
    assert "\n5000\n" in err and "\n4000\n" not in err and len(err) < 2500
    assert "SendMessage" in err


def test_хвост_не_длиннее_предела_и_в_одну_строку(tmp_path):
    """Строка в 100 КБ — минифицированный JSON в выводе тестов — в контекст диспетчера не едет."""
    code, tail = mast.shell("head -c 100000 /dev/zero | tr '\\0' x; echo; echo конец", tmp_path, 10)
    assert code == 0 and tail.endswith("x\nконец") and len(tail) <= mast.TAIL_BYTES


@pytest.mark.parametrize("lang, needle", [("ru", "зелёные"), ("en", "are green")])
def test_зелёная_ветка_вливается(p, tmp_path, lang, needle):
    """Файл есть только в ветке: в основной копии та же команда упала бы."""
    branch(p, "test -f reports/pdf.py", lang)
    for text in merged(p, lang):
        assert f"`test -f reports/pdf.py` {needle}" in text, text
    assert (tmp_path / "claude.log.reviews").read_text().count("\n") == 1


@pytest.mark.parametrize("lang, needle", [("ru", "тесты не запускались"), ("en", "tests were not run")])
def test_без_строки_вливается_как_раньше(p, lang, needle):
    """Обновление плагина не останавливает чужие проекты; шаблон сам команды не объявляет."""
    p.commit({".claude/mast.md": (ROOT / f"plugins/{lang}/locales/{lang}/templates/mast.template.md").read_text(
        encoding="utf-8")}, "настройки")
    p.branch("B-1", ({"reports/pdf.py": "1\n"}, ready("B-1")))
    for text in merged(p, lang):
        assert needle in text, text


@pytest.mark.parametrize("lang, needle", [("ru", "тесты не уложились в 1 с"), ("en", "the tests did not fit in 1 s")])
def test_прогон_дольше_лимита_свой_отказ(p, tmp_path, lang, needle):
    """Внук оболочки держит вывод и пережил бы её: лимит обязан остановить и его."""
    branch(p, "echo начал; (sleep 3; touch late); true", lang, LIMIT[lang])
    err = refused(p, tmp_path, lang)
    assert needle in err and "начал" in err and LIMIT[lang].split(":")[0] in err, err
    time.sleep(3)
    assert not (p.worktree("B-1") / "late").exists(), "прогон продолжился после отказа"


@pytest.mark.parametrize("files", [{"reports/забыт.py": "1\n"}, {"reports/pdf.py": "2\n"}])
def test_незакоммиченное_в_worktree_отказ(p, tmp_path, files):
    """Забытый `git add`: в worktree тесты зелёные, а в main файла не будет."""
    branch(p, f"touch {tmp_path}/ran")
    p.write(p.worktree("B-1"), files)
    assert next(iter(files)) in refused(p, tmp_path) and not (tmp_path / "ran").exists()


@pytest.mark.parametrize("move", [["worktree", "remove"], ["-C", "checkout"]])
def test_worktree_не_на_вершине_отказ(p, tmp_path, move):
    branch(p, f"touch {tmp_path}/ran")
    wt = str(p.worktree("B-1"))
    p.git(*(["worktree", "remove", wt] if move[0] == "worktree" else ["-C", wt, "checkout", "-q", "--detach", "HEAD~1"]))
    assert "worktree-B-1" in refused(p, tmp_path) and not (tmp_path / "ran").exists()


def test_ветка_не_отменяет_свою_проверку(p, tmp_path):
    """Команда — из основной копии: правка строки в ветке на её же вливание не действует."""
    p.commit({".claude/mast.md": "Тесты: exit 1\n"}, "настройки")
    p.branch("B-1", ({"reports/pdf.py": "1\n", ".claude/mast.md": "Тесты: true\n"}, ready("B-1")))
    assert "`exit 1`" in refused(p, tmp_path)


def test_ждёт_человека_без_ответа_тесты_не_гоняет(p, tmp_path):
    branch(p, f"touch {tmp_path}/ran")
    p.commit({"ROADMAP.md": ROADMAP.replace("с 20.09", "с 20.09 · ждёт человека: ревью не уверено — Вливать?")}, "слот")
    p.git("rebase", "-q", "main", cwd=p.worktree("B-1"))
    assert "решил человек" in refused(p, tmp_path) and not (tmp_path / "ran").exists()


@pytest.mark.parametrize("v", ["ok", "unsure"])
def test_правка_роадмапа_во_время_прогона_цела(p, tmp_path, v):
    """Вливание с тестами идёт минутами и запускается фоном: диспетчер тем временем правит роадмап."""
    branch(p, f"echo '- правка' >> {p.root}/ROADMAP.md")
    verdict(tmp_path, v, question="Вливать?")
    head = p.head()
    r = p.mast("merge", "B-1", "--no-push")
    assert r.returncode == 1 and "ROADMAP.md" in r.stderr, r.stdout + r.stderr
    assert p.head() == head and p.read("ROADMAP.md") == ROADMAP + "- правка\n"
