"""Живые тесты забирают за собой журналы пробных сессий.

`claude rm` оставляет журнал в `~/.claude/projects`, и Claude Desktop показывает его в списке чатов.
Свой журнал — тот, что появился за время теста и чья сессия шла в каталоге его проекта: `DIR` модуля
или `tmp_path`. Он уезжает во временный каталог pytest: упавшему тесту путь к нему — в выводе, а
старые каталоги pytest удаляет сам. Новому живому тесту хватает имени `test_*_live.py`.
"""
import json
import os
import re
import shutil
from pathlib import Path

import pytest

PROJECTS = Path(os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude") / "projects"
# Не разбором строк: журнал соседней живой сессии может быть дописан наполовину
CWD = re.compile(r'"cwd":\s*("(?:[^"\\]|\\.)*")')


def inside(journal, root):
    """Сессия журнала шла в каталоге `root` или глубже — по первой записи с `cwd`."""
    m = CWD.search(journal.read_text(encoding="utf-8", errors="replace"))
    cwd = os.path.realpath(json.loads(m.group(1))) if m else ""
    return (cwd + os.sep).startswith(os.path.realpath(root) + os.sep)


@pytest.fixture(autouse=True)
def journals(request, tmp_path_factory):
    """Заводится раньше фикстур файла, поэтому убирает после них: сессии к этому времени сняты."""
    if not request.module.__name__.endswith("_live"):
        yield
        return
    root = getattr(request.module, "DIR", None) or request.getfixturevalue("tmp_path")
    before = set(PROJECTS.glob("*/*.jsonl"))
    yield
    keep = tmp_path_factory.mktemp("journals")
    for f in sorted(set(PROJECTS.glob("*/*.jsonl")) - before):
        if not inside(f, root):
            continue
        # Рядом с журналом — каталог сессии с журналами субагентов
        for path in filter(Path.exists, (f, f.with_suffix(""))):
            shutil.move(str(path), str(keep))
        print(f"Журнал пробной сессии: {keep / f.name}")
        for d in (f.parent / "memory", f.parent):
            if d.is_dir() and not any(d.iterdir()):
                d.rmdir()
