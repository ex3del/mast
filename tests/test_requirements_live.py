"""Живая проверка раздела «Требования» (A-35) на установленном плагине: сессия пункта, запущенная
`mast start`, сама пишет его в `STATUS.md` — с командой у каждого требования, — и `mast merge` того же
плагина ветку вливает.

Обычный `pytest` файл пропускает: платно (фоновая сессия `sonnet` и одно ревью, до 20 минут).

  MAST_LIVE=1 MAST_BIN=<bin/mast установленного плагина> python3 -m pytest tests/test_requirements_live.py -v -s

`MAST_BIN` и каталог проекта — как в `test_hold_live.py`. О разделе в задании ни слова: его даёт скилл
пункта. Исход — из файла в ветке, а не из пересказа модели.
"""
import re
import shutil
import subprocess
import sys
import time

import pytest

from test_hold_live import DIR, ENV, MAST, ROOT, own, pytestmark, sh  # noqa: F401 — pytestmark пропускает без MAST_LIVE

LIMIT = 1200
ROADMAP = """# Роадмап

## X. Проба

- **X-1** Сводка по заказам — запланирован · —
  `python3 report.py orders.csv` печатает три блока: сумму по дням, номера повторных заказов и строки, которые не
  разобрались. Нужен план из трёх задач, по одной на блок; работа переживёт перезапуск сессии.
  Мои пути: report.py, test_report.py
  Готово когда: на `orders.csv` из 6 строк — 2 дня с суммами 30 и 25, 1 повтор, 2 неразобранные строки; тестов ≥ 3, все зелёные.
"""
ORDERS = "id,day,sum\n1,2026-12-01,10\n2,2026-12-01,20\n3,2026-12-02,25\n3,2026-12-02,25\n4,2026-12-02,много\n5\n"
TAIL = ("Диспетчера у этого проекта нет, человек на вопросы не ответит: план не согласовывай, веди пункт до конца сам, "
        "«готов» — текстом у себя.")


@pytest.fixture
def project():
    assert not (DIR / ".git").exists(), f"{DIR} уже репозиторий — проба берёт чистый каталог"
    files = {"ROADMAP.md": ROADMAP, "docs/roadmap/DONE.md": "# Закрытые пункты\n", "orders.csv": ORDERS,
             ".gitignore": ".claude/\n__pycache__/\n.pytest_cache/\n", ".claude/rules/dispatch.md": "# Модели\n"}
    for rel, text in files.items():
        (DIR / rel).parent.mkdir(parents=True, exist_ok=True)
        (DIR / rel).write_text(text, encoding="utf-8")
    for args in (["init", "-q", "-b", "main"], ["config", "user.name", "t"], ["config", "user.email", "t@t"],
                 ["add", "."], ["commit", "-qm", "init"]):
        sh("git", *args)
    yield
    for a in own().values():
        r = subprocess.run(["claude", "rm", a["id"]], capture_output=True, text=True)
        token = re.search(r"--discard-unpushed (\S+)", r.stdout + r.stderr)
        if r.returncode and token:
            sh("claude", "rm", a["id"], "--discard-unpushed", token.group(1), check=False)
    for rel in (".git", "docs", ".claude/rules", ".claude/worktrees"):
        shutil.rmtree(DIR / rel, ignore_errors=True)
    for f in DIR.glob("*"):
        if f.is_file():
            f.unlink()


def status_file():
    """`STATUS.md` с вершины ветки пункта; ещё нет — пусто."""
    for rel in ("done/X-1", "X-1"):
        r = subprocess.run(["git", "show", f"worktree-X-1:docs/roadmap/{rel}/STATUS.md"], cwd=DIR, capture_output=True,
                           text=True)
        if r.returncode == 0:
            return r.stdout
    return ""


def test_сессия_пишет_требования_с_командами(project):
    print(sh(MAST, "start", "X-1", "--model", "sonnet", "--no-push", TAIL))
    deadline = time.time() + LIMIT
    while time.time() < deadline:
        time.sleep(10)
        ready = "\nТезис:" in sh("git", "log", "-1", "--format=%B", "worktree-X-1", check=False)
        if ready and all(a.get("status") != "busy" for a in own().values()):
            break
    text = status_file()
    print(text)
    assert re.search(r"^#+ Требования", text, re.M), "раздела «Требования» нет"
    sys.path.insert(0, str(ROOT / "hooks"))
    import mast_plan
    reqs, tasks = mast_plan.parse(text)
    print(f"требований: {len(reqs)}; открытых задач: {len(tasks)}")
    assert len(reqs) >= 3 and all(r.cmd for r in reqs), reqs
    r = subprocess.run([MAST, "merge", "X-1", "--no-push"], cwd=DIR, env=ENV, capture_output=True, text=True)
    print(r.stdout, r.stderr)
    assert r.returncode == 0 and f"требования: {len(reqs)}" in r.stdout
