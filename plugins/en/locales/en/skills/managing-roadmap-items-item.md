# Item session

Read it in full at the start, reread section 3 before closing: the checklist is long, you won't get through it from memory. Invariants and the line format are in `managing-roadmap-items.md` next to this file — it's read before this one.

## 1. Start

**Take the baseline measurement now, not at closing.** Run the scenario from "Done when" against the current code and record "before" together with the measuring command: in `Journal`, or in the body of the item's first commit if there's no `STATUS.md`. If the feature doesn't exist yet, say so: the command and "no, n/a". Without a "before", the decision stays just words.

**A number no test checks — a script in the branch.** Time, a share on real data, a live check of the installed build — a number from "Done when" that no test checks, you measure with a script or a live test and put it in the branch outside `docs/roadmap/`, e.g. next to the tests. The `mast merge` reviewer sees the diff without `docs/roadmap/` and turns a number whose method it can't see into a question for the human. The "before" and "after" command is this script.

**`Unchanged:` in the item's line is a boundary.** The criterion can't be met without breaking it — a question to the human, not an edit: the reviewer refuses even if a test and a rule pin the new behavior.

**A question to the human — as text, not `AskUserQuestion`.** The form stops the work and incoming dispatcher messages, and the human runs several sessions and only sees it after stepping into yours; in an item's worktree the plugin's hook denies it. Ask in a plain message — facts with numbers, 2–3 options, your recommendation — and in a line to the dispatcher (`SendMessage`): the slot `· waiting on human: <question>` in the item's line is set by the dispatcher. No dispatcher — text only. Whatever doesn't depend on the answer, keep doing.

**A resource all items share — a staging box, a GPU, a test database — you take first:** `mast hold <resource> <minutes> "<why>"`, before you touch it and without asking the dispatcher. Name it as the project's documents or the board (`mast status`) do: under another name it is another resource, and there is no queue. Busy — the answer has the holder, the time and your place: do what doesn't depend on the resource, and if there is nothing, end your turn — the holder's message wakes you. Done — `mast free <resource>` right away and `SendMessage` to the next one the command names: it won't find out by itself.

**`STATUS.md` is opened by you, not the dispatcher, and only if at least one of these signs holds:**

1. a plan with several tasks is needed — call `writing-plans`;
2. the work will outlive a restart or `/compact` — you'll come back later, or the session has already been restarted;
3. a neighboring item is running on nearby paths — you need `Don't touch` and a log of agreements with the neighbor. Negotiate with its session directly — `SendMessage` to the name from its line, not through the dispatcher.

None of these — a line in the roadmap plus commits: decisions and small findings go into commit messages. A sign shows up along the way — open the file right then.

### If `STATUS.md` is opened

There's one path — `docs/roadmap/<item>/STATUS.md`. Create it with our header. If the `superpowers` plugin is installed, call `superpowers:writing-plans` saying "the file already exists at this path, add to it, don't change the path" (its default `docs/superpowers/plans/` isn't used). Without that plugin, write the tasks yourself, one checkable goal per task, and skip the `writing-plans` header line in the sample below. Then carry the rest forward.

```markdown
# B-4 Export reports to PDF
<writing-plans header: For agentic workers, Goal, Architecture, Tech Stack, Spec>

**My paths:** reports/**, api/routes/export.py         ← ours, copied from the roadmap line
**Don't touch:** everything else                        ← ours
**Done when:** 500 rows < 3s, file < 2 MB                ← ours, copied from the roadmap line

## Requirements                                          ← ours, before the plan
- R1. A 500-row report takes under 3 s — `pytest tests/test_pdf.py -k speed`
- R2. The table stays inside the margins — by eye: open `out/report.pdf`, page 2

## Global Constraints / File Structure / Task 1..N       ← writing-plans

## Journal                                               ← ours
- 08.09 — storage layer, migration 052 (commit "[B-4] storage layer")
## Issues                                                ← ours
## Decisions made                                        ← ours
- reportlab over weasyprint — image <measurement> MB vs <measurement> MB
```

**`Requirements` is everything the item's line and the plan promise**, one line each: `- R1. <what must hold> — <check>`. The check ends the line: a single command in backticks that fails until the requirement is met (join several with `&&`). What no command can check — `by eye: <what to open and what to see>`: it doesn't hold the merge, `mast merge` passes it to the human. A paid or long run goes there too, with a link to its output: `mast merge` runs the commands itself, in your worktree, under the tests limit. It doesn't run a prod command and refuses. A requirement fell away — delete the line, the reason goes into "Decisions made".

**Mark a task when it's done:** `- [x]`. It fell away — `- [ ] ~~task~~ — reason` on the same line. An open task or a requirement without a check — `mast merge` refuses before the tests and the review.

Don't duplicate `writing-plans`'s sections with your own: it has a proven task format, but the plan is static. Our sections are living: **`Journal` is written at the end of every step** — it's what restores context after `/compact` and a break. The journal holds commit topics, not hashes: rebase before merging changes hashes.

## 2. A finding outside the item

**The bar.** A new item — only if the fix goes beyond `My paths` or doesn't fit in the current session: it needs its own criterion with a number and its own measurement. Otherwise fix it where you are — a line in `Issues`, the chosen value (a timeout, a threshold) in `Decisions made`, and without a `STATUS.md` both go into the commit message. **If writing up the item costs more than fixing it — it isn't an item.**

Past the bar — all four steps, none skipped:

1. **An artifact, not words.** A test reproducing the problem, marked "expected to fail" (`xfail(strict=True)` in pytest or the equivalent): a plain failing test would block your merge. An architectural finding isn't caught by a test — then a measurement with a number: the scenario, the command, the result. Put the test where the tests for its area live — that's a legitimate exception to `My paths`. A separate commit `[B-4] finding: <description>`, containing only the test (and the inbox file, if there's no dispatcher) — the dispatcher will bring it into `main` via `cherry-pick`.
2. **Where else the same cause hides.** Check it, don't just note it: a token isn't revoked on a password change — check logout, deactivation, an email change, revoking access. The list of what was checked goes into the record.
3. **Urgency, with facts.** Logs, production, traces of exploitation, the number affected — one line with a figure, or "doesn't reproduce in prod".
4. **Get it to the main copy.** Don't assign a number, don't touch `ROADMAP.md` on your own branch. The record: the gist, the path to the test, the finding's branch and commit topic, places checked, urgency, the suggested section, `Depends on`, and "Done when" with a number.

| Situation | What to do |
|---|---|
| `<project>-dispatch` shows up in `ListAgents` | `SendMessage` it the record. The reply is the item's number, don't write the number anywhere before that. No reply by closing time — write it as a file in `docs/roadmap/inbox/` in a separate commit |
| no dispatcher, not urgent | a file `docs/roadmap/inbox/<DD.MM>-<word>.md` in the finding's commit — it arrives with the merge. Don't make up session names |
| urgent: production, active exploitation | tell the human right now, in a separate message, don't wait for a merge |

**Apply a mitigation on your own paths, don't just propose it** — a cheap temporary softening (a shorter TTL, a disabled flag) marked "temporary": a mitigation that's proposed but not applied protects nothing. A mitigation on someone else's paths goes into the record. Don't drop your own task.

## 3. Closing

Closed means everything below is done, **in this order**: the measurement is taken on the code that will actually be merged, i.e. after the rebase.

- [ ] **Decisions are sorted** by the "Decisions" table in `managing-roadmap-items.md`. "Decisions made" is filled in, each with a reason and its own number; without a `STATUS.md` they're already in the commits. Decisions that clear the ADR bar go into all three places; none did — skip this step.
- [ ] **Loose ends are resolved:** small stuff on your own paths — finish it; past the bar — file it as a finding per section 2; left crooked on purpose — a record for `TECH_DEBT.md` in the message to the dispatcher. Neither one nor the other — not closed.
- [ ] **Rules haven't fallen behind.** The diff made a line in `.claude/rules/` or `CLAUDE.md` false — fix it in this same branch, or the `mast merge` review refuses. Leave the `checked:` date in a rule's header alone — the merge sets it.
- [ ] **"How it works now" is about today.** The item changed behavior — write or fix the `## How it works now` section in `.claude/rules/<area>.md`: 5–10 lines on what the code does now, not on what the item did. The section exists but is silent about the new behavior — the review refuses. Speed and refactoring are not behavior.
- [ ] **A rule for the agent is proposed.** The item taught you something that will come up again — propose one edit to `.claude/rules/<subsystem>.md` with `paths:` (no such file — create it, with `checked: <today>` as the first line of its header). No rule is needed — say so explicitly; silence doesn't count as an answer: rules either grow with the code or fall behind it forever.
- [ ] **The changelog and user docs are updated**, or split off into a separate item through the dispatcher. A feature the user never learned about isn't done.
- [ ] **The plan is closed** (there is a `STATUS.md`): every requirement's command is green, no open tasks — marked or struck through with a reason. `mast merge` checks this itself and refuses.
- [ ] **Archive:** `git mv docs/roadmap/B-4 docs/roadmap/done/B-4` on your branch. There was no folder — skip this.
- [ ] **Fresh `main`:** `git fetch origin && git rebase origin/main` (here and below, `main` is your repository's default branch; yours may be named differently, e.g. `master`), the **whole project test suite** is green, not just the item's tests, `git status` is clean: `mast merge` itself runs the `Tests:` command from `.claude/mast.md` in your worktree and refuses on red tests and on an uncommitted file. After the rebase, push your branch with `git push --force-with-lease origin worktree-B-4` — this isn't a question for the human, there are no foreign commits on it.
- [ ] **"After" measurement** — on the code after the rebase, with the same command as "before": before → after; a number no test checks — a script in the branch (section 1). "Before" wasn't taken — measure it on the commit right before the item's first one.
- [ ] **The last commit carries everything for the archive** — messages are lost when the dispatcher restarts, commits aren't, and `mast merge` takes the thesis, the brief and the debt from here and won't merge the branch without the thesis and the brief. In its body, each at the start of a line:
  - `Done when: ` and the criterion **verbatim** from `ROADMAP.md` in `origin/main` (it may have changed while you worked), below it — `before → after` measurements and the command. With a `STATUS.md` — also into its header. Copy it, don't paraphrase it: the roadmap line will be deleted;
  - `Thesis: ` — a paragraph for `DONE.md`: what changed and the main number. The header with the date, the range and links to `STATUS.md` and an ADR is built by `mast merge`;
  - `Brief: ` — for the human, up to 800 characters in one block (a blank line ends it): what was done, what changed for the user, what to check by eye. `mast merge` prints it with the files and the command to ask you; for an hour after the merge you answer from the cache, follow-ups go only as a finding (section 2);
  - `TECH_DEBT.md:` and the debt entries below it in the file's format, if any remain.

  Nothing left to commit — `git commit --allow-empty`.
- [ ] **A message to the dispatcher** (no dispatcher — to the human): "B-4 is ready, branch `worktree-B-4` on a fresh main, measurements: before → after", and the same text as in the last commit. Don't touch the branch after that. A "not fast-forward" reply — repeat the rebase, the tests, and the message.

## Common mistakes

| Mistake | What it leads to |
|---|---|
| A finding recorded in words, without a test or a measurement | it can't be confirmed a month later |
| The symptom was checked, not the cause | the same hole shows up nearby |
| Small stuff on your own paths was opened as an item | the roadmap grows faster than it closes |
| A mitigation was proposed but not applied | a feeling of protection with no protection |
| The criterion was paraphrased instead of carried over verbatim | measurements drift from what was agreed |
| Only the item's tests ran before merging | the shared run is broken, a chain of fixes trails the item |
