"""`mast merge X-N` на git-фикстуре: вливание ровно названной ветки одной командой.

Команда запускается через обёртку `plugins/<язык>/bin/mast` — так же, как её зовёт
диспетчер из Bash. Вместо живого `claude` в PATH лежит заглушка: она отдаёт список
сессий из файла и пишет в журнал каждый вызов `claude rm`.
"""
import datetime
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "hooks"))
import mast  # noqa: E402

BIN = {lang: ROOT / "plugins" / lang / "bin" / "mast" for lang in ("ru", "en")}

CRIT = {"B-1": "отчёт на 500 строк < 3 с.", "B-2": "пустой отчёт — 200 за < 50 мс."}
ROADMAP = f"""# Роадмап

## B. Отчёты

- **B-1** Экспорт PDF — 🔨 в работе · `worktree-B-1` · сессия `B-1` · с 20.09
  Мои пути: reports/**
  Готово когда: {CRIT["B-1"]}

- **B-2** Экспорт CSV — 🔨 в работе · `worktree-B-2` · сессия `B-2` · с 21.09
  Мои пути: csv/**
  Готово когда: {CRIT["B-2"]}

- **B-3** Экспорт XLSX — запланирован · —
  Зависит от: B-1
  Мои пути: xlsx/**
  Готово когда: 10 листов < 1 с.
"""
DONE = """# Закрытые пункты

## B. Отчёты

- **B-0** Первый отчёт — 01.09 · `1111111..2222222`
  Отчётов 0 → 1.
"""
DEBT = "# Технический долг\n\n- **Старый долг.** Грозит ничем. **Чиним** никогда.\n"


REVIEW = {"type": "result", "is_error": False, "usage": {
    "input_tokens": 10, "cache_creation_input_tokens": 1000, "cache_read_input_tokens": 0, "output_tokens": 200}}


def verdict(tmp_path, v="ok", reasons=("дифф выполняет критерий",), question=""):
    """Ответ заглушки на `claude -p` — так же, как живой `--output-format json --json-schema`."""
    (tmp_path / "review.json").write_text(json.dumps(
        {**REVIEW, "structured_output": {"verdict": v, "reasons": list(reasons), "question": question}},
        ensure_ascii=False), encoding="utf-8")


BRIEF = ("- сделано: экспорт отчёта в PDF.\n- для пользователя: отчёт на 500 строк за 2 с вместо 8.\n"
         "- проверить глазами: открыть отчёт на 500 строк.")


def ready(item, thesis="Отчёт рендерится 8 с → 2 с.", debt=None, brief=BRIEF):
    """Последний коммит готовой ветки — в той форме, что велит скилл сессии пункта."""
    msg = f"[{item}] готов\n\nГотово когда: {CRIT[item]}\nЗамер: было 8 с → стало 2 с.\n\nТезис: {thesis}\n"
    msg += f"\nСправка:\n{brief}\n" if brief is not None else ""
    return msg + (f"\nTECH_DEBT.md:\n{debt}\n" if debt else "")


# Раздел, без которого ветку со `STATUS.md` не вольют (A-35, test_mast_requirements.py)
REQS = "\n## Требования\n\n- R1. Отчёт читается — глазами: открыть отчёт\n"
SID = "abcd1234-0000-4000-8000-000000000001"


def session(p, tmp_path, item="B-1", age=0):
    """Живая сессия пункта в его worktree, как её отдаёт `claude agents --json --all`,
    и её транскрипт: последнее сообщение — age минут назад. Возвращает путь транскрипта."""
    (tmp_path / "agents.json").write_text(json.dumps([
        {"pid": 1, "id": "abcd1234", "cwd": str(p.worktree(item)), "kind": "background",
         "sessionId": SID, "name": item, "status": "idle", "state": "done"}]))
    t = tmp_path / "claude-home" / "projects" / "-p-wt" / f"{SID}.jsonl"
    t.parent.mkdir(parents=True, exist_ok=True)
    t.write_text("{}\n")
    when = time.time() - age * 60
    os.utime(t, (when, when))
    return t


def merged_ago(p, tmp_path, age):
    """B-1 влит, последнее сообщение его сессии — age минут назад."""
    p.branch("B-1", ({"reports/pdf.py": "1\n"}, ready("B-1")))
    session(p, tmp_path)
    r = p.mast("merge", "B-1", "--no-push")
    assert r.returncode == 0, r.stdout + r.stderr
    session(p, tmp_path, age=age)


def calls(tmp_path):
    """Вызовы заглушки `claude`, кроме `agents` и `-p`."""
    log = tmp_path / "claude.log"
    return log.read_text(encoding="utf-8").splitlines() if log.exists() else []


@pytest.fixture
def env(tmp_path):
    """Окружение без глобального конфига git и с заглушкой `claude` в PATH."""
    fake = tmp_path / "fakebin"
    fake.mkdir()
    # `--bg` печатает id так же, как живой: с цветами, хотя stdout не терминал
    (fake / "claude").write_text(
        '#!/bin/sh\n'
        'if [ "$1" = agents ]; then cat "$FAKE_AGENTS" 2>/dev/null || echo "[]"; exit 0; fi\n'
        # ревьюер: аргументы по строке и вход — в файлы рядом с журналом, ответ — из файла
        'if [ "$1" = -p ]; then\n'
        '  printf "%s\\n" "$@" > "$FAKE_LOG.args"; cat > "$FAKE_LOG.input"; echo . >> "$FAKE_LOG.reviews"\n'
        # медленный ревьюер и то, что `mast` успел напечатать до его вызова
        '  [ -z "$FAKE_ERR" ] || cp "$FAKE_ERR" "$FAKE_LOG.before"; [ -z "$FAKE_SLEEP" ] || sleep "$FAKE_SLEEP"\n'
        '  cat "$FAKE_REVIEW"; exit 0\n'
        'fi\n'
        'echo "$@" >> "$FAKE_LOG"\n'
        'if [ "$1" = --bg ]; then\n'
        '  if [ -n "$FAKE_BG_FAIL" ]; then echo "$FAKE_BG_FAIL" >&2; exit 1; fi\n'
        '  printf "backgrounded · \\033[36mfakeid01\\033[39m · x\\n'
        '\\033[2m  claude attach fakeid01  open in this terminal\\033[22m\\n"\n'
        'fi\n', encoding="utf-8")
    (fake / "claude").chmod(0o755)
    (tmp_path / "gitconfig").write_text("")
    verdict(tmp_path)
    # глобальный CLAUDE.md ревьюера — из каталога теста, а не того, кто гоняет тесты
    return {**os.environ, "FAKE_REVIEW": str(tmp_path / "review.json"),
            "CLAUDE_CONFIG_DIR": str(tmp_path / "claude-home"),
            "PATH": f"{fake}{os.pathsep}{os.environ['PATH']}",
            "GIT_CONFIG_GLOBAL": str(tmp_path / "gitconfig"), "GIT_CONFIG_NOSYSTEM": "1",
            "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t",
            "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@t",
            "FAKE_AGENTS": str(tmp_path / "agents.json"), "FAKE_LOG": str(tmp_path / "claude.log")}


class Project:
    def __init__(self, tmp_path, env):
        self.root, self.env, self.tmp = tmp_path / "p", env, tmp_path
        self.root.mkdir()
        self.write(self.root, {"ROADMAP.md": ROADMAP, "docs/roadmap/DONE.md": DONE, "TECH_DEBT.md": DEBT,
                               ".gitignore": ".claude/worktrees/\n", "reports/a.txt": "a\n"})
        self.git("init", "-q", "-b", "main")
        self.git("add", ".")
        self.git("commit", "-qm", "init")

    def git(self, *args, cwd=None, check=True):
        r = subprocess.run(["git", *args], cwd=cwd or self.root, env=self.env,
                           capture_output=True, text=True)
        assert r.returncode == 0 or not check, r.stderr
        return r.stdout.strip()

    @staticmethod
    def write(where, files):
        for rel, text in files.items():
            (where / rel).parent.mkdir(parents=True, exist_ok=True)
            (where / rel).write_text(text, encoding="utf-8")

    def worktree(self, item):
        return self.root / ".claude" / "worktrees" / item

    def branch(self, item, *commits):
        """Ветка пункта в своём worktree; каждый коммит — (файлы, сообщение)."""
        self.git("worktree", "add", "-q", str(self.worktree(item)), "-b", f"worktree-{item}")
        for files, msg in commits:
            self.commit(files, msg, cwd=self.worktree(item))

    def commit(self, files, msg, cwd=None):
        cwd = cwd or self.root
        self.write(cwd, files)
        self.git("add", ".", cwd=cwd)
        self.git("commit", "-qm", msg, cwd=cwd)

    def mast(self, *args, lang="ru"):
        return subprocess.run([str(BIN[lang]), *args], cwd=self.root, env=self.env,
                              capture_output=True, text=True)

    def read(self, rel):
        return (self.root / rel).read_text(encoding="utf-8")

    def head(self):
        return self.git("rev-parse", "HEAD")

    def state(self):
        """Всё, что вливание могло бы изменить: HEAD, три файла, ветки."""
        return (self.head(), self.read("ROADMAP.md"), self.read("docs/roadmap/DONE.md"),
                self.read("TECH_DEBT.md"), self.git("branch", "--list"))


@pytest.fixture
def p(tmp_path, env):
    return Project(tmp_path, env)


def refused(p, item, needle):
    before = p.state()
    r = p.mast("merge", item)
    assert r.returncode == 1, r.stdout + r.stderr
    assert needle in r.stdout + r.stderr, r.stdout + r.stderr
    assert p.state() == before, "отказ обязан ничего не менять"
    return r


# --- четыре отказа из критерия и соседние ---

def test_отказ_не_fast_forward(p):
    """Обычная причина — диспетчер закоммитил строку другого пункта после rebase ветки.
    Отказ обязан говорить про rebase, а не «ветка правит ROADMAP.md»."""
    p.branch("B-1", ({"reports/pdf.py": "1\n"}, ready("B-1")))
    p.commit({"ROADMAP.md": ROADMAP.replace("Экспорт XLSX", "Экспорт XLSX и ODS")}, "[B-3] взят в работу")
    refused(p, "B-1", "сессия пункта делает rebase")


def test_отказ_чужой_коммит_в_диапазоне(p):
    p.branch("B-1", ({"csv/x.py": "1\n"}, "[B-2] чужая правка"),
             ({"reports/pdf.py": "1\n"}, ready("B-1")))
    refused(p, "B-1", "[B-2] чужая правка")


@pytest.mark.parametrize("rel", ["ROADMAP.md", "docs/roadmap/DONE.md", "TECH_DEBT.md"])
def test_отказ_ветка_задела_файлы_роадмапа(p, rel):
    p.branch("B-1", ({rel: "правка из ветки\n"}, "[B-1] правлю чужое"),
             ({"reports/pdf.py": "1\n"}, ready("B-1")))
    refused(p, "B-1", rel)


def test_отказ_последний_коммит_без_готово_когда(p):
    p.branch("B-1", ({"reports/pdf.py": "1\n"}, "[B-1] готов\n\nТезис: отчёт 8 с → 2 с.\n"))
    refused(p, "B-1", "Готово когда")


def test_отказ_критерий_пересказан(p):
    p.branch("B-1", ({"reports/pdf.py": "1\n"},
                     ready("B-1").replace(CRIT["B-1"], "отчёт быстрее трёх секунд")))
    refused(p, "B-1", "дословно")


def test_отказ_без_замеров(p):
    p.branch("B-1", ({"reports/pdf.py": "1\n"},
                     ready("B-1").replace("Замер: было 8 с → стало 2 с.", "Замер: быстро.")
                                 .replace("8 с → 2 с", "стало 2 с")))
    refused(p, "B-1", "было → стало")


def test_отказ_без_тезиса(p):
    p.branch("B-1", ({"reports/pdf.py": "1\n"}, f"[B-1] готов\n\nГотово когда: {CRIT['B-1']}\n8 с → 2 с.\n"))
    refused(p, "B-1", "Тезис")


def test_часть_работы_уже_в_main_вливается_и_названа_в_архиве(p):
    """Второй заход или правка в основной копии: вливает сам, а ранние коммиты называет
    в тезисе и коммите закрытия — диапазон ветки в архиве не всё."""
    p.commit({"reports/early.py": "1\n"}, "[B-1] начало в основной копии")
    early = p.git("rev-parse", "--short=7", "HEAD")
    p.branch("B-1", ({"reports/pdf.py": "1\n"}, ready("B-1")))
    r = p.mast("merge", "B-1", "--no-push")
    assert r.returncode == 0, r.stdout + r.stderr
    tail = f"{early} [B-1] начало в основной копии"
    assert f"Отчёт рендерится 8 с → 2 с. Часть работы раньше в main: {tail}" in p.read("docs/roadmap/DONE.md")
    assert tail in p.git("log", "-1", "--format=%b")


def test_отказ_нет_ветки(p):
    refused(p, "B-1", "worktree-B-1")


def test_отказ_пункт_не_в_работе(p):
    refused(p, "B-3", "B-3")


@pytest.mark.parametrize("subject", ["[B-1] находка: токен не отзывается",
                                     "[B-1] заведён: токен не отзывается",
                                     "[B-1] [B-2] заведены: токен, выгрузка",
                                     "[B-1] взят в работу · opus"])
def test_учётные_коммиты_диспетчера_не_второй_заход(p, subject):
    """Диспетчер заводит пункт из находки вместе с её тестом, при взятии кладёт ресёрч —
    это учёт, а не часть работы пункта."""
    p.commit({"tests/test_x.py": "1\n", "docs/research/x.md": "1\n"}, subject)
    p.branch("B-1", ({"reports/pdf.py": "1\n"}, ready("B-1")))
    r = p.mast("merge", "B-1", "--no-push")
    assert r.returncode == 0, r.stdout + r.stderr
    assert "раньше в main" not in p.read("docs/roadmap/DONE.md") + p.git("log", "-1", "--format=%b")


# --- вливание одной командой ---

def test_вливание_одной_командой(p, tmp_path):
    p.branch("B-1", ({"reports/pdf.py": "1\n"}, "[B-1] рендер"),
             ({"reports/pdf.py": "2\n"},
              ready("B-1", debt="- **Шрифты вшиты.** Грозит ростом образа.\n  **Чиним,** когда образ > 1 ГБ.\n"
                                "- **Кэш без TTL.** Грозит старыми данными.\n  **Чиним,** когда пожалуются.")))
    (tmp_path / "agents.json").write_text(json.dumps([
        {"id": "abcd1234", "kind": "background", "name": "B-1", "cwd": str(p.worktree("B-1"))},
        {"id": "ffff0000", "kind": "background", "name": "B-1", "cwd": "/elsewhere"}]))
    base, tip = p.head()[:7], p.git("rev-parse", "--short=7", "worktree-B-1")

    r = p.mast("merge", "B-1")
    assert r.returncode == 0, r.stdout + r.stderr

    today = datetime.date.today().strftime("%d.%m")
    assert p.read("docs/roadmap/DONE.md") == DONE.replace(
        "## B. Отчёты\n\n",
        f"## B. Отчёты\n\n- **B-1** Экспорт PDF — {today} · `{base}..{tip}`\n"
        "  Отчёт рендерится 8 с → 2 с.\n\n")
    assert "**B-1**" not in p.read("ROADMAP.md")
    assert "**B-2**" in p.read("ROADMAP.md") and "\n\n\n" not in p.read("ROADMAP.md")
    # записи в файле разделены пустой строкой — и перед первой новой, и между ними
    assert p.read("TECH_DEBT.md") == DEBT + (
        "\n- **Шрифты вшиты.** Грозит ростом образа.\n  **Чиним,** когда образ > 1 ГБ.\n"
        "\n- **Кэш без TTL.** Грозит старыми данными.\n  **Чиним,** когда пожалуются.\n")
    # одна правка трёх файлов — один коммит поверх вершины ветки
    assert p.git("log", "-1", "--format=%s") == "[B-1] закрыт"
    assert p.git("rev-parse", "--short=7", "HEAD~1") == tip
    assert sorted(p.git("show", "--name-only", "--format=", "HEAD").split()) == [
        "ROADMAP.md", "TECH_DEBT.md", "docs/roadmap/DONE.md"]
    assert p.git("status", "--porcelain") == ""
    # горячий час: сессия пункта, его worktree и ветка остаются
    assert not [c for c in calls(tmp_path) if c.startswith("rm ")]
    assert p.worktree("B-1").exists() and p.git("branch", "--list", "worktree-B-1")


def test_claude_rm_удалил_ветку_сам(p, tmp_path):
    """Живой `claude rm` убирает сессию вместе с её worktree и веткой. Уборка после часа
    идёт в чужом вливании: её сбой — строка вывода, а не отказ вливания."""
    merged_ago(p, tmp_path, 61)
    (tmp_path / "fakebin" / "claude").write_text(
        '#!/bin/sh\n'
        'if [ "$1" = agents ]; then cat "$FAKE_AGENTS"; exit 0; fi\n'
        'if [ "$1" = -p ]; then cat > /dev/null; cat "$FAKE_REVIEW"; exit 0; fi\n'
        'git worktree remove --force .claude/worktrees/B-1 && git branch -D worktree-B-1\n')
    p.branch("B-2", ({"csv/x.py": "1\n"}, ready("B-2")))
    tip = p.git("rev-parse", "worktree-B-2")

    r = p.mast("merge", "B-2", "--no-push")
    assert r.returncode == 0, r.stdout + r.stderr
    assert "ничего не изменено" not in r.stdout + r.stderr
    assert p.git("log", "-1", "--format=%s") == "[B-2] закрыт" and p.git("rev-parse", "HEAD~1") == tip
    assert not p.worktree("B-1").exists() and p.git("branch", "--list", "worktree-B-1") == ""


# --- справка сессии и горячий час ---

def test_отказ_без_справки(p):
    p.branch("B-1", ({"reports/pdf.py": "1\n"}, ready("B-1", brief=None)))
    refused(p, "B-1", "Справка")


@pytest.mark.parametrize("size, merged", [(800, True), (801, False)])
def test_справка_не_длиннее_800(p, size, merged):
    """Считается текст блока без заголовка `Справка:`."""
    brief = ("- " + "а" * size)[:size]
    p.branch("B-1", ({"reports/pdf.py": "1\n"}, ready("B-1", brief=brief)))
    if merged:
        r = p.mast("merge", "B-1", "--no-push")
        assert r.returncode == 0, r.stdout + r.stderr
    else:
        refused(p, "B-1", "800")


def test_справка_файлы_и_команда_вопроса(p, tmp_path):
    """Справку человек получает от диспетчера из вывода, а позже находит в коммите закрытия:
    там же список файлов от git, а не от модели, и команда, которой спросить сессию."""
    p.branch("B-1", ({"reports/pdf.py": "1\n"}, "[B-1] рендер"), ({"reports/fonts.py": "2\n"}, ready("B-1")))
    session(p, tmp_path)
    base, tip = p.head(), p.git("rev-parse", "worktree-B-1")
    stat = p.git("diff", "--stat", base, tip)

    r = p.mast("merge", "B-1", "--no-push")
    assert r.returncode == 0, r.stdout + r.stderr
    body = p.git("log", "-1", "--format=%b")
    resume = f"claude --resume {SID} --fork-session"
    for text in (r.stdout, body):
        assert BRIEF in text and stat in text and resume in text, text
    assert "claude attach abcd1234" in r.stdout
    # справка — в коммите, а не в архиве: тезис в DONE.md без неё
    assert "проверить глазами" not in p.read("docs/roadmap/DONE.md")


def test_справка_сразу_за_тезисом_не_утекает_в_архив(p):
    p.branch("B-1", ({"reports/pdf.py": "1\n"},
                     ready("B-1").replace("\n\nСправка:", "\nСправка:")))
    r = p.mast("merge", "B-1", "--no-push")
    assert r.returncode == 0, r.stdout + r.stderr
    assert "проверить глазами" not in p.read("docs/roadmap/DONE.md")


@pytest.mark.parametrize("cmd", ["merge", "start"])
@pytest.mark.parametrize("age, swept", [(59, False), (61, True)])
def test_уборка_закрытого_следующей_командой(p, tmp_path, cmd, age, swept):
    """Сессию закрытого пункта держат час — срок кэша; убирает её следующий `mast merge`
    или `mast start`, когда с её последнего сообщения прошло больше 60 минут."""
    merged_ago(p, tmp_path, age)
    if cmd == "merge":
        p.branch("B-2", ({"csv/x.py": "1\n"}, ready("B-2")))
        r = p.mast("merge", "B-2", "--no-push")
    else:
        r = p.mast("start", "B-3", "--no-push")
    assert r.returncode == 0, r.stdout + r.stderr
    assert ("rm abcd1234" in calls(tmp_path)) == swept, calls(tmp_path)
    assert p.worktree("B-1").exists() != swept
    assert (p.git("branch", "--list", "worktree-B-1") == "") == swept


@pytest.mark.parametrize("dirty", [False, True])
def test_уборка_без_push(p, tmp_path, dirty):
    """Пока main не запушен, `claude rm` отказывает: коммитов ветки нет на удалённом — и просит
    подтверждение. Ветка влита, worktree чистый — потери нет, подтверждение даёт уборка;
    в worktree незакоммиченное — нет."""
    merged_ago(p, tmp_path, 61)
    (tmp_path / "fakebin" / "claude").write_text(
        '#!/bin/sh\n'
        'if [ "$1" = agents ]; then cat "$FAKE_AGENTS"; exit 0; fi\n'
        'if [ "$1" = -p ]; then cat > /dev/null; cat "$FAKE_REVIEW"; exit 0; fi\n'
        'echo "$@" >> "$FAKE_LOG"\n'
        'if [ "$3" = --discard-unpushed ]; then exit 0; fi\n'
        'echo "2 unpushed commits. discard: claude rm $2 --discard-unpushed abc@123" >&2; exit 1\n')
    if dirty:
        (p.worktree("B-1") / "черновик.txt").write_text("не закоммичено\n", encoding="utf-8")
    p.branch("B-2", ({"csv/x.py": "1\n"}, ready("B-2")))
    r = p.mast("merge", "B-2", "--no-push")
    assert r.returncode == 0, r.stdout + r.stderr
    assert ("rm abcd1234 --discard-unpushed abc@123" in calls(tmp_path)) != dirty, calls(tmp_path)
    assert p.worktree("B-1").exists() == dirty


def test_без_списка_сессий_не_убирает(p, tmp_path):
    """`claude agents` не ответил JSON — час сессии не проверить, уборки вслепую нет."""
    merged_ago(p, tmp_path, 61)
    (tmp_path / "agents.json").write_text("не JSON")
    p.branch("B-2", ({"csv/x.py": "1\n"}, ready("B-2")))
    r = p.mast("merge", "B-2", "--no-push")
    assert r.returncode == 0, r.stdout + r.stderr
    assert p.worktree("B-1").exists() and p.git("branch", "--list", "worktree-B-1")


def test_отказ_не_убирает(p, tmp_path):
    """Отказ ничего не меняет — и час чужой сессии тоже не трогает."""
    merged_ago(p, tmp_path, 61)
    refused(p, "B-2", "worktree-B-2")
    assert "rm abcd1234" not in calls(tmp_path) and p.worktree("B-1").exists()


def test_коммит_закрытия_не_прошёл_не_отказ(p):
    """Мердж уже сделан — «ничего не изменено» здесь ложь; вывод говорит, что доделать."""
    p.branch("B-1", ({"reports/pdf.py": "1\n"}, ready("B-1")))
    hook = p.root / ".git" / "hooks" / "pre-commit"
    hook.write_text("#!/bin/sh\nexit 1\n")
    hook.chmod(0o755)
    r = p.mast("merge", "B-1", "--no-push")
    assert r.returncode == 1
    assert "ничего не изменено" not in r.stderr and "git commit" in r.stderr, r.stderr
    # команда из вывода доделывает коммит с тем же телом: сообщение ждёт в файле
    hook.unlink()
    p.git(*shlex.split(r.stderr.split("Закоммить: git ")[1]))
    assert p.git("log", "-1", "--format=%s") == "[B-1] закрыт" and BRIEF in p.git("log", "-1", "--format=%b")


def test_сообщение_закрытия_файлом_а_не_аргументом(p, tmp_path):
    """Список файлов ветки в `-m` на Windows упирался в предел командной строки (WinError 206)
    уже после мерджа: `ROADMAP.md` и `DONE.md` правлены, коммита нет. Аргументы всех
    `git commit` считает обёртка в PATH, список в теле коммита — полный."""
    p.branch("B-1", ({f"reports/{i:04}.txt": "1\n" for i in range(1000)}, ready("B-1")))
    shim = tmp_path / "fakebin" / "git"
    shim.write_text('#!/bin/sh\n[ "$1" != commit ] || printf "%s\\n" "$@" | wc -c >> "$FAKE_LOG.commit"\n'
                    f'exec {shutil.which("git")} "$@"\n')
    shim.chmod(0o755)
    r = p.mast("merge", "B-1", "--no-push")
    assert r.returncode == 0, r.stdout + r.stderr
    sizes = [int(n) for n in (tmp_path / "claude.log.commit").read_text().split()]
    print(f"\nаргументы git commit, байт: {sizes}")
    assert sizes and max(sizes) < 1024, sizes
    assert "1000 files changed" in p.git("log", "-1", "--format=%b")
    assert not (p.root / ".git" / "MAST_CLOSE_MSG").exists()


def test_после_вливания_линт_без_жалоб(p):
    """Тезис и удаление строки — одна правка: промежуточного состояния, на которое
    ругался линт, больше нет, а `Зависит от: B-1` у B-3 указывает в архив."""
    p.branch("B-1", ({"reports/pdf.py": "1\n"}, ready("B-1")))
    assert p.mast("merge", "B-1").returncode == 0
    lint = subprocess.run([sys.executable, str(ROOT / "hooks/roadmap_lint.py"), "ROADMAP.md"],
                          cwd=p.root, capture_output=True, text=True)
    assert (lint.returncode, lint.stdout) == (0, "\n"), lint.stdout
    ready_list = subprocess.run([sys.executable, str(ROOT / "hooks/roadmap_lint.py"), "--ready", "ROADMAP.md"],
                                cwd=p.root, capture_output=True, text=True).stdout.split()
    assert ready_list == ["B-3"]


def test_ссылки_на_status_и_adr_из_ветки(p):
    p.branch("B-1", ({"docs/roadmap/done/B-1/STATUS.md": "# B-1\n" + REQS,
                      "docs/adr/B-1-reportlab.md": "# ADR\n"}, ready("B-1")))
    assert p.mast("merge", "B-1").returncode == 0
    line = next(l for l in p.read("docs/roadmap/DONE.md").splitlines() if l.startswith("- **B-1**"))
    assert line.endswith("· [STATUS](done/B-1/STATUS.md) · [ADR](../adr/B-1-reportlab.md)")


def test_старая_форма_последнего_коммита_принимается(p):
    """Так писали A-11 и A-18: пометка в скобках у критерия, перенос по 80 символов,
    «Черновик тезиса для DONE.md:» с шапкой строки и отступом."""
    msg = ("[B-1] готов: замеры\n\nГотово когда (дословно из origin/main): отчёт на 500\n"
           "строк < 3 с.\n\nЧерновик тезиса для DONE.md:\n"
           "- **B-1** Экспорт PDF — 23.09 · <диапазон>\n"
           "  Отчёт рендерится 8 с → 2 с,\n  память 210 МБ.\n\n"
           "Правил не нужно.\n\nСправка: экспорт PDF за 2 с.\n")
    p.branch("B-1", ({"reports/pdf.py": "1\n"}, msg))
    r = p.mast("merge", "B-1")
    assert r.returncode == 0, r.stdout + r.stderr
    assert "\n  Отчёт рендерится 8 с → 2 с, память 210 МБ.\n" in p.read("docs/roadmap/DONE.md")
    assert p.read("TECH_DEBT.md") == DEBT


# --- только названная ветка ---

@pytest.mark.parametrize("last", [ready("B-2"), "[B-2] в процессе"])
def test_вливается_только_названная_ветка(p, last):
    """Решение человека: `mast merge B-1` вливает ровно B-1. Ветку B-2, которую сдвинул
    мердж, — готовую или нет — скрипт не трогает, а печатает текст для её сессии."""
    p.branch("B-1", ({"reports/pdf.py": "1\n"}, ready("B-1")))
    p.branch("B-2", ({"csv/x.py": "1\n"}, last))
    tip = p.git("rev-parse", "worktree-B-2")
    r = p.mast("merge", "B-1")
    assert r.returncode == 0, r.stdout + r.stderr
    assert p.git("log", "--format=%s").splitlines() == ["[B-1] закрыт", "[B-1] готов", "init"]
    assert "**B-2**" in p.read("ROADMAP.md") and not (p.root / "csv").exists()
    assert p.git("rev-parse", "worktree-B-2") == tip and p.worktree("B-2").exists()
    assert "B-2: ветку сдвинул мердж B-1" in r.stdout and "SendMessage" in r.stdout


# --- push и язык ---

def test_push_и_удаление_удалённой_ветки(p, tmp_path):
    p.git("init", "-q", "--bare", str(tmp_path / "origin.git"))
    p.git("remote", "add", "origin", str(tmp_path / "origin.git"))
    p.git("push", "-qu", "origin", "main")
    p.branch("B-1", ({"reports/pdf.py": "1\n"}, ready("B-1")))
    p.git("push", "-q", "origin", "worktree-B-1")
    assert p.mast("merge", "B-1").returncode == 0
    assert p.git("rev-parse", "origin/main") == p.head()
    assert p.git("ls-remote", "--heads", "origin") .count("refs/heads/") == 1


def test_no_push_ничего_не_отправляет(p, tmp_path):
    p.git("init", "-q", "--bare", str(tmp_path / "origin.git"))
    p.git("remote", "add", "origin", str(tmp_path / "origin.git"))
    p.git("push", "-qu", "origin", "main")
    before = p.git("ls-remote", "origin")
    p.branch("B-1", ({"reports/pdf.py": "1\n"}, ready("B-1")))
    assert p.mast("merge", "B-1", "--no-push").returncode == 0
    assert p.git("ls-remote", "origin") == before


def test_скилл_учит_форме_которую_разбирает_mast_merge():
    """Форму последнего коммита описывает скилл сессии пункта, а читает `mast merge`.
    Поменяют заголовок в тексте, не тронув разбор, — каждая ветка получит отказ."""
    for lang in ("ru", "en"):
        text = (ROOT / f"plugins/{lang}/locales/{lang}/skills/managing-roadmap-items-item.md").read_text(encoding="utf-8")
        heads = re.findall(r"^  - `([^`]+)`", text, re.M)
        assert len(heads) == 4, f"{lang}: блоки последнего коммита не найдены: {heads}"
        crit, thesis, brief, debt = heads
        assert mast.CRIT_LINE.match(crit + "x"), f"{lang}: {crit!r}"
        assert mast.THESIS.match(thesis + "x"), f"{lang}: {thesis!r}"
        assert mast.BRIEF.match(brief + "x"), f"{lang}: {brief!r}"
        assert mast.DEBT_HEAD.match(debt), f"{lang}: {debt!r}"


@pytest.mark.parametrize("lang", ["ru", "en"])
def test_скилл_сессии_требует_справку(lang):
    """Без блока справки в последнем коммите `mast merge` откажет: скилл сессии пункта
    называет его, его предел и что в нём писать."""
    text = (ROOT / f"plugins/{lang}/locales/{lang}/skills/managing-roadmap-items-item.md").read_text(encoding="utf-8")
    line = next((l for l in text.splitlines() if (m := re.match(r"^  - `([^`]+)`", l))
                 and mast.BRIEF.match(m.group(1) + "x")), "")
    assert line, f"{lang}: нет блока справки среди блоков последнего коммита"
    assert str(mast.BRIEF_LIMIT) in line, line


@pytest.mark.parametrize("lang, rule", [("ru", "**Число, которого нет в тестах, — скриптом в ветке.**"),
                                        ("en", "**A number no test checks — a script in the branch.**")])
def test_скилл_велит_класть_скрипт_замера_в_ветку(lang, rule):
    """Число вне тестов ревьюер принимает, только видя в диффе скрипт замера (A-22), а дифф
    он получает без исключений `REVIEWED`. Скилл сессии пункта называет их, иначе скрипт
    ляжет рядом со `STATUS.md` — и вопрос снова уйдёт человеку."""
    excluded = [x.split(")", 1)[1] for x in mast.REVIEWED if x.startswith(":(exclude)")]
    text = (ROOT / f"plugins/{lang}/locales/{lang}/skills/managing-roadmap-items-item.md").read_text(encoding="utf-8")
    para = next((x for x in text.split("\n\n") if x.startswith(rule)), "")
    assert para, f"нет правила «{rule}»"
    assert all(f"`{path}/`" in para for path in excluded), excluded


def test_раздел_вливание_короткий():
    """Механику делает `mast merge`, раздел — только как его звать и что он проверяет.
    Было 3514 (ru) и 3916 (en); английский той же мысли длиннее примерно на десятую.
    A-15 добавил ревью и ответ человека на «не уверен»: 803 → 1046 (ru), 903 → 1213 (en).
    A-23 — справку человеку и час сессии после вливания: 1077 → 1231 (ru), 1246 → 1444 (en).
    A-33 — тесты ветки до ревью: 1231 → 1377 (ru), 1444 → 1622 (en).
    A-35 — требования и открытые задачи: 1377 → 1458 (ru), 1622 → 1703 (en)."""
    for lang, head, limit in (("ru", "## Вливание", 1470), ("en", "## Merging", 1710)):
        text = (ROOT / f"plugins/{lang}/locales/{lang}/skills/managing-roadmap-items-dispatcher.md").read_text(encoding="utf-8")
        found = re.search(rf"^{head}\n.*?(?=^## )", text, re.S | re.M)
        assert found, f"{lang}: нет раздела «{head}» — переименовали, поправь сторожа"
        assert len(found.group(0)) <= limit, f"{lang}: {len(found.group(0))} символов"
        assert "mast merge" in found.group(0)


def test_английский_плагин(p):
    p.branch("B-1", ({"reports/pdf.py": "1\n"}, ready("B-1")))
    p.commit({"other.txt": "x\n"}, "moved on")
    r = p.mast("merge", "B-1", lang="en")
    assert r.returncode == 1 and "not a fast-forward" in r.stdout + r.stderr


# --- ревью с чистым контекстом ---

def test_ревью_ок_в_выводе_и_в_коммите_закрытия(p):
    p.branch("B-1", ({"reports/pdf.py": "1\n"}, ready("B-1")))
    r = p.mast("merge", "B-1", "--no-push")
    assert r.returncode == 0, r.stdout + r.stderr
    assert "ревью: ок · 1 210 токенов" in r.stdout
    assert p.git("log", "-1", "--format=%b").split("\n\n")[0] == "ревью: ок · 1 210 токенов"


@pytest.mark.parametrize("lang, head", [("ru", "# Ревью ветки перед вливанием"), ("en", "# Branch review before merging")])
def test_ревьюер_видит_строку_и_готов_но_не_историю(p, tmp_path, lang, head):
    """Строка пункта целиком — задание и решения человека, сообщение «готов» — заявления
    автора. История пункта — промежуточные коммиты, STATUS.md — не доходит; плагинов и
    инструментов нет."""
    p.branch("B-1", ({"reports/pdf.py": "print('рендер пакетами')\n"}, "[B-1] черновик: спорили с человеком"),
             ({"docs/roadmap/done/B-1/STATUS.md": "# B-1\nЖурнал: откатили weasyprint\n" + REQS}, ready("B-1")))
    assert p.mast("merge", "B-1", "--no-push", lang=lang).returncode == 0
    task = (tmp_path / "claude.log.input").read_text(encoding="utf-8")
    assert "+print('рендер пакетами')" in task
    for seen in ("- **B-1** Экспорт PDF", "Мои пути: reports/**", CRIT["B-1"],
                 "Замер: было 8 с → стало 2 с.", "Тезис: Отчёт рендерится"):
        assert seen in task, seen
    for secret in ("спорили с человеком", "weasyprint"):
        assert secret not in task, secret
    args = (tmp_path / "claude.log.args").read_text(encoding="utf-8").split("\n")
    for flag in ("--safe-mode", "--no-session-persistence", "--json-schema"):
        assert flag in args, flag
    assert args[args.index("--tools") + 1] == ""
    assert args[args.index("--system-prompt") + 1] == head


@pytest.mark.parametrize("lang, keeps, crit", [("ru", "Не меняется", "Готово когда"), ("en", "Unchanged", "Done when")])
def test_граница_поведения_доходит_до_ревьюера_и_не_входит_в_критерий(p, tmp_path, lang, keeps, crit):
    """В «готов» — один критерий, строку после него дословно не требуют. Вызов ревьюера — один."""
    line = f"  {keeps}: пустой отчёт — пустой PDF,\n    а не ошибка.\n"
    p.commit({"ROADMAP.md": ROADMAP.replace(f"  Готово когда: {CRIT['B-1']}\n", f"  {crit}: {CRIT['B-1']}\n{line}")},
             "[B-1] заведён")
    p.branch("B-1", ({"reports/pdf.py": "1\n"}, ready("B-1")))
    r = p.mast("merge", "B-1", "--no-push", lang=lang)
    assert r.returncode == 0, r.stdout + r.stderr
    assert line in (tmp_path / "claude.log.input").read_text(encoding="utf-8")
    assert (tmp_path / "claude.log.reviews").read_text().count("\n") == 1
    assert keeps not in p.read("ROADMAP.md")


RULE = '---\npaths:\n  - "{}"\n---\n\n{}\n'


def test_ревьюер_видит_правила_проекта(p, tmp_path):
    """Память сессии, тронувшей файлы диффа, — из дерева ветки: проектный CLAUDE.md, правила
    без `paths:` и с задевающими дифф, глобальный CLAUDE.md. Лишних 0: ни правила с чужими
    `paths:` или с путями вне того, что видит ревьюер, ни скиллов, ни незакоммиченного."""
    p.commit({"CLAUDE.md": "ПРОЕКТ\n", ".claude/CLAUDE.md": "ВТОРОЙ\n", ".claude/rules/always.md": "ВСЕГДА\n",
              ".claude/rules/deep/reports.md": RULE.format("reports/**", "ОТЧЁТЫ"),
              ".claude/rules/code.md": RULE.format("**/*.{sql,py}", "СКОБКИ"),
              ".claude/rules/csv.md": RULE.format("csv/**", "ЧУЖОЕ"),
              ".claude/rules/roadmap.md": RULE.format("docs/roadmap/**", "ИСТОРИЯ"),
              ".claude/skills/x/SKILL.md": "СКИЛЛ\n"}, "правила")
    (tmp_path / "claude-home").mkdir()
    (tmp_path / "claude-home" / "CLAUDE.md").write_text("ГЛОБАЛЬНОЕ\n", encoding="utf-8")
    p.branch("B-1", ({"reports/pdf.py": "1\n", "docs/roadmap/B-1/STATUS.md": "журнал\n" + REQS}, ready("B-1")))
    (p.root / ".claude/rules/always.md").write_text("ГРЯЗЬ\n", encoding="utf-8")
    assert p.mast("merge", "B-1", "--no-push").returncode == 0
    task = (tmp_path / "claude.log.input").read_text(encoding="utf-8")
    assert sorted(re.findall(r'<file path="([^"]+)">', task)) == sorted([
        "CLAUDE.md", ".claude/CLAUDE.md", ".claude/rules/always.md", ".claude/rules/deep/reports.md",
        ".claude/rules/code.md", "~/.claude/CLAUDE.md"])
    for text in ("ПРОЕКТ", "ВТОРОЙ", "ВСЕГДА", "ОТЧЁТЫ", "СКОБКИ", "ГЛОБАЛЬНОЕ"):
        assert text in task, text
    for text in ("ЧУЖОЕ", "ИСТОРИЯ", "СКИЛЛ", "ГРЯЗЬ"):
        assert text not in task, text


def test_глобальный_claude_md_без_config_dir_из_home(p, tmp_path):
    home = tmp_path / "home"
    (home / ".claude").mkdir(parents=True)
    (home / ".claude" / "CLAUDE.md").write_text("ДОМАШНЕЕ\n", encoding="utf-8")
    p.env = {**{k: v for k, v in p.env.items() if k != "CLAUDE_CONFIG_DIR"}, "HOME": str(home)}
    p.branch("B-1", ({"reports/pdf.py": "1\n"}, ready("B-1")))
    assert p.mast("merge", "B-1", "--no-push").returncode == 0
    task = (tmp_path / "claude.log.input").read_text(encoding="utf-8")
    assert '<file path="~/.claude/CLAUDE.md">\nДОМАШНЕЕ\n</file>' in task


def test_сгенерированное_ревьюеру_не_идёт(p, tmp_path):
    """Пометка GitHub `linguist-generated` — lock-файлы, сборка: проверять в них нечего,
    а токенов они съедают много. Пометка бывает и без значения, и `=true`. Вырезанное из
    диффа — и это, и `docs/roadmap/` — названо списком: иначе ревьюер считает файл забытым."""
    p.commit({".gitattributes": "*.lock linguist-generated\ndist/* linguist-generated=true\n"}, "пометки")
    p.branch("B-1", ({"reports/pdf.py": "РУКАМИ\n", "deps.lock": "ЛОК\n", "dist/app.js": "СБОРКА\n"}, "[B-1] рендер"),
             ({"docs/roadmap/done/B-1/журнал.md": "ЖУРНАЛ\n"}, ready("B-1")))
    assert p.mast("merge", "B-1", "--no-push").returncode == 0
    task = (tmp_path / "claude.log.input").read_text(encoding="utf-8")
    hidden = re.search(r"<hidden_files>\n(.*?)</hidden_files>\n", task, re.S)
    assert hidden.group(1).split() == ["deps.lock", "dist/app.js", "docs/roadmap/done/B-1/журнал.md"]
    shown = task.replace(hidden.group(0), "")
    assert "+РУКАМИ" in shown
    for gen in ("ЛОК", "СБОРКА", "ЖУРНАЛ", "deps.lock", "dist/app.js", "docs/roadmap"):
        assert gen not in shown, gen


@pytest.mark.parametrize("lang", ["ru", "en"])
def test_промпт_называет_каждую_часть_входа(p, tmp_path, lang):
    """Часть входа, о которой промпт молчит, ревьюер толкует сам — так он считал
    вырезанные файлы забытыми."""
    p.branch("B-1", ({"reports/pdf.py": "1\n"}, ready("B-1")))
    assert p.mast("merge", "B-1", "--no-push", lang=lang).returncode == 0
    tags = re.findall(r"^<(\w+)>$", (tmp_path / "claude.log.input").read_text(encoding="utf-8"), re.M)
    prompt = (ROOT / f"plugins/{lang}/locales/{lang}/review.md").read_text(encoding="utf-8")
    assert len(tags) == 6 and [t for t in tags if f"- `<{t}>` — " not in prompt] == []


# --- лимит ревью ---

# Как `bin/mast`, но умолчание лимита — 1 с: ждать настоящие 600 с тест не может
BOOT = ("import sys; sys.path.insert(0, sys.argv[1]); import mast; mast.TIMEOUT = 1; "
        "sys.argv = ['mast', *sys.argv[2:]]; sys.exit(mast.main())")


def late(p, *args, lang="ru", **env):
    """`mast merge B-1` с ревьюером, который отвечает через 3 с — дольше умолчания."""
    p.branch("B-1", ({"reports/pdf.py": "1\n" * 5000}, ready("B-1")))
    return subprocess.run([sys.executable, "-c", BOOT, str(ROOT / "plugins" / lang / "hooks"), lang,
                           "merge", "B-1", "--no-push", *args], cwd=p.root,
                          env={**p.env, "FAKE_SLEEP": "3", **env}, capture_output=True, text=True)


@pytest.mark.parametrize("args, var", [(["--review-timeout", "30"], {}), ([], {"MAST_REVIEW_TIMEOUT": "30"}),
                                       (["--review-timeout", "30"], {"MAST_REVIEW_TIMEOUT": "1"})])
def test_лимит_ревью_флагом_и_переменной(p, args, var):
    """Флаг главнее переменной: она — на все вливания, он — на одно."""
    r = late(p, *args, **var)
    assert r.returncode == 0 and "ревью: ок" in r.stdout, r.stdout + r.stderr


@pytest.mark.parametrize("lang, needle, general", [
    ("ru", "ревью не уложилось в 1 с, дифф — 0,02 МБ", "нет вердикта"),
    ("en", "the review did not fit in 1 s, the diff is 0.02 MB", "no review verdict")])
def test_тайм_аут_ревью_свой_отказ(p, lang, needle, general):
    """Общее «нет вердикта ревью» прятало причину в хвосте лога: две попытки по 10 минут впустую."""
    before = p.state()
    r = late(p, lang=lang)
    assert r.returncode == 1 and needle in r.stderr and general not in r.stderr, r.stderr
    assert "--review-timeout" in r.stderr and "MAST_REVIEW_TIMEOUT" in r.stderr
    assert (p.head(), p.read("ROADMAP.md")) == before[:2]


@pytest.mark.parametrize("args, var", [(["--review-timeout"], {}), (["--review-timeout", "0"], {}),
                                       (["--review-timeout", "10m"], {}), ([], {"MAST_REVIEW_TIMEOUT": "10m"})])
def test_лимит_не_число_секунд(p, args, var):
    p.env = {**p.env, **var}
    r = p.mast("merge", "B-1", *args)
    assert r.returncode == 2 and "MAST_REVIEW_TIMEOUT" in r.stderr, r.stdout + r.stderr


@pytest.mark.parametrize("size, warned", [(1_270_000, False), (1_830_000, True)])
def test_большой_дифф_предупреждение_до_ревью(p, tmp_path, size, warned):
    """Дифф 1,27 МБ в лимит укладывался, на 1,83 МБ — 2 тайм-аута из 5. Предупреждение
    напечатано до вызова ревьюера: заглушка копирует stderr, каким он был в этот момент."""
    # строка диффа — плюс, 98 символов и перевод строки
    p.branch("B-1", ({"reports/data.txt": ("x" * 98 + "\n") * (size // 100)}, ready("B-1")))
    err = tmp_path / "stderr"
    with open(err, "w") as f:
        r = subprocess.run([str(BIN["ru"]), "merge", "B-1", "--no-push"], cwd=p.root,
                           env={**p.env, "FAKE_ERR": str(err)}, stdout=subprocess.PIPE, stderr=f)
    assert r.returncode == 0, err.read_text(encoding="utf-8")
    before = (tmp_path / "claude.log.before").read_text(encoding="utf-8")
    assert ("дифф 1,83 МБ" in before and "600 с" in before and "--review-timeout" in before) == warned, before
    assert warned or before == ""


def test_ревью_отказ_ничего_не_меняет(p, tmp_path):
    verdict(tmp_path, "refuse", ["csv/report.py: пустой отчёт — 404, а критерий требует 200"])
    p.branch("B-1", ({"reports/pdf.py": "1\n"}, ready("B-1")))
    r = refused(p, "B-1", "ревью: отказ · 1 210 токенов — csv/report.py: пустой отчёт — 404")
    assert "SendMessage" in r.stderr


def test_ревью_не_уверен_ставит_слот_и_не_вливает(p, tmp_path):
    verdict(tmp_path, "unsure", ["правило на весь reports/"], "Правило про\nпакетный рендер — на весь reports/?")
    p.branch("B-1", ({"reports/pdf.py": "1\n"}, ready("B-1")))
    head = p.head()
    r = p.mast("merge", "B-1", "--no-push")
    assert r.returncode == 1, r.stdout + r.stderr
    assert "ничего не изменено" not in r.stderr and "Правило про пакетный рендер" in r.stderr, r.stderr
    # один коммит слота поверх прежнего HEAD, ветка не влита
    assert p.git("log", "-1", "--format=%s") == "[B-1] ждёт человека: ревью не уверено"
    assert p.git("rev-parse", "HEAD~1") == head and p.git("show", "--name-only", "--format=", "HEAD") == "ROADMAP.md"
    row = next(l for l in p.read("ROADMAP.md").splitlines() if l.startswith("- **B-1**"))
    assert row.endswith(" · с 20.09 · ждёт человека: ревью не уверено — Правило про пакетный рендер — на весь reports/?")
    waiting = subprocess.run([sys.executable, str(ROOT / "hooks/roadmap_lint.py"), "--waiting", "ROADMAP.md"],
                             cwd=p.root, capture_output=True, text=True).stdout
    assert waiting.startswith("B-1: ревью не уверено"), waiting
    # второй «не уверен» после rebase — слот заменяется, а не копится
    p.git("rebase", "-q", "main", cwd=p.worktree("B-1"))
    assert p.mast("merge", "B-1", "--no-push").returncode == 1
    assert p.read("ROADMAP.md").count("ждёт человека") == 1


@pytest.mark.parametrize("answer", [
    "не JSON", "",
    json.dumps({**REVIEW, "is_error": True, "result": "API Error: 529"}),
    json.dumps({**REVIEW, "result": "текст без схемы"}),
    json.dumps({**REVIEW, "structured_output": {"verdict": "может быть", "reasons": [], "question": ""}})])
def test_без_вердикта_не_вливает(p, tmp_path, answer):
    (tmp_path / "review.json").write_text(answer, encoding="utf-8")
    p.branch("B-1", ({"reports/pdf.py": "1\n"}, ready("B-1")))
    refused(p, "B-1", "нет вердикта ревью")


def test_нет_claude_не_вливает(p):
    p.branch("B-1", ({"reports/pdf.py": "1\n"}, ready("B-1")))
    p.env = {**p.env, "PATH": "/usr/bin:/bin"}
    refused(p, "B-1", "нет вердикта ревью")


def answer(p, text, subject="[B-1] решил человек"):
    """Диспетчер записывает ответ человека: `решил человек` вместо `ждёт человека`."""
    roadmap = re.sub(r" · ждёт человека:.*", "", p.read("ROADMAP.md"))
    roadmap = roadmap.replace("сессия `B-1` · с 20.09", f"сессия `B-1` · с 20.09 · решил человек: {text}")
    p.commit({"ROADMAP.md": roadmap}, subject)


def unsure_then_answer(p, tmp_path):
    """«Не уверен» → слот коммитом → «вливай» → rebase сессии; дальше ревьюер отказал бы."""
    verdict(tmp_path, "unsure", ["правило на весь reports/"], "Правило на весь reports/ — так задумано?")
    p.branch("B-1", ({"reports/pdf.py": "1\n"}, ready("B-1")))
    assert p.mast("merge", "B-1", "--no-push").returncode == 1
    answer(p, "вливай, так задумано")
    p.git("rebase", "-q", "main", cwd=p.worktree("B-1"))
    verdict(tmp_path, "refuse", ["ревьюер позван снова"])
    (tmp_path / "claude.log.args").unlink()


def test_решил_человек_вливает_без_ревьюера(p, tmp_path):
    unsure_then_answer(p, tmp_path)
    r = p.mast("merge", "B-1", "--no-push")
    assert r.returncode == 0, r.stdout + r.stderr
    assert not (tmp_path / "claude.log.args").exists(), "ревьюера звать не должны"
    assert p.git("log", "-1", "--format=%b").split("\n\n")[0] == (
        "вопрос ревью: Правило на весь reports/ — так задумано?\nрешил человек: вливай, так задумано")
    assert "**B-1**" not in p.read("ROADMAP.md")


def test_дифф_изменился_после_вопроса_ревью_заново(p, tmp_path):
    """Человек одобрил один дифф, сессия дописала коммит — вольётся другой. Ответ устарел:
    ревью заново, и новое «не уверен» заменяет и ответ, и старый вопрос."""
    unsure_then_answer(p, tmp_path)
    p.commit({"reports/pdf.py": "2\n"}, ready("B-1"), cwd=p.worktree("B-1"))
    verdict(tmp_path, "unsure", ["новая правка"], "А эта правка?")
    assert p.mast("merge", "B-1", "--no-push").returncode == 1
    assert (tmp_path / "claude.log.args").exists(), "ревьюера обязаны позвать"
    row = next(l for l in p.read("ROADMAP.md").splitlines() if l.startswith("- **B-1**"))
    assert row.endswith("· с 20.09 · ждёт человека: ревью не уверено — А эта правка?"), row


def test_решил_человек_не_на_вопрос_ревью_ревью_заново(p, tmp_path):
    """`ждёт человека` бывает и не от ревью: «какую библиотеку взять?» — ответ на него
    не одобряет дифф."""
    verdict(tmp_path, "refuse", ["reports/pdf.py: рендер построчный"])
    answer(p, "берём reportlab", "[B-1] ждёт человека: какую библиотеку взять")
    p.branch("B-1", ({"reports/pdf.py": "1\n"}, ready("B-1")))
    refused(p, "B-1", "ревью: отказ")
    assert (tmp_path / "claude.log.args").exists()


@pytest.mark.parametrize("flag", [["--force", "человек разрешил"], ["--skip-review"]])
def test_вливать_вопреки_ревью_флагом_нельзя(p, flag):
    """Решение человека 24.09: забытый флаг держится на памяти диспетчера, поэтому ответ
    человека живёт слотом `решил человек` в строке пункта, а флага нет."""
    p.branch("B-1", ({"reports/pdf.py": "1\n"}, ready("B-1")))
    r = p.mast("merge", "B-1", *flag)
    assert r.returncode == 2 and "использование" in r.stderr, r.stdout + r.stderr


def test_ждёт_человека_без_ответа_не_вливает(p, tmp_path):
    roadmap = p.read("ROADMAP.md").replace("сессия `B-1` · с 20.09", "сессия `B-1` · с 20.09 · ждёт человека: а шрифты?")
    p.commit({"ROADMAP.md": roadmap}, "[B-1] ждёт человека: шрифты")
    p.branch("B-1", ({"reports/pdf.py": "1\n"}, ready("B-1")))
    refused(p, "B-1", "ответ не записан")
    assert not (tmp_path / "claude.log.args").exists(), "без ответа платить за ревью незачем"


def test_строгая_планка_для_правил_агента(p, tmp_path):
    """Правила агента — `.claude/`, любой CLAUDE.md, скиллы; файл без расширения — не каталог."""
    files = {".claude/rules/reports.md": "x\n", "sub/CLAUDE.md": "x\n", "plugins/ru/skills/y/SKILL.md": "x\n",
             "bin/mast": "x\n", "reports/pdf.py": "1\n"}
    p.branch("B-1", (files, ready("B-1")))
    assert p.mast("merge", "B-1", "--no-push").returncode == 0
    task = (tmp_path / "claude.log.input").read_text(encoding="utf-8")
    strict = re.search(r"<strict_files>\n(.*?)</strict_files>", task, re.S).group(1).split()
    assert sorted(strict) == [".claude/rules/reports.md", "plugins/ru/skills/y/SKILL.md", "sub/CLAUDE.md"]


@pytest.mark.parametrize("lang,settings,told", [
    ("ru", "Порог тишины: 30 мин\nПрод: ssh train-box, aws s3 cp s3://ml-datasets\n", 1),
    ("en", "Prod: ssh train-box\n", 1),
    ("ru", "Порог тишины: 30 мин\n\nКлюч `Прод` и шаблоны через запятую.\n", 0),
    ("ru", None, 0),
])
def test_поручение_выкладки_при_строке_прод(p, lang, settings, told):
    """Диспетчеру прод закрыт хуком (A-26): выкладку после вливания делает сессия пункта,
    `mast merge` печатает текст для неё, если проект объявил прод в `.claude/mast.md`."""
    if settings is not None:
        p.commit({".claude/mast.md": settings}, "настройки")
    p.branch("B-1", ({"reports/pdf.py": "1\n"}, ready("B-1")))
    r = p.mast("merge", "B-1", "--no-push", lang=lang)
    assert r.returncode == 0, r.stdout + r.stderr
    needle = {"ru": "выложи по процедуре проекта и пришли проверку",
              "en": "deploy it per the project's procedure and send back the check"}[lang]
    assert r.stdout.count(needle) == told, r.stdout
