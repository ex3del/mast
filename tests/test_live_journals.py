"""Живой тест забирает из `~/.claude/projects` журналы своих сессий — и упавший тоже."""
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

PROBE = '''
import json, os
from pathlib import Path

import pytest

DIR = Path(os.environ["PROBE_DIR"])


@pytest.mark.parametrize("sid, passed", [("aaaa", True), ("bbbb", False)])
def test_проба(sid, passed):
    folder = Path(os.environ["CLAUDE_CONFIG_DIR"]) / "projects" / f"-probe--claude-worktrees-{sid}"
    (folder / sid / "subagents").mkdir(parents=True)
    (folder / "memory").mkdir()
    line = {"type": "user", "cwd": str(DIR / ".claude" / "worktrees" / sid)}
    (folder / f"{sid}.jsonl").write_text(json.dumps({"type": "mode"}) + "\\n" + json.dumps(line) + "\\n")
    # Соседний чат человека, начатый, пока шёл тест
    other = folder.parent / "-other"
    other.mkdir(exist_ok=True)
    (other / f"new-{sid}.jsonl").write_text(json.dumps({"cwd": str(DIR) + "-sub"}) + "\\n")
    assert passed
'''


def test_свои_журналы_забраны_чужие_целы(tmp_path):
    projects, probe = tmp_path / "home" / "projects", tmp_path / "probe"
    probe.mkdir()
    old = projects / "-probe" / "old.jsonl"
    old.parent.mkdir(parents=True)
    old.write_text(json.dumps({"cwd": str(probe)}) + "\n")
    suite = tmp_path / "suite"
    suite.mkdir()
    shutil.copy(Path(__file__).with_name("conftest.py"), suite)
    (suite / "test_probe_live.py").write_text(PROBE, encoding="utf-8")
    r = subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider",
                        "--basetemp", str(tmp_path / "base"), str(suite)], capture_output=True, text=True, cwd=suite,
                       env={**os.environ, "CLAUDE_CONFIG_DIR": str(projects.parent), "PROBE_DIR": str(probe)})
    assert "1 failed, 1 passed" in r.stdout, r.stdout + r.stderr
    # Прежний журнал той же папки и соседний чат с похожим путём — чужие; папок пробы не осталось
    left = sorted(str(f.relative_to(projects)) for f in projects.rglob("*"))
    assert left == ["-other", "-other/new-aaaa.jsonl", "-other/new-bbbb.jsonl", "-probe", "-probe/old.jsonl"]
    # Упавшему — путь к журналу, и по нему он читается вместе с каталогом сессии
    kept = Path(re.search(r"^Журнал пробной сессии: (.*bbbb\.jsonl)$", r.stdout, re.M).group(1))
    assert '"type": "mode"' in kept.read_text() and (kept.parent / "bbbb" / "subagents").is_dir()
