# Pipeline

This page follows one sequence from the OEIS database to a review folder, in the order the code runs.
Each stage names the function that implements it. Deeper pages:
[sandbox](sandbox.md), [verification and estimation](verification-and-estimation.md),
[strategies](strategies.md), [data and schema](data-and-schema.md).

```mermaid
flowchart TD
    setup["oeisbot setup<br/>runtimes, AppContainer ACLs, database"] --> sync
    sync["oeisbot sync<br/>oeisdata clone → sequences table"] --> pick
    pick["select.candidates + select.pick<br/>weight = 1/d^α, sum tree<br/>minus what could only be skipped"] --> gates
    gates{"entry loaded?<br/>keyword more?<br/>no open review?<br/>no pending re-check?"}
    gates -- no --> skip["record skip"]
    gates -- yes --> bfile["bfile.fetch<br/>LFS pointer → cache or oeis.org"]
    bfile --> known{"bfile.known_terms<br/>b-file + DATA consistent?"}
    known -- no --> skip
    known -- yes --> pari["PARI programs from the entry<br/>minus dead ends and out-of-reach searches<br/>up to 3 runs"]
    pari --> run["verify.run_attempt<br/>in the sandbox"]
    pari -. "no new terms and --model" .-> model["local model code generation<br/>up to 3 generations"]
    model --> run
    run --> record["record attempt + predictions"]
    run -- "verified with new terms" --> pending["record as recheck_pending<br/>save result to data/pending/"]
    pending --> recheck{"attempt.recheck<br/>still new on oeis.org?"}
    recheck -- yes --> artifact["artifact folder + review row<br/>outcome extended"]
    recheck -- no --> superseded["outcome superseded"]
    recheck -- "could not finish" --> later["stays recheck_pending<br/>oeisbot recheck / next oeisbot run"]
    later -.-> recheck
    artifact --> human["human review<br/>oeisbot review / dashboard"]
```

## 0. One-time setup: `oeisbot setup`

`setup_tools.setup` prepares everything the sandbox needs. It is safe to re-run.

1. Creates `data/`, `data/bfiles/`, `data/scratch/`, `tools/`, `artifacts/`.
2. **Sandbox Python** (`install_python`): downloads `python-3.11.9-embed-amd64.zip` into
   `tools/downloads/`, extracts it to `tools/python/`, adds `Lib\site-packages` to `python311._pth`,
   installs `gmpy2` and `sympy` there (`uv pip install --target ... --link-mode copy`, or pip when uv is
   absent), then precompiles the packages with the host Python (`compileall`) because the sandbox cannot
   write `__pycache__`.
3. **PARI/GP** (`install_gp`): downloads the standalone `gp64-2-17-4.exe` to `tools/pari/gp.exe`.
   Download hashes are printed, not pinned.
4. **Sandbox identity** (`grant_access`): creates (or looks up) the AppContainer profile
   `OEISBot.Sandbox` and grants its SID inheritable read/execute on `tools/python` and `tools/pari`, and
   modify on `data/scratch` (via `icacls`).
5. Creates the SQLite database with its schema.

## 1. Sync: `oeisbot sync [--no-pull]`

`ingest.oeisdata.sync` builds the candidate table.

1. **Update the mirror** (`update`): the first run shallow-clones `https://github.com/oeis/oeisdata.git`
   into `data/oeisdata/` (`--depth 1 --single-branch`); later runs `git fetch --depth 1 origin` and
   `git reset --hard FETCH_HEAD`. On Windows git runs with `-c http.sslBackend=schannel` so it trusts the
   Windows certificate store. `--no-pull` skips this and uses the current checkout.
2. **Find candidates** (`iter_more_entries`): reads every `seq/A???/A??????.seq` file, checks the `%K`
   line, and keeps entries that have `more`, have none of `dead`, `full`, `allocated`, `recycled`,
   `dumb`, and have at least one DATA term. `fini` (a finite sequence) is not excluded: a `fini,more`
   entry is finite but still missing terms.
3. **Extract features** (`sequence_row`): name, offset (first number of `%O`), keywords, DATA term count,
   digits of the last DATA term, program languages present, the number of "more terms" credits on `%E`
   lines, and whether the name reads like a search ("smallest k such that...").
4. **Store**: difficulty is computed from those features and everything is upserted into `sequences`
   with `in_more = 1`; rows not seen this time get `in_more = 0`. Because those features come from the
   entry alone, a second pass (`db.refresh_difficulty`, one transaction) then recomputes the column from
   the stored rows, which carry the b-file facts a `fetch-bfiles` sweep left behind. The commit hash and
   time are written to `meta` (`oeisdata_commit`, `synced_at`), and, when the sync pulled, `pulled_at`
   as well (since history item 58: `--no-pull` moves `synced_at` but says nothing about how old the
   mirror's data is, which is what `oeisbot daemon` asks before it climbs to longer budgets).
5. **Snapshot the pool** (`attempt.snapshot_after_sync`, called by `cmd_sync` after `oeisdata.sync` has
   committed): builds the PARI pool as a session would and stores it as a Pick-map snapshot if it differs
   from the newest one, so the map can show what the sync changed. It is a record and cannot fail the sync;
   see [operations](operations.md#where-to-look) for its output lines and
   [known limitations](known-limitations.md#the-pick-map) for its edges.

The full sync takes about 70 seconds, and the snapshot about 6 more. The 2026-09-17 snapshot has 26,814 candidates, 186 of them
`fini,more`. The mirror as synced on 2026-11-25 (commit `be2f360122`) has 27,083 candidates, and 296 rows
of the table are sequences that were `more` then and are not now (`select in_more, count(*) from
sequences group by 1` on a read-only connection, that day; the `fini,more` share was not recounted).

## 2. Selection: `oeisbot run -n N [--alpha A] [--seed S] [--model]`

`attempt.run_session` opens a session row, retries any pending re-checks
(`attempt.retry_pending_rechecks`, see [stage 7](#7-re-check-and-artifact-only-when-new-terms-were-found)),
then picks sequences with `select.candidates` and `select.pick`.

- **Pool.** Rows with `in_more = 1`, minus any A-number that has a review in status `new`, `reviewing`
  or `submitted`, a review in status `rejected` (since history item 58: a win for such a sequence is
  refused a review, so drawing it could only spend the run; only the draw is blocked, and a targeted
  `oeisbot attempt` still runs it), or an attempt whose outcome is `recheck_pending`. Without `--model` the pool is limited
  to sequences whose programs include PARI (a sequence with no PARI program could only be skipped). With
  `--model` every candidate is eligible except one with no PARI program and fewer than 3 known terms
  (`config.CODEGEN_MIN_KNOWN_TERMS`, counting the larger of `bfile_terms` and `data_terms`), which the
  model stage would refuse. That exclusion applies only once the b-file lookup has run
  (`bfile_status` is `present` or `absent`), since a b-file can add terms.
- **Nothing to run.** `attempt.Runnable` then leaves out every PARI-bearing sequence that an attempt
  could only skip: it runs the attempt's own `attempt.pari_plan` (below, in
  [stage 4a](#4a-the-entrys-own-pari-programs-always-first)) and drops the sequence when no program is
  left to run, unless `--model` is on and the sequence has at least 3 known terms (the model stage would
  still take it; with fewer, the model stage would record `too_few_known_terms`, and that is the reason
  counted). Known terms are built exactly as the attempt would build them but without any request
  (`bfile.cached`: no LFS pointer means no b-file, or a cached b-file whose sha256 matches its pointer).
  Where the attempt's own gates would record a skip -- the entry missing from the mirror, a b-file that
  cannot be decided offline (not cached) or whose lookup raises, inconsistent known terms -- the sequence
  is kept and the attempt records what happens. An error the attempt has no gate for (an entry file that
  cannot be parsed, a failure inside `pari_plan`) would stop the whole session, so that sequence is left
  out instead and the first such error is shown in the session log. The log reports how many were left
  out, by the skip reason an attempt would have recorded. On the 2026-09-18 database after session 5, at
  the default 60 s verify budget and without `--model`, this left out 1,748 of the 5,316 PARI-bearing
  candidates (1,326 `no_supported_program`, 393 `verify_out_of_reach`, 29 `all_programs_dead_ends`; 12
  before session 5's 17 timeouts) in about 3 seconds; the helper check added on 2026-09-20 moves 65 more
  sequences into `no_supported_program`, and the conjectural-program check added on 2026-09-26 a further
  3 (item 47), taking the PARI pool to 3,438, and session 11's 20 retirements (2026-09-29) took it to
  3,418 with 94 `all_programs_dead_ends`;
  with `--model` it left out 10, all `too_few_known_terms`, until item 48 (2026-09-26) made
  `conjectural_program` a model-pool exclusion too — **the model pool is not exempt from the conjectural
  check**, and as of 2026-09-28 `--all` leaves out 16 (9 `too_few_known_terms`, 7
  `conjectural_program`), taking that pool to 26,747. **On 2026-11-23**, after item 58's three rule
  changes, the PARI pool at the default budgets is 3,359 with 1,954 left out (1,430
  `no_supported_program`, 383 `verify_out_of_reach`, 141 `all_programs_dead_ends`) and the `--all` pool is
  26,745 with 16 left out (11 `too_few_known_terms`, 5 `conjectural_program`: A162762 and A162764, whose
  reviews are `rejected`, are now dropped before this check and no longer counted by it). Both from the
  real `attempt.session_pool` on the live database, read-only. **On 2026-11-25**, after the first sync
  since 2026-09-17, the PARI pool at the default budgets is 3,367 with 1,987 left out (1,455
  `no_supported_program`, 394 `verify_out_of_reach`, 138 `all_programs_dead_ends`) and the `--all` pool
  is 27,015 with 15 left out (11 `too_few_known_terms`, 4 `conjectural_program`), from `oeisbot queue
  --limit 0` and `oeisbot queue --all --limit 0` that day; these are the last figures taken before the
  daemon's nights, which move them with every sync and session. **On 2026-12-01**, after six nights of
  the daemon and with history item 59's refusal in the working tree, the same two commands printed
  `2834 candidates ... left out 2516 that could only be skipped (1502 no_supported_program, 623
  all_programs_dead_ends, 391 verify_out_of_reach)` and `26900 candidates ... left out 135 that could
  only be skipped (119 real_rounding_program, 12 too_few_known_terms, 4 conjectural_program)` (run for
  this page). **The change from the 2026-11-25 figures has two causes that these two lines cannot
  separate**: the nights' new attempt rows and syncs (649 rows, #281 to #929 by read-only query that day,
  490 of them `verify_timeout`, and a mirror pulled every night), and item 59's refusal of programs that round a real
  ([strategies](strategies.md#programs-that-make-integers-from-real-number-arithmetic)). Only the
  `real_rounding_program` count, 119, is the item's alone, because that key did not exist before it;
  in the PARI pool a refused sequence is counted under `no_supported_program` with everything else
  there. `real_rounding_program` is the second `left_out` key, after `conjectural_program`, that is a
  selection policy and not the skip an attempt would record: it is returned only with the model on, for
  a sequence that has no PARI program left to run and at least one part refused for rounding a real
  (`Runnable._why_not`, after the conjectural check), and a targeted `oeisbot attempt A... --model`
  still runs the model. `oeisbot queue` and `oeisbot pick` apply the same check
  with the default budgets (`--all` standing for the `--model` pool); `fetch-bfiles` and the dashboard's
  Queue tab do not.
- **Difficulty.** Recomputed from the current row at pick time (so b-file facts gathered since the last
  sync count), then multiplied by a failure penalty of 2^k, capped at 64, where k is the number of earlier
  attempts on that sequence with a row whose outcome was `failed` or `verified`, each attempt (one
  `attempt_sequence` call) counted once however many programs it ran (see
  [strategies](strategies.md#failure-penalty)). A row whose stop is `interrupted` is not counted (since
  history item 58): the run was stopped for the caller's reasons. An attempt with another `failed` or
  `verified` row beside the interrupted one still counts.
- **Weight.** `difficulty ** -alpha` (α defaults to 1; 0 is uniform).
- **Draw.** `min(N, 25)` distinct sequences, each draw proportional to weight, using a sum tree and
  setting a picked leaf's weight to zero. `--seed` makes the draw reproducible. When the cap
  (`budgets.session_attempt_cap`) cuts the request down, the session log says so; it truncates an
  explicit list of A-numbers too.

`oeisbot attempt A123456 ...` skips selection and runs stage 3 onward for the named sequences, outside
any session.

**Arguments for an unattended caller** (history item 58; `oeisbot daemon` is the only one, see
[daemon](daemon.md)). `run_session` takes six more keyword arguments. Left at their defaults, as
`oeisbot run` leaves them, they change nothing except that the session's note now names the budgets
(`... verify_s=60 extend_s=10800 gp=...`):

- `note`: text appended to the session's note (the daemon appends `daemon=1 tier=<name>`).
- `keep(candidate)`: asked about every pool member; one it refuses is not drawn, and the log line says
  how many were `held back by the caller`. The Pick-map snapshot is still the whole pool. Ignored when
  the caller names its own picks.
- `snapshot`: `False` stores no Pick-map snapshot for this session.
- `before_attempt(a_number)`: called before each pick. What it raises is logged and ignored.
- `may_start()`: asked before each pick; `False` ends the session with the remaining picks unrun.
- `should_stop()`: asked before each pick (first, before `may_start`), and then through
  `attempt_sequence` on every tick of every run, before each program, before the model stage and inside
  it before each model call and each run. `True` ends the run in hand as `interrupted`
  ([stage 5](#5-running-a-program-verifyrun_attempt)) and starts nothing further. It runs four times a
  second on the sandbox's watchdog loop, so it must be cheap and must not block. If it raises inside a
  run, the run is a `harness_error`.

Neither `may_start` nor `should_stop` is asked during the session's own start-up (pending re-checks, the
pool, the snapshot), nor during the per-sequence gates of stage 3. An attempt cut short this way
records the runs that ran and **no skip row**: `SequenceReport.interrupted` is set, the log says
`stopped on request; no further program was started`, and a pick stopped before any program ran has no
row at all.

See [strategies](strategies.md#difficulty-and-selection) for the difficulty factors.

## 3. Per-sequence gates: `attempt.attempt_sequence`

Checked in order. Each failure records a skip row (`outcome = skipped`) and moves to the next sequence.

| Check | Skip reason recorded |
|---|---|
| `.seq` file exists in the local mirror | `not_in_oeisdata` |
| Entry still has keyword `more` in the local mirror | `no_more_keyword` |
| No open review (new/reviewing/submitted) for this A-number, unless this attempt is that review's follow-up (`followup=` its id, and it is still `new`: history item 60) | `open_review` |
| No earlier win waiting for its re-check (outcome `recheck_pending`) | `recheck_pending` |
| B-file lookup did not raise | `bfile_error` |
| Known terms are consistent | `inconsistent_known_terms` |

### B-file lookup: `ingest.bfile.fetch`

1. Look for the LFS pointer `data/oeisdata/files/A123/b123456.txt` (it holds the real file's sha256 and
   size).
   - **No pointer**: the sequence has no b-file. No request is made.
   - **Pointer and a cached file whose sha256 matches**: use `data/bfiles/A123/b123456.txt`.
   - **Otherwise**: download `https://oeis.org/A123456/b123456.txt`.
2. Downloads go through `bfile.http_get`, which enforces at least 1 second between requests
   process-wide and sends the `OEISBot-triage/0.1` user agent. The exact bytes are cached so the
   sha256 can be compared with the pointer later. An HTML response raises an error, as does any HTTP
   error other than 404.
3. A 404 always writes a `b123456.absent` marker, but the marker is only consulted when there is no
   oeisdata snapshot. Without a snapshot, a cached b-file is reused with no hash check.

The result updates `sequences.bfile_status` (`present` or `absent`, or `error` when the lookup raised),
`bfile_terms`, `bfile_last_index` and `bfile_last_digits`.

### Known terms: `ingest.bfile.known_terms`

Produces a `KnownTerms` object: index → value, the offset, a source (`bfile` or `data`) and notes.

- No DATA terms → inconsistent.
- No b-file → the DATA terms, indexed from the offset.
- With a b-file, the b-file values are the base, and:
  - any index where DATA and the b-file disagree → inconsistent;
  - b-file starting later than the offset is accepted only if DATA covers the missing indices (noted);
    starting earlier → inconsistent;
  - DATA terms beyond the end of the b-file are merged in (noted);
  - any gap in the indices → inconsistent;
  - a repeated index in the b-file → inconsistent;
  - malformed b-file lines (noted): a line whose first two tokens are not integers is skipped, but a line
    with a valid index and value followed by extra non-comment text is still used as a known term.

## 4. Strategies

### 4a. The entry's own PARI programs (always first)

`strategies.pari.build_candidates` turns each `(PARI)` program in the entry into a runnable script, in
this order: `a(n)` functions, predicates such as `isok(k)`, then single print loops; within each form,
programs that appear later in the entry go first. Details: [strategies](strategies.md#parigp).

`attempt.pari_plan` sorts the candidates before anything runs; selection uses the same function (see
[stage 2](#2-selection-oeisbot-run--n-n---alpha-a---seed-s---model)). A candidate is not run when:

- **it is a dead end**: `db.is_dead_end` finds an earlier attempt with the same executed script
  (sha256) and the same number of known terms that
  - failed deterministically (`wrong_term`, `bad_index`, `protocol`, `crash`, `incomplete`); or
  - verified with no new terms and was judged `infeasible` under an extension time (`extend_wall_s`) at
    least as large as the current one and an *effective* memory cap (`mem_cap_bytes`) at least the
    current `mem_bytes` budget (both are stored in each attempt's `extra`; attempts without them never
    count here). Since 2026-09-30 (history item 51) the row also says which budget the verdict was
    reached on (`extra.infeasible_on`: `time`, `memory` or `time+memory`), and only that budget is
    compared — a verdict on time holds under any memory cap, one on memory under any extension time;
    older rows without the key still need both. The cap is the one the feasibility check was judged against — the budget lowered to free physical RAM
    minus the reserve — so a run squeezed by a busy machine is not retired at that budget and runs again once
    the RAM is back. It is compared against the *configured* budget rather than against the cap the next
    run would get, so the answer does not depend on free RAM at the time of asking and a session's picks
    stay reproducible (since 2026-09-20); or
  - verified with no new terms and stopped at `extend_budget` after an extension time at least as large as
    the current one (from `extra`, as above; memory is not compared, because running out of memory never
    ends a run this way), provided the job had the CPU for at least 80% of its wall time
    (`db.EXTEND_DEAD_END_MIN_CPU_SHARE`), so a run starved by a busy machine does not count. A larger
    `--extend-s` makes the program eligible again (since 2026-09-18); or
  - stopped at `verify_timeout` after running at least the current `verify_wall_s` (its `runtime_s`)
    **and** with CPU time (`cpu_s`) of at least 80% of the current `verify_wall_s`
    (`db.EXTEND_DEAD_END_MIN_CPU_SHARE`; the CPU condition since history item 58). Keyed on the measured
    runtime and CPU time, so attempts from before this rule count too; a row with no CPU figure never
    counts. A larger `--verify-s` makes the program eligible again. The CPU condition is measured
    against the budget asked now, not against the old run's own wall time: a run that took 600 s at
    half speed had 300 s of CPU, which settles a 60 s budget and not a 600 s one. It exists because the
    verify budget is wall time, and a machine that slept or was busy through a verification would
    otherwise retire a program that never had its minute.

  A run whose stop is `interrupted` matches none of these and is never a dead end.
- **it is out of reach** (`pari.out_of_reach`): a predicate program's driver calls the predicate once
  for every k from its start (1, or the first known term when that is below 1) up to the last known
  term, so reproducing the known terms takes at least that many calls. When that exceeds
  `pari.PREDICATE_MAX_RATE` (2 × 10^7 calls/s, over 3 times the 5.8 × 10^6 measured for the cheapest
  predicate, a single comparison) times `verify_wall_s`, the program cannot pass and is not run. Only the
  predicate form has such a bound.

Each is logged. Up to 3 of the remaining candidates are run (`MAX_PROGRAMS_PER_SEQUENCE`), in order.

A dead end holds nothing back (since 2026-09-19, offer E; from 2026-09-18 an `infeasible` or
`extend_budget` dead end held the entry's other programs back at that budget). Within one attempt a
verified run ends the PARI stage (below), but in a later attempt at the same budget that program is
skipped as a dead end and the next one runs, with its own full extension. At a longer `--extend-s` the
first program is no longer a dead end, so it runs first again.

The loop stops early when a run found new terms (whatever the re-check decides, including
`recheck_pending`), or when a run verified every known term but produced no new terms. Only the first
also rules out the model stage.

### 4b. Local model code generation (`--model` only)

Runs only when `--model` was given, the model server answered the availability check at startup, and
no PARI run found new terms. That includes a sequence whose PARI program reproduced every known term but
produced nothing new (stopped by the extension budget or an infeasible projection, by a
[searched bound](verification-and-estimation.md#the-searched-bound-check) the extension could not reach,
or it ended by itself), in this attempt or in an earlier one that made it a dead end: what such a
sequence needs is a faster program, or one that keeps going. A searched bound is a reason to try the
model rather than a reason not to: it defeats a program that *scans* upward, which the model is being
asked not to write. The model is then told so, and every program it writes carries
a note for the reviewer (see [strategies](strategies.md#what-the-model-is-shown)).
`strategies.codegen.generate_and_verify` asks the model to classify the sequence (and, when the known
terms strictly increase, whether it is a list of numbers with a property), then generates up to 3
programs, each run through the same path as a PARI program. For a list whose known terms strictly increase the model writes `members(work)` and a
driver numbers the members; a program identical to one that already failed in the stage in a way that
would recur there (a failure that repeats every time, or running out of the stage's verify budget) is
not run again.
Details: [strategies](strategies.md#local-model-code-generation).

- Fewer than 3 known terms (`config.CODEGEN_MIN_KNOWN_TERMS`) → skip row `too_few_known_terms` (strategy
  `python:model`), without calling the model: at least 2 known terms are always held out from it, so
  there would be nothing left to show.
- Model says `skip` → skip row `model_skip` (strategy `python:model`).
- No generation passed extraction and static checks → skip row `model_no_runnable_code`.
- Server unreachable during the run (`ModelUnavailable`) → logged, and the sequence ends as if no model
  were configured (so it may still be recorded as `no_supported_program` in stage 4c).

### 4c. Nothing ran

If no program ran (`PariPlan.nothing_to_run`):

- `verify_out_of_reach` when every candidate was out of reach, with the calls each would need;
- `all_programs_dead_ends` when at least one was a dead end (detail: "N already tried: failed the same
  way, or verified and found nothing new with no smaller budget", plus a count of any out of reach). The
  log names each one: "failed the same way before (attempt #N: mode)"; for `extend_budget` "verified
  before and found nothing new in no less time"; for `infeasible` "verified before and judged the next
  term infeasible with no more of the budget it ran out of";
- otherwise `no_supported_program`, with the reasons each PARI block was rejected — including
  "the program describes itself as \<word\> (a conjectural program cannot extend the sequence)", the
  first rejection that refuses a part whose program would otherwise have run
  ([strategies](strategies.md#programs-whose-author-calls-them-conjectural)), and since history item 59
  (2026-12-01) the second: "makes integers in a program that computes with real numbers (it uses
  \<how\>, and computes with \<what\>): its integers depend on the working precision, which reproducing
  the known terms cannot check"
  ([strategies](strategies.md#programs-that-make-integers-from-real-number-arithmetic)).

A skip row from the model stage takes precedence: with `--model` and fewer than 3 known terms, a
sequence whose PARI programs were all out of reach is recorded as `too_few_known_terms`. A sequence whose
PARI program verified and then went on to the model can also end with a model-stage skip row
(`too_few_known_terms`, `model_skip`, `model_no_runnable_code`), so `SequenceReport.skipped` is set even
though a program ran.

## 5. Running a program: `verify.run_attempt`

Every program, from either strategy, goes through the verification harness in the sandbox. In short:

- A fresh working directory `data/scratch/<A-number>-<language>-<8 hex>/` is created, and deleted after
  the run.
- The sandbox wall clock is `verify_wall_s + extend_wall_s + 30` seconds (defaults: 60 + 10,800 + 30).
- Each emitted term is checked as an (index, value) pair as it arrives, logged to
  `data/runs/<A-number>-<YYYYmmdd-HHMMSS>-<sha8>.jsonl`, and new terms are accepted only after every known
  term matched.
- After verification and after each new term, the next term's cost and memory are projected. The run
  stops before an infeasible term (on time only when the cost fit is trustworthy; on memory always), or
  kills a term running far past a trusted projection (see
  [verification](verification-and-estimation.md#assessment-estimateassess)).
- Generated Python programs are also saved next to the log as `<same stem>.py`.
- When the caller passed `should_stop` (only `oeisbot daemon` does), it is asked first on every tick,
  before any budget, and `True` halts the run with stop `interrupted`
  (`verify.Stop.INTERRUPTED`; detail `stopped on request N s into the run, during verification` or
  `during the extension`). The row is `failed` or `verified` as for any other stop; `interrupted`
  retires nothing and adds no failure penalty. New terms the run had already found follow stage 7 as
  usual.
- Once a run has halted, for any reason, no further line of its output is read
  (`verify.Harness.on_line`): the sandbox ends the job only after the halting callback has returned, so
  lines can still arrive, and a run stopped during verification could otherwise be recorded as
  verified. The one line still acted on is the driver's contract error, which can only void new terms.
- A program that ends by itself after verification is recorded as `finished` only when nothing says it
  failed; when the runner reported an error, the exit code was not 0, or gp printed an error and
  abandoned the file (it still exits 0), the stop is `ended_in_error` and the detail names the error
  (history item 59, 2026-12-01). It retires nothing, like `finished`. One error does more: a gp
  `precision too low in ...` error voids every new term of the run, whatever had stopped it, so the row
  is `verified` and stage 7 never starts
  ([verification](verification-and-estimation.md#a-run-that-ended-on-an-error-after-verification-ended_in_error)).

Full rules: [verification and estimation](verification-and-estimation.md).

## 6. Recording: `db.record_attempt`

Every run, successful or not, writes one `attempts` row (strategy, program origin and sha, known-term
count and source, reproduced count, new-term count, runtime, CPU, peak memory, cost unit, the last
projection, outcome, stop reason, detail) and one `predictions` row per projected term. The `extra` JSON
column holds the log path, the program form, rewrite notes, the weak-verification flag, the run's
`verify_wall_s` (since history item 58), `extend_wall_s` and `mem_bytes` budgets and the `mem_cap_bytes` it actually got, the attempt's key
(`attempt_call`, shared by every row of one `attempt_sequence` call) and, whenever new terms were found,
the re-check note.

Outcomes: `extended` (verified with new terms, still new on oeis.org), `verified` (verified, no new
terms), `failed`, `superseded` (new terms already on oeis.org), `recheck_pending` (new terms whose
re-check has not finished), and `skipped` for gate failures.

## 7. Re-check and artifact (only when new terms were found)

A run with new terms is handled by `_Attempter.run` in this order, so that once step 1 is done, stopping
at any later point (an error, Ctrl+C, a killed process) leaves a pending win that can be resolved later
rather than a lost one:

1. **Record as pending**: the attempt row is written with outcome `recheck_pending` and
   `extra.recheck = "not done yet"`.
2. **Save the result**: the in-memory result (program, known terms, every term record, predictions,
   sandbox result), the entry name and the budgets are written as JSON to
   `data/pending/attempt-<id>.json` (to a `.part` file, then renamed). Field by field, with the field
   names checked against the dataclasses when it is read back, so a class that gained or lost a field
   since the save is a loud error rather than a value silently defaulted; enums travel by value,
   known-term indices, known-term values and program-reported integers as strings. If saving fails, that is logged and the
   re-check still runs; only a later retry would need the file.
3. **Re-check** (`attempt.recheck`): downloads the live b-file (`fetch(..., refresh=True)`, which also
   overwrites the cached copy) and the live entry in internal format
   (`https://oeis.org/search?q=id:A123456&fmt=text`), merges them, and compares against the new terms:
   - live entry not found (404), empty, unparsable, or without any terms → treated as not new, with the
     note "could not read the live entry" or "could not read any terms from the live entry";
   - a live value that differs from ours → not new, note says it DISAGREES;
   - any new index already present live → not new;
   - otherwise still new (the note mentions it if `more` has been removed from the live entry).

   `oeisbot attempt --no-recheck` skips steps 2 and 3 and treats the terms as still new, for testing.
4. **Errors** (`_recheck_with_retries`): a transient error (`TRANSIENT_ERRORS`: `OSError`, which covers
   network errors, timeouts and HTTP errors other than 404; `http.client.HTTPException`; or
   `bfile.UnexpectedResponse`, an HTML page instead of a b-file) is logged and the re-check is tried again
   after 30 s and then 120 s (`RECHECK_RETRY_WAITS_S`). Any other exception is not retried. When the
   re-check fails for good, `extra.recheck` becomes `not done: <ErrorType>: <message>`, the attempt stays
   `recheck_pending`, and the session goes on to the next sequence.
5. **Resolve** (`_resolve`):
   - **not new**: outcome `superseded`, `extra.recheck` = the note; no artifact;
   - **still new**: `artifact.write` creates `artifacts/<A-number>/attempt-<attempt id>/` with an
     `.incomplete` marker in it; `db.record_win` sets outcome `extended`, `artifact_path` and
     `extra.recheck`, and adds a `reviews` row (status `new`, first/last new index) in one transaction;
     then `artifact.mark_complete` removes the marker.

   If this step raises (for example, the artifact folder already exists), the error is logged and the
   attempt stays pending.
6. **Clean up**: the saved file is deleted. Failing to delete it is only logged; nothing reads it once
   the attempt is resolved.

**When the sequence already has an open review (history item 60, 2026-12-08).** That happens for a
follow-up, the daemon's one longer run for a result (`attempt_sequence(followup=)`;
[daemon](daemon.md#one-longer-run-a-night-for-a-result-history-item-60-2026-12-08)), and for a pending
win resolved after a review was opened by another run. `_resolve` asks `db.open_review` before it
writes anything, and `_keeps_its_result` decides:

| The open review | What happens to this run |
|---|---|
| is `reviewing` or `submitted` | recorded `superseded`, no folder; the review is untouched |
| already reaches as far (`last_new_index` at or past this run's last new index) | `superseded`, no folder |
| holds a term this run also has, with a different value | `superseded`, no folder; `extra.recheck` and the log say `DISAGREES with review #N at a(k)` (indices, never a value), and a daemon repeats it as a heartbeat warning |
| is `new`, reaches less, and agrees on every shared term | the folder is written and `db.replace_review_result` points the review at this attempt in one transaction; the old attempt becomes `superseded` with `extra.superseded_by` |
| is `new`, reaches less, and its own b-file cannot be read (`livecheck.artifact_terms` raises `Unreadable`) | replaced as above, and the review's note and the log say `NOT compared with the result it replaced (...)` |

The comparison reads the old result from its artifact folder with the card's own strict reader and
compares values as canonical decimal text. `replace_review_result` reads the review again inside its
transaction; if it moved meanwhile, the attempt is `superseded` and the folder just written stays,
named on that row. A follow-up starts from oeis.org's known terms like any attempt, runs the program
with the review's `program_sha` first, and its re-check (step 3) is the same.

### Pending re-checks: `attempt.retry_pending_rechecks`

Runs at the start of every `oeisbot run` that has pending re-checks, and on `oeisbot recheck`. For each
attempt with outcome `recheck_pending`, oldest first, it loads the saved result, runs the re-check once
(no retries) and resolves it as in step 5, then deletes the saved file. Any exception for one attempt
(unloadable or missing file, a re-check error, a failed artifact write) is logged with its type, and that
attempt stays pending; the function never raises for a single attempt, so a session always goes on to
pick sequences. Each such failure is counted in `extra.recheck_failures` (reset when the error text
changes), and a repeat is logged as `-- the same way N times now`, so a win that can never resolve
itself stops looking like a fresh problem every session. It is still retried for ever: a pending win is
unpublished new terms, and the sequence stays blocked until a human releases it
([operations](operations.md#a-win-whose-re-check-failed-recheck_pending)). Neither reading nor writing
the counter can cost the win: `extra` is JSON a human may have edited into any shape, so the read is
guarded and says what it could not make sense of, and the write's own failure is caught and logged.

Resolving is safe to repeat. For a pending attempt, a folder that still has the `.incomplete` marker was
never recorded as a win, so `artifact.write` deletes and rewrites it; an existing folder without the marker is never
overwritten (the attempt then stays pending, with a `FileExistsError` in the log). The attempt row keeps its
original session and timestamps, and `verification.md` shows the note of the re-check that actually
ran.

The folder contents are described in [data and schema](data-and-schema.md#artifact-folders).

### The stored live check: `oeisbot.livecheck`

History item 58, Part B, slice 2 (2026-11-25; commit `7687773` since 2026-12-01, not pushed). The re-check above is asked once, at the
moment a win is recorded. A review can then wait for weeks, and whether its terms are still
unpublished is a different question asked later and repeatedly: by the daemon once a night for every
open review ([daemon](daemon.md#the-nightly-review-check)) and by `oeisbot review check ID`
([operations](operations.md#checking-a-review-against-oeisorg)). The answer is stored on the review's
row (`live_checked_at`, `live_state`, `live_last_index`;
[data and schema](data-and-schema.md#reviews-the-human-queue)), and the dashboard's "To submit" card
reads the stored answer and never makes a request itself. **On this machine's real database nothing
can be stored yet: the `reviews` table is unmigrated as of 2026-11-25**
([operations](operations.md#migrating-the-reviews-table-once)).

**What is compared** (`livecheck.check_review`, then `check`, `fetch` and `classify`):

1. *Ours.* The terms in the review's artifact b-file, known and new, read with the same strict reader
   the card uses (`submission.read_bfile`). The folder must be under `artifacts/`, the file must have
   no problem, the review's indices must be whole numbers, and the file must start before the first
   new index and end exactly at the last one. Otherwise the check is refused before any request
   (`Unreadable`). The offset the run used is taken to be the artifact's first index.
2. *Theirs.* Two GETs through `ingest.bfile.http_get`: the entry in internal format
   (`https://oeis.org/search?q=id:A123456&fmt=text`) and its b-file
   (`https://oeis.org/A123456/b123456.txt`). `fetch` writes nothing; the b-file cache in `data/bfiles/`
   is the pipeline's and is not refreshed from here.
3. *The answer* (`classify`, a pure function), decided in this order:
   - the live entry's offset is not ours → **`disagrees`**;
   - any index that is both among our terms and in the live DATA or the live b-file, with a different
     value there → **`disagrees`**, whether the index is a known term or a new one. Values are
     compared as decimal text. This is looked for before anything else is counted, so agreement
     elsewhere cannot hide it;
   - none of the new indices is live → **`still_new`**;
   - all of them are → **`live`**;
   - otherwise → **`partly_live`**.

   With it goes the last live index: the largest n such that every new index from the first up to n is
   live, or nothing when the first new index is not. And one sentence for a person, which names
   indices and never a term's value. Two notes may be attached whatever the state: the live entry no
   longer carries `more`; the live entry is marked `dead`.

**What is not an answer.** `fetch` raises `livecheck.Unreadable`, and then nothing is stored and the
review keeps the answer it had, for: a 404 for the entry; a response that does not parse as that
entry; an entry with no readable DATA terms; an entry without a readable `%O` line (the parser would
read that as offset 0, and a false disagreement would be stored as a fact); a network fault, a
timeout, an HTTP error or a connection dropped inside a body (`URLError`, `OSError`,
`http.client.HTTPException`, `ValueError`); and a b-file response that is not the whole b-file
(`_live_bfile`): a 404, more than 16 MiB (`MAX_LIVE_BFILE_BYTES`), `<html` or `<!doctype` anywhere in
the body, a body that does not end with a line ending, a line longer than 10,040 characters
(`MAX_LIVE_LINE_CHARS`), a line that is not `n value`, an index given twice, no terms at all, or a
last index below the last index of the entry's own DATA.

**The b-file half is strict on purpose, and must stay so.** DATA is cut short on a long entry, so the
b-file is the only place an entry's later terms show. If a response that is not a b-file (a rate-limit
sentence sent with status 200, an empty body, a page, a body cut off before the new terms) were read
as "this entry has no b-file", the answer would be made from DATA alone and would be `still_new`: the
one wrong answer that invites submitting terms that are already published. The slice's review found
exactly that in the first version (`tests/test_livecheck.py`,
`test_a_bfile_response_that_is_not_the_whole_bfile_is_unreadable_and_never_still_new`, 14 cases). A
404 is not "no b-file" either: oeis.org serves a b-file for every entry, made from DATA when nobody
uploaded one. The evidence in this project's cache: of the 71 files under `data/bfiles/`, 5 begin `#
A... (b-file synthesized from sequence entry)` (A162762, A162764, A343990, A343991, A385331) and
there is no `.absent` marker among them (`ls -R` and a search for the comment line, 2026-11-25).

**How it differs from `attempt.recheck`**, which is left exactly as it was and is not reused:

| | `attempt.recheck` (stage 7, step 3) | `livecheck` |
|---|---|---|
| When | once, just before a win is recorded | later and repeatedly, for a review that is waiting |
| Answer | yes or no, with a sentence | one of four states, a last live index, a sentence, notes |
| Could not read the live entry | counted as "not new" (the win is not published unchecked) | `Unreadable`: nothing is stored |
| A response that is not a b-file | `<html` in the first 500 characters is `bfile.UnexpectedResponse` and is retried; a 404 is taken as "no b-file" and DATA is used alone; anything else is parsed for what `n value` lines it has | `Unreadable`, in every form listed above |
| What is compared | the new terms only | every term of the artifact, known and new |
| Offsets | not compared | a changed offset is `disagrees` |
| The b-file cache | overwritten (`fetch(..., refresh=True)`) | not touched |
| Retries | twice, after 30 s and 120 s, inside a session | none: one try, and the next night or the next command tries again |

**One test holds the two to the same answer** where both can express it:
`tests/test_livecheck.py`, `test_recheck_and_the_live_check_agree_on_whether_the_terms_are_new`, seven
cases (nothing live, in DATA or in a b-file; all live; some live in DATA; some live in the b-file
only; a disagreement in DATA; a disagreement in the b-file). In each, `recheck` says "still new"
exactly when the live check says `still_new`. If either function is changed, that test is where a
difference between them shows.

**What `live` does not mean, and what `still_new` cannot see**: `live` is "seen on oeis.org", by
whoever put the terms there, never "accepted"; and a result that is `still_new` may have a draft
waiting in another submitter's queue, which no request shows
([known limitations](known-limitations.md#the-stored-live-check)).

## 8. Session end: `db.finish_session`

Always runs, even if the session is interrupted by an exception. It sets `finished_at`, `attempts` (all
attempt rows in the session, skips included), `wins` (rows with outcome `extended`) and `machine_s`
(sum of runtimes). A win still `recheck_pending` when the session ends is not counted, and is not added
later when its re-check succeeds.

A process that is killed runs no `finally`, so its session row stays open. Nothing closed such a row
until history item 58: `oeisbot daemon` now closes every open session row when it starts
([daemon](daemon.md#recovery)), dated at the row's last attempt. `oeisbot run` still does not.

## One writer at a time

Since history item 58, `run`, `attempt`, `sync`, `recheck`, `fetch-bfiles`, `setup` and `snapshot` take
the writers' lock (`oeisbot/lock.py`, `cli.LOCKED`) for as long as they run, and `oeisbot daemon` takes
it for its whole window. A second such command is refused at once with a message naming the first.
The reading commands and the dashboard are never refused. See
[daemon](daemon.md#the-writers-lock).

## 9. Human review

Nothing leaves the machine. The review queue is read with `oeisbot review list` or the dashboard's
Review inbox, and its status is changed only from the command line:

```
oeisbot review set <review id> reviewing|submitted|rejected [--note "..."]
```

Marking a second review for the same A-number as `submitted` is refused. While a review is `new`,
`reviewing` or `submitted`, that sequence is never picked or attempted again. The same holds while a
win for it is `recheck_pending`. While a review is `rejected`, the sequence is not picked either (since
history item 58), but a targeted `oeisbot attempt` still runs it, and a win from such a run opens no
review ([operations](operations.md#reviewing-a-result)). The review workflow is in
[operations](operations.md#reviewing-a-result).
