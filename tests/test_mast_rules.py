"""Правила `.claude/rules/` не отстают от кода (A-31): шаблоны `paths:` — как их читает
площадка, дату `checked:` ставит `mast merge`, отставшее правило называет `mast status`.

Окружение и заглушка `claude` — из `test_mast_merge.py`.
"""
import datetime

import pytest

from test_mast_merge import DONE, ROADMAP, ROOT, Project, env, mast, ready, verdict  # noqa: F401 — env нужен как фикстура

TODAY = datetime.date.today()
OLD = "2026-01-10"
R = ".claude/rules/"


def rule(paths="reports/**", checked=OLD, body="- Рендер — пакетами."):
    date = "" if checked is None else f"checked: {checked}\n"
    return f'---\n{date}paths:\n  - "{paths}"\n---\n\n# Правило\n\n{body}\n'


@pytest.fixture
def p(tmp_path, env):  # noqa: F811
    """Первый коммит — раньше дат сверки: новее их он был бы правкой после сверки."""
    p = Project(tmp_path, {**env, "GIT_COMMITTER_DATE": "2026-01-01T12:00:00"})
    p.env = env
    return p


# --- шаблоны `paths:` ---

@pytest.mark.parametrize("pattern, hit", [
    # с площадкой сверяет живой `test_rules_live.py`; 22.12, Claude Code 2.1.355 — совпало
    ("*.py", True), ("/*.py", False), ("reports", True), ("deep", True), ("deep/*.py", False),
    ("reports/*", True), ("reports/**", True), ("reports/**/*.{py,md}", True), ("csv/**", False),
])
def test_шаблон_правила_как_у_площадки(pattern, hit):
    assert mast.touches([pattern], ["reports/deep/pdf.py"]) is hit


@pytest.mark.parametrize("field, want", [
    ('paths:\n  - "a/**"\n  - b/*.py  # почему', ["a/**", "b/*.py"]), ("paths: a/**", ["a/**"]),
    ("paths: a/**, b/*.{ts,tsx}", ["a/**", "b/*.{ts,tsx}"]), ('paths: "a/**, b/**"', ["a/**", "b/**"]),
    ('paths: ["a/**", "b/**"]', ["a/**", "b/**"]), ("checked: 2026-01-10", None),
])
def test_paths_во_всех_формах(field, want):
    assert mast.rule_paths(f"---\n{field}\n---\n\nтекст\n") == want


def test_ревьюер_получает_правило_переехавшего_файла(p, tmp_path):
    """Файл ушёл из-под правила — оно и устарело: git по умолчанию назвал бы только новое имя.
    Имя правила кириллицей git без `core.quotepath=off` отдаёт кодами."""
    p.commit({"reports/pdf.py": "1\n" * 50, R + "отчёты.md": rule()}, "правила")
    p.git("worktree", "add", "-q", str(p.worktree("B-1")), "-b", "worktree-B-1")
    (p.worktree("B-1") / "export").mkdir()
    p.git("mv", "reports/pdf.py", "export/pdf.py", cwd=p.worktree("B-1"))
    p.commit({}, ready("B-1"), cwd=p.worktree("B-1"))
    r = p.mast("merge", "B-1", "--no-push")
    assert r.returncode == 0, r.stderr
    assert f'<file path="{R}отчёты.md">' in (tmp_path / "claude.log.input").read_text(encoding="utf-8")


# --- дата при вливании ---

EXAMPLE = "Пример шапки:\n\n---\nchecked: 2020-01-01\n---"
RULES = {
    R + "reports.md": rule(body=EXAMPLE),
    R + "quoted.md": rule(checked='"2026-01-10"  # сверяет mast'),
    R + "empty.md": rule("*.py", checked=""),
    R + "comment.md": rule(checked=" # день сверки"),
    # правило нового проекта: шаблон, в который человек вписал только папку
    R + "template.md": (ROOT / "plugins/ru/locales/ru/templates/rule.template.md").read_text(
        encoding="utf-8").replace("<папка>", "reports"),
    R + "no-field.md": rule(checked=None, body=EXAMPLE),
    R + "csv.md": rule("csv/**"),
    R + "always.md": f"---\nchecked: {OLD}\n---\n\n# Всегда\n",
}


def test_дата_у_задетых_правил_с_полем(p, tmp_path):
    """Дату получают ровно правила с `checked:`, чьи `paths:` задел дифф, — строкой в коммите
    закрытия; остальное в них и все прочие правила — те же байты. Вызов ревьюера — один."""
    p.commit(RULES, "правила")
    crlf = p.root / R / "crlf.md"
    crlf.write_bytes(rule().replace("\n", "\r\n").encode())
    p.commit({}, "правило с CRLF")
    before = {f.name: f.read_bytes() for f in (p.root / R).iterdir()}
    p.branch("B-1", ({"reports/pdf.py": "1\n"}, ready("B-1")))
    r = p.mast("merge", "B-1", "--no-push")
    assert r.returncode == 0, r.stderr
    new = f"checked: {TODAY}".encode()
    want = {**before, "reports.md": before["reports.md"].replace(b"checked: 2026-01-10", new),
            "quoted.md": before["quoted.md"].replace(b'checked: "2026-01-10"', new),
            "empty.md": before["empty.md"].replace(b"checked: ", new),
            "comment.md": before["comment.md"].replace(b"checked:", new),
            "template.md": before["template.md"].replace(b"checked:", new, 1),
            "crlf.md": before["crlf.md"].replace(b"checked: 2026-01-10", new)}
    assert {f.name: f.read_bytes() for f in (p.root / R).iterdir()} == want
    assert sorted(p.git("show", "--name-only", "--format=", "HEAD", "--", ".claude").splitlines()) == [
        R + n for n in ("comment.md", "crlf.md", "empty.md", "quoted.md", "reports.md", "template.md")]
    assert p.git("status", "--porcelain") == ""
    assert "Дата сверки" in r.stdout and R + "reports.md" in r.stdout and "csv.md" not in r.stdout
    assert (tmp_path / "claude.log.reviews").read_text().count("\n") == 1


def test_две_ветки_под_одним_правилом_без_конфликта(p):
    """Вторая ветка правит то же правило — и текст, и `paths:`, — а дату в main уже сменило
    первое вливание: rebase проходит сам, правка и дата на месте."""
    p.commit({R + "reports.md": rule()}, "правило")
    p.branch("B-1", ({"reports/pdf.py": "1\n"}, ready("B-1")))
    changed = rule('reports/**"\n  - "csv/**', body="- Рендер — пакетами по 100.")
    p.branch("B-2", ({"reports/csv.py": "1\n", R + "reports.md": changed}, ready("B-2")))
    assert p.mast("merge", "B-1", "--no-push").returncode == 0
    assert f"checked: {TODAY}" in p.read(R + "reports.md")
    p.git("rebase", "-q", "main", cwd=p.worktree("B-2"))
    r = p.mast("merge", "B-2", "--no-push")
    assert r.returncode == 0, r.stderr
    assert p.read(R + "reports.md") == changed.replace(OLD, str(TODAY))


def test_незакоммиченная_правка_правила_отказ_до_ревью(p, tmp_path):
    """Коммит закрытия унёс бы чужую правку основной копии. Правило без поля вливанию не мешает."""
    p.commit({R + "reports.md": rule(), R + "free.md": rule(checked=None)}, "правила")
    p.branch("B-1", ({"reports/pdf.py": "1\n"}, ready("B-1")))
    (p.root / R / "free.md").write_text("ЧЕРНОВИК\n", encoding="utf-8")
    (p.root / R / "reports.md").write_text(rule(body="ЧЕРНОВИК"), encoding="utf-8")
    before = p.state()
    r = p.mast("merge", "B-1", "--no-push")
    assert r.returncode == 1 and R + "reports.md" in r.stderr and "free.md" not in r.stderr, r.stderr
    assert p.state() == before and not (tmp_path / "claude.log.reviews").exists()
    p.git("checkout", "--", R + "reports.md")
    assert p.mast("merge", "B-1", "--no-push").returncode == 0
    assert p.read(R + "free.md") == "ЧЕРНОВИК\n"


def test_решил_человек_ставит_дату(p, tmp_path):
    """Этот дифф ревьюер уже видел вместе с правилами, а устаревшее правило — отказ, не вопрос."""
    p.commit({R + "reports.md": rule()}, "правило")
    p.branch("B-1", ({"reports/pdf.py": "1\n"}, ready("B-1")))
    verdict(tmp_path, "unsure", question="Вливать?")
    assert p.mast("merge", "B-1", "--no-push").returncode == 1
    assert OLD in p.read(R + "reports.md")
    p.commit({"ROADMAP.md": p.read("ROADMAP.md").replace("ждёт человека: ревью не уверено — Вливать?",
                                                         "решил человек: да")}, "ответ")
    p.git("rebase", "-q", "main", cwd=p.worktree("B-1"))
    r = p.mast("merge", "B-1", "--no-push")
    assert r.returncode == 0, r.stderr
    assert f"checked: {TODAY}" in p.read(R + "reports.md")


# --- сверка в `mast status` ---

def on(p, day, files, msg="правка"):
    """Коммит в основной копии датой `day`."""
    env = p.env
    p.env = {**env, "GIT_COMMITTER_DATE": f"{day}T12:00:00", "GIT_AUTHOR_DATE": f"{day}T12:00:00"}
    p.commit(files, msg)
    p.env = env


def notes(p, lang="ru"):
    r = p.mast("status", lang=lang)
    assert r.returncode == 0, r.stderr
    return [line for line in r.stdout.splitlines() if R in line]


def test_сверка_называет_отставшее_и_мёртвое(p):
    on(p, OLD, {"reports/pdf.py": "1\n", "csv/report.py": "1\n", R + "reports.md": rule(),
                R + "csv.md": rule("csv/**"), R + "xlsx.md": rule("xlsx/**", checked=None),
                R + "no-field.md": rule(checked=None)})
    on(p, "2026-01-11", {"reports/pdf.py": "2\n"})
    on(p, "2026-01-12", {"reports/новый.py": "2\n"})
    stale, dead = notes(p)
    assert R + "reports.md" in stale and OLD in stale and "`reports/новый.py`" in stale and "2026-01-12" in stale
    assert R + "xlsx.md" in dead and "`xlsx/**`" in dead
    assert [line.split("`")[1] for line in notes(p, "en")] == [R + "reports.md", R + "xlsx.md"]


@pytest.mark.parametrize("tz", ["UTC0", "UTC-12"])
def test_сверенный_проект_без_строк(p, tz):
    """Правки в день сверки, учёт диспетчера, сгенерированное, дата в чужом правиле и файлы вне
    git — не повод: их ревьюер не сверяет, а строка без повода приучит не читать сверку. Пояса
    разнесены на 12 часов: в одном из них сейчас до полудня, в другом — после."""
    p.env = {**p.env, "TZ": tz}
    on(p, OLD, {"reports/pdf.py": "1\n", ".gitattributes": "*.lock linguist-generated\n",
                ".gitignore": ".claude/worktrees/\ndata/\n", R + "reports.md": rule(), R + "all.md": rule("**"),
                R + "data.md": rule("data/raw/*.csv"), R + "always.md": "# Всегда\n"})
    p.write(p.root, {"data/raw/a.csv": "1\n"})
    on(p, OLD, {"reports/pdf.py": "2\n"})
    on(p, "2026-02-01", {"ROADMAP.md": ROADMAP + "\n", "docs/roadmap/DONE.md": DONE + "\n", "TECH_DEBT.md": "# Долг\n",
                         "deps.lock": "1\n", R + "always.md": "# Всегда и везде\n"})
    assert notes(p) == []


def test_сверка_видит_удаление_переезд_и_мердж(p):
    """Правки мимо `mast merge`: файл удалён, файл переехал, ветка со старыми коммитами влита
    позже даты — в main они попали после сверки."""
    on(p, OLD, {"a/1.py": "1\n" * 50, "a/2.py": "1\n", "b/1.py": "1\n" * 50, "b/2.py": "1\n", "c/1.py": "1\n",
                R + "a.md": rule("a/**"), R + "b.md": rule("b/**"), R + "c.md": rule("c/**", checked="2026-01-15"),
                # сверено после правки `a/` в main; мердж чужой ветки её не повторяет
                R + "a-ok.md": rule("a/**", checked="2026-01-15")})
    p.git("checkout", "-qb", "side")
    on(p, "2026-01-11", {"c/1.py": "2\n"})
    p.git("checkout", "-q", "main")
    p.git("rm", "-q", "a/1.py")
    p.git("mv", "b/1.py", "d.py")
    on(p, "2026-01-12", {})
    p.env = {**p.env, "GIT_COMMITTER_DATE": "2026-01-20T12:00:00"}
    p.git("merge", "-q", "--no-ff", "-m", "мердж", "side")
    assert [line.split("`")[1] for line in notes(p)] == [R + "a.md", R + "b.md", R + "c.md"]


def test_правка_из_восточного_пояса_назавтра_после_сверки(p):
    """`--since` без времени git дополнял текущим: вечером эта правка из сверки выпадала."""
    p.env = {**p.env, "TZ": "HST10"}
    on(p, OLD, {R + "reports.md": rule()})
    p.env = {**p.env, "GIT_COMMITTER_DATE": "2026-01-11T00:30:00+1400"}
    p.commit({"reports/pdf.py": "1\n"}, "правка")
    assert len(notes(p)) == 1


def test_дата_не_дата_сверки_не_было(p):
    on(p, OLD, {"reports/pdf.py": "1\n", R + "a.md": rule(checked=""), R + "b.md": rule(checked="вчера")})
    assert len(notes(p)) == 2


def test_после_вливания_сверка_молчит(p):
    """Дата из `mast merge` закрывает строку, с которой ветка начиналась."""
    on(p, OLD, {R + "reports.md": rule()})
    on(p, "2026-01-12", {"reports/pdf.py": "1\n"})
    assert len(notes(p)) == 1
    p.branch("B-1", ({"reports/pdf.py": "2\n"}, ready("B-1")))
    assert p.mast("merge", "B-1", "--no-push").returncode == 0
    assert notes(p) == []
