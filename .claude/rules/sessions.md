---
checked: 2026-12-22
paths:
  - "hooks/mast.py"
---

# Сессии после вливания: живой тест

После правки в `hooks/mast.py` того, что решает судьбу сессий пунктов, — `alive()`, `agents()`,
`session()`, `last_message()`, `ask_line()`, `closed_line()`, `sweep()`, `cleanup()` — живой тест
на установленном плагине (по CLAUDE.md, «Живая проверка установки»):
`MAST_LIVE=1 MAST_BIN=<bin/mast из кэша плагина> python3 -m pytest tests/test_hot_hour_live.py -v -s`.
Обычный набор ходит в заглушку `claude` и не заметит, что Claude Code поменял вывод `claude agents`
или поведение `claude rm` — так `mast status` уже считал упавшую сессию живой. Тест платный
(две фоновые сессии и четыре ревью), пара минут. Правка `mast start`, проверок `mast merge` и текстов
его не требует.

Сессию без процесса `claude agents --json --all` отдаёт с `cwd` в корне проекта, а не в worktree, и её
замок на worktree остаётся: ищи её `session()` — по имени пункта, — а не сравнением `cwd`. Замок снимает
`claude rm <id>`, вместе с worktree и веткой; `git worktree remove` под ним отказывает, жив процесс или
нет. Заглушка `claude` в новом тесте повторяет это, как в `tests/test_mast_stopped.py`: с `cwd` в
worktree у остановленной сессии набор был зелёным, а живьём её не находили (A-32).
