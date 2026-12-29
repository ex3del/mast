# Changelog

*Read this in Russian: [CHANGELOG.ru.md](CHANGELOG.ru.md)*

## 4.2.0 — 2026-12-29

### Merging

- `mast merge` runs the branch's tests itself — before the review, in the item's worktree. Red tests are a refusal with the command and the tail of the output, and no review is spent on such a branch. "The whole suite is green" used to be the session's word. Declare your project's command as a `Tests: <command>` line in `.claude/mast.md`, or run `/mast:init-project`: it proposes the line from the project's files. Without the line merging works as before, and the output and the closing commit say that the tests were not run.
- The command and the result of the run go into the item's closing commit.
- A run longer than the limit is stopped, and the refusal names the limit. The default is 600 s; the `Tests limit: <seconds>` line in the same file changes it.
- With tests declared, an uncommitted file in the item's worktree is a refusal: with a forgotten `git add` the tests are green for the session, but `main` never gets the file. Add files the run itself leaves behind to `.gitignore`.
- An edit to `ROADMAP.md`, `DONE.md` or `TECH_DEBT.md` made while the tests and the review are running is no longer overwritten: `mast merge` refuses and names the file.
- `mast merge` checks the branch's `STATUS.md` before the review: every line of its "Requirements" section has a command that checks it, and `mast merge` runs that command itself; the plan has no open tasks. No command, a failed command or an open task is a refusal with the requirement's number or the task's line. Such a branch used to be merged: two of our own items were closed with a plan where not a single task was marked. The item session writes the section; items without a `STATUS.md` are merged as before.
- A requirement no command can check is marked `by eye: <what to open and what to see>`. It doesn't hold the merge, but it goes into the `mast merge` output and the closing commit, and the dispatcher forwards it to you. A task that fell away is `- [ ] ~~task~~ — reason`: without a reason it counts as open.
- `mast merge` doesn't run a prod command from a requirement and refuses: otherwise it would slip past the guard that keeps the dispatcher off prod.
- Items started before the update: the first merge of a branch whose `STATUS.md` has no "Requirements" section is refused and shows what to add.
- The dispatcher's "the merge is done, restart" hint no longer arrives while `mast merge` is still running in the background: Claude Code moves a command there once it exceeds its timeout, and merges with tests take longer.

### Project rules

- "How it works now" is a new section in `.claude/rules/<area>.md`: 5–10 lines on what the code does today. The item that changed the behavior writes or fixes it, and the example rule for new projects already has a place for it. If the section exists but is silent about the new behavior, the review refuses; a test branch like that used to pass 3 times out of 3. The review doesn't demand the section where there is none; speed and refactoring don't count.
- In the evening `mast status` no longer misses an edit that a colleague in an eastern time zone made the day after the rule's check date: the answer used to depend on the time of day.

### Roadmap

- An optional item line, `Unchanged:`, names the neighboring behavior the item must keep: "a new order is created as before". `My paths` limits the files, this line limits the behavior inside them. The reviewer sees it and refuses a branch that broke it, even if a test pins the breakage; the item session gets the line in its brief at the start and after `/compact`. Such a line after "Done when" used to count as part of the criterion, and `mast merge` demanded it verbatim in the commit.

## 4.1.0 — 2026-12-22

### Merging

- The review time limit can be changed: `mast merge X-N --review-timeout <seconds>` for one merge, the `MAST_REVIEW_TIMEOUT` environment variable for all of them; without them it is 600 s, as before. Run a limit above 10 minutes as a background command: Bash in Claude Code holds a command no longer than that.
- A review that didn't fit in the limit is refused with exactly that, the limit in seconds and the diff size in MB, instead of the generic "no review verdict".
- A diff above 1.5 MB gets a warning before the review starts: it may not fit in the default limit.
- The reviewer gets the list of the branch's files missing from its diff — `docs/roadmap/` and anything marked `linguist-generated` — and no longer refuses because it can't see them. On a test branch referring to an archived `STATUS.md` it used to refuse 3 times out of 3.
- A large branch on Windows no longer breaks the merge halfway: the closing commit's message goes in as a file, not as a command-line argument that ran out of length. If the commit fails for another reason, the message stays in the file and the output gives the `git commit -F <file>` command.

### Project rules

- The review before a merge refuses if the branch made a rule in `.claude/rules/` or `CLAUDE.md` false and didn't fix it: the refusal names the rule's file, what is outdated and what is true now. It used to pass when the outdated part was minor: a test branch that added tests next to a rule saying "there are no tests" passed 3 times out of 3.
- A rule's check date: add `checked: YYYY-MM-DD` to its header next to `paths:`, and `mast merge` updates it whenever a branch touched the rule's files. The plugin doesn't change rules without this line. The example rule for new projects already has the field, empty: fill in the date once the rule is written. An edit to such a rule left uncommitted in the main copy stops the merge before the review.
- `mast status` names rules whose files changed after the check date, and `paths:` patterns no file matches — the agent never gets such a rule.
- The reviewer gets every rule a session would get: `*.py` and `reports/*` now apply in subfolders too, and `paths:` can be comma-separated or in `[…]` — the way Claude Code itself reads them. Such rules used to miss the reviewer.

### Item sessions

- An item session no longer stops at a multiple-choice form: the hook denies `AskUserQuestion` in `.claude/worktrees/X-N/`, as it does for the dispatcher. The session asks as text and in a line to the dispatcher, and keeps doing the work that doesn't depend on the answer. One project had 54 such forms in 11 days, up to 22 in one session. In the main copy and in worktrees with other names forms work as before.
- `mast merge` finds a closed item's session whose process has already exited: it prints the command to ask it and keeps its worktree and branch for an hour. It used to say "No item session", and the next command started the cleanup right away.
- After the hour such a session is removed completely, with its worktree and branch. The cleanup used to hit the exited session's lock and repeat on every command with a git error. The first successful `mast merge` or `mast start` removes closed items' worktrees and branches that got stuck this way on earlier versions.
- "Session, worktree and branch removed" is printed only when they are; otherwise you get the reason instead.

### Parallel sessions

- While another session is working in the same copy of the project, the hook denies `git commit`, `git stash`, `git checkout` and `git rebase` and names that session: such a command sweeps up, hides or rolls back its uncommitted files. The rule used to be text only. Idle sessions and sessions in their own worktrees don't get in the way, `git stash list` and `show` always pass.
- Once agreed, the command goes through: as is when the neighbor has finished its turn, with the mark `MAST_AGREED=…` before `git` when it keeps working; the refusal has the ready line.
- Item sessions split a shared resource — a staging box, a GPU, a test database — themselves: `mast hold <resource> <minutes> "<why>"` takes it or gets in line and names the holder, the time and your place, `mast free <resource>` releases it and names the next session, which the current one messages itself. The dispatcher used to keep that queue in its messages: in one project over three months it took about 55 of its 371.
- Restart the dispatcher after the update: sessions started by one opened before it inherit its old `mast`, without `hold` and `free`.
- `mast status` prints the board of shared resources and marks overdue entries and entries of fallen sessions. It doesn't erase them: a fallen session's entry goes with `mast free <resource> <name>` once you've checked that nothing is left on the resource.
- Hooks on `git stash`, `checkout` and `rebase` now take 87 ms instead of 29, on `git commit` — 87 ms instead of 83; other commands are as before.

## 4.0.0 — 2026-09-28

Build 3.3.2 already reached you as a marketplace auto-update, without a changelog: it brought the
"waiting on human" slot, a task instead of a plan, and the rule on self-contained messages.
Builds 3.3.3–3.3.31 were never published — everything from them is in 4.0.0 and described below.

### Dispatcher

- The dispatcher sets the task and no longer writes the plan: the item's session creates its plan and `STATUS.md`; the dispatcher provides the item's line with a description, paths, and the "Done when" criterion.
- Context from the conversation with you — why the item exists, what was rejected, what the constraints are — goes into the item's line: the line survives a session restart, the start prompt doesn't.
- The session start prompt is a short template: item number, skill, path neighbors.
- The dispatcher asks you in a plain message, not a modal: the plugin's hook denies it `AskUserQuestion`, which held up merges and session messages until you answered.
- The hook recognizes the dispatcher by the session name `<project>-dispatch`; the fallback is the environment variable `MAST_ROLE=dispatcher`.
- While the answer is pending, the item's line carries `waiting on human: <question>` and the item keeps working; `grep 'waiting on human' ROADMAP.md` lists everything waiting on you.
- The hook denies the dispatcher Edit/Write in the main copy outside `ROADMAP.md`, `docs/roadmap/`, and `TECH_DEBT.md`: a small fix goes to a subagent in its own worktree, and the dispatcher merges its branch.
- The dispatcher is always an interactive terminal session: the platform won't let a background one (`claude --bg`) edit the main copy, not even `ROADMAP.md`.
- Item sessions coordinate with each other directly; the dispatcher gets findings and "done".
- A message to you stands on its own: it makes sense without knowing the item, with an example, options, and a recommendation; an item number only comes with a note on what the item is.
- The dispatcher doesn't forward a session's question or finding as is — it rewrites it by that rule.
- Ask about the current state ("what do you need from me") with `/btw`: the answer comes from the dispatcher's context and stays out of its history.
- The dispatcher doesn't go to prod: a hook denies the `<project>-dispatch` session commands to a server, a data store or an experiment tracker — `ssh`, `scp`/`rsync` to a host, `aws s3`, `mc`, `rclone`, `lakectl`, `clearml-*`, `kubectl`, `dvc push`/`pull`, `docker --context`/`-H` — and the patterns of the `Prod:` line in `.claude/mast.md`. The dispatcher checks prod state through a subagent — the hook lets its commands through, as it does for item sessions — and the dispatcher's context gets a summary instead of the whole output.

### Starting an item

- By default an item runs on `opus` with advisor `fable`; `--model sonnet` (with advisor `opus`) is the exception for an item that passed the downgrade.
- `mast start X-N` starts an item in one command from the main copy: the item's line becomes "in progress", a commit `[X-N] taken into work · <model>`, a push if the default branch has an upstream (`--no-push` skips it), and a background session; the last line of the output is `claude attach <id>`.
- The item's worktree is created from the local `main`, so it has the item's line even without a push; then the session's prompt says "don't push, rebase onto the local main".
- Before the start it refuses and changes nothing: the item isn't ready to take; its "My paths" overlap an item in progress — the human's approval is `--force "reason"`, and the reason goes into the commit; `--model sonnet` without `.claude/rules/dispatch.md` or on an opus zone (the zones from that file, plus `CLAUDE.md` and `.claude/**`); advisor `fable` for `sonnet`; a prompt tail longer than 300 characters; a live session holds the item's name or its branch already exists.
- The command builds the prompt: number, skill, path neighbors with their session names. The dispatcher adds only the tail: what moved in `main`, windows on shared resources.

### Merging

- `mast merge X-N` merges an item in one command from the main copy; it's available in Claude Code's Bash tool, since the plugin puts it on `PATH`.
- A fast-forward of the branch, then one commit: the thesis in `DONE.md`, the item's line removed from `ROADMAP.md`, debt entries from the branch's last commit added to `TECH_DEBT.md`.
- It refuses before merging and changes nothing if the branch isn't a fast-forward, has commits without the item's prefix, edits `ROADMAP.md`, `DONE.md`, or `TECH_DEBT.md`, or its last commit lacks the verbatim criterion, "before → after" measurements, or the thesis.
- If part of the item's work was already in main — a second attempt or an edit in the main copy — `mast merge` merges anyway and lists those commits in the `DONE.md` thesis and the closing commit.
- If the default branch has an upstream, it pushes and deletes the merged branch on the remote; `--no-push` skips that.
- The branch's last commit carries a "Brief:" block for you — what was done, what changed for the user, what to check by eye, at most 800 characters; without it, or longer — a refusal. `mast merge` prints the brief, the list of files from `git diff --stat` and the command to ask the session, puts them in the closing commit, and the dispatcher forwards them to you right after the merge.
- The merged item's session lives for another hour — the Claude Code cache's lifetime: a question through `claude attach <id>` during that hour is read from the cache. The next `mast merge` or `mast start` removes it with its worktree and branch once an hour has passed since the session's last message — previously `mast merge` removed them at once. A branch that moved ahead after the merge is not deleted. While `main` isn't pushed, `claude rm` asks to confirm losing the branch's commits that exist on no remote: the cleanup confirms by itself when the branch is already merged and the worktree has nothing uncommitted.
- After the hour you ask the session with the command from the closing commit or `mast status` — `claude --resume <id> --fork-session`: it brings back the item's whole history, after the cleanup too. The first such question writes the session's whole context to the cache again. The transcript is kept as long as the Claude Code setting `cleanupPeriodDays` says — 30 days by default.
- It merges only the named item; for sessions whose branches the merge moved, it prints a ready "rebase" message, plus which items were waiting on this one and which are now ready to take.
- Before merging it calls a reviewer without the item's history: a separate `claude -p` with no plugins, tools, `STATUS.md` log or intermediate commits sees the diff, the item's whole line — the task, the human's decisions, "Done when" — and the "ready" message. `ok` — it merges; `refused` — it changes nothing and prints the reasons for the item's session; no verdict — it doesn't merge. Edits to `.claude/`, `CLAUDE.md` and skills get a stricter review.
- The reviewer gets the project rules — the ones a session editing the diff's files would get: the project `CLAUDE.md`, `.claude/rules/` with no `paths:` or with matching ones, the global `~/.claude/CLAUDE.md`. A broken rule — a refusal; what you decided in the item's line the reviewer doesn't ask again; a measurement claimed in "ready" with no test in the diff checking it — not `ok`.
- A number from "Done when" that no test can check — time, a share on real data, a live check of the installed build — the reviewer accepts without asking you if the diff holds the measuring script or live test that produced it and the script measures what is claimed. The script measures something else — a refusal; no script — a question to you, as before. The item session skill says to put such a script in the branch outside `docs/roadmap/`: the reviewer doesn't see that folder.
- Files marked `linguist-generated` in `.gitattributes` (lock files, build output) are not sent to the reviewer: there is nothing to check in them, and they eat a lot of tokens.
- The reviewer is unsure — the script gives the item `waiting on human: <the reviewer's question>` in a separate commit. You answered "merge" — the dispatcher replaces the slot with `human decided: <answer>`, and `mast merge` merges without a new review while the diff is the same; the question and the answer stay in the closing commit.
- With a `Prod:` line in `.claude/mast.md`, `mast merge` prints an assignment for the merged item's session: "if the item needs a deploy, deploy it per the project's procedure and send back the check"; the dispatcher forwards it like "rebase".

### Session check

- `mast status` checks everything in one command, from the main copy or from an item's worktree; it changes nothing. It cross-checks in-progress items, worktrees, and this project's sessions from `claude agents`, and names the mismatches: an abandoned item (no live session — with a `claude respawn <id>` command), an orphaned worktree, a stray session named after an item. Other projects' sessions on the machine stay out of the check.
- For every live item session — a ready `claude attach <id>` command.
- A session that finished its turn and waits for a prompt no longer counts as abandoned: an abandoned one is a session whose process has ended. One that died on an API disconnect, whose state Claude Code still shows as `blocked`, is abandoned too, not "in progress".
- A closed item whose session isn't removed yet — a line "X-N closed, the session is open until HH:MM" with `claude attach <id>`, after the hour — the command to ask it and `claude rm <id>`. Its worktree isn't an orphan, a session named after a closed item isn't a stray; `mast status` still removes nothing.
- An item session with no commit for longer than a threshold gets flagged, but nothing is blocked. The threshold is the line `Silence threshold: 30 min` in `.claude/mast.md`, 30 minutes without it; it counts from the item's last commit or the session's restart, whichever is later.
- The same output lists the items waiting on your answer and the number of files in `docs/roadmap/inbox/`.

### Brief after `/compact`

- After `/compact` an item session in `.claude/worktrees/X-N` gets its item's line from the main copy's `ROADMAP.md` in context — the header, "My paths" and "Done when" verbatim — and the path to `STATUS.md`. Before, after the context was compacted, the model recalled the item and its criterion on its own.
- The `<project>-dispatch` dispatcher gets its role with pointers to the skills and the output of `mast status` after `/compact`.
- The brief comes on any session start and is at most 1500 characters; a session with no role and outside an item's worktree doesn't get it.
- After `mast merge` a dispatcher whose context exceeds 500k tokens gets a hint: restart with `/clear`. A restart loses nothing — the brief brings back the role and `mast status` — while a long context is reread on every turn, and auto-compaction retells the conversation mid-work. The hint blocks nothing. The threshold is the line `Restart threshold: <k tokens>` in `.claude/mast.md`: 500k is measured on a 1M-token window; for a model with a smaller window, set it below that model's auto-compaction.

### Roadmap lint

- It catches edits to `ROADMAP.md` and `DONE.md` made from the shell — `sed`, `perl`, a Python script — not just through Edit/Write; the complaint arrives after the command, once per edit.
- It refuses `git commit` when the commit introduces a new format violation into the roadmap.
- New slot at the end of an item's line — `· waiting on human: <question>`: a slot without a question is an error, and `roadmap_lint.py --waiting ROADMAP.md` lists such items.
- No more false "item number taken, already in DONE.md" complaint when closing an item: `mast merge` writes the archive and the roadmap in one commit.

### Project settings

- The plugin's settings for a project live in their own file, `.claude/mast.md`: the silence and restart thresholds, the commands the project considers prod. It isn't loaded into sessions' context; only the plugin's scripts read it. `.claude/rules/dispatch.md` now declares only the `opus` zones: before, a file created for the sake of a threshold silently allowed `sonnet` for items as well.
- `/mast:init-project` offers `.claude/mast.md` with its own question and a `Prod:` line built from what it found in the project's files: ssh hosts in scripts, `s3://` and `aws s3` in the `Makefile`, `clearml`, `lakectl`, `kubectl`, `docker --context` in CI. Nothing beyond what was found — you add whatever it missed. In a project where the whole scaffold is already in place, the command offers only this file.

### Session guards

- A hook denies edits to `ROADMAP.md`, `docs/roadmap/DONE.md`, and `TECH_DEBT.md` in an item's worktree: only the main copy edits them, and an edit on the branch used to surface as a rebase conflict or a `mast merge` refusal. The reason says where to write instead: the line, debt, a finding — to the dispatcher; the thesis and debt for the archive — in the last commit.
- A `git commit` from a worktree that carries these files is refused, with the command to restore them.
- In a project with `ROADMAP.md` superpowers plans and specs don't go to `docs/superpowers/`: the hook denies the write and names the item's path — `docs/roadmap/<X-N>/STATUS.md`, with the spec next to it.
- A hook denies `git merge` of an item branch (`worktree-X-N`) and points to `mast merge X-N`; the dispatcher's subagent branches (`worktree-agent-*`) still merge with `git merge --ff-only`.
- The guards apply to every session, not only the dispatcher. On the history of two projects — 28,539 edits and commands — there were 0 false denials.

### For contributors

- Method texts live only in `plugins/<lang>/locales/<lang>/`; the root `locales/` is gone, so there's no second copy.
- Hook code is edited in the root `hooks/`; the copies in the plugins are marked «Сгенерировано… правь там» ("generated… edit there"), and pre-commit and CI catch both drift and a missing mark.
- Copies, not symlinks: git on Windows checks a symlink out as a plain text file by default, and the hook crashes — details in `CONTRIBUTING`.
- `tools/serve_marketplace.py` tests a plugin install through the cache, the way it comes from GitHub, without pushing — the recipe is in `CLAUDE.md`.

### Cost

The hooks fire in every project where the plugin is enabled; each one starts `python3`. Medians on the developer's machine:

- an agent's shell command takes 15 ms longer (has the roadmap changed?); a git command or an external tool's command (`ssh`, `docker`, `curl`, `bash`…) 30 ms (plus the check before it runs: a commit, prod for the dispatcher); a command the platform can't parse (a `for` loop, `case`, `"$(…)"` in a compound command) up to 60 ms, since the platform calls all 15 handlers at once for it; 25 ms on average over 27k commands;
- a commit from a worktree takes 8 ms more (does it carry roadmap files?);
- Edit/Write takes 19 ms longer (the dispatcher role hook and the session guards).

The review in `mast merge` is one `opus` call per merge: 6–23 thousand tokens, median 13 thousand, and about 45 s when measured, 94 thousand tokens and 3 min live on a large branch (about 1000 diff lines); the token count is in the output and in the closing commit.

Asking the session after the hour first writes its whole context to the cache, then within the hour it's read from the cache.

### Known limitations

- The lint hooks haven't been tried live on Windows without Git Bash (PowerShell), only in tests.
- The dispatcher role after `/rename` hasn't been tried live (it survives `/clear` and `/compact`); if the hook loses it, use `MAST_ROLE=dispatcher`.
- `git commit` is refused over a new violation in the working-copy roadmap, even if the roadmap isn't being committed.
- The guard against `git merge` of an item branch reads the command text: a merge done another way (`git pull`, a script) gets past it.
- The dispatcher's prod-command hook runs only on commands that start with an external tool (`ssh`, `aws`, `docker`, `curl`, `bash`…): the project's own script that goes to prod by itself (`python scripts/…`, `DOCKER_CONTEXT=… python3 …`) and wrappers such as `timeout ssh`, `env … docker` get past it.
- A command the platform can't parse (a `for` loop, `case`, a function, `"$(…)"` in a compound command — 7.7% of commands) goes to all 15 Bash handlers at once, and identical handlers aren't merged: such a command is delayed by up to 60 ms, and the dispatcher gets 15 identical refusals in a row for such a prod command.
- Dropping an item is still manual, and the lint complains about the in-between state between the `ROADMAP.md` and `DONE.md` edits.
- `mast start` compares paths by pattern, not by file: two different masks in the same path segment (`*.py` and `test_*`) don't count as an overlap.
- The plugin can't be distributed through organization settings on claude.ai: the platform rejects a plugin with a top-level `bin/` directory. Install it from the GitHub marketplace.
