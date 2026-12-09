# OEISBot

A local triage tool that finds [OEIS](https://oeis.org) sequences marked `more` (needing more terms),
tries to compute further terms, and turns verified results into review folders for a person to read.
**It never submits anything.** OEIS forbids bulk or automated submissions and programs the submitter
does not understand, so the output is a review queue: you read the program, understand it, check the
terms, and submit by hand.

Expect a trickle, not a flood. Most `more` sequences are stuck because their next term is expensive.

## How it works

1. **Sync** a shallow clone of [oeis/oeisdata](https://github.com/oeis/oeisdata) and build a table of
   the candidates: 27,083 on 2026-11-25 (oeisdata commit `be2f360122`; it was 26,814 on the snapshot of
   2026-09-17, and the number moves with every sync).
2. **Pick** candidates at random, weighted toward easy ones (probability ∝ 1/difficulty^α).
3. **Gather known terms** from the b-file (fetched from oeis.org, cached, 1 request/s) merged with the
   entry's DATA line, and skip the sequence if they disagree.
4. **Get a program**: the entry's own PARI/GP program, run for longer than its author ran it, or, with
   `--model`, Python written by a local code model (Ollama, `qwen2.5-coder:14b`).
5. **Run it in a sandbox**: a Windows Job Object and AppContainer with a hard memory cap, one process, no
   network and no access to your files.
6. **Verify**: every known term must come back as the right (index, value) pair before any new term
   counts. If the entry's own comments publish a range already searched and empty, and the rate just
   measured cannot reach the end of it, stop there instead of searching it again. Before each new term,
   estimate whether it fits the time and memory budget.
7. **Record** every run in SQLite. When a program finds new terms, re-check oeis.org and write a review
   folder under `artifacts/` (if oeis.org cannot be reached, the win waits for `oeisbot recheck`).
8. **Review** in the terminal or the dashboard, and submit by hand. The dashboard reads, except that
   its "To submit" page can mark, check and close a review; it sends nothing to oeis.org but that
   check's two GET requests, and it submits nothing.

## Quickstart (Windows)

```
uv venv .venv --python 3.11
uv pip install --python .venv\Scripts\python.exe -e ".[dev]"
.venv\Scripts\oeisbot setup        # sandbox runtimes in tools/, AppContainer grants, database
.venv\Scripts\oeisbot sync         # clone oeisdata (about 2.3 GB) and build the candidate table
.venv\Scripts\python -m pytest     # 1658 tests; proves the sandbox works on this machine
.venv\Scripts\oeisbot run -n 5     # pick and attempt 5 sequences that have PARI programs
.venv\Scripts\oeisbot review list  # anything found
```

With the local model (Ollama installed, `ollama pull qwen2.5-coder:14b`):

```
.venv\Scripts\oeisbot model-check
.venv\Scripts\oeisbot run -n 5 --model
```

Dashboard: `cd dashboard && npm install && npm run build`, then `.venv\Scripts\oeisbot dashboard`
(http://127.0.0.1:8765).

Unattended: `.venv\Scripts\oeisbot daemon` runs sessions back to back inside a nightly window
(22:00 to 08:00 by default) and exits; `oeisbot daemon --stop` and `--status` stop and check it. It
submits nothing, and it does nothing at all until you have run `oeisbot daemon --arm` once on the
machine (`--disarm` takes that back). Read [the daemon page](docs/daemon.md) first. On this machine it
has been armed since 2026-11-25 and a scheduled task starts it at 22:00 each day; by 2026-12-01 it had
run six nights (sessions 13 to 41 in the database, logs in `data/daemon/`), the last two of them
paused for hours because the drive was nearly full (the daemon pauses under 10 GiB free: from 22:02
until about 02:13 on the night of 2026-11-29, and from 22:49 to the window's end on the night of
2026-11-30, by the logs).

## Status

- All eight build steps from the [design spec](docs/design-spec.md) are implemented, and 1658 tests pass.
  The whole suite passed at that count on 2026-12-08, the day the project was shelved (1561 passed
  earlier that day, before history item 60 added its tests). The tests that launch the sandbox fail
  while the drive has under 8 GiB free, as they did from 2026-12-01 until then.
- **Shelved on 2026-12-08** by the user: nothing is submitted to OEIS, the nightly daemon stays armed, and
  the "To submit" page stays as the difference between oeis.org and what was found here. Built that
  day (history item 60): a result whose run stopped for lack of time gets one longer run, one a night,
  and a longer result replaces the one on its review; a verified run that ends on an error with
  nothing new retires its program at that budget; the Review inbox repeats the card's two warnings;
  and a result's README names both memory figures for a gp run and says how far a predicate search
  went, or that nothing records it ([daemon](docs/daemon.md#one-longer-run-a-night-for-a-result-history-item-60-2026-12-08)).
- Built on 2026-12-01, committed on 2026-12-08 as `80ab536` (history item 59): a run that ends on an error after verifying
  is recorded as `ended_in_error` and no longer as a clean `finished`; a gp precision error voids the
  run's new terms; and a PARI program that computes with real numbers and rounds the result is refused,
  because reproducing the known terms cannot show that a new term was rounded the right way. One of
  the nightly results (review #7, A331877) carries a wrong term for exactly that reason and is blocked
  on the "To submit" page ([strategies](docs/strategies.md#programs-that-make-integers-from-real-number-arithmetic),
  [operations](docs/operations.md#programs-that-compute-with-real-numbers-history-item-59)).
- Built on 2026-11-25 and committed on 2026-12-01 (`7687773`, not pushed): a "To submit" page for the
  dashboard, in four slices. The page lists each result that waits to be submitted by hand, with the lines to
  paste into oeis.org's own forms, the b-file to upload, and two links that open oeis.org. It can
  write three things, all of them to the review's own row: a status (reviewing, submitted, rejected),
  the stored answer of a check of whether the result's new terms are on oeis.org already ("Check
  now"; also `oeisbot review check ID`, and once a night under the daemon), and the close of a review
  whose terms were seen there. The stored check and the close need a one-time migration of the
  database's `reviews` table, which on the development machine has not been run yet
  ([operations](docs/operations.md#migrating-the-reviews-table-once)). Nothing in any of it submits:
  the person pastes and presses OEIS's own Submit
  ([operations](docs/operations.md#submitting-a-result-through-the-to-submit-page)).
- The sandbox runs on Windows only. A Linux `setrlimit` backend exists but has never run, and the rest
  of the project assumes Windows.
- Real runs so far (counted 2026-12-01 by read-only query, after six nights of the daemon; nights add to them): 816 sequences, 926 program runs, about 64.6 machine-hours (207, 277 and 18.6 on 2026-11-25, before the first night). **Seven results wait in review folders for a human**: A385331, extended by 18 terms on 2026-09-21, and six from the nights (A303261, A133380, A054133, A331877, A214033, A379152). Each of the six was vetted by two agents on 2026-12-01; five held, and **A331877's artifact has one wrong term** (its program rounds a real-number result; see the item above).
  (Two earlier runs looked like wins and were not: their programs are conjectural, and both reviews are
  closed as `rejected` — history items 45 and 49.)
  Nothing has been submitted to OEIS. See
  [known limitations](docs/known-limitations.md#observations-from-real-runs) and
  [status](docs/status.md) for the current state and next steps.

## Documentation

| Page | For |
|---|---|
| [Status and handoff](docs/status.md) | current state on the development machine, decisions, open items, next steps |
| [Operations guide](docs/operations.md) | install, commands, budgets, reading results, reviewing and submitting, troubleshooting |
| [The daemon](docs/daemon.md) | `oeisbot daemon`: running sessions unattended in a nightly window, stopping, recovery, the writers' lock, the scheduled task |
| [Pipeline](docs/pipeline.md) | the end-to-end flow, stage by stage, with the functions that implement each |
| [Sandbox and safety model](docs/sandbox.md) | what the sandbox guarantees, how, the tests proving it, and its gaps |
| [Verification and estimation](docs/verification-and-estimation.md) | the term protocol, the checks on each term, stop reasons, feasibility math |
| [Strategies](docs/strategies.md) | difficulty and selection, PARI program handling, local-model code generation |
| [Data and schema](docs/data-and-schema.md) | directories, run logs, artifact folders, database tables |
| [Dashboard](docs/dashboard.md) | views (including the Pick map), API, safety properties, frontend layout |
| [Development guide](docs/development.md) | module map, invariants, tests, how to extend |
| [Known limitations](docs/known-limitations.md) | gaps and surprises, with suggested fixes; observations from real runs |
| [Design spec](docs/design-spec.md) | the original spec, and a point-by-point map of how the implementation follows or deviates |
| [CLAUDE.md](CLAUDE.md) | orientation for coding agents |
