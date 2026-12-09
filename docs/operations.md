# Operations guide

How to install, run, read results, review a win, and fix common problems. Commands assume a PowerShell
or Git Bash prompt in the project root.

## Requirements

| Need | Version used | Notes |
|---|---|---|
| Windows 10/11 x64 | Windows 11 Pro | The sandbox is Windows-only (Job Objects + AppContainer). No admin rights needed. |
| Python | 3.11.9 | Host interpreter for the harness; the sandbox gets its own copy |
| uv | 0.12 | Creates the venv and installs sandbox packages (pip works as a fallback) |
| git | Git for Windows | For the oeisdata mirror |
| Node.js | 24 | Only to build the dashboard frontend |
| Ollama + `qwen2.5-coder:14b` | Ollama 0.34.1 | Only for `--model`. About 8.4 GB of model files; fits a 12 GB GPU with an 8k context |

Disk: about 2.3 GB for the oeisdata checkout, 130 MB for sandbox runtimes, plus logs, b-files and
artifacts. By default the sandbox stops any job if free disk drops below 8 GiB, so keep more than that
free.

## First-time setup

```
uv venv .venv --python 3.11
uv pip install --python .venv\Scripts\python.exe -e ".[dev]"
.venv\Scripts\oeisbot setup
.venv\Scripts\oeisbot sync
.venv\Scripts\python -m pytest            # 1658 tests, about 100 s until November 2026 and about 140 s since item 58's Part B (about 150 s at 1635 on 2026-12-08, when the drive had room again and the whole suite passed); confirms the sandbox works on this machine
```

Optional dashboard: see [dashboard](dashboard.md#running-it).

Optional local model:

```
winget install --id Ollama.Ollama --exact --source winget
ollama pull qwen2.5-coder:14b
.venv\Scripts\oeisbot model-check        # first call loads the model (about a minute)
ollama ps                                # PROCESSOR should read 100% GPU
```

## Everyday use

```
.venv\Scripts\oeisbot sync                         # refresh the oeisdata mirror (about 70 s), then record the PARI pool (about 6 s more)
.venv\Scripts\oeisbot run -n 10                    # pick and attempt 10 PARI-bearing sequences
.venv\Scripts\oeisbot run -n 10 --model            # any candidate; model fallback after PARI
.venv\Scripts\oeisbot run -n 10 --verify-s 600     # a slower second pass: revisits programs that timed out at 60 s
.venv\Scripts\oeisbot attempts --limit 30          # what happened
.venv\Scripts\oeisbot review list                  # wins waiting for review
.venv\Scripts\oeisbot snapshot                     # record the pick pool for the dashboard's Pick map (a session and a sync do too)
.venv\Scripts\oeisbot daemon                       # sessions back to back until the window (22:00-08:00) closes; see "Running unattended"
```

**One of these at a time** (since history item 58). `run`, `attempt`, `sync`, `recheck`, `fetch-bfiles`,
`setup` and `snapshot` take the writers' lock while they run, and `oeisbot daemon` holds it for its whole
window. A second one is refused at once, before it does anything, with a message that names the first:

```
`oeisbot run` not started: `oeisbot daemon` (pid 4242, started 2026-11-23 22:00:01 local time, by the
lock file's account) is running, and only one command that runs programs, syncs or contacts oeis.org
may run at a time. Wait for it, or stop it (`oeisbot daemon --stop` for the daemon)
```

Wait for the other command, or stop it. The lock belongs to the process, so a command that crashed or
was killed does not leave it held, and there is never a lock file to delete. `queue`, `pick`, `stats`,
`attempts`, `model-check`, `review` and the dashboard are never refused. Why these commands:
[daemon](daemon.md#the-writers-lock).

A session runs sequentially in the foreground and prints one line per step:

```
[A246855] known a(1)..a(3): 3 terms from data
[A246855] running pari:print-loop from A246855 %o (PARI) block 1
[A246855] -> verified: extend_budget (extension budget 120 s used); reproduced 3/3, 0 new, 122.8 s, peak 8 MiB
```

With default budgets a program that cannot reproduce its known terms costs at most a minute, but one
that can may then extend for 3 hours, and with `--model` the model stage can follow it (and its own
programs get the same budgets). Long sessions are best left running unattended.

The first line of a session says how many candidates were left out because an attempt could only skip
them (see [pipeline](pipeline.md#2-selection-oeisbot-run--n-n---alpha-a---seed-s---model)). A program that
timed out verifying is not run again at the same or a shorter `--verify-s`: run a session with a longer
one (say `--verify-s 600`) to give those a second, slower pass. Likewise a program that reproduced its
known terms and then used its whole extension without a new term is not run again at the same or a
shorter `--extend-s` (after one unproductive default run that means never at the default 3 h); the
entry's next PARI program runs instead in a later attempt, with its own extension. Once all of them are
dead ends, a longer `--extend-s`, `--model` (the model is asked for a faster program), or more known
terms bring the sequence back.

Stopping a session with Ctrl+C (or closing the window) ends the harness. The sandboxed job is killed
with it by the Job Object's kill-on-close setting (tested for a killed harness). The session row is
closed on Ctrl+C but stays unfinished if the process is killed outright (the next start of
`oeisbot daemon` closes such a row; nothing else does). The interrupted run gets no
attempt row, but every term it produced is already in `data/runs/`. This is `oeisbot run`: the daemon
handles Ctrl+C differently, recording the run in hand as `interrupted` (below).

## Running unattended: `oeisbot daemon`

The full reference is [daemon](daemon.md). **On this machine, as of 2026-11-25, it is armed and a
scheduled task starts it daily at 22:00** (`schtasks /query /tn "OEISBot daemon"`: `Ready`; `ls
data/daemon` shows `armed`): the user ran the sync by hand, imported the task and armed it that day, and
made one watched run that was ended during its sync, so no session has yet run under the daemon and the
first night is that evening ([status](status.md#what-the-user-did-on-2026-11-25)). Until then it had
never been run on this machine's real data and was not armed. **On any other machine, do the
[first-night checklist](daemon.md#before-the-first-night) before
trusting it with a night**, starting with one `oeisbot sync` by hand.

**Arming: the first step, and yours.** A night runs only on a machine where a person has once run

```
.venv\Scripts\oeisbot daemon --arm        # writes data\daemon\armed and says so; starts nothing
.venv\Scripts\oeisbot daemon --disarm     # takes it back: the next start does nothing
```

Until then every start of the daemon, whoever or whatever makes it (you at a console, the scheduled
task, a script, a coding agent, a test), writes one line to `data/daemon/daemon-YYYYMMDD.log`,
`daemon: not started: not armed. ...`, prints it, and exits with code 2. It takes no lock, opens no
database and writes no heartbeat. Arming stays until you disarm: a finished night, a kill and a
restart of the machine all leave it. `--disarm` does not stop a daemon that is running; `--stop` does.
`--status`, `--stop` and `--task-xml` need no arming. The reasons are in [daemon](daemon.md#arming).

**Running.**

```
.venv\Scripts\oeisbot daemon                         # one window, default 22:00-08:00 local time, then exit
.venv\Scripts\oeisbot daemon --window 23:00-06:30    # another window
.venv\Scripts\oeisbot daemon --window always         # no closing time
.venv\Scripts\oeisbot daemon --no-sync               # do not pull the mirror first
```

Started outside its window it logs that and exits at once. Inside it, it tidies up after any killed
predecessor, syncs the mirror once, then runs PARI sessions of up to 25 picks, starting at 60 s /
1,800 s budgets and moving to longer ones only when nothing is left to draw. It takes no budget flags
and no `--model`. **If another `run`, `attempt`, `sync` or the like is still running when it starts, it
waits**, trying again every minute until the window closes (with `--window always` it gives up at
once); while it waits, `--status` reports no daemon. To have Windows start it each night, write a Task
Scheduler definition and import it yourself ([daemon](daemon.md#the-scheduled-task)); the project
registers nothing:

```
.venv\Scripts\oeisbot daemon --task-xml oeisbot-daemon.xml
schtasks /create /tn "OEISBot daemon" /xml oeisbot-daemon.xml
```

**An imported task on a machine that is not armed does nothing, every night.** It starts the daemon
when the window opens; the daemon appends its `not started: not armed` line to that day's log in
`data/daemon/` and exits with code 2, which Task Scheduler shows as the task's last result. Nothing
else is written. It shows in three places: that log, `oeisbot daemon --status` (a line `not armed: a
start will do nothing until you run `oeisbot daemon --arm``), and the dashboard's line (`Daemon is not
armed, so a start will do nothing`). So the order of importing and arming does not matter, and
`--disarm` is how to keep the task and have it do nothing.

**The first night, in order** (the reference list, with the reasons, is
[daemon](daemon.md#before-the-first-night)): `oeisbot sync` once by hand, with the pull; check the
disk (the daemon pauses under 10 GiB free); `oeisbot daemon --arm`; one short run in the foreground,
watched, then `--status` and `--stop`; restart the dashboard server and look at its line; write and
import the task and check "Allow wake timers". The next morning: `oeisbot daemon --status` and the log.

**Checking.**

```
.venv\Scripts\oeisbot daemon --status
```

says whether one is running, what it is on, when the window closes, and every warning of the night. The
same is one line under the dashboard's header. The record is `data/daemon/daemon-YYYYMMDD.log`, which
holds everything a console session would have printed. `oeisbot attempts` and the dashboard work while
it runs.

**Stopping.**

```
.venv\Scripts\oeisbot daemon --stop
```

or Ctrl+C once in its console, or the window's end. The run in hand is stopped and recorded with stop
reason `interrupted`, which retires nothing, adds no failure penalty and leaves the sequence as
drawable as it was. It usually exits within seconds; longer if it is syncing (a sync is not
interrupted: up to 10 minutes for each git command, then the reading of the mirror) or the stopped run
had just found new terms (its re-check runs first).
Ctrl+C a second time ends it at once without recording the run in hand. If a stop is not obeyed for 20
minutes the daemon ends its own process.

**Closing the console window, logging off, Task Scheduler's "End" and `taskkill` are kills, not stops.**
Nothing is corrupted by one: the lock is released, the sandboxed job dies, and the next start closes
the session row and, once it is six hours old, removes the run's scratch directory. But the run in hand
leaves no attempt row.
Prefer `--stop`.

**After a warning.** Warnings are in `--status`, on the dashboard line and in the log.

| Warning or ending | What it means | What to do |
|---|---|---|
| `sync failed (...); going on with the mirror as it is` | the pull failed or timed out; the night ran on the old data | nothing at once; if it repeats, run `oeisbot sync` by hand and read git's message. While the last pull is over 7 days old the daemon stays at its lowest tier |
| `sync failed and left the mirror unusable (...); no sessions tonight` | the reset failed and the mirror could not be put back: either it was ended half way by the time limit and the repair failed too, or git refused it because another git held the mirror's index (an `index.lock` the daemon leaves alone unless it is 5 minutes old before the sync, or was left by its own timed-out reset) | check that no git is running on `data/oeisdata`, then run `oeisbot sync` by hand before anything else reads the mirror. A sync by hand removes no lock file: if git says `index.lock` exists and no git is running, delete that file |
| `attempt #N (A...) waits for a re-check but its saved result is missing` | a process was killed between recording a win and saving it | the terms are in the run log the attempt names; `oeisbot recheck --release N` frees the sequence ([below](#a-win-whose-re-check-failed-recheck_pending)) |
| `A... raised <Error> outside the sandbox and is held back for 14 days` | a session raised while on that sequence; the traceback is in the log | read the traceback: it is a bug in the pipeline or an entry it cannot read |
| `A...: N new term(s) found before the run was stopped; ... a longer run might find more` | a win was cut short by the window or a stop; its review holds the terms found | review it as any win; a targeted `oeisbot attempt A... --extend-s ...` is not possible while its review is open |
| paused: `... GiB free on the data drive; a run needs 10 GiB` | under 10 GiB free | free disk space; it looks again every 10 minutes |
| paused: `... GiB of RAM free; a run needs 4 GiB` | under 4 GiB of physical RAM free | close applications (Ollama keeps several GB loaded) |
| ended: `5 picks in a row ended as launch_error / disk_cap / harness_error / bfile_error` | the machine or the network, not the programs | find which in `oeisbot attempts`; fix it before the next night |
| ended: `2 sessions in a row raised` | a fault that repeats | read the traceback in the log |
| `Daemon is not running, and its last run did not finish` (dashboard), `did not finish` (`--status`) | it was killed | nothing: the next start recovers. Check the log if it was not you |
| `daemon: not started: not armed` (log, exit code 2), `not armed: a start will do nothing ...` (`--status`), `Daemon is not armed ...` (dashboard) | the daemon was started on a machine where `--arm` has not been run, or after `--disarm`. Nothing ran and nothing was touched but the log | if you want nights to run, `oeisbot daemon --arm`; if not, nothing. If you did not start it, find what did (the scheduled task, a script) |
| `the live check is skipped: the reviews table has not been migrated ...` (a warning, every night) | the database is from before item 58's Part B, slice 2, so the nightly review check cannot store an answer. The night's sessions ran as usual. **This is the state of this machine on 2026-11-25** | run the migration once, by day ([below](#migrating-the-reviews-table-once)); until then nothing is lost but the check |
| `review #N was not checked against oeis.org: ...` (a warning) | the nightly review check could not get an answer for that one review: oeis.org could not be read, or the response was not the entry or not the whole b-file, or the review's own artifact cannot be used. The review keeps the answer it had | nothing if it happens once; `oeisbot review check N` by day to try again ([below](#checking-a-review-against-oeisorg)). The same warning every night for one review means its entry's live b-file or its artifact needs looking at |
| `a longer run for A... (review #N, a(i)..a(j) found with 1800 s), at tier long; K more result(s) wait their turn` (log) | the night's one follow-up is starting (history item 60): a 3-hour run of a result that stopped for lack of time | nothing. Its outcome is on the next lines; see [A longer run for a result](#a-longer-run-for-a-result-history-item-60) |
| `N result(s) could use a longer run, but M min are left in the window and one needs ...; not tonight`, or `... but the mirror has not synced for over D days; not on stale data` (log) | the window has less than the start gate plus 3 hours left, or the mirror is too old. (When one was started within the last 12 hours nothing is logged.) | nothing: another night |
| `A...: attempt #N DISAGREES with review #M at a(k): two verified runs give different values ...` (a warning) | a longer run and the stored result differ on a term both computed. Nothing was replaced | **do not submit either result.** Read both programs and `data/runs/` logs, recompute a(k) independently, and reject the review if its result is the wrong one |
| `the reviews' live check failed (...); the night goes on` (a warning) | a fault in the review check as a whole | read the log; the sessions were not affected |

## Command reference

| Command | Purpose | Options |
|---|---|---|
| `setup` | install sandbox runtimes, grant access, create the database | |
| `sync` | update oeisdata, rebuild `sequences`, then record the PARI pool as a Pick-map snapshot | `--no-pull` (use the current checkout) |
| `stats` | languages present among candidates | `--forms` (classify PARI program shapes) |
| `queue` | the pool `run` would pick from (default budgets), with difficulty and pick probability, and how many were left out as unrunnable | `--alpha A` (1), `--all` (the `run --model` pool: include non-PARI), `--limit N` (40), `--sort difficulty\|weight\|a` |
| `pick` | a weighted random draw from that pool, without attempting | `--alpha`, `--all`, `-k N` (10), `--seed S` |
| `attempt A... ` | attempt specific sequences (no session) | budget flags, `--model`, `--no-recheck` (testing only) |
| `run` | pick and attempt | `-n N` (5; capped at 25, and the session log says so when the cap bites), `--alpha`, `--seed`, `--model`, budget flags |
| `recheck` | retry the oeis.org re-check of wins left as `recheck_pending`; exits with status 1 if any are still pending | `--release <attempt id>`: give up on one pending win whose saved result can no longer be read (refused while it still loads) |
| `model-check` | confirm the model server and model answer | |
| `fetch-bfiles` | look up b-files for the easiest candidates whose status is not `present` or `absent` (so earlier errors are retried); updates b-file facts and the stored difficulty | `--limit N` (100 successful lookups; errors do not count), `--all` |
| `attempts` | recent attempt rows and failure-mode counts | `--limit N` (30), `--failure MODE` |
| `review list` | all reviews | |
| `review set ID STATUS` | change a review's status. `published` is the checked close ([below](#closing-a-review-whose-terms-are-published)) and needs the [migrated table](#migrating-the-reviews-table-once) | `STATUS` = `new`, `reviewing`, `submitted`, `rejected`, `published`; `--note TEXT`; `--force` (with `published` only: close without the live check saying `live` and without the local mirror having the terms) |
| `review check ID` | ask oeis.org whether a review's new terms are published and store the answer ([below](#checking-a-review-against-oeisorg)). Two requests. Takes the writers' lock itself. Needs the migrated table | |
| `snapshot` | store the pool `run` would draw from, with each candidate's effective difficulty, as a snapshot the dashboard's Pick map can compare against later; prints how many candidates it held and whether anything was stored (a pool identical to the newest snapshot adds nothing). Takes about 10 s for PARI, about 30 s more with `--all`. Default budgets | `--all` (also the `run --model` pool) |
| `daemon` | run sessions back to back, unattended, inside a window of local time; one invocation is one window ([daemon](daemon.md)). Takes the writers' lock itself. **Does nothing (one log line, exit code 2) until a person has run `--arm`** | `--window HH:MM-HH:MM` (22:00-08:00) or `always`, `--no-sync`, `--status` (read only), `--stop` (ask the running one to stop), `--arm` (allow nights to run here: writes `data/daemon/armed`, starts nothing), `--disarm` (take that back; does not stop a running daemon), `--task-xml [FILE]` (write a Task Scheduler definition to `FILE` as UTF-16, or print it; registers nothing) |
| `dashboard` | the web UI. Every tab reads; since history item 58, Part B (2026-11-25; commit `7687773` since 2026-12-01, not pushed) its "To submit" tab can also mark a review `reviewing`, `submitted` or `rejected`, check it against oeis.org and close it as `published`, which are three writes to that review's row and to nothing else ([below](#submitting-a-result-through-the-to-submit-page)). It submits nothing. It starts building the Pick map's PARI pool in the background so that tab opens quickly. It answers only to `127.0.0.1`, `localhost`, `::1` and the `--host` given; `--host 0.0.0.0` turns that check off and says so, **and then no write is accepted**; a write is accepted only from this machine's own address, so under any `--host` that is not a loopback address the page can read and cannot write ([dashboard](dashboard.md#safety-properties)) | `--host` (127.0.0.1), `--port` (8765) |

`setup`, `sync`, `attempt`, `run`, `recheck`, `fetch-bfiles` and `snapshot` are refused while another of
them, or the daemon, is running (the writers' lock, above). So is `review check`, which takes the same
lock inside its own handler (`cli._review_check`) because it contacts oeis.org; `review` as a whole is
not in `cli.LOCKED`, so `review list` and `review set` go on working while a daemon runs. The rest are
never refused.

Budget flags on `attempt` and `run`: `--verify-s` (60), `--extend-s` (10800), `--mem-gib` (6),
`--max-new` (200). Every other limit is a constant in the code:

- the daemon's window default, tiers, cooldown, margins and timeouts: the constants at the top of
  `oeisbot/daemon.py` ([table](daemon.md#constants));

- RAM and disk reserves, scratch cap, over-prediction factor and session cap: `Budgets` in
  `oeisbot/config.py`;
- model generations per sequence: `CODEGEN_ATTEMPTS` in `oeisbot/config.py`;
- PARI programs run per sequence: `MAX_PROGRAMS_PER_SEQUENCE` in `oeisbot/attempt.py`;
- estimator thresholds: the constants at the top of `oeisbot/estimate.py`.

## Reading results

### Stop reasons, and what to do about them

| Stop reason | Usually means | Try |
|---|---|---|
| `verify_timeout` | the program cannot reproduce the known terms in time (common: the last known terms were expensive for their authors too) | a longer `--verify-s`, or accept that the sequence is hard. Until then the program is a dead end: it is not re-run at a `--verify-s` no longer than the time it already ran. Since history item 58 that holds only if the run also had CPU time of at least 80% of the `--verify-s` now asked; a timeout on a machine that slept or was busy does not retire the program, and it runs again |
| `wrong_term` | wrong program, or the program computes a different sequence than the entry's DATA | nothing: recorded as a dead end for this program |
| `bad_index` | the program starts at a different index than the offset | for PARI this points to an entry whose program and offset disagree |
| `crash` / `incomplete` | program error, or it stopped early (often a built-in limit). A gp program that calls a function no one defined prints its error and still exits 0, so it lands on `incomplete`, not `crash` -- though since 2026-09-20 a PARI block calling another entry's helper is rejected before it runs (see [strategies](strategies.md#programs-that-call-another-entrys-helper)) | read `detail`: it ends with the last stderr lines the program wrote (see [verification](verification-and-estimation.md#the-stderr-tail-in-a-detail)); dead end |
| `memory_cap` | job hit its memory cap, or the machine ran low on RAM | raise `--mem-gib` if RAM allows, or close memory-hungry apps (Ollama keeps several GB loaded) |
| `searched_bound` | verified; the entry itself publishes a searched range with no further term in it, and the extension cannot reach the end of that range at the rate just measured while verifying (see [verification](verification-and-estimation.md#the-searched-bound-check)). The bound and the comment it came from are in the attempt's `extra` | nothing, usually: a human has already searched that range. A longer `--extend-s` re-runs it, since the check is judged against the budget. The bound is an **unverified human claim** -- it is only ever used to decline to spend time, never as evidence about a term. `extra.verified_scan_to` records how far this run's own scan actually got, which is the part that is not a claim |
| `infeasible` | verified; the next term's projection exceeds the remaining budget (time, judged only on a trustworthy cost fit since 2026-09-19, or memory: the reasons are in `detail`, and since 2026-09-30 `extra.infeasible_on` names the budget) | a longer `--extend-s` if it ran out of time, a larger `--mem-gib` if memory. Without more of *that* budget the program is a dead end and is not re-run for the same known terms |
| `over_prediction` | verified; a new term ran far past a trusted projection | check the estimator view; the projection may be poor for this sequence. Since 2026-09-18 a projection whose seconds per cost unit are projected to exceed the rate it converted with by more than the kill factor (2 by default) is not trusted, so a likely cause now is a milder climb in that rate, or a term that is simply dearer than the cost fit expects, as at the edge of the known terms (see [known limitations](known-limitations.md#verification-and-estimation)) |
| `extend_budget` | verified; the budget ran out without (more) new terms. Also the usual end when the next term's projection was not trusted, since only a trusted one can kill a term and only a trustworthy cost fit can stop the run before it on time | a longer `--extend-s`; with `--model`, the model is asked for a faster program right away if no new terms were found. Without new terms the program is a dead end at the same or a shorter `--extend-s` (unless the machine was so busy the job got under 80% CPU) |
| `finished` | verified; the program ended by itself with no sign of a failure (a table that ran out, a loop with a fixed end). Rows from before 2026-12-01 with this name may be errors: until history item 59 every end after verification was stored so, and the two in the database that day, #741 and #886, both are | nothing; with `--model` the model is told the program may only cover the known range |
| `ended_in_error` | verified; then the program failed: gp printed an error and abandoned the file, the exit code was not 0, or the runner reported an error (since history item 59, 2026-12-01). `detail` names the error. If the error was gp's `precision too low in ...`, every new term of the run was voided and the row is `verified` | read `detail`. A stack overflow or another resource limit leaves the terms before it as they were; any other error is a reason to doubt the last terms, and the win's README and card say so. Not a dead end: the daemon holds the sequence back for its cooldown and then runs it again |
| `launch_error` | not enough free RAM to start a job | free memory |
| `harness_error` | **our** `on_line` or `on_tick` callback raised inside the sandbox; `detail` names the exception (since 2026-09-30). The program did nothing wrong | fix the harness bug, then re-run: this is deliberately not a dead end |
| `interrupted` | `oeisbot daemon` stopped the run: a stop request, the end of its window, or Ctrl+C (since history item 58). `detail` says how far in and in which phase. The program did nothing wrong | nothing: it is not a dead end, adds no failure penalty, and the sequence can be drawn again the next night. If the run had already found new terms it is a win like any other |

A skip row with reason `daemon_error` (strategy `daemon`) is not a stop: the daemon writes it for the
sequence a session was on when the session raised, so that the same sequence is not drawn again for 14
days. The exception is in `detail` and the traceback in the daemon's log.

Skip reasons are listed in [pipeline](pipeline.md#3-per-sequence-gates-attemptattempt_sequence).

### Where to look

- `oeisbot attempts` for a quick list; the dashboard's Attempts tab for counts and filters.
- `data/runs/<A>-<time>-<sha>.jsonl` for every term a run accepted. A term that failed a check (wrong
  value, wrong index, malformed line) stops the run before it is logged; the attempt's `detail` holds it.
  A run that had no term accepted — a wrong first term counts — writes no such file, and its attempt row
  then has no `extra.log` at all (rows written before 2026-09-20 name a file that was never created).
- `data/runs/<same stem>.py` for model-generated programs that ran, including failed ones, as they ran
  (a `members(work)` program with its driver); the attempt row names it as `extra.program`. Generations
  rejected before running, including a repeat of a program that already failed the same way, are not saved.
- The dashboard's Estimator accuracy tab once there are finished projections.
- The dashboard's Pick map tab for what a session is about to draw and what moved since the last look: a
  sequence that failed turns red, one that was retired or whose program was refused drops out and is listed
  under "Left the pool" with the reason. Every `oeisbot run` that draws from a pool stores a snapshot of it
  first, so the next visit has something to compare with; `oeisbot snapshot` stores one without running.
  **`oeisbot sync` stores one too, after it has refreshed the data** (history item 55): the PARI pool only,
  under the budgets of the newest PARI snapshot, and a new snapshot only if the pool differs from the newest
  one's (if it does not, the newest is re-stamped with the rules fingerprint of the code on disk, as for any
  snapshot call). `oeisbot snapshot` takes no budget flags and stamps the defaults, so run after a session
  with other budgets it puts the defaults back for the syncs and the dashboard that follow. It
  costs about 6 s (5.4 to 5.8 s measured on the real pool) and prints one line, `pick snapshot #N stored (M
  candidates)` or `pick snapshot unchanged (M candidates)`. It cannot fail the sync: if the pool cannot be
  built or stored the line reads `pick snapshot not recorded: ...` and the sync's own work stays committed,
  and a pool for which the per-sequence check failed (a missing or unreadable b-file, say) is not stored at
  all, since the sequences it lacks would show up as arrivals in the next snapshot (the line then says `the
  check failed for N (first: ...)`). The snapshot records the selection rules of the code **on disk**, which
  may differ from the code a running dashboard loaded. The model pool is not recorded by a sync (it takes
  about half a minute to build): `oeisbot snapshot --all` or a `run --model` does that. Up to 30 PARI
  snapshots are kept, and a pool that flips back and forth (A, B, A) is stored each time, because only the
  newest snapshot is compared for equality.

### A win whose re-check failed (`recheck_pending`)

When a run finds new terms, the pipeline records it as `recheck_pending`, saves the full result as
`data/pending/attempt-<id>.json`, and only then asks oeis.org whether the terms are still new. When
that finishes, the run becomes a win (artifact and review) or `superseded`. It stays `recheck_pending`
when the re-check does not finish:

- oeis.org could not be reached three times (network or HTTP errors, with pauses of 30 s and 120 s);
- the re-check raised some other error (not retried);
- the process was stopped (Ctrl+C, closed window) during the re-check.

After a failure the log says `kept as recheck_pending (attempt #<id>)`, and the attempt's
`extra.recheck` holds the error (`not done: <ErrorType>: <message>`; `not done yet` after an interrupted
run). No artifact or review exists yet, and the sequence is neither picked nor attempted (skip reason
`recheck_pending`) until it is resolved. The new terms are also in the run log, as for every run.

Every `oeisbot run` retries pending re-checks before picking sequences. To retry by hand, run
`oeisbot recheck` (exit status 1 while any remain). A retry that fails logs
`still pending (<ErrorType>: <message>)` and moves on; it never stops the session.

If one stays pending, the logged error type says why:

- **A network error type** (`URLError`, `TimeoutError`, ...): wait until oeis.org is reachable.
- **`FileExistsError`**: a folder `artifacts/<A-number>/attempt-<id>/` already exists and is not this
  win's unfinished folder, for example one kept from a database that was deleted. Move that folder
  elsewhere and run `oeisbot recheck` again.
- **`FileNotFoundError`, `JSONDecodeError`, `ValueError` and similar**: the saved result is missing, or
  can no longer be read. A `ValueError` naming fields that "do not match the code" means the saved win
  predates a change to one of the classes it holds; the new terms are still in the run log. To release
  the sequence, give the win up and attempt the sequence again:

  ```
  .venv\Scripts\oeisbot recheck --release <id>
  ```

  This marks the attempt `verified`, records why and when in its `extra` (`recheck`, `released_at`) and
  renames `data/pending/attempt-<id>.json`, if it exists, to `attempt-<id>.released.json` (a result whose
  fields drifted is still the whole result in readable JSON, and nothing reads that name again). It replaces the `UPDATE attempts SET outcome =
  'verified'` this page used to prescribe (item 57), and it checks what a person at a SQL prompt cannot
  easily check: **it refuses a win whose saved result still loads** (that one is not lost: wait for
  oeis.org, or move the folder that is in the way, and run `oeisbot recheck`), it refuses a saved result
  that exists and cannot be opened (close whatever has the file open), and it refuses a row that is not
  `recheck_pending`. It exits with a message beginning `not released:` in each case and writes nothing.
  **Do not run it while `oeisbot run` is in progress**: a run records its row a moment before it saves
  the result, and a release in that moment would give up a live win. The pipeline never runs it: giving up on new terms is a person's decision. The new terms stay
  in the run log named in the attempt's `extra`; the command prints its path and says so if the file is gone. `verified` counts toward that
  sequence's selection penalty, at most once for its attempt: nothing more if another row of the same
  attempt already counts.

## Reviewing a result

A win appears as a new review (`oeisbot review list`, or the dashboard's Review inbox), with its folder
at `artifacts/<A-number>/attempt-<id>/`. Nothing has been sent anywhere. **Since 2026-11-25 there are
two ways to do the last steps**, and both are valid: by hand at a console, as the checklist below
describes, or through the dashboard's To submit tab
([below](#submitting-a-result-through-the-to-submit-page)), which gives the same lines and file, runs
step 7's look at oeis.org as a stored check, and records steps 1 and 9 with buttons. Either way a
person reads the program, checks the terms independently and presses OEIS's own Submit.

**There are seven waiting** as of 2026-12-01 (`oeisbot review list`): `#1 A385331 a(25)..a(42) new`,
in `artifacts/A385331/attempt-139/` (history items 35, 44 and 49), the first the project produced and
the one the box below is about; and six from the daemon's nights of 2026-11-25 to 2026-11-30, all
`new`: #4 A303261, #5 A133380, #6 A054133, #7 A331877, #8 A214033 and #9 A379152. Each of the six was
vetted by one agent and attacked by a second on 2026-12-01, and the verdict on each, with what to trim
or drop before submitting, is in [status](status.md#the-six-new-reviews-the-verdicts-of-2026-12-01);
**review #7 carries a wrong term and its card is blocked**
([below](#a-card-blocked-because-its-program-rounds-a-real)). Reviews #2 and #3
were closed as `rejected` on 2026-09-28 (item 49) and are not waiting on anything.

> **Read this before running anything from the checklist below.** **Steps 2 to 7 are already done**
> (item 44, 2026-09-23; the account and the re-run command are in `data/review1/README.md`), so they do
> not need repeating — in particular do **not** re-run the 775 s independent sweep or re-run A385331
> itself. **Step 7 was re-run on 2026-09-28** (item 49) and still passes: the live entry ends at a(24),
> keyword `more` is present, and all 24 published terms agree with the run. **Step 1 is deliberately not
> done**: the row is left at `new` because its status is the user's own workflow marker. An agent must
> not run `oeisbot review set`, and must never do step 8. What remains is steps 8 and 9, and both are
> the user's alone.
>
> **The step-8 material is assembled in `data/review1/SUBMISSION.md`** (item 49): the DATA line with all
> 42 terms (191 characters, inside the style sheet's 260-character guide, so nothing needs truncating),
> the `%E` extensions line, and **`b385331-submit.txt`** — the artifact b-file plus the trailing blank
> line, to be renamed `b385331.txt` before uploading. Read `program.gp` yourself regardless; that is
> step 3's real purpose and OEIS does not accept programs you do not understand.

Four notes specific to this review, so the checklist below is not misread:

- **Step 5 will look alarming and is fine here.** `timing.csv` does not continue any trend: after
  a(25) at 454 s the costs jump about, 11 of the 18 new terms landing under a millisecond while
  **a(32), a(37) and a(38) cost 66.8 s, 57.7 s and 153 s**. That is not a shortcut. a(n) is the smallest
  prime factor of an integer, so the cost is a property of the *value* — most integers have a small
  factor and a few have none below 10^7 — and it is not a function of n at all. Judge the terms, not the
  shape of the curve. The entry's own `a(3k) = 3` is provable and worth checking by hand: the n-th
  numerator is a sum of n distinct powers of 10, so its digit sum is n and 3 divides it exactly when 3
  divides n. Every new multiple of 3 in the b-file is 3.
- **Step 6 is discharged (2026-09-23, history item 44).** Two scripts do it, and the difference between
  them is the point. `scripts/verify_A385331.py` re-derives `N(n) = sum_{k=1..n} 10^(n!-k!)` from the
  sequence's *name* rather than from the entry's program, so it shares no code with `program.gp` — but
  it tests divisibility with `sum_k 10^((n!-k!) mod (q-1)) mod q`, the **same method** the entry uses,
  so a fault in that arithmetic would show up identically in both. On its own it did **not** discharge
  step 6. `data/review1/indep_A385331.py` does: it never forms `n!-k!` and never reduces modulo `q-1`,
  using modular **inverses** instead (`10^(n!-k!) = 10^(n!) * inv(10^(k!))`, with `10^(k!)` built by
  iterated small-exponent powering), with gmpy2 for arithmetic and sympy for primes. It reproduced all
  23 known terms a(2)..a(24) before being trusted on anything new, then confirmed **all 18 new terms**,
  and bounds `a(43) > 2x10^8`. Two checks beside it: `N(n)` **is** A145571, verified against the live
  entry; and for n = 2..10 the real integer `N(n)` was built and factored by plain trial division with
  no modular arithmetic at all, agreeing every time — up to n = 10, whose `N` has 3,628,800 digits.
  Beyond about n = 11 the integer has tens of millions of digits, so modular arithmetic is unavoidable.
  `data/review1/README.md` has the whole account.
- **Step 2's warnings do not apply**: 24 known terms were reproduced (not weak), the program was not
  rewritten, it is the entry's own PARI program rather than an AI-generated one, and its `forprime(p=3,
  oo, ...)` has no hard-coded bound.
- **Steps 3, 4 and 7 are done too** (item 44). Step 3: the program returns the first prime from 3 upward
  dividing `N(n) = sum_{k=1..n} 10^(n!-k!)`, the n-th numerator of a partial sum of Liouville's
  constant; the `k = n` term is `10^0 = 1` and the rest are positive powers of 10, so `N(n) == 1
  (mod 10)` and skipping 2 and 5 is sound, and `N(n)` is a sum of n *distinct* powers of 10, so its digit
  sum is n — which proves `a(3k) = 3`. Step 4: offset 1, first new index 25, b-file contiguous 1..42.
  Step 7: re-checked live on 2026-09-23 — the entry still ends at a(24), keyword `more` is still there,
  all 24 known terms agree and none of the new terms is published. **You still have to read `program.gp`
  yourself before submitting**: OEIS does not accept programs you do not understand, and that is step 3's
  real purpose.

1. **Claim it**: `oeisbot review set <id> reviewing`. The sequence stays out of future picks while the
   review is new, reviewing or submitted (and, since history item 58, when it is rejected too).
2. **Read `README.md`**, especially the warnings:
   - *Weak verification*: fewer than 10 known terms were checked.
   - *Program was rewritten*: a print loop's bounds were lifted; compare `program.gp` with `executed.gp`
     and ask whether lifting the bound changed the meaning.
   - *AI-generated program*: OEIS does not accept programs you do not understand. Treat the terms as a
     lead and re-derive them with a program you understand.
   - *Numbered by the runner*: the model wrote only the list (`members(work)` in `program.py`); the driver
     at the end of `executed.py` numbers the members from the offset and stops if they do not increase.
   - *Hard-coded bound*: terms beyond that bound may be wrong even though verification passed.
   - *A term lands below a published bound* (since 2026-09-30): a new term sits inside a range the
     entry's own comment reports as searched and empty. Either that search or this program is wrong;
     resolve which before submitting anything.
3. **Understand the program** (`program.gp` or `program.py`) well enough to explain why it computes this
   sequence. This is required, not optional.
4. **Check the index convention**: the entry's offset, and the first new index in the README.
5. **Look at `timing.csv`**: do the new terms' costs continue the trend of the known ones? A sudden drop
   can mean the program took a shortcut that is not valid.
6. **Check independently** with a second program or method.
7. **Re-open `https://oeis.org/<A-number>`** to confirm nobody has extended it since the pipeline's
   re-check (its note is in `verification.md`; for a win that was `recheck_pending`, the check that
   counted ran later than the run itself).
8. **Submit by hand**, one sequence at a time, following OEIS's own instructions: b-files are described
   at https://oeis.org/SubmitB.html, contributions at https://oeis.org/Submit.html, and formatting in the
   style sheet at https://oeis.org/wiki/Style_Sheet. The artifact's `b<number>.txt` is in b-file format,
   but check it against those instructions before uploading. Since 2026-09-28 it ends with the trailing
   blank line SubmitB.html requires (item 49); an artifact written before that date does **not**, and the
   rule's stated consequence is that the last data line — the highest new term — may be ignored.
9. **Record the result**: `oeisbot review set <id> submitted --note "..."`, or `rejected` with the reason.
   **Either one keeps the sequence out of every future draw** (since history item 58, see below). For
   review #1 that means: once step 9 is recorded, in either way, A385331 is not picked again by
   `oeisbot run` or the daemon for as long as that row stands. `review set` is not refused while the
   daemon runs.

Marking a second review for the same sequence as `submitted` is refused. `rejected` is a legal status
(`db.py`'s CHECK constraint) and is **not** in `db.OPEN_REVIEW_STATUSES`, so it does not gate a targeted
`oeisbot attempt`. **Until history item 58 it also released the sequence back into the draw**, which
is why rejecting a false win needed a reason to believe the pipeline would not simply pick it again (for
reviews #2 and #3 that reason was `pari.conjectural`, item 47, measured before the close and again
after: the pool stayed at 3,438). **Since item 58 `select.candidates` does not draw a sequence with a
`rejected` review at all.** A win for such a sequence is refused a review anyway (next paragraph), so
drawing it could only spend the run and write an artifact folder nobody is shown, and an unattended
loop would repeat that. The consequences:

- The four statuses `new`, `reviewing`, `submitted` and `rejected` each keep a sequence out of the
  draw, and no command deletes a review row. Until history item 58's Part B (slice 2, 2026-11-25) those
  were all the statuses there were, and a sequence that had had a review was drawn again only if
  someone removed the row by hand. **Since then a fifth status, `published`, lets the sequence back
  in**: it is for a review whose terms are on oeis.org
  ([below](#closing-a-review-whose-terms-are-published)). It exists in the code and in a new database;
  the real database cannot hold it until the [migration](#migrating-the-reviews-table-once) is run.
- Rejecting a win because the *run* was wrong (not the sequence) therefore gives up the sequence for
  sessions too. A targeted `oeisbot attempt A...` still runs it.
- For review #1: if A385331's terms are accepted by OEIS, the entry gains them at the next sync and
  nothing is lost by its staying out. If the review is `rejected`, A385331 stays out as well, where
  before it would have been re-run from a(1).

**A `rejected` review also refuses any later review for the same sequence** (2026-09-30, history item
51). A `rejected` row does not gate `attempt_sequence` — only the open statuses do, deliberately, so a
targeted `oeisbot attempt A162762 --model` still runs — but if such a run wins, `db.record_win` records
the attempt as `extended` with its artifact folder and **opens no review**: the console says `review
refused: A162762 already has a rejected review (#2)`, and `attempts.extra.review_refused` names the
prior row. The terms are kept; nothing appears in the inbox. If a result really is different from what
was rejected, reopen the question by changing the old row's status (`oeisbot review set 2 reviewing`),
which lifts the refusal; the pipeline never guesses.

`oeisbot review list` prints each review as three lines — the sequence and its name, then the addition
and where it came from, then the folder and note — the same facts, in the same order, as the
dashboard's inbox:

```
#1    A385331  new        a(1) = 1 and a(n) is the smallest prime factor of n-th numerator of partial sum for Liouville's constant (A145571), for n > 1.
      18 new terms, a(25)..a(42), from A385331 %o (PARI) block 1, attempt #139
      artifacts\A385331\attempt-139
```

### A longer run for a result (history item 60)

Since 2026-12-08 the daemon gives each result one longer run, one result a night, before its ordinary
sessions. Nothing has to be done for it, and no command starts one by hand.

- **Which results:** a review still `new` whose run stopped because its time ran out (`extend_budget`,
  `interrupted`, or `infeasible` for time), found with less than the top tier's 3 hours, whose sequence
  still has keyword `more` and whose terms oeis.org did not have at the last live check. A result that
  ended for another reason (a crash, a timeout on one term, memory) gets none: more time would not
  help.
- **What you see when it finds more:** the review keeps its number and its place on the "To submit"
  page, and now shows the longer range. Its note has a line `replaced by a longer run (attempt #N,
  a(i)..a(k)); it held attempt #M, a(i)..a(j)`. Its folder is the new attempt's (`artifacts/A.../attempt-N/`); the old
  folder stays on disk and its attempt shows as `superseded` in the Attempts tab. The two ticks on its
  card are cleared, and the card is blocked as "not checked against oeis.org yet" until the next
  night's live check or a Check now. **Anything you prepared by hand from the old result (a DATA line,
  a b-file, `data/review1/SUBMISSION.md`) is out of date.**
- **When it finds nothing more:** the review is as it was, and the result is not run again by the
  daemon.
- **To keep a result from being replaced** while you work on it, mark it `reviewing` on the page:
  only `new` reviews are touched. If you do so while its longer run is under way, that run's result is
  dropped (its terms are in `data/runs/` only).
- **If the note says `NOT compared with the result it replaced (...)`**, the old folder's b-file could
  not be read, so the usual check that the two results agree was skipped. Compare the two folders'
  b-files by hand before trusting the new one.
- **A `DISAGREES` warning** on the dashboard's daemon line is the one case that needs you: see the
  table under [Running unattended](#running-unattended-oeisbot-daemon).

Two lines of a result's README changed with the same item. `Peak memory` for a PARI run now gives both
figures: gp's own stack between terms, and the job's peak (which for gp is the reserved stack, not use).
A predicate search has a `Searched to` row: either how far past the last term the driver reported
having tested, or that nothing recorded it, in which case no bound on the next term can be taken from
the run. And the Review inbox now shows, on a result's row, the same two warnings its card shows: that
the run ended on an error after verification, and that the program computes with real numbers.

### Programs that compute with real numbers (history item 59)

Since 2026-12-01 the pipeline refuses a PARI program that computes with real numbers and also makes an
integer (`round`, `floor`, `ceil`, `truncate`, `\`, `\/`, `contfrac`, `bestappr`), because reproducing
the known terms cannot show that a new term was rounded the right way: review #7's program did exactly
that and carried a wrong a(37). The rule, its lists and what it costs are in
[strategies](strategies.md#programs-that-make-integers-from-real-number-arithmetic). What you see of
it:

- **In `oeisbot queue` and at the head of a session**: nothing with its own name. A refused sequence
  with no other program to run is one of the `no_supported_program` left out. `oeisbot attempt A...`
  on one prints the reason, which begins `makes integers in a program that computes with real numbers
  (it uses ...)`, and records a `no_supported_program` skip.
- **In `oeisbot queue --all` and at the head of a `--model` session**: its own count,
  `real_rounding_program` (119 on 2026-12-01). Such a sequence is not drawn for the model either; a
  Python translation into floats would reproduce the known terms for the same reason. `oeisbot attempt
  A... --model` still runs the model if you ask for one sequence by name, and the prompt then quotes
  the program under a header telling the model not to translate it into floating point.
- **In `oeisbot stats --forms`**: a row `rounds a real-number result (refused)`, for an entry with no
  usable program of which at least one part was refused this way (`cli.form_bucket`). Not run for this
  page, so no count is given here.
- **In a win's `README.md`**: `**Computes with real numbers** (...)` when the program has real
  arithmetic and rounds nothing (a real in a comparison, a test or a loop bound), and `**The program
  stopped on an error after its last term**` when the run ended on an error.
- **On a "To submit" card**: the flags `real_arithmetic` and `ended_in_error` for the same two cases,
  and a block for a result whose program rounds a real, made before the refusal existed.

**Reviewing a result whose program computes with reals** (the README warning or the `real_arithmetic`
flag). The gate checked that the program reproduces the known terms at gp's working precision, 38
digits unless the program sets more. It did not check that a comparison (`if(x < sqrt(n), ...)`), a
test or a loop bound (`for(k=1, sqrt(n), ...)`) taken from a real came out right for the new terms,
which are larger. Before submitting: read where the real is used; recompute the new terms with the
precision raised well past the size of the numbers involved (`default(realprecision, N)` in a gp
session of your own), or by an exact method (`sqrtint`, `logint`, integer arithmetic), and compare.
Agreement at two precisions is evidence, not proof, and a constant typed into the program with a fixed
number of digits is not improved by raising the precision around it.

#### A card blocked because its program rounds a real

On 2026-12-01 that is **review #7, A331877** (attempt #741), and only that one. The card shows the
sentence `program.gp makes integers in a program that computes with real numbers (it uses ...)` and
offers no DATA line, no signed line and no download. **Nothing on the page lifts the block, and the
rule is not to be weakened to lift it.** Your options, both yours alone:

1. **Reject the review**: `.venv\Scripts\oeisbot review set 7 rejected --note "..."`, or Reject on the
   page with a note. A rejected review keeps the sequence out of every draw.
2. **Submit by hand from values recomputed independently of the artifact.** The artifact's b-file must
   not be uploaded and its DATA must not be pasted: by the vetting of 2026-12-01
   (`data/item59/review.md`, the table at its end) its a(37) is wrong, the correct value being
   394349743757828972772249514248487985 by two independent recomputations at 130 and 220 digits, and
   the other 23 new terms are correct. Those recomputations were made by agents in a session and their
   reports were not kept on disk, so **recompute the terms yourself before submitting anything**; the
   same vetting notes that the entry's `%F` has `x/log(x)` where the program integrates `1/log(x)`.
   Then record it with `oeisbot review set 7 submitted --note "..."`, naming how the terms were
   recomputed.

Leaving it at `new` costs nothing but the sequence's place in the draw (an open review keeps it out).

### Checking a review against oeis.org

`.venv\Scripts\oeisbot review check ID` (history item 58, Part B, slice 2; 2026-11-25; commit `7687773` since 2026-12-01, not pushed)
asks oeis.org whether the review's new terms are published and stores the answer in the review's three
live columns. The reference for what is compared is
[pipeline](pipeline.md#the-stored-live-check-oeisbotlivecheck). **It has not been run on the real
database, which cannot store the answer until the [migration](#migrating-the-reviews-table-once) is
run.** The daemon makes the same check for every open review once a night
([daemon](daemon.md#the-nightly-review-check)), and since slice 3 the dashboard's **Check now**
button makes it too, through the same function and under the same lock
([below](#submitting-a-result-through-the-to-submit-page)). The one time it has met the real
oeis.org was through that button, on a scratch copy of the data, on 2026-11-25 at 13:54 local time:
`still_new` for review #1 (the building session's account; the answer is in the copy only).

- It makes two GET requests (the entry, then its b-file) through the rate-limited `bfile.http_get`,
  and nothing else leaves the machine. It writes the three live columns of that one row. It never
  changes a review's status.
- It takes the writers' lock, so it is refused while a daemon, a session or a sync is running, with
  the lock's usual message (`` `oeisbot review check` not started: ... is running ... ``).
- On an answer it prints one line, `review #ID: <state> (<one sentence>)`, then one `  note: ...`
  line for each of two things it may notice about the live entry (it no longer carries `more`; it is
  marked `dead`), and exits 0 whatever the state. For review #1 as it stood on 2026-11-25 the code's
  wording for an unpublished result is `review #1: still_new (none of the 18 new terms a(25)..a(42) is
  on oeis.org)` (from the format string in `livecheck.classify`; the command was not run for this
  page). The sentence carries indices and never a term's value.

The four states: `still_new` (none of the new terms is on oeis.org), `partly_live` (some are, and each
agrees), `live` (all are, and agree), `disagrees` (a term on oeis.org differs from the result's at any
index, known or new, or the entry's offset is not the one the run used). **`live` means the terms were
seen on oeis.org, whoever put them there; it never means "accepted".**

What each refusal means (each is one line and exit code 1; nothing is stored, and the answer the review
already had, if any, stays):

| Message | Meaning |
|---|---|
| `review #ID not checked: the reviews table has not been migrated ...` | the database is from before the migration. No request was made |
| `no review ID` | there is no such row |
| `` `oeisbot review check` not started: ... `` | another command or the daemon holds the writers' lock |
| `review #ID not checked: could not open the writers' lock ...` | the lock file itself could not be opened |
| `review #ID not checked: review #ID's artifact folder was not found under artifacts/` or `... artifact b-file cannot be used: ...` or `... does not end with its new terms a(F)..a(L)` or `... indices are not whole numbers` | the review's own artifact cannot be trusted as the thing to compare (it is read as strictly as the "To submit" card reads it). No request was made |
| `review #ID not checked: oeis.org could not be read (<ErrorType>: ...)` | a network fault, a timeout, an HTTP error, a connection dropped inside a body |
| `review #ID not checked: oeis.org has no entry A... (404)`, `oeis.org did not answer with the entry A...`, `the live entry A... has no DATA terms that could be read`, `... has no offset line that could be read` | the first response was not the entry |
| `review #ID not checked: oeis.org has no b-file for A... (404), though it serves one for every entry`, `oeis.org answered with a page instead of the b-file of A...`, `the live b-file of A... does not end with a line ending: the body was cut off`, ``... has a line that is not `n value` ``, `... gives a(n) twice`, `... holds no terms`, `... ends at a(m), before the entry's own DATA does ...`, `... has a line of more than 10,040 characters`, `... is N bytes, more than is read here` | the second response was not the whole b-file. **This is strict on purpose**: a b-file response that is not one must never be read as "no b-file, so the terms are still new" |

In every one of the last three rows the remedy is to run it again later; a b-file on oeis.org that
really does hold a malformed line makes that entry uncheckable until it is fixed there
([known limitations](known-limitations.md#the-stored-live-check)).

### Closing a review whose terms are published

`.venv\Scripts\oeisbot review set ID published` closes a review whose new terms are on oeis.org. It
is the user's decision, as every close is: the daemon never moves a status, and neither does `review
check`. A `published` review no longer keeps its sequence out of the draw, and a later win for the
sequence may open a new review.

Without `--force` it is the **checked close** (`db.publish_review` with `livecheck.mirror_behind`),
and it is refused unless all of these hold:

1. the review is `new`, `reviewing` or `submitted` (a `rejected` review is reopened by hand first);
2. its stored live check says `live`, **and said so within the last day** (`db.LIVE_ANSWER_KEEPS`,
   since slice 3, 2026-11-25: a check that fails stores nothing and leaves the old answer standing,
   and a review is not closed on an answer of weeks ago; an answer whose time cannot be read, or is
   dated more than 5 minutes ahead, is refused too). So run `review check ID` first, or close on the
   day after a night's check;
3. an attempt started now would not begin from the old known terms. Asked the way an attempt asks
   (`attempt.offline_known_terms`): if the entry no longer carries `more` in the local table, or is
   not in it, there is nothing to wait for; if an attempt could not decide its known terms without a
   download, nothing to wait for either; otherwise the known terms an attempt would read must reach
   the review's last new term. The reason for the rule: once closed, the sequence can be drawn again,
   and from the old known terms it would run as long as the first time and find the same terms. So
   after the terms appear on oeis.org, **the close usually has to wait for the next sync** (the
   daemon syncs at the start of every night).

On success it prints `review #ID -> published`, the status becomes `published`, and the note gains the
line `published (was <old status>)`; a `--note TEXT` is added on a further line after it, in the same
transaction (`db.publish_review(..., note=...)`; until slice 3 the command wrote the note in a second
one). **The dashboard's "Close as published" button is this same checked close** with the same three
conditions ([below](#submitting-a-result-through-the-to-submit-page)); it has no `--force`.

What each refusal means (one line, exit code 1, the row unchanged):

| Message | Meaning |
|---|---|
| `review #ID not changed: the reviews table has not been migrated ...` | the database is from before the migration; `--force` is refused the same way |
| `no review ID` | there is no such row |
| ``review #ID not changed: review #ID is `rejected`; only a new, reviewing or submitted review is closed as published`` | condition 1 (the same for one already `published`) |
| ``review #ID not changed: review #ID's last live check says `still_new`, not `live`; check again once the terms are on oeis.org`` (or `not checked`, `partly_live`, `disagrees` in place of `still_new`) | condition 2 |
| ``review #ID not changed: review #ID's `live` answer is more than a day old; check again, then close`` (or `of no readable date`, `dated in the future`) | condition 2, the answer's age |
| `review #ID not changed: the local mirror does not have a(L) of A... yet (it ends at a(M)); close this review after the next sync` | condition 3 |

Each of the last four ends with a hint in parentheses naming `--force`.

**`--force`** is the hand override: `oeisbot review set ID published --force` writes the status
through the plain status write (`db.set_review_status`) and skips all three conditions. It is not the
same write as the checked close in two more ways, both from the code: the line `published (was ...)`
is not added, and a `--note` given with it **replaces** the note the review had (as `--note` does for
every other status) instead of being appended. Use it knowing what it skips: the sequence returns to
the draw with whatever known terms the local mirror has.

To reopen a `published` review, set it to another status (`oeisbot review set ID reviewing`). Closing
it again adds a second `published (was ...)` line to the note.

### The name on the "To submit" card

The dashboard's "To submit" card (history item 58, Part B; the page that shows it was built on
2026-11-25, [below](#submitting-a-result-through-the-to-submit-page); its contents are described in
[dashboard](dashboard.md#the-to-submit-card-item-58-part-b-slice-1)) writes the submitter's name into
the `%E` and `%H` lines. **The name is the first line of `data/oeis_name.txt`**, and setting it is the
user's step:

- Write one line: your name exactly as OEIS shows it, for example `Jane Q. Example`. Save the file as
  UTF-8. A file saved as UTF-16 with its byte-order mark is read too (tested with Python's `utf-16`
  encoding, which writes one), and a UTF-8 byte-order mark is dropped.
- Allowed: letters, digits, spaces and `. , ' ’ - ( )`, starting with a letter or digit, at most 80
  characters. Not allowed: an underscore, an angle bracket, a tab. Only the first line is used.
- The file is read on every request, so no restart is needed after editing it.
- Without the file the lines carry `Your Name` and the card says the name is a placeholder
  (`name_is_placeholder`). With a file that holds nothing usable they carry the placeholder too, and
  `name_problem` says why.
- The file is local state, like everything under `data/`: never committed, and safe to delete (the
  card goes back to the placeholder). It does not exist on this machine on 2026-11-25
  (`ls data/oeis_name.txt`); the user has no OEIS account name yet.
- **What the page does without a name**: the DATA line, the two downloads and the two links are
  offered once both boxes are ticked, and the two signed lines (Extensions, and the link line for the
  b-file) stay locked, with the reason `No OEIS name is set (data/oeis_name.txt), so the two signed
  lines are not offered` (`submit.gate`; the page never offers a line that says `Your Name`).

### Submitting a result through the "To submit" page

History item 58, Part B, slices 3 and 4 (built and reviewed 2026-11-25; commit `7687773` since 2026-12-01, not pushed). The dashboard's
**To submit** tab (`http://127.0.0.1:8765/#submit`) shows one card for each review at `new` or
`reviewing` whose terms the stored check has not seen on oeis.org, and under them the reviews marked
`submitted` and not yet closed. **The page submits nothing and sends nothing to oeis.org.** It gives
you the lines and the file, and two ordinary links that open oeis.org in new tabs; you paste, upload
and press OEIS's own Submit. The hand steps of [Reviewing a result](#reviewing-a-result) remain valid
and are the same work: the page is a second way to do steps 7, 8 and 9, and for review #1 the
material in `data/review1/SUBMISSION.md` is still correct. What follows was read from
`dashboard/src/submitview.tsx`, `dashboard/src/submit.ts` and `oeisbot/dashboard/app.py` on
2026-11-25; what was and was not seen in a browser is listed in
[dashboard](dashboard.md#seen-in-a-browser-and-not-seen).

**On this machine today (2026-11-25) the page is only partly usable**, for two reasons that are both
the user's to remove: the `reviews` table is not migrated (so the tab shows a notice, **Check now** is
disabled on every card, and nothing can be closed as published), and there is no
`data/oeis_name.txt` (so the two signed lines stay locked). Review #1 is still `new`.

The steps, in order:

1. **Set your OEIS name**, once: the first line of `data/oeis_name.txt`
   ([above](#the-name-on-the-to-submit-card)). No restart is needed.
2. **Migrate the `reviews` table**, once, by day, with no daemon running
   ([below](#migrating-the-reviews-table-once)). Until then the page still shows each card, and a
   card is not held back for want of a check, because none can be stored; open the entry on oeis.org
   yourself before submitting anything from such a card.
3. **Open the To submit tab and press Check now** on the card. The server makes two GET requests to
   oeis.org (the entry, then its b-file) and stores the answer on the review. On a migrated database
   a card is blocked until an answer of `still_new` has been stored within the last day, so this is
   the first thing to do each day you use the page; the daemon's nightly pass stores the same answer
   at the start of each window. A fresh `still_new` reads `Not on oeis.org as of the last check
   (checked ...). A draft waiting in someone else's queue would not show.`
4. **Read the card from the top.** Its order is: the status, the A-number (a link to the entry), the
   name and the review's number; how many new terms and their range, where the program came from, the
   attempt, and why the run stopped; the review's note; then **what blocks the card** (each line
   begins `Blocked:`), then **the flags**, which are what should make you hesitate and never disable
   anything; then the line about oeis.org with **Check now**; then the program, opened, under the
   words "read it until you can say why it computes this sequence"; then the new terms, closed.
5. **Tick the two boxes yourself**: "I have read and understand the program", and "An independent
   check of the new terms was done, by this method:" with the method typed in the field beside it.
   The method must hold at least one letter or digit. The page never ticks a box, stores the ticks
   nowhere, forgets them on a reload, and clears them if the program, a line or a download changes
   while the page is open (it then says `What this card offers changed, so the two boxes were
   cleared: read it again.`). When both are ticked for the first time on a `new` review the page
   marks it `reviewing`.
6. **Copy the lines.** With both boxes ticked, nothing blocking and a card that refreshed, **Copy**
   is enabled beside DATA; beside Extensions and the link line it is enabled once a name is set.
   Each line is shown whether or not it may be copied. There is no Copy button for the program. The
   sentence under DATA says which of its four states it is in, and the one under the link line says
   whether uploading the b-file is optional or replaces a file the entry already has.
7. **Download the b-file**, with CRLF or LF line endings. Both end with the blank line OEIS requires.
   Which ending the upload form wants is not settled (published b-files use LF; the files this
   project writes on Windows are CRLF): if one is refused, use the other. The link carries the
   SHA-256 the card gave, and the server answers 409 instead of a file if the folder has changed
   since.
8. **Open oeis.org**: "Open the entry's edit page" and "Open the b-file page", two links in new tabs.
   Paste the lines and upload the file there, following OEIS's own instructions, and **press OEIS's
   own Submit**. Nothing on this page does that for you.
9. **Mark submitted**, after you have submitted on oeis.org. The button needs the two boxes and an
   open review, and is deliberately not held back by a block: it records what you did, and a card
   whose check went stale in the meantime must not stop that from being written down. The review's
   note gains `independent check: <your method>` and, on a second line, whatever you typed in the
   Note field. The card moves to **Submitted, not yet closed**. The sequence stays out of every draw.
10. **Later: Check now again, then Close as published.** When a check has seen every new term on
    oeis.org (`All of these terms are on oeis.org already`), the card offers **Close as published**.
    The server closes the review only if that answer is less than a day old and an attempt started
    now would read the new terms as known terms, which usually means after the next sync (the daemon
    syncs at the start of each night); otherwise it says which condition failed. A `published` review
    no longer keeps its sequence out of the draw. `live` means the terms were seen on oeis.org, never
    that an editor accepted yours.

**Reject** is at the far end of the same row, apart from Mark submitted. It needs a note that says
why, and it is pressed twice: `Reject…`, then `Really reject: this is not a result`, with `Keep it`
beside it to step back. A rejection keeps the sequence out of every draw and refuses every later
review for it, and it cannot be undone from the page: reopening any review is done at a console,
with `oeisbot review set ID STATUS`.

**What the page cannot do, by design**: move a review backwards or reopen one, mark a second review of
one sequence `submitted`, close a review as published on an old or absent `live` answer, force a
close (`oeisbot review set ID published --force` is a console command), or change anything but the
one review's status, note and stored check.

**What each refusal on the page means.** A refused write is shown in red under the line about
oeis.org, as the server's own sentence:

| What the page says | Meaning, and what to do |
|---|---|
| `The daemon is running and holds the writers' lock: it checks every open review once a night, so this one will be checked tonight.` | Check now while a night is running. Nothing was asked of oeis.org. Wait for the morning, or check after the window. (On an unmigrated database the page says the migration sentence instead, because there the daemon checks nothing.) |
| `Another command (<name>) is running and holds the writers' lock: try again when it has finished.` | a `sync`, `run`, `attempt` or another locked command is running |
| ``the reviews table has not been migrated for the live check and the `published` status: run `python scripts/migrate_reviews_partB.py` once (see docs/operations.md)`` | Check now or Close as published on the unmigrated database. Marking a review `reviewing`, `submitted` or `rejected` works without the migration |
| `oeis.org could not be read (...)`, and the other sentences of [the check's refusals](#checking-a-review-against-oeisorg) | the check got no answer it could trust (502). Nothing was stored and the older answer stands. Try again later |
| ``review #N is `rejected`; only a new, reviewing or submitted review is checked`` | Check now on a closed review. oeis.org is not asked on its account |
| ``review #N is `submitted`; it is moved to `rejected` only from `new` or `reviewing`; at a console, `oeisbot review set N STATUS [--note ...]` moves a review anywhere`` (and the like) | the page moves a review forward only: `new` to `reviewing`, and `new` or `reviewing` to `submitted` or `rejected`. Usually the review was changed elsewhere since the card loaded. The console command does the rest |
| `A... already has a submitted review (#M); not marking twice` | a second review of the same sequence cannot be marked `submitted` |
| `a rejection needs a note saying why` | the Note field was empty or held only spaces |
| `a note is plain text; it holds U+202E` (or other code points) | the note holds a control, format or private-use character (an escape, a NUL, a zero-width or right-to-left mark). Line breaks and tabs are fine. Retype the note |
| ``review #N's last live check says `still_new`, not `live`; check again once the terms are on oeis.org`` | Close as published before a check has seen the terms |
| ``review #N's `live` answer is more than a day old; check again, then close`` | the stored answer is too old to close on. Press Check now, then close |
| `the local mirror does not have a(L) of A... yet (it ends at a(M)); close this review after the next sync` | the terms are on oeis.org and not yet in the local mirror. Close after the next sync |
| `the database is busy (...); try again` | another writer had the database at that moment (the daemon recording a run). Press again |
| `no database at ...`, `the database could not be used (...)`, `the writers' lock ... could not be opened (...)` | the database file is missing, empty or not a database, or the lock file cannot be opened (503). Nothing was written |
| `writes are accepted from this machine only`, `this server was started on a wildcard host and accepts no writes` | the page was opened from another machine or the server was started with a wildcard `--host`. Open it on the machine itself, at `http://127.0.0.1:8765` |
| `writes are accepted from the dashboard's own page only` | the browser did not say the request came from this page: a browser too old to send `Sec-Fetch-Site`, or the page served over plain http from an address that is not loopback. Use a current browser on the machine itself |
| `The server could not be reached (...)` | the dashboard process is not running |
| `This card could not be refreshed: ...` (in the list of reasons, and as a `Blocked:` line) | the card's last request failed. What is shown is the last answer that arrived, and nothing is enabled from it until a refresh succeeds |
| `Review #N could not be drawn from what the server sent. Nothing is offered for it here.` | the card's data had a shape the page does not expect. The rest of the dashboard still works; restart the server if it is older than the page |

**Why writes need loopback.** The server has no password. A write is accepted only when four things
hold together: the host check is on, the request comes from `127.0.0.1` or `::1`, the browser states
that the dashboard's own page made it, and the body is JSON of a declared small size
([dashboard](dashboard.md#safety-properties)). So `--host 0.0.0.0` leaves a server that reads and
never writes (tested). `--host <a LAN address>` does the same in practice by slice 3's security
reviewer's account, which was not tried: a request to that address does not arrive from a loopback
address, and the reviewer adds that browsers send no `Sec-Fetch-Site` to a plain-http origin that is
not loopback. Reading from another machine is as before. To use the page's buttons, run the server on the default host and use a browser on the
same machine.

**After an update of the code**: restart the server (Ctrl+C in its terminal, then
`.venv\Scripts\oeisbot dashboard`), because a running server keeps the Python it loaded at start; and
run `npm run build` in `dashboard/` for a change to the page, which needs no restart. **A hard
reload is no longer needed after a rebuild**: until 2026-11-25 a browser kept the old page file and
went on showing the page from before the build (the new tab appeared only on a hard reload); the
page file is now served with `Cache-Control: no-cache`, so the browser asks each time whether it
has changed (`app.spa`; the header is in the code, and that a plain reload now picks up a rebuild
was not tried in a browser after the change).

**For a coding agent**: the buttons on the real dashboard (port 8765) are the user's. An agent never
clicks a write there and never posts to the three endpoints, as it never runs `oeisbot review set`
unasked. A browser pass that needs a write uses a scratch copy of the data on another port with its
own `OEISBOT_HOME` ([development](development.md#changing-the-dashboard)).

## Migrating the reviews table (once)

**State on 2026-11-25: not done. The real database is unmigrated, and this is the user's step: an
agent never runs it on the real database.** Until it is done everything that worked before works as
before, and the new things say so instead of working: the nightly live check is skipped with one
warning, and `oeisbot review check` and `oeisbot review set ID published` are refused (the full table
is in [data and schema](data-and-schema.md#the-one-time-migration-scriptsmigrate_reviews_partbpy),
with what the script does and checks). It is needed once per database made before 2026-11-25; a
database created by today's code needs none.

The steps, in order. Run them from `C:\gtest\OEISBot\OEISBot`, by day.

1. **Make sure no daemon is running.**

   ```
   .venv\Scripts\oeisbot daemon --status
   ```

   It must say `daemon is not running`. Between 22:00 and 08:00 the scheduled task's daemon may be
   running: wait until it has finished, or stop it (`oeisbot daemon --stop`, then `--status` again
   until it says not running). No `oeisbot run`, `attempt` or `sync` may be running either. The script
   takes the writers' lock itself and refuses if anything holds it, so this step is a courtesy to
   yourself, not the only protection. Leave time before 22:00: a daemon that starts while the script
   holds the lock waits for it.

2. **Optionally, try it on a copy first.** Copy `data\oeisbot.sqlite3` to a folder of its own outside
   `data\` and name the copy with `--db`:

   ```
   .venv\Scripts\python scripts\migrate_reviews_partB.py --db C:\some\folder\oeisbot.sqlite3
   ```

   The backup of a copy is written beside the copy (`oeisbot-before-partB.sqlite3` in that folder),
   and the real database is not opened. The session that built the script did this twice on
   2026-11-25 and reported 3 rows kept, 3 columns added and `schema_version` 2 to 3
   ([data and schema](data-and-schema.md#the-one-time-migration-scriptsmigrate_reviews_partbpy)).

3. **Run it on the real database.**

   ```
   .venv\Scripts\python scripts\migrate_reviews_partB.py
   ```

4. **What a good run prints** (the two `log(...)` calls in the script; exit code 0):

   ```
   backup written and checked: C:\gtest\OEISBot\OEISBot\data\oeisbot-before-partB.sqlite3 (<size> bytes)
   C:\gtest\OEISBot\OEISBot\data\oeisbot.sqlite3: reviews migrated (3 rows kept, 3 columns added, status `published` allowed, schema_version 3)
   ```

   The paths are printed as `config.DB_PATH` holds them, and the size is the backup's own (a
   `VACUUM INTO` copy need not be the same size as the 7,008,256-byte original). A second run prints
   `...: the reviews table is already migrated; nothing was changed`, exits 0 and writes no backup.

5. **What a refusal looks like.** One line that starts `not migrated:`, and exit code 1. **The
   database is then as it was**: either nothing had been changed yet, or the one transaction was
   rolled back. A backup that the refused run had written is removed again by the script, so it does
   not stand in the way of the next run. The messages, from the script:

   | Message after `not migrated:` | Meaning, and what to do |
   |---|---|
   | `` `oeisbot migrate` not started: `oeisbot daemon` (pid ...) is running, ... `` | something holds the writers' lock. Wait for it or stop it, then run again |
   | `... is not a database file` | the path is wrong |
   | `the reviews table has the columns [...], not the ten this migration expects` | the table is neither the old one nor the new one. Stop and look; do not force anything |
   | `a table named reviews_old exists: ...` | a trace of an interrupted rebuild made outside a transaction (this script works inside one). Stop and look |
   | `the database has objects this migration would break or lose (...); nothing was changed` | a view or trigger exists, or `reviews` has an index that is not its own. None exists today |
   | `...oeisbot-before-partB.sqlite3 already exists; move it away first ...` | the backup is never overwritten. If an earlier run was killed, that file is its backup and the database is unchanged: move the file away and run again |
   | `the database does not pass PRAGMA integrity_check as it is; nothing was changed` | the database was damaged before this script. Stop |
   | `rolled back, the database is as it was (OperationalError: database is locked)` | another connection held SQLite's write lock for more than 5 seconds (a `review set` in the middle of its write, say). Run again |
   | `rolled back, the database is as it was: <what did not hold>` | one of the checks before the commit failed, or the backup was not a faithful copy, or the database changed between the backup and the transaction. Nothing was committed. Report the message before trying again |
   | `not migrated, the database is as it was (<an OSError>)` | a file could not be opened or written |

6. **Check afterwards.**

   ```
   .venv\Scripts\oeisbot review list
   .venv\Scripts\oeisbot review check 1
   ```

   `review list` shows the same three reviews as before. `review check 1` is the first use of what
   the migration allows: it makes two requests to oeis.org and stores the answer
   ([above](#checking-a-review-against-oeisorg)). Before the migration it answers `review #1 not
   checked: the reviews table has not been migrated ...`; after it, a line such as `review #1:
   still_new (...)`. From the next night on, the daemon's log carries a line `daemon: review #1:
   <state> (...)` where it would otherwise carry the warning that the live check is skipped. The
   dashboard server must be restarted before `/api/reviews` reports `"migrated": true` or any live
   field, if it was started before this code (the one running on 2026-11-25 was); that is the user's
   process.

7. **Going back, if it is ever wanted. This is the user's call, and it has not been needed.** The
   migrated table holds every row and every old column's value the old one held (the script checks
   that before it commits). To go back all the same: stop everything that has the database open (no daemon, by
   `oeisbot daemon --status`; no `oeisbot` command; the dashboard server stopped), check that
   `data\oeisbot.sqlite3-wal` is absent or 0 bytes (a non-empty one means something still has the
   database open, or wrote and was killed: do not copy over it), then copy
   `data\oeisbot-before-partB.sqlite3` over `data\oeisbot.sqlite3`. **Everything written after the
   migration is lost by that**: every attempt, session and snapshot of each night since, and every
   review change. The backup is a copy of one moment and grows older with every night the daemon
   runs. Keep the backup until you are sure you will not want it; nothing deletes it, and it does not
   stop a later run of the script (a migrated database is recognised before the backup is looked
   for).

## Troubleshooting

### TLS errors on downloads

Some antivirus products and corporate proxies intercept HTTPS with their own certificate. Tools with
their own certificate bundles then fail, while tools using the Windows certificate store work.

- **uv** (`invalid peer certificate: UnknownIssuer`): set `UV_SYSTEM_CERTS=1`. `oeisbot setup` sets it for
  its own uv call.
- **git** (`unable to get local issuer certificate`): `git -c http.sslBackend=schannel ...`.
  `oeisbot sync` does this automatically on Windows.
- **npm**: set `NODE_USE_SYSTEM_CA=1` (supported by recent Node releases; it worked with Node 24).
- **winget** (`0x8a15005e` on the msstore source): add `--source winget`.

### Sandbox

- **Sandbox tests fail with access-denied errors after moving or copying the project**: the AppContainer
  grants are path-based. Run `oeisbot setup` again.
- **`PermissionError` importing gmpy2 or sympy inside the sandbox**: the packages were installed as hard
  links (they keep uv's cache ACL). Delete them from `tools/python/Lib/site-packages` and run
  `oeisbot setup`, which reinstalls them as copies.
- **Every run ends in `launch_error`**: less than 3 GiB + 256 MiB of physical RAM is free. Close
  applications or unload the model (`ollama stop qwen2.5-coder:14b`).
- **`runtime_problems` / tests skipped**: `tools/python/python.exe`, `tools/pari/gp.exe` or
  `data/scratch` is missing; run `oeisbot setup`.

### Model

- **`--model: no model server at ...`**: start the Ollama app (it runs the server on port 11434).
- **`model 'qwen2.5-coder:14b' not found`**: `ollama pull qwen2.5-coder:14b`, or set `OEISBOT_MODEL`.
- **Generation is very slow**: `ollama ps` shows a CPU/GPU split; lower `OEISBOT_MODEL_CONTEXT` or use a
  smaller model.

### Dashboard

- **"dashboard not built"**: run `npm install` and `npm run build` in `dashboard/`.
- **503 from the API**: the database does not exist yet; run `oeisbot setup` and `oeisbot sync`.
- **`/api/reviews/1/submission` or `/api/reviews/1/bfile` answers 404 for a review that
  exists** (every path no route claims is a 404): the server was started before the code that has them. A running server keeps the Python
  modules it loaded at start (only the built page and its assets are looked for at each request), so
  **it must be restarted to serve a new endpoint**: stop it with Ctrl+C in its terminal and run
  `.venv\Scripts\oeisbot dashboard` again. The server on this machine had been started on 2026-11-25
  before item 58's Part B, slice 1 was built, and was restarted later that day (next sentence but
  one); an agent does not stop or start it unasked. A review that does not exist also answers
  404, with the detail `no such review`. **Later on 2026-11-25 the building session of Part B's
  slices 3 and 4 restarted the server on 127.0.0.1:8765 from the final code**, so it serves the card,
  the three writes and the To submit tab; by that session's account it runs as that session's
  background process and stops when the session ends, after which `.venv\Scripts\oeisbot dashboard`
  starts it again (not checked for this page, which may not contact the server).
- **A button on the To submit tab is refused**: the table of refusals is under
  [Submitting a result through the "To submit" page](#submitting-a-result-through-the-to-submit-page).
  A POST that answers 405 means the server is older than the page (it has no such route, and the
  page route takes GET only): restart it.
- **The page looks as it did before `npm run build`**: reload. Since 2026-11-25 the page file is
  served `Cache-Control: no-cache`; before that a browser could keep it and a hard reload
  (Ctrl+Shift+R) was needed.
- **The Pick map says "The PARI pool could not be built: ..."** The reason after the colon is the
  exception's type and message. The full traceback is in the terminal that runs `oeisbot dashboard`
  (logger `oeisbot.dashboard`). Nothing is cached for a failure, so **Try again** asks for a fresh build.
  The last map that loaded stays on screen, labelled as such. This path has been exercised by tests that
  make the pool build raise, not by a failure met in use, so the reason on screen and the traceback are the
  only evidence of what went wrong; a failure that repeats is worth running `oeisbot queue` against, which
  builds the same pool from the command line.
- **The Pick map is slow to open.** It draws from the pool a session would, which is built when asked for
  (6 to 12 s for either pool, 25 s for a first build on a cold disk) and kept until the database file changes. Anything
  that commits invalidates it, so **while a session is running every visit rebuilds the pool**; the tab
  says "Building the pool" meanwhile. `oeisbot dashboard` builds the PARI one at start-up, in a background
  thread, so only the first visit after a database change waits. **Rebuild now** forces a rebuild.
- **The Pick map says there is nothing to compare with.** No snapshot of that pool is stored (a new
  database, or the model pool before a `run --model` or `oeisbot snapshot --all`), or every stored
  snapshot equals the live pool. Run `oeisbot snapshot`, change something (a session, a `sync`), and
  reload; every tile is gray until then, but the areas are still right.

## Maintenance

- **Which gp produced a result.** `oeisbot setup` and every `oeisbot run` record the runtime versions.
  The current ones are in `meta`, and each session carries a short token of its own:

  ```sql
  SELECT key, value FROM meta WHERE key IN ('gp_version', 'sandbox_python_version');
  SELECT id, started_at, note FROM sessions ORDER BY id DESC LIMIT 5;   -- note ends with gp=2.17.4/GMP-6.1.2
  ```

  `unknown` means the probe could not be trusted — **not** that gp failed to run the session. Four
  causes: the binary is missing or the probe timed out (10 s); a non-zero exit; no output; or exit 0
  from something whose banner does not say `GP/PARI`, which includes a real gp behind a wrapper whose
  preamble runs past the 300-character cap. If `gp --version` works by hand but the row says `unknown`,
  it is one of the last two. The session token is the one that survives a gp upgrade; see
  [data and schema](data-and-schema.md#meta) and
  [known limitations](known-limitations.md#runtime-provenance).
- **Refresh the mirror** with `oeisbot sync` before sessions. Sequences that lost `more` drop out of the
  pool. `oeisbot daemon` does this itself at each start, under a 10-minute limit per git command.
- **Disk growth**: `data/runs/` (logs and generated programs) and `data/bfiles/` are never pruned. Both
  are safe to delete, but deleting run logs loses the term records of past runs. The daemon's logs in
  `data/daemon/` are never pruned either and are safe to delete while it is not running. The database's pick
  snapshots **are** pruned, in the transaction that writes a new one: the 30 newest of the PARI pool
  (about 3,400 rows each) and the 10 newest of the model pool (about 26,700 rows each), set by
  `config.PICK_SNAPSHOTS_KEPT`. At those numbers they are a few tens of megabytes at most.
  See [data and schema](data-and-schema.md#pick_snapshots-and-pick_snapshot_rows-the-pool-a-session-drew-from-history-item-54).
- **Starting over**: stop any session, the daemon and the dashboard, then delete `data/oeisbot.sqlite3*` and run
  `oeisbot setup` and `oeisbot sync`. This deletes all attempt and review history, including which
  sequences were already submitted.
