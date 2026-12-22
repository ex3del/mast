"""Замок основной копии (A-29): `git commit`, `stash`, `checkout`, `rebase` — отказ, пока в той же
копии работает другая сессия. Хук гоняется как на площадке: отдельный процесс, JSON на stdin;
`claude` — заглушка, отдаёт список из файла в форме живого `claude agents --json` (2.1.355)."""
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

import pytest

HOOK = Path(__file__).resolve().parent.parent / "hooks" / "roadmap_watch.py"
COMMANDS = ["git commit -m x", "git stash", "git checkout -b x", "git rebase main"]
SID = "4ee9cc09-e1bf-4e77-b454-6ab328882716"


def git(cwd, *args):
    subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", *args], cwd=cwd,
                   check=True, capture_output=True)


class Copy:
    """Основная копия с роадмапом, worktree A-1 и список живых сессий."""

    def __init__(self, tmp):
        self.tmp, self.root = tmp, tmp / "proj"
        (self.root / "sub dir").mkdir(parents=True)
        (self.root / "ROADMAP.md").write_text("# ROADMAP\n", encoding="utf-8")
        git(self.root, "init", "-q", "-b", "main")
        git(self.root, "add", ".")
        git(self.root, "commit", "-qm", "init")
        git(self.root, "worktree", "add", "-q", "-b", "worktree-A-1", ".claude/worktrees/A-1")
        self.wt = self.root / ".claude/worktrees/A-1"
        self.projects = tmp / "projects"
        (self.projects / "p").mkdir(parents=True)
        self.stub("cat \"$FAKE_AGENTS\"")
        self.path = os.pathsep.join([str(tmp / "bin"), os.environ["PATH"]])
        self.listed()

    def stub(self, body):
        (self.tmp / "bin").mkdir(exist_ok=True)
        (self.tmp / "bin" / "claude").write_text(f"#!/bin/sh\n{body}\n")
        (self.tmp / "bin" / "claude").chmod(0o755)

    def listed(self, *agents):
        (self.tmp / "agents.json").write_text(json.dumps(agents), encoding="utf-8")

    def agent(self, name="сосед", cwd=None, status="busy", sid=SID, saved=True):
        if saved:
            (self.projects / "p" / f"{sid}.jsonl").touch()
        return {"pid": 1, "cwd": str(cwd or self.root), "kind": "interactive", "startedAt": 1,
                "sessionId": sid, "name": name, "status": status}

    def refusal(self, command, cwd=None, lang="ru", tool="Bash"):
        """Причина отказа или None."""
        env = {k: v for k, v in os.environ.items() if k != "MAST_ROLE"}
        env.update(PATH=self.path, FAKE_AGENTS=str(self.tmp / "agents.json"),
                   CLAUDE_PLUGIN_DATA=str(self.tmp / "data"), CLAUDE_PROJECT_DIR=str(self.root))
        payload = {"hook_event_name": "PreToolUse", "session_id": "own", "tool_name": tool,
                   "transcript_path": str(self.projects / "p" / "own.jsonl"),
                   "tool_input": {"command": command}, "cwd": str(cwd or self.root)}
        r = subprocess.run([sys.executable, str(HOOK), lang], input=json.dumps(payload), env=env,
                           capture_output=True, text=True, encoding="utf-8")
        assert r.returncode in (0, 2) and "Traceback" not in r.stderr, r.stderr
        return r.stderr if r.returncode == 2 else None


@pytest.fixture
def copy(tmp_path):
    return Copy(tmp_path)


@pytest.mark.parametrize("command", COMMANDS)
@pytest.mark.parametrize("lang,word", [("ru", "SendMessage"), ("en", "another session")])
def test_сосед_занят_отказ_с_именем(copy, command, lang, word):
    copy.listed(copy.agent("Вклад в Ouroboros"))
    reason = copy.refusal(command, lang=lang)
    assert reason and "«Вклад в Ouroboros»" in reason and word in reason, reason
    assert f"`{' '.join(command.split()[:2])}`" in reason and "MAST_AGREED=4ee9cc09" in reason, reason


@pytest.mark.parametrize("command", COMMANDS)
def test_после_договорённости_проходит(copy, command):
    copy.listed(copy.agent())
    assert copy.refusal(f"MAST_AGREED=4ee9cc09 {command}") is None


@pytest.mark.parametrize("command", ["git commit -m 'MAST_AGREED=4ee9cc09'",
                                     "git commit -F - <<'EOF'\nMAST_AGREED=4ee9cc09\nEOF",
                                     "MAST_AGREED=539af5d8 git commit -m x", "MAST_AGREED= git commit -m x"])
def test_отметка_не_о_том_или_в_тексте_коммита_отказ(copy, command):
    copy.listed(copy.agent())
    assert copy.refusal(command)


def test_отметка_одна_на_всю_команду(copy):
    copy.listed(copy.agent())
    assert copy.refusal("git add . && MAST_AGREED=4ee9cc09 git stash && git rebase main") is None
    assert copy.refusal('$env:MAST_AGREED = "4ee9cc09"; git commit -m x', tool="PowerShell") is None


def test_два_соседа_отметка_нужна_от_обоих(copy):
    copy.listed(copy.agent("раз"), copy.agent("два", sid="539af5d8-4c1e"))
    reason = copy.refusal("git stash")
    assert "«раз», «два»" in reason and "MAST_AGREED=4ee9cc09,539af5d8" in reason, reason
    reason = copy.refusal("MAST_AGREED=4ee9cc09 git stash")
    assert "«два»" in reason and "«раз»" not in reason, reason
    assert "MAST_AGREED=4ee9cc09,539af5d8" in reason, reason  # прежняя отметка не теряется
    assert copy.refusal("MAST_AGREED=4ee9cc09,539af5d8 git stash") is None


def test_сосед_в_подкаталоге_той_же_копии_отказ(copy):
    copy.listed(copy.agent(cwd=copy.root / "sub dir"))
    assert copy.refusal("git stash")


@pytest.mark.parametrize("command", COMMANDS)
def test_не_мешают(copy, command):
    """Своя сессия, простаивающая и ждущая человека, без процесса (её папка — корень проекта, A-32),
    в worktree, в другом проекте и в каталоге над копией, ревьюер `mast merge` без транскрипта."""
    stopped = {"id": "d68d574a", "cwd": str(copy.root), "kind": "background", "startedAt": 1,
               "sessionId": "d68d574a-046a", "name": "J-9", "state": "blocked"}
    copy.listed(copy.agent(sid="own"), copy.agent(status="idle"), copy.agent(status="waiting"), stopped,
                copy.agent(cwd=copy.wt), copy.agent(cwd=copy.tmp), copy.agent(cwd=copy.tmp / "projects"),
                copy.agent("proj-b6", sid="8546c0c4-7b3e", saved=False))
    assert copy.refusal(command) is None


def test_из_worktree_сосед_в_основной_копии_не_мешает(copy):
    copy.listed(copy.agent())
    assert copy.refusal("git rebase main", cwd=copy.wt) is None


@pytest.mark.parametrize("command", ["cd .claude/worktrees/A-1 && git rebase main",
                                     "git -C .claude/worktrees/A-1 stash",
                                     "cd '{wt}'\ngit commit -m x"])
def test_команда_для_worktree_из_основной_копии_проходит(copy, command):
    copy.listed(copy.agent())
    assert copy.refusal(command.format(wt=copy.wt)) is None


@pytest.mark.parametrize("command", ["cd '{root}/sub dir' && git commit -m x", "git -C '{root}' -c a=b stash",
                                     "cd ../../.. && git --no-pager rebase main"])
def test_команда_для_основной_копии_из_worktree_отказ(copy, command):
    copy.listed(copy.agent())
    assert copy.refusal(command.format(root=copy.root), cwd=copy.wt)


@pytest.mark.parametrize("command", ["git stash list", "git stash show -p", "git status", "git log --grep commit",
                                     "echo 'git commit'", "git commit-graph write", "git pull --rebase"])
def test_прочие_git_команды_проходят(copy, command):
    copy.listed(copy.agent())
    assert copy.refusal(command) is None


def test_проект_без_роадмапа_не_наш(copy):
    copy.listed(copy.agent())
    (copy.root / "ROADMAP.md").unlink()
    assert copy.refusal("git stash") is None


def test_нет_claude_в_path(copy):
    copy.listed(copy.agent())
    copy.path = str(Path(shutil.which("git")).parent)
    assert not shutil.which("claude", path=copy.path)
    for command in COMMANDS:
        assert copy.refusal(command) is None


@pytest.mark.parametrize("body", ["echo 'error: unknown option --json' >&2; exit 1", "echo мусор", "echo '[]'"])
def test_claude_не_отдал_список(copy, body):
    copy.stub(body)
    assert copy.refusal("git stash") is None


def test_зависший_claude_не_держит_команду(copy):
    copy.stub("exec sleep 30")
    t = time.monotonic()
    assert copy.refusal("git stash") is None and time.monotonic() - t < 10
