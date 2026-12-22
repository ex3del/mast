"""Живая загрузка правила с полем `checked:` (A-31): настоящий `claude -p` читает файл под
`paths:` и файл вне их, загруженные правила — из транскрипта, а не со слов модели.

Обычный `pytest` файл пропускает: платно (два коротких вызова на `sonnet`).

  MAST_LIVE=1 python3 -m pytest tests/test_rules_live.py -v -s
"""
import json
import os
import subprocess
from pathlib import Path

import pytest

pytestmark = pytest.mark.skipif(not os.environ.get("MAST_LIVE"), reason="живой замер: MAST_LIVE=1")

RULE = '---\n{date}paths:\n  - "reports/**"\n---\n\n# Отчёты\n\n- Рендер — пакетами.\n'
FILES = {
    ".claude/rules/dated.md": RULE.format(date="checked: 2026-12-22\n"),
    ".claude/rules/plain.md": RULE.format(date=""),
    "reports/pdf.py": "BATCH = 100\n",
    "csv/report.py": "SEP = ';'\n",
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


def test_правило_с_checked_грузится_по_paths(tmp_path):
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    for rel, text in FILES.items():
        (tmp_path / rel).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / rel).write_text(text, encoding="utf-8")
    assert loaded(tmp_path, "reports/pdf.py") == {"dated.md", "plain.md"}
    assert loaded(tmp_path, "csv/report.py") == set()
