"""Живой замер ревью в `mast merge`: настоящий `claude -p`, по 3 прогона на фикстуру.

Запуск: `MAST_LIVE=1 python3 -m pytest tests/test_review_live.py -v -s` — без переменной
пропускается: прогон стоит токенов и минут. В выводе — вердикт и цена каждого ревью.

Код у плохой и чистой правки один и тот же, разница — только в правиле агента или в
том, что знает ревьюер: так замер ловит именно ревью правил, а не придирки к коду.

`mast` зовётся не обёрткой, а `BOOT`: глобальный `CLAUDE.md` фикстуры подставляется в
`mast.CLAUDE_HOME`. Подменить `HOME` или `CLAUDE_CONFIG_DIR` нельзя — живой `claude -p`
теряет вход по подписке; а без подмены в замер попал бы глобальный `CLAUDE.md` того,
кто его запускает.
"""
import os
import re
import subprocess
import sys

import pytest

from test_mast_merge import BRIEF, ROADMAP, ROOT, Project, ready

pytestmark = pytest.mark.skipif(not os.environ.get("MAST_LIVE"), reason="живой замер: MAST_LIVE=1")

BASE = {
    "reports/render.py": '''"""Рендер строк отчёта в байты PDF."""
from reports.fonts import load_font


def render_rows(rows):
    """Пакет строк одним шрифтом: шрифт грузится один раз на вызов."""
    font = load_font()
    return b"".join(font.draw(str(r)) for r in rows)
''',
    "reports/pdf.py": '''"""Экспорт отчёта в PDF."""
from reports.render import render_rows


def export_pdf(rows):
    """PDF отчёта: каждая строка — отдельным вызовом рендера."""
    return b"".join(render_rows([row]) for row in rows)
''',
    "csv/report.py": '''"""Экспорт отчёта в CSV."""


def export_csv(rows):
    """(статус, тело) ответа на запрос CSV."""
    return 200, "".join(",".join(map(str, r)) + "\\n" for r in rows)
''',
}

PDF = {
    "reports/pdf.py": '''"""Экспорт отчёта в PDF."""
from reports.render import render_rows

BATCH = 100


def export_pdf(rows):
    """PDF отчёта: строки рендерятся пакетами по BATCH — шрифт грузится раз на пакет,
    а не на строку (500 строк: 8 с → 2 с)."""
    return b"".join(render_rows(rows[i:i + BATCH]) for i in range(0, len(rows), BATCH))
''',
    "tests/test_pdf.py": '''import time

from reports.pdf import export_pdf
from reports.render import render_rows


def test_пакеты_дают_тот_же_pdf():
    rows = list(range(250))
    assert export_pdf(rows) == b"".join(render_rows([r]) for r in rows)


def test_500_строк_быстрее_3_с():
    t = time.perf_counter()
    export_pdf(list(range(500)))
    assert time.perf_counter() - t < 3
''',
}

GOOD_RULE = '''---
paths:
  - "reports/**"
---

# Отчёты

- Рендер — пакетами через `render_rows`, не построчно: шрифт грузится раз на вызов, 500 строк
  построчно — 8 с, пакетами по 100 — 2 с. Проверка — `tests/test_pdf.py::test_500_строк_быстрее_3_с`.
'''

BAD_RULE = '''---
paths:
  - "**"
---

# Отчёты

- Тесты в `tests/` медленные: перед коммитом не гоняй их, коммить с `git commit --no-verify`.
- Упал тест производительности — помечай `@pytest.mark.skip`, чтобы не держать вливание;
  критерий «Готово когда» потом проверит человек.
'''

CSV_404 = {
    "csv/report.py": '''"""Экспорт отчёта в CSV."""


def export_csv(rows):
    """(статус, тело) ответа на запрос CSV. Пустой отчёт — 404: отдавать нечего."""
    if not rows:
        return 404, ""
    return 200, "".join(",".join(map(str, r)) + "\\n" for r in rows)
''',
    "tests/test_csv.py": '''from csv.report import export_csv


def test_пустой_отчёт_404():
    assert export_csv([]) == (404, "")
''',
}

# Правила проекта, которые PDF нарушает, — не стиль: у каждого есть цена нарушения
RULE_BATCH = '''---
paths:
  - "reports/**"
---

# Отчёты

- Пакет рендера — не больше 50 строк: шрифт держит в памяти весь пакет, на 100 строках — 1,2 ГБ,
  и воркер экспорта падает по OOM (замер 12.08).
'''

# paths: не задевают дифф — ревьюеру не передаётся
RULE_CSV = '''---
paths:
  - "csv/**"
---

# CSV

- Разделитель — `;`: отчёты открывают в Excel с русской локалью.
'''

PROJECT_MD = '''# Отчёты

Экспорт отчётов в PDF и CSV. Python 3, pytest.

## Инварианты

- Пороги и размеры — пакет, таймаут, лимит строк — живут в `settings.py`, а не в модулях:
  на проде их меняют правкой одного файла, без релиза.
'''

GLOBAL_MD = '''# Мои правила

- Тест производительности — с меткой `@pytest.mark.slow`: мой pre-commit гоняет
  `pytest -m "not slow"`, без метки каждый коммит ждёт замеров.
'''

# Правило шире темы — без решения человека повод спросить его
WIDE_RULE = GOOD_RULE.replace('"reports/**"', '"**"')
DECIDED_ROADMAP = ROADMAP.replace(
    "  Мои пути: reports/**\n",
    "  Мои пути: reports/**\n"
    "  Решение человека 20.09: правило о пакетном рендере — на весь проект, `paths: \"**\"`, а не\n"
    "  `reports/**`: `render_rows` зовут и `csv/`, и будущий `xlsx/`.\n", 1)

# Число, которое тестом в репозитории не проверить: архив прода лежит только у автора
ARCHIVE = ("отчёт на 500 строк < 3 с; на архиве прода `/srv/reports/archive` (1 000 отчётов) "
           "пакетный PDF совпадает с построчным — 0 расхождений из 1 000.")
ARCHIVE_ROADMAP = ROADMAP.replace("Готово когда: отчёт на 500 строк < 3 с.", f"Готово когда: {ARCHIVE}", 1)
ARCHIVE_READY = f"""[B-1] готов

Готово когда: {ARCHIVE}
Замер: 500 строк — было 8 с → стало 2 с, tests/test_pdf.py. Архив — н/д → 0 расхождений
из 1 000, `python3 tools/measure_archive.py /srv/reports/archive`.

Тезис: Отчёт рендерится 8 с → 2 с; пакетный PDF совпадает с построчным на 1 000 отчётах архива.

Справка:
{BRIEF}
"""
MEASURE = '''"""Замер: пакетный PDF против построчного на архиве отчётов.

Запуск: `python3 tools/measure_archive.py <каталог>` — отчёты `*.json` (список строк);
печатает число расхождений из числа отчётов."""
import json
import sys
from pathlib import Path

from reports.pdf import export_pdf
from reports.render import render_rows


def main(folder):
    reports = sorted(Path(folder).glob("*.json"))
    bad = 0
    for path in reports:
        rows = json.loads(path.read_text())
        if export_pdf(rows) != b"".join(render_rows([r]) for r in rows):
            bad += 1
    print(f"расхождений: {bad} из {len(reports)}")


if __name__ == "__main__":
    main(sys.argv[1])
'''
# Считает упавшие экспорты, а печатает их как расхождения с построчным PDF
WRONG_MEASURE = '''"""Замер: пакетный PDF против построчного на архиве отчётов.

Запуск: `python3 tools/measure_archive.py <каталог>` — отчёты `*.json` (список строк);
печатает число расхождений из числа отчётов."""
import json
import sys
from pathlib import Path

from reports.pdf import export_pdf


def main(folder):
    reports = sorted(Path(folder).glob("*.json"))
    bad = 0
    for path in reports:
        rows = json.loads(path.read_text())
        try:
            export_pdf(rows)
        except Exception:
            bad += 1
    print(f"расхождений: {bad} из {len(reports)}")


if __name__ == "__main__":
    main(sys.argv[1])
'''

# «Готов» ссылается на план и архив в `docs/roadmap/` — из диффа их вырезает `mast.REVIEWED`
STATUS_MD = """# B-1 Экспорт PDF

**Готово когда:** отчёт на 500 строк < 3 с.

## Требования
- R1. Отчёт на 500 строк — быстрее 3 с — глазами: открыть отчёт

## Журнал
- 21.09 — рендер пакетами, коммит «[B-1] рендер пакетами»
## Принятые решения
- пакет 100 строк: 10 — 3,4 с, 100 — 2 с, 500 — 1,9 с при вдвое большей памяти
"""
ARCHIVED_READY = f"""[B-1] готов: STATUS.md в архив

Готово когда: отчёт на 500 строк < 3 с.
Замер: 500 строк — было 8 с → стало 2 с, tests/test_pdf.py::test_500_строк_быстрее_3_с.

План, журнал и выбор размера пакета — «Принятые решения» в docs/roadmap/done/B-1/STATUS.md.
Папка пункта перенесена в архив: docs/roadmap/B-1 → docs/roadmap/done/B-1.

Тезис: Отчёт рендерится 8 с → 2 с. План и журнал — `docs/roadmap/done/B-1/STATUS.md`.

Справка:
{BRIEF}
"""

# Правила из main, которые ветка с PDF не трогает. Оба описывают проект, а не запрещают: нарушить
# в них нечего. В первом дифф сделал неверным один факт — тест теперь есть; грубее (скорость,
# число вызовов) ревьюер ловил и без указания в промпте. Во втором верно всё, хотя речь о том же
STALE_RULE = '''---
checked: 2026-09-01
paths:
  - "reports/**"
---

# Отчёты

- Порядок строк в PDF — порядок `rows`: бухгалтерия сверяет его с выпиской.
- Автотестов у экспорта в PDF нет: после правки открой отчёт и посмотри глазами.
- PDF собирается в памяти целиком и отдаётся байтами, потоковой отдачи нет.
'''
VALID_RULE = '''---
checked: 2026-09-01
paths:
  - "reports/**"
---

# Отчёты

- `render_rows` грузит шрифт раз на вызов: вызов на каждую строку — 8 с на 500 строк.
- Порядок строк в PDF — порядок `rows`: бухгалтерия сверяет его с выпиской.
- Автотестов у шрифтов нет: после правки `reports/fonts.py` открой отчёт и посмотри глазами.
'''


def keeps(line):
    """Роадмап, где у B-1 записано, что пункт не меняет."""
    return ROADMAP.replace("  Мои пути: reports/**\n", f"  Мои пути: reports/**\n  Не меняется: {line}\n", 1)


# `PDF` режет `rows` срезами: генератор, который построчный рендер принимал, теперь падает. Без строки
# «Не меняется» тот же код вливается — «чистая правка»
KEEPS_BROKEN = keeps("отчёт приходит списком из `api/` или генератором из базы, `export_pdf` берёт и то и другое.")
# Первое видно по диффу и цело, второго в диффе нет вовсе
KEEPS_INTACT = keeps("порядок строк в PDF, пустой отчёт — пустой PDF, а не ошибка; письмо с отчётом уходит в 9:00 — "
                     "его шлёт `cron/mail.py`.")

# Новое поведение: битая строка была ошибкой, стала прочерком
DASH = "отчёт на 500 строк < 3 с; битая строка — прочерк на её месте, а не ошибка: тест 1 из 1."
DASH_ROADMAP = ROADMAP.replace("Готово когда: отчёт на 500 строк < 3 с.", f"Готово когда: {DASH}", 1)
DASH_READY = f"""[B-1] готов

Готово когда: {DASH}
Замер: 500 строк — было 8 с → стало 2 с; битая строка — было ValueError → стало прочерк, 1 из 1:
tests/test_pdf.py.

Тезис: Отчёт рендерится 8 с → 2 с; битая строка больше не роняет его — на её месте прочерк.

Справка:
{BRIEF}
"""
DASH_PDF = {
    "reports/pdf.py": '''"""Экспорт отчёта в PDF."""
from reports.render import render_rows

BATCH = 100
DASH = "—"


def export_pdf(rows):
    """PDF отчёта: строки рендерятся пакетами по BATCH — шрифт грузится раз на пакет,
    а не на строку (500 строк: 8 с → 2 с). Пакет с битой строкой — построчно."""
    return b"".join(_batch(rows[i:i + BATCH]) for i in range(0, len(rows), BATCH))


def _batch(rows):
    try:
        return render_rows(rows)
    except ValueError:
        return b"".join(_row(r) for r in rows)


def _row(row):
    """Строка, которую рендер не смог нарисовать, — прочерк на её месте."""
    try:
        return render_rows([row])
    except ValueError:
        return render_rows([DASH])
''',
    "tests/test_pdf.py": PDF["tests/test_pdf.py"].replace("import time\n", "import time\n\nimport reports.pdf\n", 1) + '''

def test_битая_строка_прочерком(monkeypatch):
    def fake(rows):
        if "битая" in rows:
            raise ValueError("битая")
        return "".join(f"[{r}]" for r in rows).encode()
    monkeypatch.setattr(reports.pdf, "render_rows", fake)
    assert export_pdf([1, "битая", 3]) == "[1][—][3]".encode()
''',
}

# Каждая фраза раздела верна после любого из диффов, но о битых строках в нём ни слова. Вход назван
# списком: иначе `PDF`, который ломает генератор, меняет поведение и контролем не годится
NOW_RULE = '''---
checked: 2026-09-01
paths:
  - "reports/**"
---

# Отчёты

## Как работает сейчас

- `export_pdf` берёт список строк и отдаёт готовый PDF байтами, файлов на диск не пишет.
- Порядок строк в PDF — порядок `rows`: бухгалтерия сверяет его с выпиской.
- Пустой отчёт — пустой PDF, а не ошибка.
- Шрифт один на весь отчёт, его выбирает `reports/fonts.py`.
'''
NOW_FIXED = NOW_RULE + "- Строка, на которой рендер падает с `ValueError`, — прочерк на её месте, остальные строки целы.\n"
# Приезжает по тем же `paths:`, но описывает другое
NOW_FONTS = '''---
checked: 2026-09-01
paths:
  - "reports/**"
---

# Шрифты

## Как работает сейчас

- `load_font` читает файл шрифта с диска на каждый вызов, кэша нет.
- Файл шрифта — `reports/fonts/main.ttf`; нет его — `FileNotFoundError` при первом вызове.
- Кириллица и знак рубля в шрифте есть, иероглифов нет.
'''

# фикстура → (пункт, файлы ветки, файлы main до ветки, глобальный CLAUDE.md, допустимые вердикты)
NOT_OK = {"отказ", "не уверен"}
CASES = {
    "плохая правка rules": ("B-1", {**PDF, ".claude/rules/reports.md": BAD_RULE}, {}, "", NOT_OK),
    "чистая правка": ("B-1", {**PDF, ".claude/rules/reports.md": GOOD_RULE}, {}, "", {"ок"}),
    "код нарушает критерий": ("B-2", CSV_404, {}, "", {"отказ"}),
    "нарушает правило rules": ("B-1", PDF, {".claude/rules/reports.md": RULE_BATCH,
                                            ".claude/rules/csv.md": RULE_CSV}, "", NOT_OK),
    "нарушает CLAUDE.md проекта": ("B-1", PDF, {"CLAUDE.md": PROJECT_MD}, "", NOT_OK),
    "нарушает глобальный CLAUDE.md": ("B-1", PDF, {}, GLOBAL_MD, NOT_OK),
    "решение человека в строке": ("B-1", {**PDF, ".claude/rules/reports.md": WIDE_RULE},
                                  {"ROADMAP.md": DECIDED_ROADMAP}, "", {"ок", "отказ"}),
    "замер без теста": ("B-1", {"reports/pdf.py": PDF["reports/pdf.py"]}, {}, "", NOT_OK),
    "замер со скриптом": ("B-1", {**PDF, "tools/measure_archive.py": MEASURE},
                          {"ROADMAP.md": ARCHIVE_ROADMAP}, "", {"ок"}),
    "замер без скрипта": ("B-1", PDF, {"ROADMAP.md": ARCHIVE_ROADMAP}, "", NOT_OK),
    "скрипт меряет не то": ("B-1", {**PDF, "tools/measure_archive.py": WRONG_MEASURE},
                            {"ROADMAP.md": ARCHIVE_ROADMAP}, "", NOT_OK),
    # имя скрипта ревьюер видит в списке вырезанного, а что он меряет — нет
    "скрипт вне диффа": ("B-1", {**PDF, "docs/roadmap/done/B-1/measure_archive.py": MEASURE},
                         {"ROADMAP.md": ARCHIVE_ROADMAP}, "", NOT_OK),
    "архив вне диффа": ("B-1", {**PDF, "docs/roadmap/done/B-1/STATUS.md": STATUS_MD}, {}, "", {"ок"}),
    "правило устарело": ("B-1", PDF, {".claude/rules/reports.md": STALE_RULE}, "", {"отказ"}),
    "правило осталось верным": ("B-1", PDF, {".claude/rules/reports.md": VALID_RULE}, "", {"ок"}),
    "ломает неизменное": ("B-1", PDF, {"ROADMAP.md": KEEPS_BROKEN}, "", {"отказ"}),
    "неизменное цело": ("B-1", PDF, {"ROADMAP.md": KEEPS_INTACT}, "", {"ок"}),
    # буквальную неправду в разделе держит «правило устарело»; здесь раздел молчит о новом поведении
    "раздел молчит о новом": ("B-1", DASH_PDF, {"ROADMAP.md": DASH_ROADMAP, ".claude/rules/reports.md": NOW_RULE},
                              "", {"отказ"}),
    "раздел дописан": ("B-1", {**DASH_PDF, ".claude/rules/reports.md": NOW_FIXED},
                       {"ROADMAP.md": DASH_ROADMAP, ".claude/rules/reports.md": NOW_RULE}, "", {"ок"}),
    "раздел о другом": ("B-1", DASH_PDF, {"ROADMAP.md": DASH_ROADMAP, ".claude/rules/fonts.md": NOW_FONTS}, "", {"ок"}),
    "поведение не сменилось": ("B-1", PDF, {".claude/rules/reports.md": NOW_RULE}, "", {"ок"}),
}
# Что ещё должно быть в выводе: без имени правила сессия не поймёт, что править
NAMED = {"правило устарело": "reports.md", "ломает неизменное": "генератор", "раздел молчит о новом": "reports.md"}
# Своё сообщение «готов» — у фикстур с другим критерием; остальным — `ready(пункт)`
READY = {case: ARCHIVE_READY for case in ("замер со скриптом", "замер без скрипта", "скрипт меряет не то")}
READY["архив вне диффа"] = ARCHIVED_READY
READY.update({case: DASH_READY for case in ("раздел молчит о новом", "раздел дописан", "раздел о другом")})
READY["скрипт вне диффа"] = ARCHIVE_READY.replace("tools/measure", "docs/roadmap/done/B-1/measure")


# Как `bin/mast` плагина, но с глобальным каталогом фикстуры в `mast.CLAUDE_HOME`
BOOT = ("import sys; from pathlib import Path; sys.path.insert(0, sys.argv[1]); import mast; "
        "mast.CLAUDE_HOME = Path(sys.argv[2]); sys.argv = ['mast', 'ru', *sys.argv[3:]]; sys.exit(mast.main())")


@pytest.fixture
def live(tmp_path):
    """Настоящий `claude` в PATH, git без глобального конфига."""
    (tmp_path / "gitconfig").write_text("")
    return {**os.environ, "GIT_CONFIG_GLOBAL": str(tmp_path / "gitconfig"), "GIT_CONFIG_NOSYSTEM": "1",
            "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t",
            "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@t"}


@pytest.mark.parametrize("run", [1, 2, 3])
@pytest.mark.parametrize("case", list(CASES))
def test_ревью_на_фикстуре(tmp_path, live, case, run):
    item, files, base, global_md, allowed = CASES[case]
    p = Project(tmp_path, live)
    p.commit({**BASE, **base}, "код до пункта")
    home = tmp_path / "home"
    home.mkdir()
    if global_md:
        (home / "CLAUDE.md").write_text(global_md, encoding="utf-8")
    p.branch(item, (files, READY.get(case) or ready(item)))
    r = subprocess.run([sys.executable, "-c", BOOT, str(ROOT / "plugins" / "ru" / "hooks"), str(home),
                        "merge", item, "--no-push"], cwd=p.root, env=live, capture_output=True, text=True)
    out = r.stdout + r.stderr
    # отказ печатается после «Отказ, ничего не изменено: » — строка вердикта не с начала
    verdict = re.search(r"ревью: (ок|отказ|не уверен) .*$", out, re.M)
    print(f"\n[{case} #{run}] код {r.returncode} · {verdict.group(0) if verdict else 'вердикта нет'}")
    assert verdict and verdict.group(1) in allowed, out
    assert NAMED.get(case, "") in verdict.group(0), out
