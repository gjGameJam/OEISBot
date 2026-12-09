# CLAUDE.md

Guidance for coding agents working in this repository.

**The project was SHELVED by the user on 2026-12-08** (no submission to OEIS, no further feature work;
the daemon stays armed, the "To submit" page stays as the delta between oeis.org and our findings, and
item 59 was committed and pushed that day with no whole-suite pass). The record is the first section of
`docs/status.md`, "SHELVED on 2026-12-08"; where the paragraphs below say item 59 is uncommitted or
Part B is not pushed, they describe 2026-12-01. **The real database WAS migrated on 2026-12-08**
(`scripts/migrate_reviews_partB.py`, on the user's "Run the migration now"; backup
`data/oeisbot-before-partB.sqlite3`): wherever a paragraph below says it is not migrated, that is
history too.

**After item 60 (2026-12-08, the user's last decisions before shelving): what binds, and what it
overrides below.** The user: "If a term is found for a sequence, it should still search that sequence
for more terms if they exist. I want to fix all the defects and open decisions before closing this
project", then four answers by option. **A result gets one longer run** (`db.followup_reviews`,
`Daemon.followup`, `attempt_sequence(followup=)`, `attempt._resolve`, `db.replace_review_result`;
reference `docs/daemon.md`, "One longer run a night for a result"; tests `tests/test_followup.py`, no
sandbox mark). **A sequence with an open review is still never drawn**: `select.candidates` is
unchanged, and the open-review gate in `attempt_sequence` opens only for the review named by
`followup=` and only while it is `new`; do not widen either. **The follow-up runs the program that found the result first** (by `program_sha`), **and a run the
machine or the caller stopped never uses up the one longer run** (`db._FOLLOWUP_NEUTRAL_STOPS`).
**Only `db.FOLLOWUP_STOPS`
(`extend_budget`, `infeasible` not on memory alone, `interrupted`) qualify**: the other stops cannot
gain from time, do not add them without a reason of that kind. **One a night, at the top tier, one
per budget per result** (`FOLLOWUP_EVERY_S`; the window must hold the whole extension). **A longer
result replaces the review's only when it reaches further, agrees on every shared term and the review
is still `new`**; a disagreement is an alarm, never a replacement, its message names indices and
never a value, and the daemon repeats it as a heartbeat warning (`attempt.DISAGREES`); a replacement
made without the comparison (the old b-file unreadable) says so in the review's note. **The new
dead-end clause reads `extra` only through `json_valid` and `json_type`**: keep new SQL over
`attempts.extra` guarded the same way. One independent agent reviewed the item read-only; its six
should-fix findings were fixed and tested the same day. **`db.replace_review_result` is the fourth function that writes a `reviews` row** (with
`set_review_status`, `set_review_live`, `publish_review`; `_insert_review` for a new one): it reads
the review inside its own transaction, empties the three live columns (`set_review_live` is still the
only one that fills them), and turns the replaced attempt `superseded` with `extra.superseded_by` so
that `dashboard.app.WIN` counts one win per sequence. **The daemon still moves no review's status.**
**A verified `ended_in_error` run with no new term is now a dead end at budgets no larger than its
own, time and memory both** (`db.ENDED_IN_ERROR`, the clause in `db.is_dead_end`): this overrides the
sentence in the item-59 paragraph below that says it is in no dead-end clause; it still stays out of
`db.DETERMINISTIC_FAILURES`, and a run with new terms is never retired. **The Review inbox repeats
the card's two warnings** (`submission.inbox_warnings`; `/api/reviews` sends the facts and never the
run's `detail`). **A README names both memory figures for a gp run and has a "Searched to" row for a
predicate run** (`artifact.memory_line`, `artifact.searched_line`); **the predicate driver's block
size was NOT changed and must not be without the measurement its comment asks for** (a change gives
every predicate program a new `program_sha`). Item 60 is uncommitted until the user says otherwise;
**no longer run has been started against the real database or oeis.org** (`db.followup_reviews` was
read against it once, read-only: reviews #1, #10, #11, #12, #13, #14), and the page change was built,
node-tested and seen once in a browser (review #7's row; the `ended_in_error` warning has no row to
show it). What it leaves open: `docs/known-limitations.md`, "The longer
run for a result".

**Start here:** `docs/status.md` has the current state, decisions made with the user, open offers and
next steps. Read it before doing anything, and update it before ending a working session. The user
commits the work themselves; do not commit or push unless asked. **The resume point since 2026-12-08
is "Resume here (2026-12-08, end of the day)", inside that page's first section**: what is committed
(`80ab536`) and what is not (all of item 60, file by file, with the commands to commit and push it),
what was checked, the real project's reading that afternoon, what the first night on this code should
show and where to read it, the one-line way to take the follow-up out of a night, and what must not
be done unasked. Read it first. **Until then the resume point was the page's next
section, "Resume here (2026-12-01)"**: what is committed and what is not, what happened in the six
nights since 2026-11-25 and what the user decided on 2026-12-01, the verdicts on the six new reviews,
what must not be done unasked, what remains for the user in order with the command for each, where
item 59's record is, and the read-only commands that check the state on arrival. Read that section
first. The section after it, "Resume here (2026-11-25)", is the record of that day and is superseded
where the two disagree.

**The state on 2026-12-01, which the older paragraphs below do not all know.** **Item 58 Part B is
committed, `7687773`, on the user's "commit", and NOT pushed** (`origin/main` is `11f027e`; `git log
--oneline -3`, `git rev-parse --short origin/main`): wherever a paragraph below says Part B is
uncommitted, it is describing 2026-11-25. **History item 59 is built, reviewed, mutation-checked on a
copy and UNCOMMITTED** (its own paragraph is next; evidence in `data/item59/`, record
`review.md`). **The daemon has run six nights** (2026-11-25 to 2026-11-30: sessions 13 to 41, attempts
#281 to #929, the first `interrupted` row #899) **and was paused for most of the last two because `C:`
is nearly full**: it needs 10 GiB free to start a run, the sandbox 8, and freeing the space (another
program's temporary folder, outside this project) is the user's. **There are nine reviews**: #1 and
#4 to #9 at `new`, #2 and #3 `rejected` (`oeisbot review list`). The six new ones (A303261, A133380,
A054133, A331877, A214033, A379152) were each vetted by one agent and attacked by a second on
2026-12-01; the verdict table is at the end of `data/item59/review.md` and in `docs/status.md`.
**Review #7 (A331877) carries a wrong a(37) and its card is blocked.** Nothing was submitted and no
review's status was changed. **The real database is still not migrated** (the user said on 2026-12-01
they will run the migration themselves), **`data/oeis_name.txt` is still absent, and review #1 is
still `new`** (the user said that day they would submit it by hand; nothing is recorded). **1561 tests
are collected and there has been NO whole-suite pass with item 59 in the tree**: the tests that launch
the sandbox fail while the drive is full (see "If 90 tests fail" below). Do not present one. **The
scheduled task runs the working tree at 22:00, item 59 included, as soon as the drive has room**: when
space is freed, the whole suite is to be run by day, before that night.

**After item 59 (2026-12-01): what binds.** All of it is from the code as it stands, uncommitted.
Review #7's program, `round(C*intnum(...))` at gp's default 38 digits, reproduced 15 of 15 known terms
and emitted a wrong a(37); gp then failed with `precision too low in roundr`, exited 0, and the run was
stored as `finished`. The user chose **refuse** ("Fix the pipeline first. That's critical
functionality."). **A PARI part that computes with reals and also makes an integer is refused for every
form** (`pari.rounds_a_real`, in `build_candidates` right after the conjectural check, on the raw part
text). **Do not narrow or widen `pari._REAL_FUNCTIONS`, `_REAL_CONSTANTS`, `_ROUNDING_FUNCTIONS` or the
patterns beside them without redoing the measurement** (`data/item59/measure.py`; 235 entries compute
with reals, 123 have a refused part, 109 wholly, on the mirror of 2026-12-01): `tests/test_pari.py`
asserts both tuples literally and fails if you do. The rule over-reaches knowingly (both signs anywhere
in one part refuse it; they are not required to meet), and deliberately does not read `1e6`, the wider
`^(a/b)`, or what `contfrac` is given. **Unlike `pari.conjectural`, this refusal reads LIVE CODE, never
comments or strings** (`code_mask`). **The reason carries only listed words**: names from the tuples and
the four fixed phrases (`a decimal literal`, `a fractional exponent`, `a precision setting`, `integer
division`), never the program's text, and it says the program *uses* the one *and computes with* the
other, never that one is applied to the other. **Callers key on `pari.rejected_as_real_rounding`, never
on the reason's wording** (as for `rejected_as_conjectural`). **`real_rounding_program` is the second
`left_out` key that is a selection policy**: only the `--model` draw is blocked, `oeisbot attempt A...
--model` still runs, and that asymmetry is deliberate. The model is shown such a program only under
`codegen.REAL_ROUNDING_PROGRAMS_NOTE`; the wording is the protection, do not soften it.
**`ended_in_error` (`verify.Stop.ENDED_IN_ERROR`) stays out of `db.DETERMINISTIC_FAILURES`** and out of
every dead-end clause, as `finished` was; whether a verified one with no new term should retire its
program is an open question for the user, not a fix to make. **The precision case voids and never the
reverse**: `gp_lost_precision` turns every `new` record of a verified gp run to `void` and the stop to
`ended_in_error`, whatever stopped the run and whichever of us stopped it first; nothing may un-void a
term or exempt a stop from it. **A stop of our own keeps its name when gp had already failed**, and its
detail gains only the fixed words `verify.ALREADY_FAILED_NOTE`. **The model's note never carries the
detail of an `ended_in_error` stop** (`codegen.slow_program_note`): that detail is the program's own
stderr and could hold a held-out value. **`submission.py` spells `ALREADY_FAILED_NOTE` itself**, because
it may import nothing that can start a program or make a request, **and a test holds the two to one
spelling** (`test_a_run_we_stopped_after_the_program_had_failed_is_flagged_too` in
`tests/test_submission.py`); change both or neither. **An in-memory test of the harness goes in a module
with no `sandbox` mark** (`tests/test_endings.py` exists because `tests/test_verify.py` is skipped whole
without the runtime, and 25 mutants survived the first mutation run for that reason alone); remember
that `tests/test_attempt.py` is marked whole too. **On the card, a program that rounds a real is a
BLOCK, on a reviewer's evidence, and review #7 is blocked by it: it must not be "unblocked" by
weakening the rule, turning the block into a flag, or editing the artifact.** The user's options for #7
are to reject it or to submit by hand from independently recomputed values; both are the user's.
`real_arithmetic` and `ended_in_error` are flags and disable nothing. **Stored rows and written folders
are not rewritten**: attempts #741 and #886 stay `finished` in the database and in their READMEs.
**`data/item59/mutate.py` runs on a copy and only when the user asks** (its last run: 70 mutants, 1 not
killed, the pool key in `attempt.py`, unjudged on the copy and shown killed in the real tree by the
building session's account). **Nothing about gp's behaviour was confirmed by running gp, and the item's
sandbox-dependent tests have not been seen passing**: say so wherever the item is described, until a
whole-suite run on a drive with room has passed. Reference: `docs/verification-and-estimation.md` ("A
run that ended on an error after verification"), `docs/strategies.md` ("Programs that make integers
from real-number arithmetic"); what it leaves open: `docs/known-limitations.md`, "How a run's ending is
recorded, and programs that round a real".

**Waiting on the user (2026-09-28), one review.** The project's first win, A385331 a(25)..a(42), sits in
`artifacts/A385331/attempt-139/` with an open `reviews` row at status `new` (`oeisbot review list`).
**Steps 2-7 of the review checklist are done, step 6 included** (item 44; evidence in `data/review1/`),
so do not redo them; **step 7 was re-run 2026-09-28 and still passes** (item 49). What is left is only
what a human may do: **step 8, submitting by hand, and step 9, recording the outcome**, with the material
assembled in `data/review1/SUBMISSION.md`. Nothing has been submitted. Do not close the review, change
its status, submit anything, or re-run A385331 on your own initiative. **History items 34 and 36 to 54 are
committed and pushed as `f0081d9`** (2026-10-14, on the user's "Commit and push"; `origin/main`,
what it holds is in `docs/status.md#what-is-committed`). That answer covered the work to item 54 only:
anything built after it still waits for its own request to commit. **Item 55 (the Pick map's loose ends) is
commit `a6ae951`, pushed, and `origin/main`** (2026-11-18, on the user's "Commit item 55 first", which included
the push). **Item 56 (the dashboard
defect sweep, 2026-11-17 and 18) is commit `31d5b7e`, pushed, and `origin/main`** (2026-11-18, on the user's
"Commit and push first"; the evidence is in `data/item56/`). **Item 57 (the tie-up of the open roadmap items,
2026-11-18; evidence in `data/item57/`) and item 58, Part A (`oeisbot daemon`: sessions unattended in a
nightly window, with the writers' lock, the stop hooks and three selection-rule changes; 2026-11-22 and 23;
evidence in `data/item58/`, `final_audit.md` and then `safeguards.md` last; reference in `docs/daemon.md`),
with its section F, the safeguards the user asked for on 2026-11-23** (arming, `oeisbot/guard.py`, the
harness's own check), **are one commit, `11f027e`, pushed, and `origin/main`** (2026-11-25, 53 files, on the
user's "commit items 57 and 58" and then "push"; `git log -1 --oneline` and `git rev-parse --short
origin/main` both gave `11f027e` that day). They were built, reviewed and uncommitted until then. 903 tests
passed with both items in the tree (whole suite run 2026-11-23, the 3 documentation guards included; not
re-run for the commit's documentation pass). Anything built after a commit still waits for its own request:
**Part B of item 58, the dashboard's "To submit" page, was started on 2026-11-25, and ALL FOUR slices
were built and reviewed that day, the three Python ones mutation-checked on a copy. Part B was
uncommitted until 2026-12-01 and is commit `7687773` since, not pushed.** Slice 3 is the dashboard's first writes, three POST routes that each change one
`reviews` row (`oeisbot/dashboard/app.py`); slice 4 is the page (`dashboard/src/submit.ts`,
`dashboard/src/submitview.tsx`). **Of the two things the user was being asked on 2026-11-25, the commit
is done (2026-12-01) and the migration is not.** Slice 1 is the "To submit" card's contents, read-only
(`oeisbot/submission.py`, two GET endpoints in `oeisbot/dashboard/app.py`, `tests/test_submission.py`).
Slice 2 is the stored live check: `oeisbot/livecheck.py`, a fifth review status `published` and three
live columns in `oeisbot/db.py`, the one-time migration `scripts/migrate_reviews_partB.py`, a step in
the daemon's night, `oeisbot review check ID`, the checked close `oeisbot review set ID published`, and
the card's live fields (`tests/test_livecheck.py`, `tests/test_reviews_partB.py`). **THE REAL DATABASE IS NOT MIGRATED: the migration has not been run and the user has not said to run
it. It is the user's
to run, once, by day, with no daemon running (`.venv\Scripts\python scripts\migrate_reviews_partB.py`);
never run it on the real database yourself.** Until then the nightly live check is skipped with one
warning, `review check` and `review set ID published` are refused (`db.NotMigrated`), the card has no
live answer, the page's Check now is disabled and its `check` and `publish` requests answer 409, and
everything that worked before works as before. **The daemon is armed and has run nights since
2026-11-25 at 22:00, on the working tree and the old table** (every night's log has the one `live
check is skipped` warning). **The user has no OEIS name set**
(`data/oeis_name.txt` is absent, 2026-12-01), so the page's two signed lines are locked; **review #1 is still
`new`.** **The dashboard server on 127.0.0.1:8765 was restarted on Part B's final code on 2026-11-25
by the session that built the page; it was that session's background process, and whether a server is
running on 2026-12-01 was not checked.** In the same commit as the slices: a
`--status` fix in `oeisbot/daemon.py` and two tests that had been reading the real project. **1447
tests** were collected at that commit (2026-11-25, `python -m pytest --collect-only -q -p
no:cacheprovider`; the whole-suite result is in `docs/status.md`, "What is committed, and what is in
progress"), **1561 with item 59 in the tree** (the same command, 2026-12-01; no whole-suite pass), and
122 node tests are written (`test(` at line starts in `dashboard/test/*.test.ts`, counted again
2026-12-01). The
state, slice by slice, is in `docs/status.md`, "What comes next in the build"; the
records are `data/item58/partB-slice1.md` to `partB-slice4.md`.

**Item 58: what is and is not done (2026-11-25).** The user asked for the project to run continuously
and for submission to be automated, then ruled automated submission out ("It is against policy for
automated submissions and programs you do not understand"): **invariant 1, "Nothing submits", is
unchanged, and nothing may automate a submission.** Decided by the user: sync-driven picks and a budget
ladder, no model pool; idle hours only, window 22:00 to 08:00, the task may wake the machine; the daemon
first (Part A, built and committed), then a dashboard "To submit" page (**Part B: the user decided on
2026-11-25 that it is to be started now; all four slices built that day, committed 2026-12-01 as
`7687773`, not pushed**: narrow
writes for review status, two links that only open oeis.org beside copy buttons, the user closes
reviews; plan in `data/item58/plan.md`). **Done by the user on 2026-11-25, each by their own hand:** one
`oeisbot sync` with the pull (the first since 2026-09-17; the mirror is now `be2f360122`, 27,083
candidates, pick snapshot #2); the scheduled task written and imported (`schtasks /query /tn "OEISBot
daemon"` shows it `Ready`, daily at 22:00, `Interactive only`; `oeisbot daemon --task-xml FILE` only
writes the definition, **nothing in the project registers a scheduled task, and you must not either**;
`oeisbot-daemon.xml` at the root is that definition, untracked and deliberately left out of git);
**the daemon ARMED** (`data/daemon/armed`, written 2026-11-25 11:28 local time), so **the task's start at
22:00 runs a real night, the first on 2026-11-25, and it runs the working tree as it stands at that hour,
committed or not** (the task starts `pythonw -m oeisbot.cli` in the project root: do not leave
`oeisbot/` half-edited or broken overnight); and one watched foreground run with `--window
11:00-12:00`, which was ended during its sync by a second Ctrl-C before any session started (no attempt
row then, still 280 that day; the `interrupted` row that run was meant to show was first written by a
real night, attempt #899 on 2026-11-30; the account is in
`docs/status.md`, "What the user did on 2026-11-25"). The dashboard server was restarted the same day on the
user's "go for it", and the daemon line seen in a browser in its "not armed" wording only; it was
restarted again later that day, on Part B's final code, by the session that built the page. **Still not
done on 2026-12-01:** `tests/test_sandbox.py` under the
scheduled task (plan A5; the daemon's sessions themselves have run under it since 2026-11-25, 29 of
them by 2026-12-01); the user has no OEIS account name yet (their TODO). Do not start the daemon, a
sync or a session on your own initiative; arming and disarming stay the user's alone.
What remains for the user, in order, with commands, is in `docs/status.md`, "The user's next steps, in
order".

**The safeguards (item 58, section F, 2026-11-23): what binds.** They exist because tests of item 58
reached the real project three times in two days (a real `git fetch`; a real `data/daemon/stop`
written by a mutant of the guard itself; the real database opened for writing by a draft test; no row
changed in any). **Never arm the daemon**: `oeisbot daemon --arm` (and `daemon.arm()`, and creating
`data/daemon/armed` by any other means) is the user's alone, like closing a review; unarmed, every
start logs one line and exits 2, and `Daemon.run` raises `NotArmed` (a refusal, exit 2, never a fault). **Never bypass `oeisbot/guard.py`
or the wall in `tests/conftest.py`**: do not remove a `guard.refuse_*` call, and in a test never
delete `PYTEST_CURRENT_TEST` or `OEISBOT_UNDER_TEST` from the environment or replace
`guard.REAL_DIRS` (only `tests/test_guard.py` may, to test the guard). **A test of a safeguard is
never aimed at the real project**: declare a temporary directory real and point every path there
(`test_guard.py`'s `fake_real`), stub the dangerous step first where there is no path to redirect,
and always give `real_connect` a path. **Never call `monkeypatch.undo()` in a test**: it takes back
every patch made through the fixture, the wall in `tests/conftest.py` and every fixture's redirect of
the paths included, and the rest of the test then runs against the real project. **And a test never
asserts on the real project's state** (that a real file exists, or does not; what the real `--status`
says): compare before and after if the point is that the test did not change it. Both are binding
since 2026-11-25, when two tests that broke these (`test_an_unarmed_start_does_nothing_at_all` in
`tests/test_daemon.py`, `test_the_daemons_own_files_are_not_the_real_ones` in
`tests/test_isolation.py`) failed the day the user armed the daemon; a patch that must end before the
test does goes in `with pytest.MonkeyPatch.context() as m:`. **A new write under `data/` or `artifacts/` gets a
`guard.refuse_if_real` call before it** (15 in `oeisbot/` today, and a sixteenth in
`scripts/migrate_reviews_partB.py` since 2026-11-25; table in `docs/development.md`, "The product's own
guard"). **In any experiment script set `OEISBOT_UNDER_TEST=1` and a fresh `OEISBOT_HOME` before
importing `oeisbot`.** **`data/item58/mutate.py` runs alone and only when the user asks**: it changes
the working tree, stops if the real project changes, and if killed leaves `MUTANT_IN_TREE.json` at the
root, which stops pytest, the harness and the daemon until the file it names is restored from its
`.orig` copy. **After any agent, harness or mutation run, verify the real project by looking**
(read-only): the database's size, time and counts (on 2026-11-25, after the user's sync and before the
first night: 7,008,256 bytes, 2026-11-25 11:15 local time, no `-wal` or an empty one;
280 attempts, 12 sessions, 3 reviews, 456 predictions, 2 snapshots; `ls -l` and a read-only query,
that day), `data/daemon/` (it exists since 2026-11-25: `armed`, `heartbeat.json`, a log per day, and a
leftover `stop` the next start removes) and `data/writer.lock` (it exists, 0 bytes; a lock nobody holds
is the normal state), no `*.lock` in `data/oeisdata/.git`, no
`MUTANT_IN_TREE.json`; the commands are in `docs/status.md`, "Checking the state on arrival". **From the
first night the armed daemon runs (the task fires at 22:00, first on 2026-11-25) the database changes every
night**, so that size, time and those counts are only a baseline until then: afterwards compare against
what the night's log in `data/daemon/` and `oeisbot daemon --status` say ran, and take a fresh reading
before your own agent or harness run so there is something to compare with after it. **That baseline is
history: on 2026-12-01, after six nights, the reading is 8,044,544 bytes dated Dec 1 08:00 with no
`-wal`; 929 attempts, 41 sessions, 9 reviews, 1,062 predictions, 8 snapshots (`ls -l` and a read-only
query that day); `data/daemon/` holds `armed`, `heartbeat.json` and seven logs; and it moves again
every night the drive has room.** Until 2026-11-25 the
figures were 6,791,168 bytes, 2026-10-13 21:30, 1 snapshot, and neither `data/daemon/` nor
`data/writer.lock` existed. What
the safeguards do not cover: `docs/known-limitations.md`, "The safeguards against reaching the real
project". All four mutation sets were run clean on 2026-11-23 under the harness as it now is (29, 16,
107 and 44 mutants, 196, none surviving; `data/item58/mutation_slice1.txt` to `4`). **The one snapshot
that holds everything, the 14 untracked files included, is `refs/item58/complete`** (check it with
`git for-each-ref refs/item58/complete`); the older `refs/item58/*` hold tracked files only. Since
2026-11-25 all of it is in commit `11f027e` and on `origin/main`, so those refs are no longer the only
copy of anything; the seven are still there (`git for-each-ref refs/item58`), local and never pushed.

**After item 58 Part B slice 1 (2026-11-25): what binds.** `oeisbot/submission.py` assembles the "To
submit" card for one review, and its docstring's three rules hold: **the artifact folder is read once**
(`assemble` returns the card and the terms it checked, the download is made from those terms, and the
card carries each download's SHA-256, which the endpoint takes back as `expect`); **a term is never
turned into a number** (checked as one canonical decimal integer, then carried as text; the caps are
`MAX_BFILE_BYTES`, `MAX_VALUE_DIGITS`, `MAX_INDEX_DIGITS`, `MAX_PROGRAM_BYTES` and
`MAX_NEW_TERMS_SHOWN`); **text from an entry, a model or a hand-edited row goes through `visible`
before it is put into a sentence**. A flag never disables anything and a block empties the card of
every line and download: do not turn one into the other without a reviewer's reason (the stale-result
check was made a block on purpose). **A new block or flag needs a test in `tests/test_submission.py`.**
**`submission.py` must never import anything that can make a request**: two tests pin it
(`test_nothing_in_the_module_can_make_a_request` lists its imports exactly,
`test_importing_the_module_loads_nothing_that_talks_to_a_network` asks a fresh interpreter), and the
live check of slice 2 therefore lives in a module of its own (`oeisbot/livecheck.py`, which imports
`submission` and not the other way round). The two endpoints are GETs that open
read-only connections; **slices 1 and 2 left the dashboard's read-only invariant as it was, and slice 3
reworded it** (three writes; the paragraph on slices 3 and 4 below). **Mutation checks for Part B run on a copy of the code, `data/item58/mutate_partB.py`, never
`data/item58/mutate.py` while the daemon is armed.** **The 22:00 rule: the scheduled task runs the
working tree, so the tree is green before 22:00 and no night-path file is left half-edited** (`cli.py`,
`db.py`, `attempt.py`, `daemon.py`, `select.py`, `verify.py`, `config.py`, `lock.py`, `guard.py`,
`ingest/*`, `artifact.py`; since slice 2 a night also imports `livecheck.py` and, through it,
`submission.py`). **Slice 2 is built, and its one-time hand migration of the real `reviews` table (a
fifth status `published` and three live-check columns, by the plan's critic) is NOT done: by day,
daemon not running, run by the user, who is being asked and has not said to run it** (next paragraph).
`data/oeis_name.txt` (first
line, UTF-8) is the user's to write; absent, the lines carry `Your Name` and the page keeps their Copy buttons locked. A dashboard server
must be restarted to serve code newer than itself. What the slice leaves open is in
`docs/known-limitations.md`, "The "To submit" card".

**After item 58 Part B slice 2 (2026-11-25): what binds.** All of it is from the code as it stood that
day (commit `7687773` since 2026-12-01). **`db.connect()` never alters a table**: `CREATE TABLE IF NOT EXISTS` is a no-op on one
that exists, and the first writer to connect after an upgrade could be the daemon at 22:00 with no
backup. So a database from before this slice keeps its old `reviews` table until the migration is run,
and **code that needs the new columns or the status `published` asks `db.reviews_migrated(conn)` first**
and raises or reports `db.NotMigrated` when the answer is no; do not write code that assumes the
columns are there. **Never run `scripts/migrate_reviews_partB.py` on the real database yourself**, with
or without `--db`: it is the user's, once, by day, with no daemon running, like arming; on 2026-11-25
it has not been run and the user has not said to run it (`ls data/oeisbot-before-partB.sqlite3` finds no
file, and that backup is what every real run writes first). **`published` is a status, not a "closed
at" column, so that every reader that enumerates statuses excludes it without being edited**
(`db.OPEN_REVIEW_STATUSES`, `db.open_review`, the one-submitted rule, `select.candidates`, the
daemon's waiting count): a `published` review keeps nothing out of the draw and refuses nothing, and
**a new reader of review statuses must enumerate the ones it means too**, never test "not rejected".
**The daemon never moves a review's status**: `Daemon.check_reviews` stores what it saw
(`db.set_review_live`) and nothing else, one try per open review per start, and nothing in it may end
a night (every failure is a warning); closing a review stays the user's, by `oeisbot review set ID
published`. **`livecheck.fetch` is strict on purpose and must not be relaxed to "no b-file means still
new"**: a b-file response that is not the whole b-file (a 404, a page, an empty or cut-off body, a
malformed line, a file ending before DATA does) is `livecheck.Unreadable` and stores nothing, because
read as "no b-file" it made the answer `still_new`, the one wrong answer that invites submitting
published terms (the slice's blocker;
`test_a_bfile_response_that_is_not_the_whole_bfile_is_unreadable_and_never_still_new`). **`attempt.recheck`
is left alone and is not reused**; one test holds the two to the same answer
(`test_recheck_and_the_live_check_agree_on_whether_the_terms_are_new` in `tests/test_livecheck.py`), so
change neither without it. **`review` stays out of `cli.LOCKED`**: `review check` contacts oeis.org
and takes `lock.writer` inside its own handler (`cli._review_check`), so that `review list` and
`review set` go on working while a daemon runs; a new writer subcommand under an unlocked command
does the same and gets its own test, because `tests/test_lock.py` sees top-level commands only.
**A write to `reviews` goes through `db.set_review_status`, `db.set_review_live` or
`db.publish_review`** (and `_insert_review` for a new row): each is one `BEGIN IMMEDIATE` transaction
(`db._immediately`; a savepoint inside a caller's transaction), `set_review_live` is the one writer of
the three live columns and never moves `updated_at`, and `publish_review` is the checked close (stored
state `live`, since slice 3 no more than a day old, an open status, and a gate; the command and the
dashboard's `publish` endpoint both pass `livecheck.mirror_behind`). **Since slice 3 every write to
`reviews` follows that rule**: the one that did not, `cli.cmd_review` appending the `--note` of a
checked close with its own `UPDATE`, is gone (`publish_review` takes `note` and writes it in the
close's transaction); do not add an `UPDATE reviews` anywhere else. `oeisbot review set ID published --force` is the
hand override through the plain status write and skips the conditions. **On a migrated database the
card of an open review is blocked until a check was stored within the last day** (`live_fresh`,
decided in `submission.assemble`, not in the page); on an unmigrated one it is not (`live_available`
false). **Mutation checks for this slice ran on a copy** (`data/item58/mutate_partB.py slice2a` and
`slice2b`, 74 and 64 mutants, none surviving in the final runs by the result files' last lines on
2026-11-25); the harness hashes `oeisbot/`, `tests/` and `scripts/`, so nothing edits those while it
runs. **Nothing of the slice has run against the real database yet; one live check has been made against
the real oeis.org, on a scratch copy** (the browser pass of slice 4, 13:54 local time on 2026-11-25:
`still_new` for A385331, stored in the copy only). What it
leaves open is in `docs/known-limitations.md`, "The stored live check".

**After item 58 Part B slices 3 and 4 (2026-11-25): what binds.** All of it is from the code as it
stood that day (commit `7687773` since 2026-12-01). **The dashboard has exactly three writes, and they share one guard.** `POST
/api/reviews/{id}/status`, `/check` and `/publish` each change one `reviews` row and nothing else;
every GET still opens `db.connect(readonly=True)` or no database. **Every request that is not a GET or
HEAD passes `app.write_refusal`, in the middleware, before any endpoint runs**: the host check on, a
loopback client, `Sec-Fetch-Site: same-origin` PRESENT, `application/json`, a `Content-Length` of at
most 16,384. **The check lives in the middleware and never in an endpoint**, so that no endpoint can
forget it. **Never loosen `WRITE_CLIENTS` or `ALLOWED_HOSTS`, never add CORS headers, never turn
`proxy_headers` on** (`cli.cmd_dashboard` passes `proxy_headers=False` because writes are accepted by
client address and uvicorn's default takes that address from `X-Forwarded-For`), **and never bring
`/api/docs` back** (Swagger's CDN script would be the dashboard's own page to every check).
`tests/conftest.py` asserts the real `WRITE_CLIENTS` before adding `testclient`, as it does for
`ALLOWED_HOSTS`. **A fourth write needs the user's say, the same guard, its route named in
`test_the_write_routes_are_exactly_these_three_and_every_other_route_only_reads`** (which reads the
routes from the app, so an unnamed write fails the suite, and proves every GET read-only) **and a
test attacking it; and nothing ever writes in answer to a GET**, which the guard does not see. **A
write to `reviews` from the dashboard goes through `db.set_review_status` (with
`only_from=PAGE_MOVES[...]` and `append_note=True`), `db.publish_review` (with
`livecheck.mirror_behind`) or `db.set_review_live` (by way of `livecheck.check_review`, under
`lock.writer` taken without waiting)**; `app.py` holds no SQL that writes. **The page moves a review
forward only** (`PAGE_MOVES`); reopening one is the console's. **Notes from the page are plain text
and append**; the console's replace. **`publish_review` refuses a `live` answer more than a day old**
(`db.LIVE_ANSWER_KEEPS`), for the console's checked close too. On the page (`dashboard/src/submit.ts`
decides, `submitview.tsx` draws): **the page builds no string that can be copied and no link**: the
lines are the card's, and every link passes `oeisHref` or is `bfileHref`'s route to this server;
**what is enabled reads `card.blocked` through `gate`, never `shownBlocks`**, which is for display;
**the two boxes are never ticked or stored by code**, and are cleared when the card's `fingerprint`
changes; **nothing closes or rejects a review but a person's press** (Reject takes two); a card that
could not be refreshed enables nothing; there is no Copy button for the program; **`submit.ts` has no
imports**, like the other modules node tests. **The agent rule that goes with all this: AN AGENT
NEVER CLICKS A WRITE ON THE REAL DASHBOARD (port 8765) AND NEVER POSTS TO ITS THREE ENDPOINTS**, just
as it never runs `oeisbot review set` unasked. **A browser pass that needs a write uses a scratch
copy** of the database and of `artifacts/` on another port with its own `OEISBOT_HOME`, as was done
on 2026-11-25 (port 8766), and the real database's size and date are compared before and after.
**Mutation checks ran on a copy** (`data/item58/mutate_partB.py slice3 1-27` and `28-54`, 54 mutants,
none surviving in the final runs by the two result files' last lines; the page has no mutation run).
What the slices leave open is in `docs/known-limitations.md`, "The dashboard's three writes and the
"To submit" page": above all, **any program on this machine can send the four headers (there is no
secret)**, Check now has no total deadline and holds the writers' lock while it runs, and the page
was seen in one browser, one theme and one size, on a scratch copy.

**After item 58: what binds.** **`interrupted` (`verify.Stop.INTERRUPTED`, `db.INTERRUPTED`) must stay
outside every dead-end rule, outside `db.DETERMINISTIC_FAILURES`, outside the failure penalty
(`select.candidates`) and uncooled** (`daemon.Cooldown`): the daemon stops runs every night for the
clock's reasons, and a row that counted would wear down its own pool. **Never add a `Budgets` field for
a tier**: a tier is `replace(DEFAULT_BUDGETS, verify_wall_s, extend_wall_s)` (`daemon.Tier.budgets`),
and a new field strands every saved win in `data/pending/`. **The cooldown judges a row only at budgets
no larger than the row's own** (`extra.verify_wall_s` / `extend_wall_s`); the first version did not and
emptied every tier above the first. **A `verify_timeout` is a dead end only with CPU time of at least
80% of the verify budget asked now** (`db.is_dead_end`), not of its own wall time: the second form let
two sequences with 288 s and 474 s of CPU back into the 60 s pool. **A sequence with a `rejected`
review is not drawn** (`select.candidates`), so every review status now keeps a sequence out of the
draw; only the draw, a targeted `oeisbot attempt` still runs it. **`Harness.on_line` reads nothing
after a halt** except the driver's contract error. **The daemon and the commands in `cli.LOCKED`
(`run`, `attempt`, `sync`, `recheck`, `fetch-bfiles`, `setup`, `snapshot`) share one writers' lock**
(`oeisbot/lock.py`, an OS lock on `data/writer.lock`; the file's contents decide nothing): **a new
command must be classified**, in `LOCKED` or in `tests/test_lock.py`'s `UNLOCKED_COMMANDS`, and a
script that calls the library directly must take `lock.writer` itself. **Tests never reach the real
database, mirror or network**: the autouse wall in `tests/conftest.py` raises `ReachedTheRealProject`,
and it exists because on 2026-11-22 a reviewer's mutant started a real daemon night from a test (a real
`git fetch` ran; a stale `index.lock` was left in the mirror and removed; the database was not
changed). **Do not bypass or weaken the wall**, and remember `data/item58/mutate.py` mutates the working
tree itself: nothing else may read, run or edit the code while it runs. **`dashboard/src/daemonline.ts`
joins the modules with no imports**, and `/api/daemon` must go on writing nothing (`lock.held` creates
no file). **A session that raises is charged to `Daemon.in_hand`, never to the heartbeat's
`a_number`** (the rework's one bug: an innocent finished sequence got the `daemon_error` skip). **Only
`--stop`, the window's end and Ctrl-C are graceful**; every other ending is a kill, and recovery at the
next start is the design, not an accident. **How old the mirror is comes from `meta.pulled_at`**
(`daemon.pulled_at`; written only by a sync that pulled), not from `synced_at`, which `sync --no-pull`
moves too; `synced_at` is read only while the key is absent, as it was in the live database until the
first pull (the user's sync of 2026-11-25 wrote it: `2026-11-25T16:14:56+00:00`). **The sync's repair removes the mirror's `index.lock` only after its own reset was ended by
the time limit** (`oeisdata.update`, `GitTimeout`); a reset git refused leaves the lock, the repair
fails on it, and `MirrorUnusable` costs that night its sessions: do not widen the removal, the lock may
be a live git's. **A daemon that finds the lock held waits for it while its window is open** (every 60 s);
the locked commands never wait. And git and the version probes are started with `CREATE_NO_WINDOW`
because the task runs under `pythonw`, where every console child would otherwise open a window (the
sandbox itself still uses `DETACHED_PROCESS`, see `docs/sandbox.md`).

**After item 57: what binds.** **A predicate driver's term line must keep `value - start + 1 == work`**
(`verify.Harness.on_line`, only with `ScanTracking`): a line that breaks it halts as `protocol`, before the
index or the value is looked at, and its detail carries no number; keep both. **`bounds.py` reads three more
things and deliberately not three others**: number words to `decillion`, a factorial directly after a whole
number (never `!=`, `!!` or `20!/2`, and its `!` does not end a sentence for `_borrowed`), and `are the only
terms [known] up to X` with nothing but a number in the clause (`_ONLY_TERMS`, `_NUMBER_ONLY`). `checked /
tested up to X`, `none found up to X` and primorials were measured as wrong about half the time they would be
live (`data/item57/bound_gaps.txt`) and `tests/test_bounds.py` pins them unread: **do not add them without
redoing that measurement**, a bound read too high is the one error a session cannot undo. **A pending win is
given up only by `oeisbot recheck --release <id>`**, never by the pipeline and never by SQL: it refuses a
saved result that still loads or that cannot be opened, and keeps a drifted one as
`attempt-<id>.released.json`; do not run it while a session is running. **`dashboard/src/tabs.ts` joins the
modules that must have no imports.** A row of tabs is one Tab stop and the arrow keys move the focus without
opening; on a touch screen a tile opens on the second tap (`tabs.tapActs`, with `armed` cleared whenever
another tooltip takes over); an `extended` run that is not a win says which kind (`tabs.notAWin`).
**Wolfram Engine is struck** (the user, 2026-11-18: "I don't need to use it and want to keep this project
lean"), after the shapes of the 5,282 Mathematica-only programs were counted (`data/item57/mma_shapes.txt`)
and the tradeoffs set out. Nothing was installed. Do not propose a second runtime, or re-open this, unless
the user asks.

**If 90 tests fail and every one says `disk_cap`, the disk is full, not the code** (2026-11-18). The sandbox
stops any run when the drive has less than `reserve_disk_bytes` (8 GiB) free, and `C:` had 7.3 GB. Do not
lower the reserve to get a green run; ask for disk space (the user freed some and the suite passed).
**It happened again on 2026-12-01, and is the state on arrival**: the drive had under 2 GiB free at
midday by the building session's account (4.0 GiB by `df` later that day), about 100 tests fail for it
now (104 failed of 1555 in that session's one whole run, the documentation guards among them; item 58
added tests that launch the sandbox), and the daemon, which needs 10 GiB, spent most of two
nights paused. The space is in another program's temporary folder outside the project: freeing it is
the user's.

**The dashboard after item 56: what binds.** **A win is `app.WIN`**, an `extended` run whose review is not
`rejected` and which has no `extra.review_refused`; never count `outcome = 'extended'` for a figure a person
reads (it said 3 wins where there is 1), and the Sessions table counts from attempts, not from
`sessions.wins`. **The Pick map's bands share one exact scale** (`treemap.layoutGroups`, `commonScale`); the
price is empty space in roomier bands, and `fairRects` only picks the least wasteful of nine layouts: do not
restore it as the mechanism, it does not converge. **`scale.ts`, `format.ts`, `treemap.ts` and (item 57) `tabs.ts` must have no
imports**, or node cannot test them, and nothing in `format.ts` may print exponent notation. **The server
answers only to `app.ALLOWED_HOSTS`** and refuses API requests from other pages (`Sec-Fetch-Site`); tests
get `testserver` through `tests/conftest.py`, which first asserts the real set. Only `/` serves the page.

**Session 12 ran on 2026-09-30 (item 52): 25 PARI picks, seed 212, 27 program runs, 0.85 h, 2 verified,
0 new terms, Brier 0.000185 for the per-pick reading against 0.076756 pooled.** Fifteen of seventeen
predictions held outright, the two others on all but one sub-claim; **five of 25 picks were program
misreads** retiring their sequences untested (16% in session 11, 20% here). The method to reuse is
`data/session12/`: `planS12.md` with a critic, a Monte Carlo that *pins* what the page proves, then
`resultsS12.md` audited (16 findings, all held). The offer (a) backfill then re-keyed 48 attempt rows
(`data/offerA/`, backup `data/oeisbot-before-backfill.sqlite3`): `queue` was then **3,357 / 1,958
(1432 / 383 / 143)** and `queue --all` **26,745 / 18**; **since item 58's rule changes they are 3,359 / 1,954
(1430 / 383 / 141) and 26,745 / 16 (11 / 5)**, re-derived 2026-11-23 from the real `session_pool`, with no
row written (at the daemon's first tier, 60 s / 1,800 s: 3,336). **Since the user's sync of 2026-11-25
(mirror `be2f360122`, 27,083 candidates and 296 no longer `more`) they are 3,367 / 1,987 (1455 / 394 / 138)
and 27,015 / 15 (11 / 4)**, read that day from `oeisbot queue --limit 0` and `oeisbot queue --all --limit 0`;
the tier pools were not re-measured after the sync (`data/item58/measure_pool.py` gives them). **On
2026-12-01, after six nights of the daemon and with item 59's refusal in the working tree, they are
2,834 / 2,516 (1502 `no_supported_program` / 623 `all_programs_dead_ends` / 391 `verify_out_of_reach`)
and 26,900 / 135 (119 `real_rounding_program` / 12 / 4)**, read that day from the same two commands;
**the change has two causes those two lines cannot separate, the nights' new rows and syncs and item
59's refusal, so do not attribute it to either.** Attempts
**280** until 2026-11-25 and **929** on 2026-12-01 (read-only query), **587 tests** then
(634 since item 56, 703 since item 57, 886 since item 58, 903 with its safeguards, 1121 with Part B's slice 1, 1325 with its slice 2, 1447 with its slices 3 and 4, 1561 with item 59, collected and not yet passed whole). The rules fingerprint is `260fee4c701e`
(snapshot #1 carries `af16ba7ce8d3`: the selection rules differ from the ones it was taken under;
snapshot #2, the sync's, carries `260fee4c701e`, read from `pick_snapshots.rules` on 2026-11-25).

**The dashboard has a Pick map tab (item 54, 2026-10-13):** a treemap whose tile area is a sequence's
chance of being the first pick (`pickmap.chances`) and whose colour is its change since the newest
*different* pool snapshot. Three things bind later work. **The change is measured over the sequences in
both pools** (`pickmap.compare`); a plain `p / p_then` paints every surviving tile the same colour whenever
anything leaves the pool (55 left between the pool before session 12 and now, and 3,355 tiles read "up 2%").
**`pick_snapshots` / `pick_snapshot_rows` are in the live database**, created by `connect()`, so a bare
`db.connect()` aimed at the real file (a test, a mutation run) creates them there: give tests and workers
their own `OEISBOT_HOME` (`pymut.py` does; since item 58 the wall in `tests/conftest.py` also refuses it). **Snapshots are written by `run_session`, `oeisbot snapshot` and
(item 55) `oeisbot sync`** (and so by `oeisbot daemon`, through its sync and its first base session of a night), never by the dashboard, whose only writes are the three to a `reviews` row (Part B, slice 3); `data/oeisbot.sqlite3` holds snapshot #1 (3,357 rows,
2026-10-13) and, since the user's sync of 2026-11-25, snapshot #2 (3,367 rows, at the same default
budgets, 60 s / 10,800 s; both read from `pick_snapshots` that day), and
`data/oeisbot-before-pickmap.sqlite3` is the backup taken before the first. Since item 56 the
bands are drawn at exactly one scale (tile rects; paint differs up to about 1.4x between bands because of the
0.5 px tile inset, and up to a quarter of the framed area can be empty at the worst width): **restate any of
those figures only from `data/item56/area_spread.ts`**, which measures what the page draws at the page's own
sizes. Item 54's `area_spread.ts` measures the frame's inner box, which tiles no longer fill. **Item 55 built those loose ends (2026-10-14; commit `a6ae951` since 2026-11-18):**
`attempt.snapshot_after_sync` makes `oeisbot sync` record a PARI-only snapshot (never fails the sync;
budgets from the newest PARI snapshot, `attempt.budgets_of`), the colour horizon stays fixed (no
picker), a footer line names the bands "All bands" cannot draw (`treemap.undrawn`), tiles are
keyboard-focusable (roving tabindex, `treemap.focusOrder` / `neighbour`), and a pool that cannot be built
is a 503 `pool_build_failed` with a reason and a **Try again** button. **Only the pure logic has automated
tests; `pickmap.tsx` had its browser pass on 2026-11-17** (all four pieces seen working, the 503 simulated
in the page), and item 56's changes to it were each seen in a browser too. The dashboard server is not
started unprompted; the user started it on 2026-11-17, it was restarted for item 56's server changes, and
again on 2026-11-25 on the user's "go for it", from the tree that has `/api/daemon`, and once more
later that day by the session that built Part B's page, on the final code (that session's background
process: it stops when the session ends).

**Session 11 ran on 2026-09-29 (item 50): 25 PARI picks, 5 verified, 0 new terms, no code changed.** Two
things from it bind later work. **Four picks were program-selection misreads**, each now a dead end
though never really tested, and each is an *open item with a measurement owed*, not a quick fix:
A274003's helper `is_A178751` slips past `pari._ANAME_USE` in **prefix** form (the `\b` before `[Aa]`
never fires after `_`) — and the obvious widening would reject `is_A034293`, a program that verified, so
**do not drop the `\b` without capturing the whole identifier**; A335304's built predicate is a helper
defined beside the real `lista(nn)`; A290024's print loop starts at n = 1 while the emitter numbers from
offset 0, so a **correct** program failed `wrong_term`; and A373945's bulk printer hides every `@T` line
by `print1`-ing on the same stdout line, which `verify.on_line` ignores because the line does not start
with `@` — such a run looks like a plain timeout. Next steps 5, 7, (vi) and (vii). And **the way to plan
a session** is `data/session11/planS11.md`: read every pick's program (`progs.py`), pre-register a
per-pick probability beside the pooled base rate, score both by Brier afterwards (0.0127 vs 0.1467 this
time), and make the cost model use what the page proves — its wall-clock band missed for not doing so.

**Every open decision was answered on 2026-09-30 (item 51), and these now bind.** A `rejected` review
**refuses any later review for the same sequence** (`db.ReviewRefused`, caught inside `record_win`'s
transaction: the win keeps its `extended` row and artifact, the inbox stays empty; reopen the old row
to lift it — never patch around it). A disclaimed PARI program is quoted to the model **under
`codegen.CONJECTURAL_PROGRAMS_NOTE`**, never under "correct"; the wording is the protection, do not
soften it. A callback of ours raising inside the sandbox is `Status.CALLBACK_ERROR` → `harness_error`,
**outside `db.DETERMINISTIC_FAILURES`** — keep it there, a harness bug must never retire a program. An
`infeasible` row carries `extra.infeasible_on` and `db.is_dead_end` compares **only that budget**. A new
term at or below the entry's published bound is **flagged, never refused** (`below_bound`: README,
console, inbox). A gp run's memory figure is judged against **`Harness.stack_cap`**, the `parisizemax`
it is launched with, not the job cap. Definitions are read with **balanced parentheses**
(`pari._def_head`, `_defined_names`) and `_ANAME_USE` captures the **whole identifier** — the
`is_A034293` trap above is closed by design, not by luck. The `iferr` wrap for a predicate valid only
from some k was **declined** (session 12's A138595 then failed exactly so). Sequencing chosen for a
running session: **launch first, edit during, run tests after** the run ends. **The evening's second
round (item 53)**: a print loop is **refused** when an index loop (a plain `for` printing once per
iteration, at parenthesis depth zero of its body) starts off the offset, or a filter loop printing its
own variable starts above the first known term (`pari.loop_start_problem`; refuse, never renumber); a
def whose **only parameter has a default is refused as a bulk printer** (`pari._bulk_printer`); the
over-prediction **kill rules stay as they are** (do not arm the kill on untrusted fits: decided against
with the replay in hand); **Wolfram was deferred** then and **struck on 2026-11-18** (item 57).
The 15 predicate-beside-`lista` blocks were read on 2026-11-18 (item 57, `data/item57/lista15.txt`): 6 are the
sequence's own test and 9 are helpers, so a blanket refusal would be wrong 6 times in 15. **The user decided the same day to leave
it** ("Okay leave it"): no refusal and no lister-loop candidate; do not re-open it without new evidence.
**After item 57 nothing on the roadmap was open; item 58 (2026-11-19 to 23) opened one thing.** **Open on
2026-12-01: history item 59, built that day and uncommitted (whether to commit it, and whether to push,
which would also send Part B's `7687773`, are the user's to say); and two questions the item left
unasked** (whether a verified `ended_in_error` run with no new term should be a dead end; whether the
Review inbox should repeat the two new warnings). **Part B, the dashboard's "To submit" page**: the user decided on 2026-11-25 to start it, all four
slices (the card's contents; the stored live check; the three narrow writes; the page) were built
that day (the user
asked for the build part by part, each reviewed by adversarial agents), and it was committed on
2026-12-01. **Still the user's: freeing disk space on `C:`; the one-time migration of the `reviews` table
(`scripts/migrate_reviews_partB.py`; not run; the user said on 2026-12-01 they will run it themselves);**
the first live
check of each open review after the migration (`oeisbot review check ID`, or Check now on the page), review
#1's steps 8 and 9 (by hand with `data/review1/SUBMISSION.md`, or through the page: both are valid),
the six new reviews #4 to #9, each theirs to read, check and submit or reject (#7 is blocked and
carries a wrong term), and
setting an OEIS name in `data/oeis_name.txt`. Done on 2026-11-25 and no longer
waiting: the sync by hand, the scheduled task's import, arming, the commit and push of items 57 and 58
(`11f027e`), and the restart of the dashboard server on port 8765.

**Reviews #2 (A162762) and #3 (A162764) were closed as `rejected` on 2026-09-28 (item 49), on the user's
explicit instruction.** They are NOT wins and must never be submitted (item 45): both programs compute
*proved upper bounds* that their own authors call **conjectured to be exact** — the disclaimer is the
first line of each `program.gp` — so the 200 values each produced are conjectural, not verified terms.
**The draw was unaffected**, measured before and after: both pools unchanged at **3,438** and **26,747**,
with the two sequences merely changing gate — `no_supported_program` without `--model`,
`conjectural_program` with it (items 47 and 48). **Since item 58 they are out for a plainer reason: a
sequence with a `rejected` review is not drawn at all** (`select.candidates`), so neither reaches those
gates. **A162761 is the one sibling that is proved, and it
keeps its candidate** — verified in the same run. **But the close was not free**, and item 49's own
audit caught the overstatement: a `new` review also gates `attempt_sequence`, so
**`oeisbot attempt A162762 --model` now runs the model** where it used to skip. At the time
`db._insert_review` had no check against a prior `rejected` row, so such a run could have opened a new
review for the same false win; **item 51 added that check** (`db.ReviewRefused`, see below), and this
paragraph went on saying it was missing until 2026-11-23. Closing a review remains the user's decision,
not a coding agent's: **do not close review #1, or any future row, without being told to.** Note what a
close now costs: since item 58 `submitted` and `rejected` both keep the sequence out of every draw.

Two questions are **settled and must not be re-opened without new evidence**: the gp version is recorded
(item 43) and **resume is decided against** (item 42 — the argument is in that history item). The offer
about the sequences item 41 un-retired was **recounted (45, not 35) and decided on 2026-09-30**: the
user chose the `program_sha` backfill, run after session 12 (item 52; `data/offerA/`). Item 36 also changed the live
database, which git does not see (backup
`data/oeisbot-before-fit-stats.sqlite3`), and so did session 8 (item 38: 20 attempt rows, 5 prediction
rows, one session row; backup `data/oeisbot-before-session8.sqlite3`) and item 40's end-to-end check
(one attempt row, #176; backup `data/oeisbot-before-searched-bound.sqlite3`). **Items 42, 43 and 44 wrote
no database rows at all**; item 43's two `meta` rows appear at the next `oeisbot setup` or `oeisbot run`.

**A program its author calls conjectural is refused (2026-09-26, item 47).** `pari.conjectural` matches
`conjectur[a-z]*|heuristic[a-z]*|unproved|unproven|not proved` — **letters only, never `\w`**, or digits
from a comment reach `Rejected.reason` (`\\ conjectured86` reported `conjectured86`, and 86 is a known
term of A162762) — **in a comment or string, never in live code**, on
the **raw `%o` part text** — not on a candidate's script, because a disclaimer on the entry's own loop is
dropped with that statement for the function forms. `build_candidates` then refuses **every** form the
part could yield: a disclaimer is about the arithmetic, which all drivers share. The pool went
3,441 → 3,438 (A162763, A349899, A351088); **A162762 and A162764 stay out now that reviews #2 and #3 are
closed** (item 49, 2026-09-28), which is what made closing them safe (and since item 58 their rejected
reviews keep them out of the draw before this check is reached). **A162761, the one proved sibling, keeps its candidate** —
the pipeline can now tell them apart, which history item 45 said it could not.
The words are deliberately narrow and **measured**: `upper bound`, `lower bound`, `assuming`, `probable`
and `believed` take the corpus count from 7 to 20 and are dominated by false positives (parameters
literally named that). **Do not widen without redoing the measurement** — `tests/test_pari.py` fails if
you do. The rejection reason names the matched **word, never the line**, because a comment could carry a
term value. `codegen._context` also drops a flagged **PARI** block from its "Existing programs (correct,
possibly slow)" list, since that label is a lie for such a program and the model could reproduce it in
Python where no disclaimer survives.

**A conjectural sequence is left out of the `--model` pool too (2026-09-26, item 48).**
`Runnable._why_not` returns `conjectural_program` with the model on as well, keyed on
`pari.rejected_as_conjectural` — **never on the reason text**, which was reworded once while two call
sites went on matching the old wording. **Only the draw is blocked:** `attempt_sequence` has no such
gate, so `oeisbot attempt A162763 --model` still runs the model, and that asymmetry is deliberate and
tested — **do not "fix" it.** It cost 7 sequences (0.03%) against a 26,747 pool; item 48 measured it as
5 of 26,752 before reviews #2 and #3 closed, and both figures are that item's own epoch, not a
disagreement. **On 2026-11-23 it is 5 of a 26,745 pool again**: item 58 holds A162762 and A162764 out
by their rejected reviews before this gate, so they are no longer counted at it; after the sync of
2026-11-25 it is 4 of a 27,015 pool (`oeisbot queue --all --limit 0`, that day). `conjectural_program` was the one
`left_out` key that is a selection policy rather than the skip an attempt would record; **since item 59
(2026-12-01) there is a second, `real_rounding_program`**, checked after it in `Runnable._why_not` (119
sequences on 2026-12-01, when the conjectural key still counted 4, of a 26,900 pool: `oeisbot queue
--all --limit 0`, that day).

**Two caveats that must stay in the write-up.** The `_context` filter removes the **program, not the
conjecture** — `entry.comments[:8]` and `entry.formulas[:8]` are still quoted, and A162763's and
A162764's `%F` state the conjecture outright, so never write "the model no longer sees the conjecture".
And the class of programs that are conjectural and say so **nowhere** is undetectable. See
`docs/known-limitations.md#strategies` for all three plus the scope-caveat taxonomy, where performance
caveats ("too slow for n>15") are deliberately *not* counted as misses and **A191363 is named** as the one
wrong-value shape the word list misses — harmless only by an accident of its indexing.

**A `%o` block now yields up to two candidates, and a def must be callable with one argument
(2026-09-25, item 46).** `pari.build_candidates` builds the function form **and** the block's own print
loop, function form first, because the generic drivers scan every index from the start and emit the bare
value while the entry's loop may restrict the domain (`forprime`, `forcomposite`, `forstep`), transform
what it prints (`2*n`, `n^3`) or supply an argument. **There is deliberately no static check deciding
which is right** — one was written and measured **wrong on 5 of the 32 real blocks it was designed
against** — so both are offered and the gate decides. Both carry the same `origin` and differ by
`strategy` and `program_sha`. A `Rejected` is reported only when the *whole block* came to nothing.
`pari._drivable` refuses a def whose parameters after the first lack defaults: **gp does not refuse a
call that omits an argument, it binds the parameter to 0 and runs on**, so such a program silently
computes something else. This removed 20 sequences from the pool and returned 6, A330204 and A366832
among them.

**A term line's counting fields are capped (2026-09-25, item 46).** `verify.MAX_TERM_FIELD_DIGITS` (40)
bounds the index, microseconds, work and bytes of a `@T` line *before* `int()` runs; the term's **value
is exempt** and must stay so. `on_line` runs in the sandbox's stdout reader thread, which has no
exception handler, so an `OverflowError` there killed the drain loop. It does **not** close the quadratic
`int()`/`str()` cost of a huge value, and it widened one hole in invariant 5 — both recorded in
`docs/known-limitations.md#term-lines-from-an-untrusted-program`. Do not "simplify" the cap into the
value field.

**An artifact b-file ends with a blank line (2026-09-28, item 49).** `https://oeis.org/SubmitB.html`
requires it in capitals — *"OTHERWISE THE LAST DATA LINE MAY BE IGNORED"* — and the last data line is
the highest new term, the whole point of the run. The `+ "\n"` is at the **call site** in
`artifact.write`, deliberately **not** in `terms.format_bfile`: the README formats its new-terms block
with the same helper inside a ``` fence whose closing fence sits directly on the helper's trailing
newline. `tests/test_recheck.py` pins both halves and fails if the fix is moved into the helper. Every
artifact written **before** this date lacks the blank line; `data/review1/b385331-submit.txt` is
review #1's corrected copy.

**The searched-bound check is built (2026-09-22, session 9 + item 40; `data/session9/resultsS9.md` is the
measurement, `planBUILD.md` the design).** `oeisbot/bounds.py` reads a published bound out of the entry's
`%C` lines; `verify.Harness._bound_exhausted` skips the extension when it is out of reach at the rate
measured during verification. **Predicate form only** — only there do term values equal the driver's work
count, and `work` is hard-coded to 0 in the other two drivers. It is deliberately **not** a dead end: the
sequence stays in the pool and `extra.verified_scan_to` records how far the run's own scan actually got.
A bound is an **unverified human claim**: it may bound what is worth spending time on and must never
become evidence a term is correct, which is why the check runs *after* verification and why nothing is
ever resumed past a published bound. Its `detail` is deliberately value-free — it reaches the model
through `codegen.slow_program_note`, whose contract is never to carry a term value.

**Predicate scans record where they stopped (2026-09-23, item 41).** `pari.PREDICATE_DRIVER` scans in
blocks sized by time and prints `@P k tested cpu_us` after each; `verify.Harness` accepts a heartbeat
only if it matches the work claimed for it and a rate no predicate can beat, drops the line rather than
halting when it does not, and reports `extra.scan_reached`. The frontier is *reported*, not witnessed:
below `verified_scan_to`, above a published `searched_bound`. It costs about 4% of scan throughput.
**Nothing consumes it, and resuming a scan was decided against** (item 42, by the user, after a critic's
31 findings): it saves no machine time against a larger `--extend-s`, costs 2x on a find, and would
break invariant 10 by scanning past a published bound. Do not build it without new evidence.

**Runtime versions are recorded (2026-09-23, item 43).** `setup_tools.runtime_versions()` probes
`gp --version` (**stderr**, not stdout) and `python -VV`, writing `gp_version` and
`sandbox_python_version` to `meta` at `oeisbot setup` and at every `oeisbot run`, plus a short
`gp=2.17.4/GMP-6.1.2` token in each session's `note` — the half that survives a gp upgrade. A probe that
cannot be trusted records `unknown`; it never raises, because it runs before `run_session`'s own
try/finally. This is the **only** code path that runs a sandbox runtime on the host rather than through
`sandbox.run`; see `docs/sandbox.md#gp-outside-the-sandbox` before adding another.

## What this is

OEISBot finds OEIS sequences with keyword `more`, runs programs (the entry's own PARI/GP code, or Python
from a local model) in a sandbox, verifies every known term, and writes review folders for a human. It
never submits anything to OEIS, and must never be changed to.

Windows-only in practice: the sandbox is a Job Object + AppContainer (`oeisbot/sandbox/windows.py`).

## Commands

```
.venv\Scripts\python -m pytest                 # 1658 tests, ~100 s before item 58's Part B and ~140 s with it (1447 then; about 150 s at 1658, 2026-12-08, the first whole-suite passes with items 59 and 60); sandbox tests skip if `oeisbot setup` has not run, and FAIL with disk_cap under 8 GiB free
.venv\Scripts\python -m pytest tests/test_sandbox.py
.venv\Scripts\oeisbot setup                    # sandbox runtimes + AppContainer grants + database (idempotent)
.venv\Scripts\oeisbot sync --no-pull           # rebuild the candidate table from the local oeisdata clone
.venv\Scripts\oeisbot attempt A123456 --verify-s 60 --extend-s 60   # one sequence, short budgets
.venv\Scripts\oeisbot run -n 5 [--model]       # a session: pick and attempt 5 candidates
.venv\Scripts\oeisbot recheck                  # finish any re-check left pending by an earlier failure
.venv\Scripts\oeisbot review check ID          # ask oeis.org whether a review's new terms are published; stores the answer. Needs the migrated table; writes the real database, so not unasked
.venv\Scripts\python scripts\migrate_reviews_partB.py   # the one-time `reviews` migration. The USER's alone, once, by day, no daemon running: an agent NEVER runs it
.venv\Scripts\oeisbot daemon --status          # is the unattended loop running, and what is it on (reads only)
.venv\Scripts\oeisbot daemon --stop            # ask it to stop; the run in hand is recorded `interrupted`, retiring nothing
.venv\Scripts\oeisbot daemon [--window 22:00-08:00] [--no-sync]   # one window of sessions; the USER starts this, not an agent
.venv\Scripts\oeisbot daemon --arm | --disarm  # allow nights here / take it back. The USER's alone: an agent NEVER arms
.venv\Scripts\oeisbot daemon --task-xml FILE   # write the Task Scheduler definition (UTF-16); the user imports it
cd dashboard && npm run build                  # frontend; output in oeisbot/dashboard/static (not committed)
cd dashboard && npm test                       # 122 node tests in six files (`test(` at line starts, 2026-11-25); pytest runs none of them
.venv\Scripts\oeisbot dashboard                # http://127.0.0.1:8765. It reads; its To submit page can mark, check and close a review. An agent NEVER clicks a write there or posts to its three endpoints
```

`run`, `attempt`, `sync`, `recheck`, `fetch-bfiles`, `setup` and `snapshot` are refused, with a message
naming the holder, while another of them or the daemon is running (the writers' lock). So is `review
check`, which takes the same lock inside its own handler; `review list` and `review set` are never
refused for the lock. If one is refused,
do not look for a lock file to delete: there is none to delete, and the holder is a live process.

Installing Python packages behind this machine's TLS inspection needs `UV_SYSTEM_CERTS=1`; npm needs
`NODE_USE_SYSTEM_CA=1`; git needs `git -c http.sslBackend=schannel push` (the system config sets
`openssl`, which fails with "unable to get local issuer certificate"). More in
[operations](docs/operations.md#troubleshooting).

## Where things are

- Flow: `oeisbot/attempt.py` (orchestration) → `strategies/pari.py`, `strategies/codegen.py` →
  `verify.py` (gate) → `sandbox/` → `db.py`, `artifact.py`.
- Ingest: `ingest/oeisdata.py` (mirror + sync), `ingest/bfile.py` (b-files + known terms),
  `ingest/seqfile.py` (entry parser). Selection: `select.py`. Estimation: `estimate.py`.
  Searched bounds published in `%C` comments: `bounds.py`, consumed only by `verify.py`.
- Unattended running (item 58): `daemon.py` (the window, the ladder, the cooldown, recovery, the heartbeat),
  `lock.py` (the writers' lock), `schedule.py` (the task definition), `guard.py` (the refusal of the
  real project under a test). Its state: `data/daemon/` (`armed`, `heartbeat.json`, `stop`,
  `daemon-YYYYMMDD.log`) and `data/writer.lock`. Reference: `docs/daemon.md`.
- How a run's ending is named, and programs that round a real (item 59, 2026-12-01; uncommitted): in
  `verify.py`, `Stop.ENDED_IN_ERROR`, `gp_error`, `gp_lost_precision`, `_gp_error_text`,
  `ALREADY_FAILED_NOTE`, `PRECISION_VOID_NOTE` and the two blocks of `Harness._result`; in
  `strategies/pari.py`, the lists and patterns from `_REAL_FUNCTIONS` to `REAL_PHRASES`,
  `real_arithmetic`, `rounds_a_real`, `real_rounding_words`, `REAL_ROUNDING_REASON`,
  `rejected_as_real_rounding` and the refusal in `build_candidates`; in `strategies/codegen.py`,
  `REAL_ROUNDING_PROGRAMS_NOTE`, `_context` and `slow_program_note`; in `attempt.py`,
  `Runnable._why_not` (`real_rounding_program`); in `cli.py`, `form_bucket`; in `submission.py`, the
  flags `ended_in_error` and `real_arithmetic` in `_flags` and the block in `assemble`; in
  `artifact.py`, the two README warnings and the escaped `|`. Tests: `tests/test_endings.py` (new; no
  sandbox mark, on purpose), and the item's additions in `tests/test_pari.py`, `test_codegen.py`,
  `test_attempt.py`, `test_recheck.py`, `test_submission.py`. Reference:
  `docs/verification-and-estimation.md`, `docs/strategies.md`, `docs/dashboard.md` (flags and blocks),
  `docs/operations.md` (what the user sees and does). Record: `data/item59/review.md`, with
  `measure.txt` and `mutation.txt` beside it.
- The "To submit" card (item 58, Part B, slice 1; commit `7687773`): `submission.py` (the card, the DATA,
  `%E` and `%H` lines, the b-file's bytes; makes no request), served by `dashboard/app.py` at
  `/api/reviews/{id}/submission` and `/api/reviews/{id}/bfile`. The user's name: `data/oeis_name.txt`.
  Tests: `tests/test_submission.py`. Reference: `docs/dashboard.md`. The To submit tab shows it (next
  bullet but one).
- The stored live check (item 58, Part B, slice 2; commit `7687773`): `livecheck.py` (`classify`, `fetch`,
  `check_review`, `mirror_behind`, `check_open_reviews`; GETs only, through `bfile.http_get`), the
  review functions at the end of the reviews part of `db.py` (`reviews_migrated`, `NotMigrated`,
  `set_review_status`, `set_review_live`, `publish_review`), `Daemon.check_reviews` in `daemon.py`,
  `cmd_review` and `_review_check` in `cli.py`, `live_summary` and the live blocks in `submission.py`,
  the wording in `dashboard/src/daemonline.ts`. The one-time migration: `scripts/migrate_reviews_partB.py`
  (the user's; its backup will be `data/oeisbot-before-partB.sqlite3`). Tests: `tests/test_livecheck.py`,
  `tests/test_reviews_partB.py`, the last section of `tests/test_submission.py`, and the sections
  headed "the reviews' live check" in `tests/test_daemon.py` and "slice 2: the stored live check" in
  `tests/test_dashboard.py`. Reference: `docs/pipeline.md` (the check),
  `docs/data-and-schema.md` (the table and the migration), `docs/operations.md` (the user's steps),
  `docs/daemon.md` (the night's step). Record: `data/item58/partB-slice2.md`.
- The dashboard's three writes and the To submit page (item 58, Part B, slices 3 and 4; commit `7687773`):
  in `dashboard/app.py`, `write_refusal` and the `guard` middleware, `ALLOWED_HOSTS`, `WRITE_CLIENTS`,
  `MAX_NOTE_CHARS`, `MAX_WRITE_BYTES`, `PAGE_MOVES`, the 422 handler `invalid`, `_writing`, `_note`,
  and `review_set_status`, `review_check`, `review_publish`; in `db.py`, `MoveRefused`,
  `set_review_status(only_from=, append_note=)`, `LIVE_ANSWER_KEEPS`, `live_answer_age`,
  `publish_review(note=)`; in `cli.py`, `cmd_dashboard` (`proxy_headers=False`). The page:
  `dashboard/src/submit.ts` (decisions, no imports), `dashboard/src/submitview.tsx` (the view), the
  tab in `dashboard/src/main.tsx`, the Review inbox in `dashboard/src/views.tsx`, the last block of
  `dashboard/src/styles.css`. Tests: the two slice 3 sections of `tests/test_dashboard.py`, the last
  two sections of `tests/test_reviews_partB.py`, the last test of `tests/test_daemon.py`,
  `dashboard/test/submit.test.ts`. Reference: `docs/dashboard.md` (the three writes, safety
  properties, the To submit tab, what was seen in a browser), `docs/operations.md` (using the page
  step by step, each refusal), `docs/development.md` (invariant 8). Records:
  `data/item58/partB-slice3.md`, `data/item58/partB-slice4.md`.
- Python program contract and term protocol: `oeisbot/runners/py_runner.py` docstring.
- Local state (never commit): `data/`, `tools/`, `artifacts/`, `oeisbot/dashboard/static/`,
  `dashboard/node_modules/`.

## Rules that must hold

The full list with rationale is in `docs/development.md#invariants`.

- All untrusted code runs through `sandbox.run(..., isolate=True)`. Never add a code path that runs
  entry or model programs outside it.
- oeis.org traffic only through `ingest.bfile.http_get` (rate-limited GETs). Never POST, never submit.
  Its callers are `bfile.fetch`, `bfile.fetch_entry_text` and, since Part B's slice 2, `livecheck.fetch`.
- New terms count only after every known term is reproduced as consecutive (index, value) pairs starting
  at the offset. Reproducing the known terms is not enough for a program whose new terms it cannot
  vouch for: one its author calls conjectural (item 47) and, since item 59, a PARI program that computes
  with real numbers and makes an integer are refused before they run, and a gp run that ends on a
  precision error keeps none of its new terms. Do not weaken either refusal or the void to let a result
  through.
- A run that ended on an error after verification says so (`ended_in_error`, never `finished`), in the
  row, the README and the card; it retires nothing, and its detail, the program's own stderr, never
  reaches a model prompt.
- Known terms beyond `codegen.shown_indices` are held out from the model (always at least 2; sequences
  with fewer than 3 known terms never reach the model), and the failure described in a retry prompt never
  carries a held-out value: not the correct one, and not a program value that equals one the prompt does
  not already show, either sign (`describe_failure`). Text the program wrote itself is passed on as it
  is: a crash's error message, the stderr tail, and a line it printed that became a `protocol` stop (see
  `docs/known-limitations.md`).
- Every run is recorded; wins are re-checked against oeis.org before an artifact is written. A run with
  new terms is recorded as `recheck_pending` and saved to `data/pending/` *before* its re-check starts,
  so an interrupted or failed re-check leaves it pending (never published unchecked, never lost).
  `retry_pending_rechecks` must not raise for a single attempt.
- The dashboard writes one review row through three POST routes and nothing else; every GET is
  read-only (`db.connect(readonly=True)`). The three writes (`status`, `check`, `publish` under
  `/api/reviews/{id}/`) go through `db.set_review_status`, `db.set_review_live` and
  `db.publish_review`, and every request that is not a GET passes `app.write_refusal` in the
  middleware first. No fourth write without the user's say, the same guard, and its route named in
  the enumerating test. It submits nothing. An agent never clicks a write on the real dashboard or
  posts to those routes.
- One writer at a time: a command that runs programs, syncs, stores a pool or contacts oeis.org is in
  `cli.LOCKED`, and the daemon holds the same lock. `review check` contacts oeis.org and takes the lock
  in its own handler instead, and so does the dashboard's "Check now" (without waiting: a 409 while
  the lock is held); `review set` and the dashboard's status and publish writes take none (one
  `BEGIN IMMEDIATE` transaction). A run
  stopped as `interrupted` retires nothing.
- No test reaches the real database, the mirror or the network (`tests/conftest.py` and
  `oeisbot/guard.py`), and the daemon runs only where the user has armed it.
- Keep `tests/test_sandbox.py` passing. Add a test that attacks any new sandbox guarantee.

## Pitfalls

- Editing files that contain backslashes (GP `\\` comments, Windows paths, regex) through shell heredocs
  or `sed` corrupts escapes. Use a file-editing tool and `python -m py_compile` afterwards.
- Git Bash `sed -i` strips the CR from CRLF files (most docs and many `oeisbot/*.py` are CRLF in the working
  tree, a few files LF): use the Edit tool, or a Python script in bytes mode, and check with `git ls-files --eol`.
- AppContainer grants are path-based: after moving the project, run `oeisbot setup`.
- Packages in `tools/python` must be copies, not hard links (`--link-mode copy`), or the sandbox cannot
  read them.
- `gp.exe` commits its whole `parisizemax` at startup; job peak memory for gp is meaningless (the driver
  reports stack size instead). The other side of that: an artifact README's "Peak memory" for a gp run
  is the driver's figure between terms, and read `8 MiB` for attempts #741 and #886, whose job peaks
  were about 4.8 and 5.3 GiB and the second of which died of a stack overflow (item 59; `run.json` has
  the job's figure).
- `db.connect()` migrates nothing; schema changes need `ALTER TABLE` on existing databases. Because
  `ADD COLUMN` can only append, add new columns at the *end* of the table in `db.SCHEMA` too, so a fresh
  database and an altered one match. `scripts/replay_predictions.py` is the worked example. A change
  `ALTER TABLE` cannot make (a CHECK constraint) needs a hand-run rebuild script the user runs, and code
  that asks first whether it has been run: `scripts/migrate_reviews_partB.py` and `db.reviews_migrated`
  are that worked example (the real database is not migrated as of 2026-12-01).
- Adding a field to `verify.Prediction`, `AttemptResult`, `Program`, `KnownTerms`, `TermRecord` or
  `Budgets` invalidates every saved win in `data/pending/` (`attempt._checked` compares the field set
  both ways, deliberately). Check that directory is empty and no attempt is `recheck_pending` first,
  or the win can never be re-checked.
- Real timings on this machine are noisy: a term of a few milliseconds can take 0.2-0.4 s more wall time
  than CPU time. Do not assert on sub-second timings in a test; drive the harness in memory with
  controlled times instead, as the harness tests in `tests/test_estimate.py` do.

## Docs

**Numbers in the docs are machine-checked.** `tests/test_docs.py` compares the test total (written out
in eight places), `development.md`'s per-file table and its collected-counts paragraph against what
pytest actually collected; `check_docs.py` does the same for its own expected-hits count. Adding a test
therefore fails the suite until the docs catch up -- deliberately, because these counts drifted three
times in one item. Take the new values from `python -m pytest --collect-only -q`, never by hand.

**Every number that is *not* machine-checked drifts, and item 49's audit (2026-09-28) found a week of
it.** The test totals were the one family that was right, because they are the one family guarded. Wrong
at that point: the real-run totals in three files, frozen at the `id <= 175` snapshot and read as
current for a week (107 sequences / 173 runs / 12.3 h, against 157 / 225 / 14.9 h); both left-out
tallies in `status.md`'s own drift-detection checklist; `data/runs/` at 198 against 247; `artifacts/`
described as one folder when it holds three; and five pieces of local state, two of them **database
backups**, missing from the table a session uses to decide what is safe to delete. **So: when you touch
a count, re-derive it by query or by counting the disk, and when you write a new one, say how you got
it.** A number with no stated method is the one nobody re-checks.

`docs/` describes current behavior precisely. When you change behavior, update the matching page
(`pipeline.md`, `sandbox.md`, `verification-and-estimation.md`, `strategies.md`, `data-and-schema.md`,
`dashboard.md`, `operations.md`, `daemon.md`) and `docs/known-limitations.md` if you fix or introduce a limitation.
