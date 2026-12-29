"""`mast merge` сверяет `STATUS.md` пункта (A-35): у каждого требования — команда, которая прошла,
или пометка «глазами», открытых задач нет. Всё — до ревью, `STATUS.md` — с вершины ветки.

Окружение и заглушка `claude` — из `test_mast_merge.py`.
"""
import pytest

from test_mast_merge import ROOT, Project, env, ready  # noqa: F401 — env нужен как фикстура

HEAD = {"ru": "Требования", "en": "Requirements"}
LANGS = pytest.mark.parametrize("lang", ["ru", "en"])
# Архив на 29.12: у двух пунктов план влит без единой отметки
ARCHIVE = {"A-1": 0, "A-13": 0, "A-14": 0, "A-15": 0, "A-20": 0, "A-23": 22, "A-26": 19, "A-31": 0, "B-2": 0}


@pytest.fixture
def p(tmp_path, env):  # noqa: F811
    return Project(tmp_path, env)


def status(*rows, lang="ru", plan="- [x] Step 1: код\n"):
    return f"# B-1 PDF\n\n## {HEAD[lang]}\n\n" + "\n".join(rows) + f"\n\n### Task 1: рендер\n\n{plan}"


def branch(p, text, rel="docs/roadmap/done/B-1/STATUS.md", tests=None):
    """Готовая ветка B-1 со своим `STATUS.md`; `tests` — команда `Тесты:` проекта."""
    if tests:
        p.commit({".claude/mast.md": f"Тесты: {tests}\n"}, "настройки")
    p.branch("B-1", ({"reports/pdf.py": "1\n", rel: text}, ready("B-1")))


def refused(p, tmp_path, *needles, lang="ru"):
    """Отказ до ревью: `main` и файлы роадмапа те же, ревьюера не звали. Возвращает текст отказа."""
    before = p.state()
    r = p.mast("merge", "B-1", "--no-push", lang=lang)
    assert r.returncode == 1, r.stdout + r.stderr
    assert p.state() == before and not (tmp_path / "claude.log.reviews").exists()
    for needle in needles:
        assert needle in r.stderr, r.stderr
    return r.stderr


def merged(p, tmp_path, lang="ru"):
    """Вливание прошло, ревьюера звали один раз. Возвращает (вывод, тело коммита закрытия)."""
    r = p.mast("merge", "B-1", "--no-push", lang=lang)
    assert r.returncode == 0, r.stdout + r.stderr
    assert (tmp_path / "claude.log.reviews").read_text().count("\n") == 1
    return r.stdout, p.git("log", "-1", "--format=%b")


# --- отказы из критерия ---

@LANGS
def test_отказ_требование_без_команды(p, tmp_path, lang):
    branch(p, status("- R1. Отчёт открывается — `true`", "- R2. Пустой отчёт — не ошибка", lang=lang))
    err = refused(p, tmp_path, "R2", lang=lang)
    assert "R1" not in err.splitlines()[1], err


@LANGS
def test_отказ_команда_упала(p, tmp_path, lang):
    branch(p, status("- R1. Есть файл — `test -f reports/pdf.py`", "- R2. Пустой отчёт — `echo упал на пустом; exit 3`",
                     "- R3. Дальше — `true`", lang=lang))
    err = refused(p, tmp_path, "R2", "упал на пустом", "exit 3", "SendMessage", lang=lang)
    assert "R1" not in err and "R3" not in err, err


@LANGS
def test_отказ_открытая_задача(p, tmp_path, lang):
    """Задача без своего номера называется заголовком и строкой; команда требования не запускалась."""
    branch(p, status(f"- R1. Есть файл — `touch {tmp_path}/ran`", lang=lang,
                     plan="- [x] Step 1: код\n- [ ] Step 2: тесты\n"))
    refused(p, tmp_path, "Task 1: рендер", " 10", "~~", lang=lang)
    assert not (tmp_path / "ran").exists()


@LANGS
def test_отказ_без_раздела_с_готовым_текстом(p, tmp_path, lang):
    """Ветка, начатая до обновления: сессия жива и дописывает раздел по образцу из отказа."""
    branch(p, "# B-1 PDF\n\n- [x] Step 1: код\n")
    refused(p, tmp_path, f"## {HEAD[lang]}\n", "- R1. ", "STATUS.md", lang=lang)


def test_отказ_раздел_без_требований(p, tmp_path):
    branch(p, "# B-1\n\n## Требования\n\nОтчёт открывается.\n\n## Журнал\n\n- R1. Не здесь — `true`\n")
    refused(p, tmp_path, "- R1. ")


def test_отказ_требование_под_подзаголовком(p, tmp_path):
    """Подзаголовок раздела не прячет требование, а шаг плана с номером требования — не требование."""
    branch(p, status("- R1. Есть — `true`", "", "### Интерфейс", "", "- R2. Кнопка видна", plan="- [x] R1: код\n"))
    err = refused(p, tmp_path, "R2")
    assert "R1" not in err.splitlines()[1], err


def test_отказ_называет_всё_сразу(p, tmp_path):
    """Все недочёты плана — одним отказом: иначе сессия чинит их по одному за вливание."""
    branch(p, status("- R1. Первое", "- R2. Второе — ``", "- Без номера — `true`", plan="- [ ] Step 1: код\n"))
    refused(p, tmp_path, "R1", "R2", "Без номера", "Task 1: рендер")


@pytest.mark.parametrize("row", [
    "- R1. Цвет верный — глазами",                      # человеку нечего открыть
    "- R1. Команда `true` печатает справку",            # идентификатор в тексте — не проверка
    "- R1. Два прогона — `true` и `false`",             # какую из двух — не видно
    "- R1. Отчёт — `true`, но позже"])
def test_отказ_проверка_не_названа(p, tmp_path, row):
    branch(p, status(row))
    refused(p, tmp_path, "R1")


@pytest.mark.parametrize("task", [
    "- [ ] ~~Step 1: код~~", "- [ ] ~~Step 1: старый~~ новый код", "- [-] Step 1: код", "- [] Step 1: код",
    "  * [ ] вложенная", "1. [ ] нумерованная", "> - [ ] в цитате", "```sh\necho\n\n- [ ] после незакрытого блока"])
def test_отказ_задача_не_закрыта(p, tmp_path, task):
    branch(p, status("- R1. Есть — `true`", plan=task + "\n"))
    refused(p, tmp_path, "Task 1: рендер")


def test_отказ_требование_дольше_лимита(p, tmp_path):
    p.commit({".claude/mast.md": "Лимит тестов: 1 с\n"}, "настройки")
    branch(p, status("- R1. Быстро — `sleep 5`"))
    refused(p, tmp_path, "R1", "1 с", "Лимит тестов")


@pytest.mark.parametrize("dirty", [True, False])
def test_отказ_требования_не_в_том_дереве(p, tmp_path, dirty):
    """Строки `Тесты:` нет, а команды требований всё равно идут только по тому, что вливается."""
    branch(p, status(f"- R1. Есть — `touch {tmp_path}/ran`"))
    if dirty:
        p.write(p.worktree("B-1"), {"reports/забыт.py": "1\n"})
    else:
        p.git("checkout", "-q", "--detach", "HEAD~1", cwd=p.worktree("B-1"))
    refused(p, tmp_path, "reports/забыт.py" if dirty else "worktree-B-1")
    assert not (tmp_path / "ran").exists()


def test_отказ_статус_не_в_архиве(p, tmp_path):
    """Сессия забыла `git mv` в `done/` — проверка от этого не пропадает."""
    branch(p, status("- R1. Отчёт"), rel="docs/roadmap/B-1/STATUS.md")
    refused(p, tmp_path, "docs/roadmap/B-1/STATUS.md", "R1")


# --- прод ---

@pytest.mark.parametrize("cmd", ["ssh train-box true", "bash check.sh", "python3 scripts/deploy.py --check"])
def test_прод_команда_не_запускается(p, tmp_path, cmd):
    """Отказ — до первого запуска: не идут ни безобидная команда выше, ни тесты проекта. `ssh` — из
    базового списка, файл `check.sh` читается с диска worktree, `deploy.py` объявлен строкой `Прод:`."""
    fake = tmp_path / "fakebin" / "ssh"
    fake.write_text(f"#!/bin/sh\ntouch {tmp_path}/ran\n")
    fake.chmod(0o755)
    p.commit({".claude/mast.md": f"Тесты: touch {tmp_path}/ran\nПрод: `python3 scripts/deploy.py`\n"}, "настройки")
    p.branch("B-1", ({"check.sh": "ssh train-box true\n", "scripts/deploy.py": f"open('{tmp_path}/ran', 'w')\n",
                      "docs/roadmap/done/B-1/STATUS.md": status(f"- R1. Есть — `touch {tmp_path}/ran`",
                                                               f"- R2. Выложено — `{cmd}`")}, ready("B-1")))
    err = refused(p, tmp_path, "R2", cmd)
    assert "R1" not in err and not (tmp_path / "ran").exists(), err


# --- вливается ---

@LANGS
def test_всё_зелёное_вливается(p, tmp_path, lang):
    """Число требований, команды и «глазами» — в выводе и в коммите закрытия. Одинаковая команда, в том
    числе совпавшая с `Тесты:`, запускается один раз."""
    eyes = {"ru": "глазами: открыть отчёт в тёмной теме", "en": "by eye: open the report in the dark theme"}[lang]
    run = f"echo . >> {tmp_path}/ran; test -f reports/pdf.py"
    branch(p, status(f"- R1. Есть файл — `{run}`", f"- **R2.** `GET /x` отдаёт его\n  без ошибок —\n  `{run}`",
                     f"- R3. Цвет верный — {eyes}", "- R4. Пустой отчёт — `true`", lang=lang,
                     plan="- [x] Step 1: код\n- [ ] ~~Step 2: кэш~~ — не нужен, 2 с и без него\n\n"
                          "```markdown\n- [ ] образец\n```\n\n> чекбоксы `- [ ]`\n"), tests=run)
    for text in merged(p, tmp_path, lang):
        assert f"{HEAD[lang].lower()}: 4" in text and "`true`" in text and "R1, R2" in text, text
        assert f"- R3. Цвет верный — {eyes.split(': ')[1]}" in text, text
    assert (tmp_path / "ran").read_text().count(".") == 1


@LANGS
def test_без_статуса_вливается_как_раньше(p, tmp_path, lang):
    """Worktree у пункта без `STATUS.md` и без `Тесты:` никто не проверяет — как до A-35."""
    p.branch("B-1", ({"reports/pdf.py": "1\n"}, ready("B-1")))
    p.write(p.worktree("B-1"), {"reports/забыт.py": "1\n"})
    for text in merged(p, tmp_path, lang):
        assert HEAD[lang].lower() not in text.lower(), text


def test_одни_глазами_вливается_без_worktree(p, tmp_path):
    """Запускать нечего — worktree не нужен."""
    branch(p, status("- R1. Цвет верный — глазами: открыть отчёт"))
    p.git("worktree", "remove", str(p.worktree("B-1")))
    for text in merged(p, tmp_path):
        assert "- R1. Цвет верный — открыть отчёт" in text, text


# --- архив ---

@pytest.mark.parametrize("item, n", ARCHIVE.items())
def test_архив_открытые_задачи(item, n):
    import mast_plan
    text = (ROOT / "docs" / "roadmap" / "done" / item / "STATUS.md").read_text(encoding="utf-8")
    assert len(mast_plan.parse(text)[1]) == n
