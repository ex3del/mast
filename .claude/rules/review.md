---
checked: 2026-12-22
paths:
  - "hooks/review.py"
  - "hooks/mast.py"
  - "hooks/mast_rules.py"
  - "plugins/*/locales/*/review.md"
  - "tests/test_review_live.py"
  - "tests/test_rules_live.py"
---

# Ревьюер `mast merge`

После правки промпта ревьюера (`review.md`, любой язык), его вызова (`hooks/review.py`) или того,
что ему кладёт во вход `hooks/mast.py` (`memory()`, `verdict()`) и `hooks/mast_rules.py` (`touches()`), —
`python3 tools/sync_plugins.py` (замер берёт `mast` из `plugins/ru/hooks`, без sync проверяется старый код) и живой замер:
`MAST_LIVE=1 python3 -m pytest tests/test_review_live.py -v -s`. Это 45 вызовов настоящего `claude -p`
на `opus`: платно, около 25 минут. Каждый вердикт должен попасть в допустимые для своей фикстуры; упал
хоть один — правка испортила ревьюера. Обычный `pytest` этот файл пропускает, поэтому без замера порча не видна.

Правка не должна менять вход (перенос, соседняя проверка) — это доказывается бесплатно: тот же файл на старом и
новом коде с заглушкой `claude` в PATH, которая пишет аргументы и stdin в файл, и `diff -r` записей. Совпали
45 из 45 — платный замер не нужен (A-33).

Часть фикстур (базовый замер новых) — `-o disable_test_id_escaping_and_forfeit_all_rights_to_community_support=true
-k <слово из имени фикстуры>`: имена кириллицей, без флага pytest экранирует их в `\uXXXX`, и `-k` не находит ничего.

Новой фикстуре сначала сними «до» на нетронутом промпте: проходит и так — она ничего не проверяет.
Правило, устаревшее грубо (скорость, число вызовов), ревьюер ловил без указания в промпте, 9 из 9, а
«автотестов нет» при диффе с тестами пропускал, 3 из 3 (A-31).

`touches()` читает `paths:` как площадка, по правилам gitignore; «Мои пути» пунктов — `segments()`, там
`*.py` — только корень. После правки `touches()` или `rule_paths()` —
`MAST_LIVE=1 python3 -m pytest tests/test_rules_live.py -v -s`: 2 вызова, 10 секунд.
