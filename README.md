<p align="center">
  <img src="assets/logo.svg" width="128" alt="MAST">
</p>

<h1 align="center">MAST</h1>

<p align="center">
  <img src="https://img.shields.io/badge/dynamic/json?url=https%3A%2F%2Fraw.githubusercontent.com%2Fex3del%2Fmast%2Fmain%2Fplugins%2Fen%2F.claude-plugin%2Fplugin.json&query=%24.version&label=version&color=0E2238" alt="version">
  <img src="https://img.shields.io/badge/Claude%20Code-%E2%89%A5%202.1.242-D97757" alt="Claude Code ≥ 2.1.242">
  <a href="LICENSE"><img src="https://img.shields.io/github/license/ex3del/mast?color=4F7CAC" alt="MIT"></a>
</p>

<p align="center"><i>Read this in Russian: <a href="README.ru.md">README.ru.md</a></i></p>

**MAST — Method for Agents, Sessions and Tasks.** A way to run a project with several
Claude Code agents so they don't get in each other's way, and what they build doesn't
drift apart.

The goal is development that runs as autonomously as possible. Several tasks move in
parallel while you work from **a single terminal**: you talk to one dispatcher session,
and it hands work out to agents, collects the results, talks to other sessions, turns to
a stronger model for advice, and comes to you only when a decision is yours to make.

## Where it came from

It started with the problems of ultracode mode: it launches dozens of agents at once, and there's no
keeping track of who's doing what or what's already done. The goal was the same reach,
but under control. The pieces turned up in other projects:

- **[beads](https://github.com/steveyegge/beads)** — tasks live in a tracker agents
  understand: what's free, what's taken, what's waiting on what. *But* it's a separate
  database (Dolt) with its own CLI, in embedded mode only one process writes to it, and
  tasks move out of the text next to the code — for a small project that's more
  machinery than benefit;
- **[Agent Teams](https://code.claude.com/docs/en/agent-teams.md)** — a dispatcher role,
  and agents that message each other, not just the human. *But* it's experimental and
  built as "a lead hands out work to subordinates": the lead can't change, one team per
  session, and teammates don't survive `/resume`;
- **[claude-squad](https://github.com/smtg-ai/claude-squad)** — every task gets its own
  working copy, so agents don't trample each other's files. *But* it's a separate program
  on top of tmux, and Claude Code now does worktrees and background sessions natively —
  an extra layer;
- **[superpowers](https://github.com/obra/superpowers)** — discipline around the code:
  plan first, then tests and implementation, then review.

One thing none of them had — **a single source of truth**. When agents write the code,
everything drifts: docs fall behind the code, decisions get forgotten, and the next
session undoes what was agreed yesterday. MAST organizes the work around documents that
grow as the work goes and can be trusted: the roadmap, the archive of what's done,
per-folder rules, debts with the condition for fixing them.

Later, some rules came from **[Ouroboros](https://github.com/razzant/ouroboros)** — a
system that rewrites its own rules: a recurring mistake gets caught by a check, not by
one more paragraph of instructions, and every fact has exactly one owner.

## How it works

1. **The rules arrive on their own.** The plugin injects a short core of rules into every
   session — nobody has to remind the agent.
2. **The scaffold.** `/mast:init-project` lays out the project's documents once:
   `CLAUDE.md`, the roadmap, the archive, per-folder rules.
3. **Work comes in items.** A task bigger than one session becomes a roadmap item with a
   measurable "Done when".
4. **The dispatcher.** One session in the main copy runs the roadmap: it decides what to
   take and starts a separate agent for each item.
5. **Each item gets its own copy.** The agent works in its own worktree and branch, so
   parallel items don't get in each other's way.
6. **Agents message each other.** Findings and "done" go to the dispatcher as messages
   instead of getting lost in someone's context. A resource all items share — a staging box, a
   GPU, a test database — they split themselves, by a queue: `mast hold` takes it or gets in line,
   `mast free` releases it and names the next one, `mast status` shows who holds what.
7. **Merge and archive.** The dispatcher merges a ready branch with one command, `mast merge`:
   it runs the branch's tests itself, and a red branch isn't merged whatever the session wrote.
   Neither is one with an open task or a failed check of a requirement from the plan.
   Then a reviewer with a clean context reads the diff, and you do when it's unsure; the closed
   item moves to the archive with its "before → after" measurements, and the sessions whose
   branches the merge has moved get a ready "rebase" text. Only the named branch is merged.
   The session writes you a brief — what was done and what to check by eye — the dispatcher
   forwards it right away, and for another hour the session answers your questions from the cache.
8. **Memory lives in documents.** Decisions, debts, and rules are written down next to the
   code, so the next session reads them instead of guessing.

### Documentation layers

Each document answers its own question, and every fact has one home.

**What we're doing**

- `ROADMAP.md` — the overall plan: open items only, each with a done-criterion that has a
  number, who drives it, and what it depends on. An optional `Unchanged:` line names the
  neighboring behavior the item must keep: break it, and the reviewer won't let the branch in.
- `docs/roadmap/<A-1>/STATUS.md` — the detailed plan of one item: requirements with the command that
  checks each, tasks, a step-by-step journal, issues, decisions made. It survives an agent restart; opened only when the item
  needs it.
- `docs/roadmap/inbox/` — agents' findings nobody has triaged yet.

**What we did and why**

- `docs/roadmap/DONE.md` — the archive of closed work: two lines per item — what changed,
  with a number, when, and in which commits. It answers "has this been done before?", and
  its "Dropped" subsection answers "was this tried and rejected?".
- `docs/adr/` — why it was done this way: for decisions that are costly to reverse. Such a
  decision also lives in a rule for the agent and in a test that fails if it's undone.
- `TECH_DEBT.md` — what was deliberately left crooked, and under what condition we fix it.

**Rules**

- `CLAUDE.md` — the project's passport: stack, commands, invariants. It loads into every
  session, so it stays under 200 lines; reference material lives in `docs/`.
- `.claude/rules/*.md` — agreements about a specific folder: they reach the agent only
  when it touches those files. To keep a rule from falling behind the code, add
  `checked: YYYY-MM-DD` to its header next to `paths:` — the day you checked it: `mast merge`
  updates the date when a branch touched those files and the reviewer confirmed the rule, and
  `mast status` names a rule whose files changed later. The reviewer compares a rule only with the
  branch's changes and won't find what was wrong before, so set the first date after reading the
  rule next to the code. The plugin doesn't touch rules without the field. A "How it works now"
  section in such a file is 5–10 lines on what the code does today: the item that changed the
  behavior writes or fixes it, and if the section is silent about the new behavior, the reviewer
  refuses.

A closed item reads top-down exactly as deep as you need: a line in the archive → the
item's journal → why it was decided that way → the code itself in `git diff`.

## What's inside

A Claude Code plugin that brings a particular way of working into your project: roadmap
items with measurable acceptance criteria, a worktree per item, a dispatcher for parallel
work, path-scoped rules, an archive of closed work. It never touches your global
`~/.claude/CLAUDE.md`, and it doesn't write to your project without asking first. Claude
Code itself records the plugin being enabled in your `settings.json` — the same
bookkeeping entry any plugin gets — but the method and its hooks never write there
themselves.

## Requirements

Claude Code **2.1.242 or newer**. Two things set that floor: `SendMessage` and
`ListAgents`, which the dispatcher and the parallel-session rules rely on,
reached all platforms in 2.1.234; and a dependency entry that names a
marketplace — which is how this plugin declares `superpowers` — is resolved
correctly from 2.1.242 on. `/mast:init-project` checks the running version
during its survey step and tells you if a part of the method won't work.

The plugin **depends on `superpowers@claude-plugins-official`** and Claude
Code installs it along with MAST: the item-session skill hands planning over
to `superpowers:writing-plans`. Without that plugin the method still works —
the skill says to write the plan's tasks yourself — but the handover is the
path it was built for.

## Setup

```bash
claude plugin marketplace add ex3del/mast
claude plugin install mast@ex3del --scope user
```

**The language is the plugin you install.** `mast` carries the English texts,
`mast-ru` the Russian ones — install one of the two, not both, or two copies of
the core land in every session. They share one code base and one repository;
only the texts differ. To switch languages later, uninstall one and install the
other:

```bash
claude plugin install mast-ru@ex3del --scope user
```

Then turn auto-update on — this step is easy to skip and shouldn't be,
because auto-update is **off by default** for third-party marketplaces. Either through the `/plugin`
menu inside a session (find the `ex3del` marketplace → enable auto-update), or
by adding this to `~/.claude/settings.json` yourself:

```json
{ "extraKnownMarketplaces": { "ex3del": { "source": { "source": "github", "repo": "ex3del/mast" }, "autoUpdate": true } } }
```

Without this step new releases won't reach you — Claude Code only checks
auto-update-enabled marketplaces in the background, roughly once per session
start with a random delay of up to ten minutes; a fresh version is picked up
on the next start or via `/reload-plugins`.

### Install variant: the core in every project

```bash
claude plugin install mast@ex3del --scope user --config always_core=true
```

How this differs from the install above: by default the core reaches **only**
projects where the method is already set up (`ROADMAP.md` or `.claude/rules/`
present), and everywhere else a single line arrives instead — "the method isn't
set up here, run `/mast:init-project`". With `always_core=true` the core reaches
**every** project; in unscaffolded ones that same line stays on top as a hint.
Nothing else changes: same skills, same command, same lint — the only difference
is whether the rules show up where there's no scaffold.

Install it this way if the method is how you work in general, not only in
prepared repositories. The price is roughly 8k characters of context per session.

- `--config` is stored **only during an actual install**. Already installed —
  `install` reports "already installed" and stores nothing: run
  `claude plugin uninstall mast@ex3del` first, then the command above.
- The value lands in `~/.claude/settings.json` — you can also write it by hand:
  ```json
  { "pluginConfigs": { "mast@ex3del": { "options": { "always_core": true } } } }
  ```
- It takes effect from the next session; in the current one run `/reload-plugins`.

## Setting up a project: what `/mast:init-project` does

One command, one scenario, for both a brand-new project and one with history:
it surveys the repository (stack, tests, existing `CLAUDE.md`/`ROADMAP.md`/
`TODO.md`/`CHANGELOG.md`, rules under `.claude/rules/`, git remote and
default branch, open issues), then goes file by file. A file that doesn't
exist yet is scaffolded from the plugin's templates (`CLAUDE.md`,
`ROADMAP.md`, an example `.claude/rules/*.md` with `paths:`, a
`.claude/worktrees/` line in `.gitignore`). A file that already exists gets a
diff — "was → would become" — and a direct question; nothing is overwritten
silently, and a "no" is a legitimate answer, not an error. Run
`/mast:init-project --check` to see the same survey and the same diffs
without touching anything — a forced dry run, useful to see what the command
would propose to a project you're not ready to hand it yet.

The plugin's settings for the project live in a separate file, `.claude/mast.md`: the
dispatcher's thresholds, a `Tests:` line with the command for the whole test suite and a `Prod:`
line with the commands the project considers prod — they go to a server, a data store, an
experiment tracker. The command finds both in scripts, the `Makefile` and CI and proposes the
lines from what it found; whatever it missed, you add yourself. The file isn't loaded into
sessions' context; only the plugin's scripts read it.

`mast merge` runs the command of the `Tests:` line before the review, in the item's worktree. Red
tests, an uncommitted file in that worktree or a run longer than the limit (`Tests limit: 600 s`)
— a refusal with the tail of the output. Without the line the merge runs no tests and its output
says so.

If the item has a `STATUS.md`, the commands of its "Requirements" section run there too, under the
same limit:

```markdown
- R1. A 500-row report takes under 3 s — `pytest tests/test_pdf.py -k speed`
- R2. The table stays inside the margins — by eye: open `out/report.pdf`, page 2
```

A requirement without a check, a failed command, a prod command or an open task of the plan is a
refusal. What is marked "by eye" doesn't hold the merge: the dispatcher forwards it to you. The
script can't tell a weak check — it only sees that the check passed.

A hook won't let the dispatcher run the commands of the `Prod:` line and of the base
list (`ssh`, `aws s3`, `docker --context`…): it checks prod state through a subagent, and the
item session deploys after the merge.

Guardrails baked into this scenario: a "Done when" criterion is never
invented — a vague acceptance line is carried over as-is and flagged as
"unmeasured, needs your number"; a file already on disk is only rewritten
against a clean git tree, so the diff and the rollback are `git diff`/`git
checkout` away; nothing is created or changed without a question first.

## Working: starting the dispatcher

The method's main command. Once the scaffold is in place, start a dispatcher
session in the project's **main copy** — it drives the whole chain from there:

```bash
cd ~/code/<project>
claude --name <project>-dispatch --model opus --advisor fable \
  "You are this project's roadmap dispatcher: run it per skill mast:managing-roadmap-items. Start by checking for abandoned items, then show what's ready to take."
```

- **`--name <project>-dispatch`** — item sessions find the dispatcher by this name in
  `ListAgents` and send it findings and "done". The project is in the name because
  `ListAgents` lists sessions from every project on the machine.
- **`--model opus --advisor fable`** — the dispatcher decides what to take, who runs it,
  and when to merge; don't save on it. If you have `opus[1m]`, use it: a dispatcher
  accumulates context for hours.
- **What it does:** opens items in `ROADMAP.md`, starts a session per item in its own
  worktree, triages findings, merges ready branches one at a time, moves closed items to
  `DONE.md`. Only the dispatcher edits `ROADMAP.md`, `DONE.md`, and `TECH_DEBT.md`.
- **What it doesn't do.** It doesn't edit code: a hook denies it Edit/Write outside
  `ROADMAP.md`, `docs/roadmap/`, and `TECH_DEBT.md` — a small fix goes to a subagent in a
  worktree. It doesn't touch prod: the hook also denies it commands to a server, a data store,
  or an experiment tracker — the item's session deploys, a subagent checks the state. The
  dispatcher is never a background session (`claude --bg`): the platform won't let one edit
  the main copy.
- **You don't start item sessions by hand** — the dispatcher launches them in the
  background with one command, `mast start A-1`, by default on `opus` with advisor `fable`.
  It refuses if the item isn't ready, its paths overlap an item in progress, or `sonnet`
  was asked for without `.claude/rules/dispatch.md` or on an opus zone. List them with
  `claude agents`, step into one with `claude attach <id>` — `mast start` prints that line last.
- **Questions about state** ("what do you need from me", "what did A-4 end up doing") — ask
  with `/btw`: the answer comes from the dispatcher's context and stays out of its history.
  The dispatcher asks you as plain text and marks the item's line with
  `waiting on human: <question>` — `grep 'waiting on human' ROADMAP.md` lists what waits on you.
  Item sessions ask the same way: as text in their own session and in a line to the dispatcher;
  the hook denies multiple-choice forms.
- **No dispatcher** is fine while there's a single item: drive it yourself in the main
  copy; findings land as files in `docs/roadmap/inbox/` and wait for a dispatcher.

## What's in the plugin

The texts live in `plugins/<lang>/locales/<lang>/` and are edited right there. The hook
code is shared by both plugins: it is edited at the root, in `hooks/`, and
`tools/sync_plugins.py` lays out its copies inside `plugins/<lang>/`. The links below
point to the sources.

### The core — rules in every session

[`plugins/en/locales/en/core.md`](plugins/en/locales/en/core.md) — the handful of rules the method breaks without:
where to write a decision, plan before code, marking ownership with the session's name, an
item's model and advisor, concurrent sessions in one working copy, turning a task into a
checkable goal. Every rule names the skill that holds the details.

- **How it arrives.** At session start a `SessionStart` hook runs
  [`hooks/core.py`](hooks/core.py), and Claude Code puts its output into the context —
  nothing is copied into your project.
- **When.** `ROADMAP.md` or `.claude/rules/` present — the whole core; neither — a single
  line, "the method isn't set up here". With the `always_core` option — the core
  everywhere (see "Setup").
- **Size.** Capped at 8200 characters against the platform's 10000 limit: anything
  heavier lives in skills.

### Skills — load when their description matches the task

| Skill | Files | What's inside |
|---|---|---|
| `mast:managing-roadmap-items` | [shared](plugins/en/locales/en/skills/managing-roadmap-items.md) · [item session](plugins/en/locales/en/skills/managing-roadmap-items-item.md) · [dispatcher](plugins/en/locales/en/skills/managing-roadmap-items-dispatcher.md) | Shared: invariants, the item line format, the archive of closed work, where decisions go. Item session: the baseline measurement, `STATUS.md`, findings outside the item, the closing checklist. Dispatcher: abandoned items, triaging findings, choosing the model, starting sessions, merging branches. Each role reads only its own file |
| `mast:worktree-flow` | [worktree-flow.md](plugins/en/locales/en/skills/worktree-flow.md) | An item's worktree cycle: starting the background session, `[A-1]` commits, rebase, merging by the main copy, cleanup; the dispatcher's role in brief |
| `mast:project-structure` | [project-structure.md](plugins/en/locales/en/skills/project-structure.md) | The table of project documents: when each one appears and what goes in it |

The `skills/<name>/SKILL.md` files in the plugin hold only the description used to pick
the skill and a line saying "read the file above": the texts live in `locales/` so they
aren't duplicated per language.

### The command

[`/mast:init-project`](plugins/en/commands/init-project.md) — survey the project →
proposals with a question per file → apply and lint. Five guardrails: no invented
criterion, an existing file is changed only on a clean git tree, no silent overwrite, the
Claude Code version is checked, only what was found goes into `CLAUDE.md` and `.claude/mast.md`. `--check` — the
same without writing anything.

### Scaffold templates — [`plugins/en/locales/en/templates/`](plugins/en/locales/en/templates/)

| Template | What it becomes |
|---|---|
| [`CLAUDE.template.md`](plugins/en/locales/en/templates/CLAUDE.template.md) | the project's `CLAUDE.md`: stack, commands, code (fail loud), invariants |
| [`ROADMAP.template.md`](plugins/en/locales/en/templates/ROADMAP.template.md) | an empty `ROADMAP.md` that passes the lint |
| [`rule.template.md`](plugins/en/locales/en/templates/rule.template.md) | `.claude/rules/example.md` — an example rule with `paths:` |
| [`context7.rule.template.md`](plugins/en/locales/en/templates/context7.rule.template.md) | `.claude/rules/context7.md` — library docs through the tool, not from memory |
| [`dispatch.rule.template.md`](plugins/en/locales/en/templates/dispatch.rule.template.md) | `.claude/rules/dispatch.md` — the zones that always run on `opus` |
| [`mast.template.md`](plugins/en/locales/en/templates/mast.template.md) | `.claude/mast.md` — the project's settings for the plugin's scripts: the silence and restart thresholds, the test command and its limit, prod commands |

### Hooks and plumbing

| File | What it does |
|---|---|
| [`hooks.json`](plugins/en/hooks/hooks.json) | the wiring: `SessionStart` → `core.py` with the plugin's language and `dispatcher.py` (the role by the session's name and the session brief); `AskUserQuestion`, Edit or Write → `dispatcher.py`; Bash before a git command or an external tool's command (`ssh`, `aws`, `docker`, `curl`, `bash`…) and after any command → `roadmap_watch.py`; an edit to `ROADMAP.md` or `DONE.md` → `roadmap_lint.py` |
| [`hooks/core.py`](hooks/core.py) | injects the core or the one-line hint |
| [`hooks/dispatcher.py`](hooks/dispatcher.py) | in any session denies edits to `ROADMAP.md`, `docs/roadmap/DONE.md` and `TECH_DEBT.md` in a worktree, Write to `docs/superpowers/` in a project with `ROADMAP.md`, and before a git command (via `roadmap_watch.py`) — `git merge` of an item branch and a commit of roadmap files from a worktree; in a `<project>-dispatch` session (or with `MAST_ROLE=dispatcher`) denies `AskUserQuestion` and Edit/Write in the main copy outside `ROADMAP.md`, `docs/roadmap/**` and `TECH_DEBT.md`; in a session in `.claude/worktrees/X-N` denies `AskUserQuestion`; at session start prints a brief: to a session in `.claude/worktrees/X-N` — its item's line from the main copy and the path to `STATUS.md`, to the dispatcher — the output of `mast status` |
| [`hooks/mast.py`](hooks/mast.py) | `mast start X-N` — starts an item in one command: refuses an unready item, overlapping paths, `sonnet` on an opus zone, `fable` for `sonnet`; the "in progress" line as a commit, a background session, `claude attach <id>`. `mast merge X-N` — merges an item's branch in one command: the checks, the requirements and open tasks from `STATUS.md`, the branch's tests by the `Tests:` command from `.claude/mast.md`, a clean-context review, the thesis in `DONE.md`, the line out of `ROADMAP.md`, the check date in rules with `checked:`, the session's brief with the files and the command to ask it, cleanup of closed items after an hour, a "rebase" text for the branches the merge moved. `mast status` — cross-checks sessions, in-progress items and worktrees: abandoned, orphans, strays, quiet sessions, closed items with a live session, `waiting on human`, `inbox/`, rules whose files changed after their `checked:` date, `paths:` no file matches, and the board of shared resources; changes nothing. `mast hold` and `mast free` — the queue for a shared resource (`hold.py`). The output texts live in [`hooks/mast_texts.py`](hooks/mast_texts.py), the `paths:` patterns and the rule check in [`hooks/mast_rules.py`](hooks/mast_rules.py), the `STATUS.md` parsing in [`hooks/mast_plan.py`](hooks/mast_plan.py) |
| [`bin/mast`](plugins/en/bin/mast) | the wrapper: the platform puts the plugin's `bin/` on the Bash tool's `PATH`, so `mast` is a bare command |
| [`hooks/restart.py`](hooks/restart.py) | after `mast merge` (via `roadmap_watch.py`) hints a dispatcher whose context exceeds the threshold to restart with `/clear`; the threshold is `Restart threshold` in `.claude/mast.md`, 500k tokens without it |
| [`hooks/neighbour.py`](hooks/neighbour.py) | before `git commit`, `stash`, `checkout`, `rebase` (via `roadmap_watch.py`) denies the command while another session from `claude agents` is working in the same copy, and names it; once agreed, the mark `MAST_AGREED=<start of its sessionId>` before `git` lets the command through |
| [`hooks/hold.py`](hooks/hold.py) | the board of shared resources: `mast hold <resource> <minutes> "<why>"` takes it or gets in line, `mast free <resource>` erases your entry and names the next one, `mast free <resource> <name>` drops a fallen session's entry; `mast status` marks overdue entries and those of fallen sessions. The file is `mast-hold.db` in git's common directory: every worktree sees it, commits don't |
| [`hooks/prod.py`](hooks/prod.py) | before an external tool's command (`ssh`, `aws`, `docker`, `curl`, `bash`…; via `roadmap_watch.py`) denies the `<project>-dispatch` main thread a prod command — the base list and the `Prod:` patterns of `.claude/mast.md`; the dispatcher's subagents and item sessions pass |
| [`hooks/review.py`](hooks/review.py) | the reviewer for `mast merge`: `claude -p` in safe mode with no tools; the input is the diff, the list of files cut from it, the item's line, the "ready" message and the project rules — `CLAUDE.md`, `.claude/rules/` by the diff's paths, the global `CLAUDE.md`; the limit is 600 s, changed by `--review-timeout` and `MAST_REVIEW_TIMEOUT`; the prompt in [`review.md`](plugins/en/locales/en/review.md), a JSON answer `ok` / `refuse` / `unsure` |
| [`hooks/roadmap_lint.py`](hooks/roadmap_lint.py) | catches format violations in the roadmap and the archive right after an edit; with `--ready` — the items ready to take; with `--waiting` — the items waiting on you |
| [`hooks/roadmap_watch.py`](hooks/roadmap_watch.py) | the fast entry for Bash hooks: after a command — the lint, if `ROADMAP.md` or `DONE.md` changed; before a git command — the commit and item-branch `git merge` guards, the lock on a copy where another session is working (`neighbour.py`); after `mast merge` — the restart hint (`restart.py`); for the dispatcher's main thread — the prod-command denial (`prod.py`) |
| [`hooks/plugin_names.py`](hooks/plugin_names.py) | the plugin's name per language — for the links the hooks print |
| [`.mcp.json`](plugins/en/.mcp.json) | the Context7 MCP server |
| [`plugin.json`](plugins/en/.claude-plugin/plugin.json) | the manifest: version, the `superpowers` dependency, the `always_core` and `context7_key` options |

## Context7 bundled

The plugin ships the [Context7](https://context7.com) MCP server (remote,
`https://mcp.context7.com/mcp`) so up-to-date library docs are one lookup
away. No key is required — the free tier is enough for normal use — so the
"two commands and you're set" promise holds even here. If you hit its rate
limit, add your own key in the plugin's configuration under "Context7 API
key"; the field is optional and stored as sensitive.

The bundle also includes a rule, offered by `/mast:init-project` as its own
scaffold artifact (`.claude/rules/context7.md`): check a documentation-lookup
tool before relying on memory for library/framework/SDK/CLI questions. It
names the tool by role, not by exact server name, so it works whether you use
the bundled Context7 or one of your own — and if you already have your own
docs server configured, the command says so and offers to skip.

## Honest limitations, today

- `hooks/roadmap_lint.py` understands **only** these status words,
  acceptance-criterion headings and fields (`запланирован`/`planned`, `в работе`/
  `in progress`, `готов`/`done`, `снят`/`dropped`, «Готово когда»/`Done when`,
  `Мои пути`/`My paths`, `Зависит от`/`Depends on`, `Не меняется`/`Unchanged`).
  Invent your own synonym and the line stops being recognized.
- In some restricted session setups `/mast:init-project` may not be able to
  read its own template files under the plugin's install directory; if it
  reports templates as unavailable, relaunch the session with
  `--add-dir <path to the mast plugin>`.
- The dispatcher's prod-command hook runs only on commands starting with `ssh`, `scp`,
  `rsync`, `aws`, `mc`, `rclone`, `lakectl`, `clearml*`, `kubectl`, `dvc`, `docker`, `curl`,
  `bash` or `sh`: the project's own script (`python scripts/…`, `DOCKER_CONTEXT=… python3 …`)
  and wrappers like `timeout ssh`, `env … docker` get past it.
- The copy lock sees only sessions on this machine and only `git commit`, `stash`, `checkout` and
  `rebase` that a session runs itself: it doesn't check `git push`, `switch`, `reset`, `pull` or
  commits inside scripts — `mast start` and `mast merge` included.
- The board of shared resources is an agreement, not a lock: it won't stop a session that goes to
  the staging box without `mast hold`, and it doesn't see sessions from another clone or machine.
- On Windows without Git Bash (commands through PowerShell) the hooks aren't verified live —
  only by tests.
- The plugin can't be distributed through organization settings on claude.ai: the platform
  rejects a plugin with a top-level `bin/` directory. Install it from the GitHub marketplace.

## Contributing

Bugs and ideas go to [issues](https://github.com/ex3del/mast/issues), code through a pull
request. The rules that aren't obvious — where to edit, both languages, the version bump — are in
[CONTRIBUTING.md](CONTRIBUTING.md).
