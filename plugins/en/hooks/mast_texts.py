# Сгенерировано tools/sync_plugins.py из hooks/mast_texts.py — правь там, здесь затрётся
"""Тексты `mast` на двух языках: ключ — (ru, en). Язык выбирает `mast.say()`."""

T = {
    "usage": ("использование: mast start X-N [--model opus|sonnet] [--advisor M] [--force \"причина\"] "
              "[--no-push] [\"хвост\"] | mast merge X-N [--no-push] [--review-timeout <секунды>] | mast status | "
              "mast hold <ресурс> <минуты> \"<зачем>\" | mast free <ресурс> [имя упавшей сессии]; "
              "лимит ревью без флага — MAST_REVIEW_TIMEOUT, целое число секунд",
              "usage: mast start X-N [--model opus|sonnet] [--advisor M] [--force \"reason\"] "
              "[--no-push] [\"tail\"] | mast merge X-N [--no-push] [--review-timeout <seconds>] | mast status | "
              "mast hold <resource> <minutes> \"<why>\" | mast free <resource> [name of a fallen session]; "
              "without the flag the review limit is MAST_REVIEW_TIMEOUT, a whole number of seconds"),
    "refused": ("Отказ, ничего не изменено: ", "Refused, nothing changed: "),
    "main_copy": ("mast {c} запускается из основной копии, а не из worktree",
                  "mast {c} runs from the main copy, not from a worktree"),
    "no_roadmap": ("нет ROADMAP.md в корне репозитория", "no ROADMAP.md at the repository root"),
    "no_item": ("{i}: строки нет в ROADMAP.md", "{i}: no such line in ROADMAP.md"),
    "not_in_work": ("{i}: пункт не «в работе»", "{i}: the item is not in progress"),
    "no_branch": ("{i}: нет ветки {b}", "{i}: no branch {b}"),
    "dirty": ("незакоммиченные правки в {f} — закоммить или убери", "uncommitted changes in {f} — commit or drop them"),
    "empty": ("в {b} нет новых коммитов — уже влита?", "{b} has no new commits — already merged?"),
    "not_ff": ("{b} — не fast-forward от HEAD: сессия пункта делает rebase на свежий main",
               "{b} is not a fast-forward of HEAD: the item session rebases onto a fresh main"),
    "foreign": ("в диапазоне чужие коммиты: {c}", "foreign commits in the range: {c}"),
    "touched": ("ветка правит {f} — их правит только основная копия, запись — в последний коммит",
                "the branch edits {f} — only the main copy does, entries go in the last commit"),
    "no_crit": ("в последнем коммите {b} нет «Готово когда»", 'the last commit of {b} has no "Done when"'),
    "not_verbatim": ("в последнем коммите {b} нет критерия из ROADMAP.md дословно: {c}",
                     "the last commit of {b} lacks the ROADMAP.md criterion verbatim: {c}"),
    "no_measure": ("в последнем коммите {b} нет замеров «было → стало»",
                   'the last commit of {b} has no "before → after" measurements'),
    "no_thesis": ("в последнем коммите {b} нет абзаца «Тезис:» для DONE.md",
                  'the last commit of {b} has no "Thesis:" paragraph for DONE.md'),
    "no_brief": ("в последнем коммите {b} нет блока «Справка:» для человека",
                 'the last commit of {b} has no "Brief:" block for the human'),
    "long_brief": ("справка в последнем коммите {b} — {n} символов при пределе {t}",
                   "the brief in the last commit of {b} is {n} characters, the limit is {t}"),
    "brief": ("Справка:\n{b}", "Brief:\n{b}"),
    "files": ("Файлы:\n{s}", "Files:\n{s}"),
    "resume": ("Вопрос сессии: `{c}`", "Ask the session: `{c}`"),
    "ask_hot": ("Вопрос сессии: `claude attach {id}` — из кэша до {t}, позже — `{c}`",
                "Ask the session: `claude attach {id}` — from the cache until {t}, later — `{c}`"),
    "no_session": ("Сессии пункта нет — спросить некого", "No item session — nobody to ask"),
    "swept": ("{i}: час после вливания прошёл — сессия, worktree и ветка убраны",
              "{i}: the hour after the merge is over — session, worktree and branch removed"),
    "earlier": ("Часть работы раньше в main: {c}", "Part of the work was in main earlier: {c}"),
    "lint": ("после вливания линт нашёл бы: {e}", "after the merge the lint would report: {e}"),
    "v_ok": ("ок", "ok"),
    "v_refuse": ("отказ", "refused"),
    "v_unsure": ("не уверен", "unsure"),
    "review": ("ревью: {v} · {t} токенов", "review: {v} · {t} tokens"),
    "no_tests": ("тесты не запускались: в `.claude/mast.md` нет строки `Тесты: <команда>`",
                 "tests were not run: `.claude/mast.md` has no `Tests: <command>` line"),
    "tests_green": ("тесты: `{c}` зелёные, {s} с", "tests: `{c}` are green, {s} s"),
    "tests_red": ("тесты: `{c}` красные, код {n}, {s} с\n{o}\nВерни сессии {i} через SendMessage: «Тесты ветки "
                  "красные: `{c}`. Исправь, прогони весь набор тестов и напиши, что готов»",
                  "tests: `{c}` are red, exit code {n}, {s} s\n{o}\nSend the {i} session via SendMessage: \"The "
                  "branch tests are red: `{c}`. Fix it, run the whole test suite and report ready.\""),
    "tests_late": ("тесты не уложились в {t} с: `{c}`\n{o}\nПрогон остановлен. Лимит — строка `Лимит тестов: <с>` "
                   "в `.claude/mast.md`; тесты и ревью вместе дольше 10 минут — запускай `mast merge` фоном: "
                   "Bash держит команду не дольше",
                   "the tests did not fit in {t} s: `{c}`\n{o}\nThe run is stopped. The limit is the "
                   "`Tests limit: <s>` line in `.claude/mast.md`; if the tests and the review together take over "
                   "10 minutes, run `mast merge` in the background: Bash holds a command no longer"),
    "plan_refused": ("`{f}` ветки не готов к вливанию:\n- {l}\nВерни это сессии {i} через SendMessage: пусть поправит "
                     "файл, закоммитит — последним снова коммит «готов» — и напишет, что готов",
                     "`{f}` of the branch isn't ready to merge:\n- {l}\nSend this to the {i} session via SendMessage: "
                     "it fixes the file, commits — the \"ready\" commit goes last again — and reports ready"),
    "plan_empty": ("нет раздела «Требования» или он пуст. По строке на всё, что обещали пункт и план:\n\n"
                   "## Требования\n\n- R1. <что должно быть> — `<команда, которая это проверяет>`\n"
                   "- R2. <что видно только человеку> — глазами: <что открыть и что увидеть>\n",
                   "the \"Requirements\" section is missing or empty. One line for everything the item and the plan "
                   "promised:\n\n## Requirements\n\n- R1. <what must hold> — `<command that checks it>`\n"
                   "- R2. <what only a human can see> — by eye: <what to open and what to see>\n"),
    "plan_odd": ("требование без номера: {l} — вид строки: `- R1. <что должно быть> — <проверка>`",
                 "a requirement without a number: {l} — the line looks like `- R1. <what must hold> — <check>`"),
    "plan_no_check": ("нет проверки: {l}. Строка требования кончается командой в обратных кавычках после тире — одной, "
                      "несколько соединяет `&&` — или словами `глазами: <что открыть и что увидеть>`",
                      "no check: {l}. A requirement line ends with a command in backticks after a dash — a single one, "
                      "`&&` joins several — or with `by eye: <what to open and what to see>`"),
    "plan_prod": ("{r}: прод-команда `{c}` — `mast merge` таких не запускает. Проверь то же без прода или запиши "
                  "`глазами: <что посмотреть>`",
                  "{r}: prod command `{c}` — `mast merge` doesn't run those. Check the same without prod or write "
                  "`by eye: <what to look at>`"),
    "plan_lines": ("«{h}» — строки {l}", "\"{h}\" — lines {l}"),
    "plan_tasks": ("открытых задач {n}: {l}. Сделана — `[x]`, отпала — `- [ ] ~~задача~~ — причина`",
                   "open tasks, {n}: {l}. Done — `[x]`, dropped — `- [ ] ~~task~~ — reason`"),
    "req_red": ("{r}: `{c}` — код {n}, {s} с\n{o}\nВерни сессии {i} через SendMessage: «Требование {r} не выполнено: "
                "`{c}`. Исправь, прогони команды всех требований и весь набор тестов и напиши, что готов»",
                "{r}: `{c}` — exit code {n}, {s} s\n{o}\nSend the {i} session via SendMessage: \"Requirement {r} is "
                "not met: `{c}`. Fix it, run the commands of all requirements and the whole test suite and report "
                "ready.\""),
    "req_late": ("{r}: `{c}` не уложилась в {t} с\n{o}\nПрогон остановлен. Лимит общий с тестами — строка `Лимит "
                 "тестов: <с>` в `.claude/mast.md`; проверки и ревью вместе дольше 10 минут — запускай `mast merge` фоном",
                 "{r}: `{c}` did not fit in {t} s\n{o}\nThe run is stopped. The limit is shared with the tests — the "
                 "`Tests limit: <s>` line in `.claude/mast.md`; if the checks and the review together take over 10 "
                 "minutes, run `mast merge` in the background"),
    "reqs": ("требования: {n}", "requirements: {n}"),
    "green": ("{s} с", "{s} s"),
    "reqs_eyes": ("Проверить глазами:\n{l}", "Check by eye:\n{l}"),
    "tests_where": ("проверки запускать негде: worktree `.claude/worktrees/{i}` нет или он не на вершине {b}. Нет — "
                    "`git worktree add .claude/worktrees/{i} {b}`, есть — сессия {i} переключает его на свою ветку",
                    "nowhere to run the checks: worktree `.claude/worktrees/{i}` is missing or not at the tip of {b}. "
                    "Missing — `git worktree add .claude/worktrees/{i} {b}`, present — the {i} session switches it "
                    "back to its branch"),
    "tests_dirty": ("в worktree {i} незакоммиченное: {f} — проверки увидели бы не то, что вливается. Сессия {i} "
                    "коммитит или убирает это; файл оставил сам прогон — ему место в `.gitignore`",
                    "uncommitted in the {i} worktree: {f} — the checks would see something other than what is "
                    "merged. The {i} session commits or drops it; if the run itself left the file, it belongs in "
                    "`.gitignore`"),
    "edited": ("пока шли тесты и ревью, изменился {f} — закоммить правку, сессия пункта сделает rebase, и повтори",
               "{f} changed while the tests and the review were running — commit the edit, the item session "
               "rebases, then retry"),
    "no_verdict": ("нет вердикта ревью — без него не вливаю: {e}", "no review verdict — not merging without one: {e}"),
    "big_diff": ("{i}: дифф {m} МБ — ревью может не уложиться в {t} с. Лимит — "
                 "`--review-timeout <с>` или MAST_REVIEW_TIMEOUT; больше 600 с — запускай фоном: "
                 "Bash держит команду не дольше 10 минут",
                 "{i}: the diff is {m} MB — the review may not fit in {t} s. The limit is "
                 "`--review-timeout <s>` or MAST_REVIEW_TIMEOUT; above 600 s run it in the background: "
                 "Bash holds a command for 10 minutes at most"),
    "timed_out": ("ревью не уложилось в {t} с, дифф — {m} МБ. Повтори с лимитом больше — "
                  "`mast merge {i} --review-timeout <с>` или MAST_REVIEW_TIMEOUT; больше 600 с — фоном: "
                  "Bash держит команду не дольше 10 минут",
                  "the review did not fit in {t} s, the diff is {m} MB. Retry with a longer limit — "
                  "`mast merge {i} --review-timeout <s>` or MAST_REVIEW_TIMEOUT; above 600 s in the background: "
                  "Bash holds a command for 10 minutes at most"),
    "review_refused": ("{r} — {w}\nВерни сессии {i} через SendMessage: «Ревью отказало: {w}. Исправь, сделай "
                       "rebase, прогони весь набор тестов и напиши, что готов»",
                       "{r} — {w}\nSend the {i} session via SendMessage: \"The review refused: {w}. Fix it, "
                       "rebase, run the whole test suite and report ready.\""),
    "slot": ("ждёт человека: ревью не уверено — {q}", "waiting on human: review unsure — {q}"),
    "slot_commit": ("[{i}] ждёт человека: ревью не уверено", "[{i}] waiting on human: review unsure"),
    "slot_body": ("{r} — {w}\nвопрос ревью: {q}\nотпечаток диффа: {p}", "{r} — {w}\nreview question: {q}\ndiff fingerprint: {p}"),
    "unsure": ("{r} — {w}\n{i} не влит: слот «ждёт человека» закоммичен ({h}). Спроси человека: «{q}» "
               "«Вливай» — замени слот на `решил человек: <ответ>`, закоммить и отправь сессии {i} через "
               "SendMessage: «сделай rebase на свежий main и прогони весь набор тестов»; «не вливай» или "
               "«поправь» — сними слот и отдай ответ сессии",
               "{r} — {w}\n{i} not merged: the \"waiting on human\" slot is committed ({h}). Ask the human: \"{q}\" "
               "\"Merge\" — replace the slot with `human decided: <answer>`, commit and send the {i} session via "
               "SendMessage: \"rebase onto a fresh main and run the whole test suite\"; \"don't merge\" or "
               "\"fix it\" — drop the slot and pass the answer to the session"),
    "no_answer": ("{i} ждёт человека, а ответ не записан — «вливай» пишется слотом `решил человек: <ответ>` "
                  "вместо `ждёт человека`",
                  "{i} is waiting on human and no answer is recorded — \"merge\" goes in as the slot "
                  "`human decided: <answer>` in place of `waiting on human`"),
    "decided": ("вопрос ревью: {q}\nрешил человек: {a}", "review question: {q}\nhuman decided: {a}"),
    "commit_failed": ("мердж сделан, файлы записаны, но коммит не прошёл: {e}\nЗакоммить: git commit -F {m} -- {f}",
                      "merged and files written, but the commit failed: {e}\nCommit: git commit -F {m} -- {f}"),
    "closed": ("[{i}] закрыт", "[{i}] closed"),
    "merged": ("{i} влит: `{r}`", "{i} merged: `{r}`"),
    "rebase": ("{i}: ветку сдвинул мердж {m} — отправь сессии {i} через SendMessage: «{m} в main. "
               "Сделай git rebase на свежий main и прогони весь набор тестов, прежде чем писать, что готов.»",
               "{i}: the merge of {m} moved its branch — send the {i} session via SendMessage: \"{m} is in main. "
               "Rebase onto a fresh main and run the whole test suite before reporting ready.\""),
    "deploy": ("{i}: в `.claude/mast.md` объявлен прод — отправь сессии {i} через SendMessage: «{i} влит. "
               "Если пункт требует выкладки — выложи по процедуре проекта и пришли проверку.»",
               "{i}: `.claude/mast.md` declares prod — send the {i} session via SendMessage: \"{i} is merged. "
               "If the item needs a deploy, deploy it per the project's procedure and send back the check.\""),
    "pushed": ("push: {r}", "push: {r}"),
    "no_push": ("push пропущен: {w}", "push skipped: {w}"),
    "no_upstream": ("у ветки нет upstream", "the branch has no upstream"),
    "push_failed": ("push не прошёл: {e}", "push failed: {e}"),
    "cleanup": ("уборка {i}: {w}", "cleanup of {i}: {w}"),
    "waited": ("Ждали {i}: {l} — их живым сессиям: «{i} в main, сделай rebase»",
               "Waited on {i}: {l} — tell their live sessions: \"{i} is in main, rebase\""),
    "ready": ("Готовы к взятию: {l}", "Ready to take: {l}"),
    "inbox": ("В docs/roadmap/inbox/ файлов: {n} — разбери", "Files in docs/roadmap/inbox/: {n} — triage them"),
    "live": ("{i} в работе: сессия `{n}` {s}", "{i} in progress: session `{n}` {s}"),
    "attach": (" · `claude attach {id}`", " · `claude attach {id}`"),
    "abandoned": ("{i} брошен: в работе, а живой сессии `{n}` нет", "{i} abandoned: in progress, but no live session `{n}`"),
    "respawn": ("; последняя {id} — `claude respawn {id}`, затем `claude attach {id}`",
                "; the last one is {id} — `claude respawn {id}`, then `claude attach {id}`"),
    "orphan": ("сирота: worktree `.claude/worktrees/{i}`, а пункта {i} «в работе» нет — не удаляй сам, "
               "там могут быть незакоммиченные правки",
               "orphan: worktree `.claude/worktrees/{i}`, but item {i} is not in progress — don't delete it "
               "yourself, it may hold uncommitted changes"),
    "stray": ("лишняя: живая сессия `{n}` ({id}) не ведёт ни один пункт «в работе» — держит имя, "
              "новая сессия пункта получит суффикс",
              "stray: live session `{n}` ({id}) runs no in-progress item — it holds the name, "
              "a new session for the item gets a suffix"),
    "quiet": ("{i} тихо: без коммита {m} мин при пороге {t} — пометка, а не приговор: спроси сессию",
              "{i} quiet: no commit for {m} min, threshold {t} — a flag, not a verdict: ask the session"),
    "no_agents": ("сессии не сверены: нет `claude` или его вывод не JSON — брошенные и лишние не проверены",
                  "sessions not checked: no `claude` or its output isn't JSON — abandoned and stray not checked"),
    "hot": ("{i} закрыт, сессия открыта до {t} — `claude attach {id}`",
            "{i} closed, the session is open until {t} — `claude attach {id}`"),
    "cold": ("{i} закрыт, час прошёл", "{i} closed, the hour is over"),
    "gone": ("{i} закрыт, сессия остановлена", "{i} closed, the session is stopped"),
    "cold_ask": (" — вопрос: `{c}`", " — ask: `{c}`"),
    "cold_rm": (" · убрать: `claude rm {id}`", " · remove: `claude rm {id}`"),
    "waiting": ("ждёт человека — {w}", "waiting on human — {w}"),
    "dated": ("Дата сверки обновлена: {f}", "Check date updated: {f}"),
    "stale": ("правило `{r}` отстало: `checked: {c}`, а позже менялись файлы под его `paths:` — {n}, последний "
              "`{f}` ({d}). Прочти правило рядом с ними: неверное поправь, дату обнови",
              "rule `{r}` is behind: `checked: {c}`, but files under its `paths:` changed later — {n}, the latest "
              "`{f}` ({d}). Read the rule next to them: fix what is wrong, update the date"),
    "dead": ("правило `{r}`: под `{p}` из `paths:` не подходит ни один файл — правило по нему не приедет, "
             "поправь путь",
             "rule `{r}`: no file matches `{p}` in `paths:` — the rule never loads by it, fix the path"),
    "clean": ("Брошенных, сирот и лишних нет", "No abandoned items, orphans or strays"),
    "not_ready": ("{i}: не готов к взятию — статус «{s}», зависимости: {d}; очередь — roadmap_lint.py --ready",
                  "{i}: not ready to take — status \"{s}\", dependencies: {d}; the queue is roadmap_lint.py --ready"),
    "no_paths": ("{i}: нет «Мои пути» — пересечение с пунктами в работе не проверить",
                 "{i}: no \"My paths\" — overlap with items in progress can't be checked"),
    "overlap": ("«Мои пути» пересекаются с пунктами в работе: {l} — параллельно их не запускают; "
                "решил человек — --force \"причина\"",
                "\"My paths\" overlap items in progress: {l} — they don't run in parallel; "
                "if the human decided otherwise — --force \"reason\""),
    "no_dispatch": ("{m} без .claude/rules/dispatch.md: файла нет — всё идёт на opus",
                    "{m} without .claude/rules/dispatch.md: no file — everything runs on opus"),
    "opus_zone": ("{m} на opus-зоне: {z} — эти пути ведёт только opus",
                  "{m} on an opus zone: {z} — these paths are opus only"),
    "fable_sonnet": ("советник fable у {m}: его унаследуют субагенты, выйдет дороже opus — советник opus",
                     "advisor fable for {m}: subagents inherit it, costlier than opus — use advisor opus"),
    "tail": ("хвост промпта {n} символов при пределе {t}: в нём только координация — что сдвинулось "
             "в main; контекст разговора с человеком — в описание строки, общие ресурсы — на табло, `mast hold`",
             "prompt tail is {n} characters, the limit is {t}: coordination only — what moved in main; "
             "the context of the conversation goes in the line's description, shared resources go on the "
             "board, `mast hold`"),
    "name_taken": ("имя {i} держит живая сессия {id} — брошенный пункт? mast status",
                   "live session {id} holds the name {i} — an abandoned item? mast status"),
    "branch_taken": ("ветка {b} уже есть — след прошлого захода? mast status",
                     "branch {b} already exists — left from an earlier run? mast status"),
    "row": ("🔨 в работе · `worktree-{i}` · сессия `{i}` · с {d}",
            "🔨 in progress · `worktree-{i}` · session `{i}` · since {d}"),
    "taken": ("[{i}] взят в работу · {m}", "[{i}] taken into work · {m}"),
    "started": ("{i} взят в работу · {m}: {h}", "{i} taken into work · {m}: {h}"),
    "prompt": ("Веди пункт {i} по скиллу {p}:managing-roadmap-items: строка в ROADMAP.md. "
               "Первым шагом — базовый замер.",
               "Drive item {i} per skill {p}:managing-roadmap-items: its line in ROADMAP.md. "
               "First step — the baseline measurement."),
    "alone": ("Соседей по путям в работе нет.", "No neighbors on nearby paths in progress."),
    "neighbors": ("Соседи по путям в работе: {l} — договаривайся напрямую.",
                  "Neighbors on nearby paths in progress: {l} — negotiate directly."),
    "neighbor": ("{i} (сессия `{n}`)", "{i} (session `{n}`)"),
    "dont_push": ("Не пушь: rebase на локальный {b}.", "Don't push: rebase onto the local {b}."),
    "no_sid": ("mast {c} зовёт сессия Claude Code: нет CLAUDE_CODE_SESSION_ID — чью запись вести, не видно",
               "mast {c} is called by a Claude Code session: no CLAUDE_CODE_SESSION_ID, so whose entry it is is unknown"),
    "held": ("`{r}` твой до {t}. Закончил — сразу `{c}`; нужно дольше — снова `mast hold`, срок пойдёт заново",
             "`{r}` is yours until {t}. Done — run `{c}` right away; need longer — `mast hold` again, the time restarts"),
    "others": ("\nДругие сессии держат ресурсы под другими именами:\n{l}\nСреди них этот же ресурс — сними свою "
               "запись, `{c}`, и займи под тем именем",
               "\nOther sessions hold resources under other names:\n{l}\nIf one of them is this same resource, drop "
               "your entry, `{c}`, and take it under that name"),
    "place": ("ты {k}-й в очереди. Опрашивать не нужно: освободится — тебе напишут (SendMessage), до этого ресурс "
              "не трогай и делай то, что от него не зависит. Срок выйдет, а сообщения нет — спроси держателя сам",
              "you are #{k} in the queue. No need to poll: once it is free you get a message (SendMessage); until "
              "then leave the resource alone and do what doesn't depend on it. If the time passes with no message, ask the holder"),
    "holder": ("`{r}`: держит `{n}` до {t} — {w}", "`{r}`: held by `{n}` until {t} — {w}"),
    "queued": ("`{r}`: {k}-й в очереди `{n}`, на {m} мин — {w}", "`{r}`: #{k} in the queue `{n}`, for {m} min — {w}"),
    "overdue": (" · срок вышел {m} мин назад", " · overdue by {m} min"),
    "fallen": (" · сессии больше нет: проверь, что она ничего не оставила на ресурсе, и сними запись — `{c}`",
               " · its session is gone: check it left nothing running on the resource, then drop the entry — `{c}`"),
    "freed": ("`{r}` свободен, очереди нет", "`{r}` is free, nobody is waiting"),
    "left": ("Запись на `{r}` снята", "The entry for `{r}` is dropped"),
    "next": ("`{r}` освобождён. Следующий — `{n}`, его срок — до {t}", "`{r}` is released. Next is `{n}`, its time runs until {t}"),
    "tell": (". Напиши ему сейчас через SendMessage: «`{r}` твой до {t}»",
             ". Message it now via SendMessage: \"`{r}` is yours until {t}\""),
    "no_hold": ("такой записи нет на `{r}` — табло покажет `mast status`",
                "no such entry for `{r}` — `mast status` shows the board"),
    "not_fallen": ("`{n}` ещё работает, или список сессий недоступен — её запись не снимают, ей пишут через SendMessage",
                   "`{n}` is still running, or the session list is unavailable — don't drop its entry, message it via SendMessage"),
    "start_failed": ("строка {i} помечена и закоммичена ({h}), а сессия не запустилась: {e}\nЗапусти: {c}",
                     "the {i} line is marked and committed ({h}), but the session didn't start: {e}\nRun: {c}"),
}
