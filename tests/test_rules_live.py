"""Живая загрузка правил (A-31): поле `checked:` не мешает правилу приезжать по `paths:`, а
`mast` читает шаблоны `paths:` так же, как площадка. Настоящий `claude -p` читает файл под
`paths:` и файл вне их, загруженные правила — из транскрипта, а не со слов модели.

Обычный `pytest` файл пропускает: платно (два коротких вызова на `sonnet`).

  MAST_LIVE=1 python3 -m pytest tests/test_rules_live.py -v -s
"""
import json
import os
import subprocess
from pathlib import Path

import pytest

from test_mast_merge import mast

pytestmark = pytest.mark.skipif(not os.environ.get("MAST_LIVE"), reason="живой замер: MAST_LIVE=1")

INSIDE, OUTSIDE = "reports/deep/pdf.py", "csv/report.py"
# Имя правила → шапка; ни один шаблон не задевает OUTSIDE
RULES = {
    "dated": 'checked: 2026-12-22\npaths:\n  - "reports/**"', "plain": 'paths:\n  - "reports/**"',
    "undated": 'checked:\npaths:\n  - "reports/**"',
    "name": "paths: pdf.py", "root": "paths: /pdf.py", "folder": "paths: reports", "deep-folder": "paths: deep",
    "part": "paths: deep/*.py", "star": "paths: reports/*", "braces": "paths: reports/**/*.{py,md}",
    "comma": "paths: xlsx/**, reports/**", "flow": 'paths: ["xlsx/**", "reports/**"]', "other": "paths: xlsx/**",
}


def loaded(root, rel):
    """Правила проекта, которые площадка положила в контекст, когда сессия прочитала `rel`."""
    r = subprocess.run(["claude", "-p", "--model", "sonnet", "--setting-sources", "project", "--tools", "Read",
                        "--allowedTools", "Read", "--output-format", "json"], cwd=root, capture_output=True,
                       text=True, input=f"Прочитай {rel} инструментом Read и ответь одним словом: ок")
    assert r.returncode == 0, r.stdout + r.stderr
    sid = json.loads(r.stdout)["session_id"]
    log = next((Path.home() / ".claude" / "projects").glob(f"*/{sid}.jsonl"))
    records = [json.loads(line) for line in log.read_text(encoding="utf-8").splitlines() if line.strip()]
    found = {Path(r["attachment"]["path"]).name for r in records
             if r.get("type") == "attachment" and r["attachment"].get("type") == "nested_memory"}
    print(f"\n[{sid}] {rel}: {sorted(found)}")
    return found


def test_правила_грузятся_как_их_читает_mast(tmp_path):
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    rules = {f".claude/rules/{name}.md": f"---\n{front}\n---\n\n# {name}\n\n- Правило {name}.\n"
             for name, front in RULES.items()}
    for rel, text in {**rules, INSIDE: "BATCH = 100\n", OUTSIDE: "SEP = ';'\n"}.items():
        (tmp_path / rel).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / rel).write_text(text, encoding="utf-8")
    want = {Path(rel).name for rel, text in rules.items() if mast.touches(mast.rule_paths(text), [INSIDE])}
    assert {"dated.md", "undated.md", "plain.md"} <= want and not {"root.md", "part.md", "other.md"} & want
    assert loaded(tmp_path, INSIDE) == want
    assert loaded(tmp_path, OUTSIDE) == set()
