---
checked: 2026-12-29
paths:
  - "hooks/dispatcher.py"
  - "hooks/roadmap_watch.py"
  - "hooks/restart.py"
  - "hooks/neighbour.py"
  - "hooks/mast.py"
  - "hooks/prod.py"
  - "plugins/*/hooks/hooks.json"
  - "plugins/*/locales/*/templates/*.template.md"
---

# Хуки на Edit/Write и git-команды

Новая проверка на Edit/Write или git-команду — в существующий хук (`hooks/dispatcher.py`; для Bash —
медленный путь `hooks/roadmap_watch.py`), а не новым хуком в `hooks.json`: каждый хук — отдельный старт
python3, около 10 мс на каждый вызов инструмента. Накладные меряются парно: старый и новый хук вперемешку,
python3 из PATH. Абсолютное время зависит от машины (на батарее после сна старый хук — 21 мс), сравнивается
разница.

Код, нужный только на медленном пути Bash, — отдельным модулем с ленивым импортом из `roadmap_watch.py`
(как `hooks/restart.py`), а не в `dispatcher.py`: тот запускается на каждый Edit/Write и компилируется
целиком, 3,8 КБ лишнего кода в нём стоили Edit/Write +0,3–0,6 мс (A-24).

Настройка проекта для скриптов плагина — строка `Ключ: значение` в `.claude/mast.md` (шаблон
`mast.template.md`, ключ на обоих языках), не в `.claude/rules/`: файл в `rules/` агент получает
в контекст, а `dispatch.md` своим наличием разрешает `sonnet` (A-25).

Команду проекта — `Тесты:` и команды требований из `STATUS.md` — `mast` запускает только через `shell()` в
`hooks/mast.py`, не `run()`: там лимит времени, который останавливает и внуков оболочки, и короткий хвост вывода
вместо всего (A-33). Команду из файла ветки до запуска сверяй с `prod.hit()`: `mast merge` идёт мимо хука (A-35).

Новое слово в фильтре `if` на Bash (`prod.FILTER`, `hooks.json`) — ещё один процесс python3 на каждую
команду, которую площадка не может разобрать (7,7% команд): их она отдаёт всем обработчикам разом.
Мерить `python3 tools/hook_overhead.py <база> 60 --mix ~/.claude/projects` до и после (A-26).

Замок копии (`hooks/neighbour.py`) держится на том, что отдаёт `claude agents --json`: `busy` у занятой
сессии, `claude -p` в списке, папка после EnterWorktree — уже worktree, у ревьюера `mast merge` нет
транскрипта. Обычный набор ходит в заглушку `claude` и не заметит, что Claude Code это поменял, — после
правки замка живой тест на установленном плагине (CLAUDE.md, «Живая проверка установки»):
`MAST_LIVE=1 python3 -m pytest tests/test_neighbour_live.py -v -s`, две сессии `sonnet`, до 30 секунд.
Сессия `mast merge` вызывает git сама, мимо хука, и замка не видит (A-29).
