# Dashboard

A web view over the database: FastAPI backend (`oeisbot/dashboard/app.py`) and React frontend
(`dashboard/`).

**What it reads and what it writes.** Every GET reads and writes nothing: each opens a `mode=ro`
connection, or none. Until 2026-11-25 that was the whole of it, and this page began "A read-only web
view". Since history item 58, Part B, slice 3 (built that day; commit `7687773` since 2026-12-01, not pushed) there are **three
requests that write, all POSTs under `/api/reviews/{id}/`, and each writes one row of `reviews` and
nothing else**:

| Request | What it writes | Through |
|---|---|---|
| `POST /api/reviews/{id}/status` | the review's `status`, `note` and `updated_at` | `db.set_review_status` |
| `POST /api/reviews/{id}/check` | the review's `live_checked_at`, `live_state` and `live_last_index`, after two GET requests to oeis.org | `livecheck.check_review`, which stores through `db.set_review_live` |
| `POST /api/reviews/{id}/publish` | the review's `status` (`published`), `note` and `updated_at` | `db.publish_review` |

They exist for the To submit tab ([below](#the-to-submit-tab-slice-4)), and every one must first
pass one guard, `app.write_refusal` ([safety properties](#safety-properties)). **Nothing in the
dashboard submits anything to oeis.org**, and the only requests it can cause are the check's two GETs
([invariant 1](development.md#invariants)). **On this machine, on 2026-11-25, the real database is
not migrated**, so `check` and `publish` answer 409 there and only `status` can write; no button has
been pressed against it.

## Running it

```
cd dashboard
npm install          # once; on TLS-inspecting networks: set NODE_USE_SYSTEM_CA=1 first
npm run build        # type-checks, then writes oeisbot/dashboard/static/
cd ..
.venv\Scripts\oeisbot dashboard            # http://127.0.0.1:8765
.venv\Scripts\oeisbot dashboard --host 127.0.0.1 --port 8765
```

Without a build, `oeisbot dashboard` says so and serves only the API (`/` is then a 404 that names
the build command). **There are no interactive API docs since 2026-11-25**: `/api/docs` is a 404
(`docs_url=None`), for the reason given under [the API](#api); the machine-readable description
stays at `/api/openapi.json`. At start the command prints `OEISBot dashboard on http://<host>:<port>
(it reads; its To submit page can mark, check and close a review, and submits nothing)`, and it
starts uvicorn with `proxy_headers=False` ([safety properties](#safety-properties)). The frontend can be built while the server
runs: the page and its assets are looked for at each request. The dashboard needs the `dashboard` extra (`fastapi`, `uvicorn`), which the `dev` extra
includes.

For frontend development run `oeisbot dashboard` and, separately, `npm run dev` in `dashboard/`. Vite
proxies `/api` to `127.0.0.1:8765`.

It can run while a session is writing: SQLite WAL lets it read mid-write. Its own three writes need
SQLite's write lock for a moment each, and answer 503 "try again" when another writer has it.

## Views

Tabs are addressable by URL hash (`#estimator`, `#pickmap`, `#queue`, `#attempts`, `#reviews`,
`#submit`, `#history`; the seventh, To submit, was added by history item 58, Part B, slice 4 and sits
between Review inbox and Run history, `TABS` in `main.tsx`); choosing a tab adds a browser-history entry, and an address with no fragment or an unknown
one is corrected in place to the first tab. **From the keyboard the row of tabs is one Tab stop**, on the
selected tab: Left and Right move the focus along the row and wrap at its ends, Home and End go to the
first and last, and Enter or Space opens the focused tab (`tabs.tabAfter`, `lib.tabKeys`; item 57). Moving
does not open, because opening adds a history entry and starts a request; a key held with Alt, Ctrl,
Shift or the Windows key is left to the browser. The Pick map's band tabs work the same way. The header shows the number of sequences with keyword `more`
in the mirror (`sequences.in_more`: far more than any pool a session draws from, which the Queue and the
Pick map each count for themselves), runs, **wins** and, after them, how many more were rejected in review,
reviews awaiting action, machine hours, and the oeisdata commit and sync time. **A win, everywhere on the
dashboard, is a run recorded `extended` whose review was not rejected and not refused** (`app.WIN`; history
item 56): reviews #2 and #3 were rejected as conjectural and their runs stay `extended`, so `extended` alone
counted them (the header read "3 wins" where there is one). Data refreshes every 15 s (the queue every 60 s, the Pick map every hour).
The previous data stays on screen while it reloads; the estimator card, the queue table, the attempts table
and the Pick map are also dimmed during a reload.

### The daemon line

One line under the header, on every tab (`DaemonStrip` in `src/main.tsx`; history item 58), says whether
`oeisbot daemon` is running and what it is doing. It polls `/api/daemon` every 15 s like the rest. Until
the first answer arrives an empty line of the same height holds its place, so the tabs do not jump. **If
the request fails the line says `Daemon status unavailable (<error>)`** instead of keeping the last
answer, which `useApi` would otherwise leave on screen: a "Daemon running ..." left by a server that has
gone away would read as current. The words are decided by
`daemonLine` in `src/daemonline.ts`, and the tone is carried by a dot and the rule down the left side,
never by text colour. The line is deliberately not a live region: its text carries a ticking "N min
ago", which a screen reader would read out again every minute. **It was first seen in a browser on
2026-11-25, and only in its "not armed" wording** (one screenshot, dark theme, Estimator tab, after the
server was restarted from the tree that has `/api/daemon` and before the user armed the daemon); the
other wordings and tones in the table below have not been looked at, and its layout and contrast have
had no review. It had not been seen at all on 2026-11-23. Only `daemonLine` is tested,
by the 12 node tests in `test/daemonline.test.ts` (the `test(` calls at the start of a line, counted
2026-11-23; the 12th is the not-armed line), and a server started before item 58 has no
`/api/daemon`, so against such a server the line reads `Daemon status unavailable`.

Whether a daemon is running comes from the writers' lock, never from the heartbeat's age: a daemon
inside one long pick can be quiet for an hour, and a killed one leaves a fresh-looking heartbeat.

| Situation | Text | Tone |
|---|---|---|
| no daemon, and `armed` is false | `Daemon is not armed, so a start will do nothing (oeisbot daemon --arm allows it)`, with `; last night: <why it ended>` added when the last heartbeat is `stopped` and has a detail | idle |
| no daemon, another locked command running | `Daemon not running; oeisbot <command> is` | idle |
| no daemon, no heartbeat file | `Daemon has not run here` | idle |
| no daemon, last heartbeat `stopped` | `Daemon not running; last night: <why it ended>` | idle; warn if that night left warnings |
| no daemon, last heartbeat not `stopped` | `Daemon is not running, and its last run did not finish (it was <state> when its process ended)` | warn |
| running a pick | `Daemon running A123456 at tier base · window closes 08:00 · started 12 min ago` | ok |
| running, between picks | `Daemon building the pool at tier base · window closes 08:00` (the heartbeat's detail, or `between picks`) | ok |
| syncing | `Daemon syncing the mirror · window closes 08:00` | ok |
| paused | `Daemon paused, the disk is nearly full` / `paused, memory is short` / `paused, the machine was short of disk or memory`, with what is short as a note | warn |
| stopping | the line gains ` · stopping (<reason>), N min so far` | warn |

**Not armed is said first** (history item 58, section F; [daemon](daemon.md#arming)). The rows are
tried in the order of the table, so while no daemon is running and the answer's `armed` is `false`
the not-armed text replaces whichever of the next four rows would have applied: it is why nothing will
happen tonight, whatever last night's heartbeat says. Two consequences, both as coded: its tone is
always idle, even when last night left warnings (they are still listed as notes), and a last run that
did not finish is not said at all until the daemon is armed. Only `armed === false` counts: an answer
without the field (a server started before section F) is read as it was before, never as "not armed".
While a daemon is running the line says nothing about arming, so disarming in the middle of a night
does not change it.

The three tones are CSS classes on the line (`styles.css`): `ok` colours the dot and the rule with
`--good-text`, `warn` with `--critical`, and `idle` leaves the dot at `--text-muted`.

Further rules: with `--window always` the line reads `window always` in place of a closing time. The
closing time is cut out of the heartbeat's local timestamp as text, not parsed as a date, since a
browser would shift it. "started N ago" is the time since the main loop's last step (`progress_at`).
**If that step is more than 4.5 hours old** (`NO_STEP_MS`: the longest honest silence is one pick at the top
tier, three ten-minute verifications, a three-hour extension and a win's re-check in network trouble,
about 3 h 45 min) the tone is warn and a note says `no step for ...: it may be stuck (see oeisbot daemon --status)`.
**If the heartbeat of a daemon the lock says is running was written more than 5 minutes ago**
(`NO_BEAT_MS`; the daemon writes it every 30 s) the tone is warn and a note says `this was written ...
ago and has not been refreshed since: it may not be current`: the file cannot be written, or the whole
process is frozen.
Each of the night's warnings from the heartbeat is shown as a note on its own row, and any note makes
the tone warn. The heartbeat's fields are listed in [daemon](daemon.md#the-heartbeat-file-and---status).

### Estimator accuracy

Whether the feasibility step works.

- **Filters**: cost unit (all, work counts, CPU time), projections (all; trusted; trusted, or cost fit
  sound), chart/table toggle. *Trusted* is `predictions.trustworthy`: the projections the over-prediction
  kill acts on, unless the term is value-dependent (session 5's two kills came before that rule and are
  stored untrusted). It is the *kill's* flag, not the cost fit's: a sound fit whose rate of work per second
  was drifting is stored `trustworthy = 0, fit_trustworthy = 1`. Since item 57 the page is sent both
  (`tabs.trustOf`), the third choice keeps such a projection, the table's Trusted column reads "no: rate
  drifting, cost fit sound" for it and the tooltip says the same. One of the 20 points has that pair on
  2026-11-18 (A229209, a(12)); a row from before the fit's own verdict was stored has neither and reads
  "no".
- **Tiles** (computed by the server over all points; the unit and trusted filters do not change them):
  - terms predicted and finished (and how many were stopped before finishing);
  - share within 2× of prediction;
  - median actual/predicted (above 1 means underestimates);
  - share inside the reported range, widened ×2 (low/2 ≤ actual ≤ high×2);
  - number stopped at more than 2× their high estimate.
- **Chart**: log-log scatter of predicted vs actual seconds per new term. Blue = work-count projections,
  orange = CPU-time projections. The diagonal is a perfect prediction; the shaded band is within 2×
  (between `y = 2x` and `y = x/2` along its whole length). Hollow points were stopped before finishing, so
  the true cost is at least the plotted value. Hovering or focusing a point shows sequence, index,
  predicted, range, ratio and model; a focused point has a visible ring and an `aria-label` with the same
  figures. The legend lists only the series the cost-unit filter leaves.
  - **The axes always hold every point** (`scale.timeDomain`, history item 56). The tick ladder is powers
    of ten of a second up to 10 s, then 1 min, 10 min, 1 h, 1 d and powers of ten of a day, with no first or
    last rung, and the axes run from the tick at or below the smallest value (less a margin) to the one at or
    above the largest. Until item 56 the ladder stopped at 1 ms, so seven terms of A385331 that finished in
    0.28 to 0.60 ms were drawn below the axis, on its labels. Nothing is clipped: a clip would hide such a
    point instead of showing the mistake. Tick labels are thinned when they would overlap.
  - A point is a finished time or, failing that, the time the term was stopped at (`scale.actualOrBound`,
    using the `finished` flag the server sends). A row with neither is not drawn; the table still lists it.
- **Table**: the same rows, sortable (defaults to worst ratio first). The Actual column sorts a stopped
  term by the time it was stopped at.
- **Durations** everywhere on the dashboard are written by `format.fmtSeconds`: three significant digits
  in µs, ms, s, min, h or d, never in exponent notation (an Attempts runtime used to read "1.1e+2 ms").

A point appears once a verified run has a time projection whose term finished (filled) or was cut short
(hollow, a genuine lower bound). A projection that stopped the run as `infeasible` does not appear: its
term never started, so it has neither an actual nor a censored time (see
[verification](verification-and-estimation.md#where-predictions-are-stored)). On the real database as
of 2026-11-17 the view has 20 points (`/api/estimator`: 10 finished, 10 stopped). **All ten finished points
are one run**, A385331's attempt 139, so the tiles above the chart describe that run and not the estimator
in general: its median actual/predicted is 0.0000013, because terms projected at minutes arrived in under a
millisecond. As of 2026-09-19 the view had five points, all hollow: A277532 and A390295 twice each, and
A247883's model program (attempt 92), which ran its whole 120 s extension without a new term. In session 5 the first
new terms of A277532 and A390295 were killed for over-prediction after 24 s and 10 s (before only trustworthy projections
could kill); in the offer-B check the same terms ran the whole 300 s extension without finishing.

### Pick map

How likely each candidate is to be drawn, and how that has moved (history items 54 and 55). A treemap in the
manner of a stock-market heat map: **a tile's area is the sequence's pick chance, its colour is how the chance
has changed** since an earlier snapshot of the pool. The pool is the one a session draws from
(`attempt.session_pool`, the same call `run_session`, `oeisbot queue`, `oeisbot snapshot` and `oeisbot sync`
make), not the wider one the Queue tab shows.

- **Pick chance** is `weight / sum of weights` with `weight = difficulty ** -alpha` (`select.weight`) over
  the pool, i.e. the chance of being a session's **first** draw. It is the share that adds up to 100%
  across the pool and so can be drawn as area. A session makes later draws without replacement, so a
  sequence's chance of appearing somewhere in a session of k picks is larger than its tile says
  ([known limitations](known-limitations.md#the-pick-map)).
- **Controls**: the pool (`PARI pool`, about 3,400 sequences; `Model pool`, about 26,700), α (0 to 6, applied
  half a second after typing stops; it changes the areas and the colours, not the pool), and **Rebuild now**.
  The line after them says how long ago the pool was built and what it left out (`Runnable.summary()`).
  The age is the one in the last response (`age_s`), and the page asks again once an hour, so the line can
  read up to an hour less than the pool's true age.
  - **An α the server would refuse is not sent.** Empty, not a number, negative or above 6
    (`treemap.parseAlpha`, whose limit `MAX_ALPHA` is the server's; `tests/test_pickmap.py` fails if the two
    differ): the field is marked invalid, a message under the controls says so, and the map keeps the last
    α that was valid, which it names.
  - **Rebuild now asks once.** The request carries `refresh=true` and a counter (`treemap.pickmapPath`), so the
    browser cannot answer it from its cache; the hourly refresh that follows carries neither, and choosing
    another pool or α drops the request. While a load is in flight the button reads "Building…" and is
    `aria-disabled` (a click does nothing), and the map is dimmed. It is `aria-disabled` rather than `disabled`
    so that a keyboard user who pressed it keeps the focus, which a button that becomes disabled loses.
  - **A pool that cannot be built is said so, and the last map stays.** The server answers 503 with a JSON body
    `{"error": "pool_build_failed", "reason": "<ExceptionType>: <message>"}` (the message on one line, at most
    200 characters; the traceback goes to the `oeisbot.dashboard` logger, which nothing configures, so Python's
    last-resort handler prints it to the standard error of `oeisbot dashboard`; checked under uvicorn's own
    logging configuration, which touches only its three loggers) and caches nothing, so the next request builds
    again. The page shows
    "The PARI pool could not be built: <reason>" (`treemap.failureReason` reads the reason out of the error text
    `useApi` keeps) and a **Try again** button that asks for a rebuild, above the map of the last request that
    loaded, which the message says it is. Any other failure (including the 503 for a missing database, whose
    body is not this one) reads "Could not load: ..." with the same button; the text after the colon is
    `format.describeError`'s reading of the failure (the status and the server's reason, at most 200
    characters, never a raw JSON body or a whole HTML page), on this tab and every other. The message goes as soon as the
    new request starts, taking the button with it, so **Try again moves the keyboard focus to Rebuild now**
    (which then reads "Building…"); otherwise the focus would fall to the top of the page. The map is dimmed only while a
    request is out, not behind the message. The failure is not stored anywhere: the message goes when the page
    asks on another path (Try again, another pool or α) or when any request succeeds, and returns if the
    new request fails; the hourly refresh is the only retry on a timer.
- **Tiles** above the map: candidates; the snapshot compared with (id, time, session, size); how many
  sequences **moved 10% or more** and what share of the picks they hold; how many sequences entered and left
  the pool and what share of the picks each side held.
- **Notes** appear when the comparison needs a caveat. One that says the colours may mislead carries a red
  "!"; one that only describes the state of things a gray "i" (they all carried the "!" until item 56). The
  note for a pool with no snapshot names the command that stores one **for that pool**: `oeisbot snapshot`
  stores the PARI pool only, and the model pool needs `oeisbot snapshot --all` or a session started with
  `oeisbot run --model`. The cases: no snapshot is stored yet; every stored snapshot equals
  the live pool; the baseline was taken under other **budgets** than the live pool; the **selection rules**
  (the code that scores and gates candidates) changed since the baseline, or **could not be compared** with
  it (the baseline recorded none, or either side's fingerprint is `unknown` because a source file could not
  be read: the note then says a change cannot be ruled out); or a session is running now (the map then
  shows the attempts it has recorded so far; only the newest session can be running, and one unfinished for
  more than 24 hours counts as crashed, `RUNNING_SESSION_MAX_AGE`).
- **An empty pool** (no candidate left for it) draws no map: the card says so and nothing else is built.
- **Tabs by difficulty band**: *All bands* draws every band as a labelled block whose area is the band's
  share of the picks, with its tiles inside; one tab per **non-empty** band draws only that band's tiles,
  so a band of 800 sequences is readable on its own. The bands are on the *effective* difficulty
  (`pickmap.BAND_EDGES`: 0.5, 0.75, 1, 1.5, 2, 4, 8, 16; a value equal to an edge belongs to the band above),
  and each tab carries the band's size and share. Clicking a band's header, or a lump inside it, opens that
  band's tab. Pressing the pool button that is already chosen does nothing (it used to reset the band).
- **Bands too small to draw are named under the map** (history item 55). In *All bands*, a band whose tiles get
  less than 6 px (`treemap.MIN_DRAWN_SIDE`) in either direction, inside its frame and padding, can be neither
  seen nor pointed at (`treemap.undrawn`; a band that got no area at all counts). Such a band is also the one
  band not drawn at the map's common scale (`scaled: false`, below). A line under the map,
  "Too small to draw to scale here:", lists each as a button reading the band's label, size and share; it
  opens the band's tab and puts the keyboard focus on that tab (the button it came from is gone).
  Measured on the real PARI pool at every width the page gives the map, 200 to 1198 px
  (`data/item56/area_spread.txt`): **band 8 (2 sequences, 0.002%) is listed at all 999 widths and band 7
  (25 sequences, 0.07%) at 678 of them**; on the model pool only band 8, at 102 widths. So the line is
  normally there on the PARI pool, and a band tab's own view never has it, because the band fills the box.
- **Keyboard** (history item 55). Tab reaches the map at **one** tile, the one last focused or else the first
  in `treemap.focusOrder`; the arrow keys then move to the nearest tile in that direction (`treemap.neighbour`: of the tiles whose
  centre lies beyond the current one's that way, the one with the smallest gap along the axis plus **twice** the
  miss across it, 0 when they overlap there; then the closer centre across the axis, then the smaller
  A-number; nothing happens at an edge), Home and End go to the first and the last, **Enter or Space** opens
  the entry on oeis.org (a lump opens its band and the focus then goes to the new map's first tile; on a
  band's own tab, where there is no band left to open, a lump opens the **table view** and the focus goes to
  its heading; a key held down acts once, not once per repeat, so it cannot open a tab per repeat), and
  **Escape** closes the tooltip (and it stays closed through a resize or a refresh, until the focus moves to
  a tile again). A focused tile shows the same 2 px outline as a hovered one
  and, when the browser calls the focus keyboard-driven (`:focus-visible`), its tooltip; a click that focuses a
  tile shows none. A sequence tile is a `link`, a lump a `button`, each with an `aria-label` of
  its name and figures. **Not reachable:** a tile under 3 px on either side (`treemap.MIN_FOCUS_SIDE`: a tile
  that changed is drawn however small, and a focus ring on a speck helps nobody; a band left with no stop at
  all by that rule keeps one, on its largest tile), a tile with no area, and every tile of a band listed in
  the "too small to draw to scale" line; the table view reaches all of them.
- **Colour** is one of seven classes of `ratio`, the chance now over the chance then (red is down, blue is
  up, gray is within 1%): down 45% or more (ratio at most 0.55), down 10 to 45%, down 1 to 10%, within 1%,
  up 1 to 10%, up 10 to 80%, up 80% or more (at least 1.8). The outer edges are 0.55 and 1.8 rather than 0.5
  and 2 on purpose: the commonest event, one failed attempt, doubles a sequence's difficulty and so moves its
  chance to 0.50 times what it was (at α 1), and a class edge must not sit on the value the data piles up at.
  A tile for a sequence that was **not in the baseline** is hatched. With no baseline every tile is gray and
  its label shows the pick chance instead of the change.
- **How the change is measured** matters more than it looks. `ratio` compares each sequence with the others
  that were **in both pools**: its share of the picks those sequences hold between them, now over then
  (`pickmap.compare`). A plain `p / p_then` would move every tile by the same factor whenever sequences
  enter or leave. Measured 2026-10-13 from `data/oeisbot-before-session12.sqlite3` to the live database
  (`select.candidates` over the PARI pool, α 1): 55 sequences left, holding 1.9% of the picks, and a plain
  ratio painted the 3,355 survivors whose difficulty had not changed all "up 2%", which is true and says
  nothing about any of them. Here a sequence that failed (its difficulty doubled, its share halved) shows as
  about −50% and the rest as about 0%. "About" because the others read `1 / (1 − f/2)` when the sequences
  that moved held a fraction f of the survivors' picks at α 1: 1.006 for f = 1.25%, 1.016 for a single tile
  with 3.2%. The "Chance before (rescaled)" in a tooltip (and "Before (rescaled)" in the table view) is
  scaled by the same factor, so `before × change = now` adds up on screen; it is not the share the
  sequence held in the earlier pool, which is what the "Left the pool" card shows for sequences that left.
- **Small tiles are lumped.** A tile that would get less than `max(36, width × height / 9000)` pixels² is not
  drawn on its own; a band's small tiles share one dashed-outline "N small" tile, coloured by what its
  members hold between them. **A tile that changed (down 10% or more, up 10% or more) and a new tile are never
  lumped**, however small: the map exists to show them. A lump of one is just that tile. A lump has no entry
  to open: in *All bands* clicking it opens its band's tab, and on a band's own tab it opens the table view,
  which lists what it stands for. That second case is the only way into a band too dense for tiles: the model
  pool's band "1 to 1.5" holds 9,395 sequences, and its tab is one lump at the default width and a lump of
  6,851 beside 2,544 tiles at full width (it used to be a tile that did nothing).
- **Area means the same thing in every band, exactly** (history item 56). In *All bands* each band's block
  loses a header strip and padding, which take a larger part of a small block than of a large one, so laying
  out the plain band totals would draw the same pick chance smaller in a small band. `treemap.layoutGroups`
  therefore draws every band **at one scale**: the px² per unit of pick chance of the tightest band that has
  room for tiles (`commonScale`). A roomier band draws its tiles in the part of its inner box that scale fills
  (the box's top-left, cut along its longer side) and **leaves the rest of the box empty**; that empty strip is
  the price, and the caption says so. Before that, `treemap.fairRects` tries nine layouts of the band blocks
  (the plain totals, then eight in which each band's weight is enlarged by the part of its block the frame took
  in the layout before) and keeps the one whose tightest band has the most room, so that little is left
  empty: on the PARI pool a median of 0.4% of the framed area over the page's 999 widths, 23.5% at the worst
  one (`data/item56/area_spread.txt`). Until item 56 that search was the whole mechanism and was assumed to
  converge; it cycles on the squarified layout's row breaks, and bands were drawn 5% or more apart at 542 of
  the 999 widths and 2.0× apart at 323 px. A band with no room for tiles (under 6 px either way inside its
  frame) cannot be drawn at the common scale and does not set it; it is the band the line under the map
  names. A tile's paint stops 0.5 px short of its rect on each side (`pickmap.TILE_INSET`), so what is
  exactly equal is the tile's rect, gutter included; what that leaves is in
  [known limitations](known-limitations.md#the-pick-map).
- **Hover or keyboard focus** shows the chance of being picked first, the chance before (rescaled) and the change,
  the difficulty and the band; **clicking a tile opens its entry on oeis.org**. **On a touch screen the first
  tap on a tile shows its tooltip, with a line saying to tap again, and only a second tap on that same tile
  opens it** (`tabs.tapActs`; item 57): a finger cannot hover, and one tap used to open oeis.org before a
  word of the tooltip could be read. The tile stays armed only while its tooltip is up, so after a scroll or
  a tap elsewhere the next tap shows a tooltip again. A lump follows the same rule; a band's header, a mouse
  and a pen act at once. Whichever of the two moved last
  owns the tooltip: the mouse leaving, or moving over a band's header or frame, does not close one the keyboard
  opened, nor does blurring close one the mouse opened. A new layout (another band, a resize, a refresh) or a
  scroll (of the page or of anything in it) closes
  the tooltip, except that a tile which still has the keyboard focus gets its tooltip back, placed where the tile
  now is (it would otherwise stay closed until a key moved the focus, and the browser scrolls a half-hidden
  tile into view just after focusing it). A tooltip is not a live region: the focused tile's own label
  already says what it shows. If the new layout no longer has the
  focused tile (a refresh that lumps it, a pool without it) the browser drops the focus to the page and the next Tab
  starts from the top of it, by reading of the DOM rules and not seen in a browser; only opening a lump from
  the keyboard moves the focus on. The map is an SVG with `role="group"` and a
  label that names the keys, and a **table
  view** (`details` under the legend, built only when opened; opened by hand or by a lump on a band's tab,
  and closed again when another band is chosen) of the rows of the tab shown: sequence, name,
  difficulty, band, pick chance, before (rescaled), change, sortable; a new sequence has no "before" and reads
  `new`. A name longer than 90 characters is cut at a word and ends in "…" (`app.short_name`), in the map,
  the table and the "Left the pool" card alike; it used to stop mid-word with no mark. A change is written so
  that it never reads as the next colour class (`treemap.fmtChange`: −9.999% is "−9.9%", in "down 1 to 10%"),
  and a share too small for four decimals reads "< 0.0001%" (`format.fmtShare`).
- **"Left the pool since #N"**: the sequences in the baseline that are not in the live pool, how much of the
  baseline's picks they held, **why** (`pickmap.departure_reason`, read from what the database recorded after
  the snapshot) and the ten that held most. In order of precedence: an open review (`review new`, ...) or,
  since history item 58, a rejected one (`review rejected`: it keeps a sequence out of the draw now, and it
  is the reason whatever the run that led to it recorded); the
  newest attempt since the snapshot (`attempted: failed (verify_timeout)`; `win waiting for its re-check` for a
  `recheck_pending` win), **passing over any `failed` or `verified` row whose stop is `interrupted`**
  (`app._departures`): such a run takes nothing out of the pool, and the daemon writes one whenever its
  window closes on a run, so it would be named as the reason for whatever really happened to the
  sequence. An interrupted run that had found new terms is not passed over, since its outcome is a win
  (`win waiting for its re-check`, or `attempted: extended (interrupted)`); the sequence no longer being in the `more` list at a sync; the selection rules
  having changed; the budgets differing; otherwise **`unexplained`**. A sequence reads `unexplained` only when
  nothing the database recorded accounts for it and neither fingerprint is known to differ. When the rules
  cannot be compared (the baseline recorded none, or a fingerprint is `unknown`) the map carries a note saying
  a change in them cannot be ruled out, and a departure that rules could explain still reads `unexplained`,
  because the label would otherwise claim a cause nobody measured. The attempt reason looks at attempts that
  started at or after the baseline's `taken_at`, so the session that took the snapshot counts; the review
  reason is whatever review is open or rejected now (the newest such row), and the `more` list is read as it is now.
  The rules fingerprint is the one of the code the dashboard process **loaded** (taken once per process, so
  an edit to a rule file the server has not reloaded does not read as a change), against the one stored with
  the baseline (`attempt.rules_fingerprint`: [data and schema](data-and-schema.md#pick_snapshots-and-pick_snapshot_rows-the-pool-a-session-drew-from-history-item-54)
  lists what it covers).
- **The live pool is built on demand and cached.** Building it costs about 6 to 12 s for either pool, and
  the first build after a cold start more (measured 2026-10-13, six fresh processes against the live database:
  PARI 25.1, 5.8 and 5.7 s, the model pool 9.3, 6.0 and 6.7 s; the slow first build is presumably the disk cache,
  which was not isolated). The cache holds one pool per kind, keyed
  on the database file's and its WAL's modification time and size (any commit moves one, including a `sync` or
  a rescore) plus the budgets, with an hour as a backstop (`POOL_TTL_S`). A lock makes two requests that
  arrive together wait for one build, and a request accepts a build that **finished after it asked** even if
  the database has moved since (a build counter, `_generation`, decides that, not a clock: Windows'
  monotonic clock ticks about every 16 ms, so a build and the next request can read the same tick).
  Without that rule, while a session is running and the database moves all the time, every waiter would
  build again. A lookup that finds a usable entry takes no lock, so the PARI pool is never held up behind
  the model pool's build. So **while a session is running every commit invalidates the cache** and a fresh
  load waits for a rebuild. `oeisbot dashboard` builds the PARI pool in a background thread at start-up
  (a failure there is printed and the tab reports its own), so the first visit to the tab does not wait. The
  pool is built under the **budgets of the pool's newest snapshot** (the defaults when there is none), so a
  difference from the baseline is something that happened and not a change of budget. **A build that fails is
  never cached**: the next request builds again, which is what the tab's "Try again" button asks for.

### Queue

The candidate pool as selection sees it, before the last check a session applies (see the last point):

- **Controls**: α, "only sequences with a PARI program". α follows the Pick map's rule: only a number from
  0 to 6 is sent, half a second after typing stops (`treemap.parseAlpha`); anything else marks the field
  invalid and the message names the α the table still shows. The server refuses the same values with a 422.
- **Table** (up to 2,000 rows, sortable): A-number (links to oeis.org), name, difficulty, pick chance,
  programs, known terms, b-file status, extension credits, search flag. **Sorting reorders the rows that
  were sent, not the whole queue** (5,313 with a PARI program on 2026-11-23, the PARI pool's 3,359 plus
  the 1,954 a session leaves out; it was 5,315 until history item 58 took out the two sequences with a
  rejected review, and it is 5,354 since the sync of 2026-11-25, 3,367 plus 1,987 by `oeisbot queue
  --limit 0` that day; of these the 2,000 most likely
  are sent), and at α 0 every sequence is equally likely, so which 2,000 are sent is arbitrary; the caption
  says both.
- Sequences with an open review, a rejected review (since history item 58) or a `recheck_pending` win
  are excluded, exactly as in selection.
- Unlike a session, `oeisbot queue` and `oeisbot pick`, the tab does **not** leave out sequences an attempt
  could only skip (no supported PARI program, all programs dead ends or out of reach): that check reads
  every PARI-bearing entry from disk (about 3 s) and the tab refreshes every minute. Its totals and pick
  chances are therefore those of the wider pool. `oeisbot queue` shows the pool a session really uses.

### Attempts

What to fix next.

- **Filters**: outcome, strategy.
- **"Why runs stopped"**: bar chart of stop reasons for program runs. Clicking a bar (or Enter or Space on
  it) filters the table; a chip above clears the filter. **Both bar charts count all runs**, whatever the
  outcome and strategy filters say: they are the control that filters, not a view of the filtered rows. A run
  with no stop reason is counted, and filtered, as `none`.
- **"Why sequences were skipped"**: bar chart of skip reasons.
- **Table** (latest 1,000 matching rows, with a line saying so when more match): id, start time, sequence,
  strategy, outcome, stop reason, reproduced/known, new terms, runtime, peak memory, detail. An `extended`
  run that is not a win is marked with why (`tabs.notAWin`; item 57): "review rejected" when a person
  rejected its review, "no review opened" when it never had one because its sequence already had a rejected
  review (`extra.review_refused`), with the earlier review's number in the label's tooltip when the row
  records it. No run of the second kind exists on 2026-11-18. Peak memory reads "–" for a gp run that ended before
  reporting any stack figure (the stored value is 0 there, which is "not measured": 20 rows on 2026-11-17).

### Review inbox

Runs that produced new terms, those waiting for a person first (`new`, then `reviewing`, then the
rest, newest first: the order `/api/reviews` sends).

- **Tiles**: counts by status, five since history item 58, Part B, slice 4: New, Reviewing,
  Submitted, **Published** and Rejected (`ReviewsView` in `views.tsx`). A `published` review is drawn
  set apart like a rejected one (the class `closed`).
- **A rejected review is set apart** (a rule down its left side, a red pill) **and shows its note**, which is
  where the rejection says why; `oeisbot review list` prints the note, and until item 56 this page dropped it,
  so reviews #2 and #3 read "200 new terms" under a caption about successes.
- **Each review** opens with the same three facts, in the same order, as `oeisbot review list`
  (`cli.review_block`): the sequence (status, A-number, name, review id), then the addition and where it
  came from (`N new terms, a(i)..a(j), from <program origin>, attempt #k`, with strategy, runtime and
  creation time after it), then the bookkeeping below. Keep the two in step (history item 51).
- **Warnings**: weak verification, AI-generated program, "numbered by the runner" (a `members(work)`
  program: read `executed.py` too), hard-coded bounds and "compare with the entry's program" (model
  programs), program rewrites (gp), and, since 2026-09-30, a term that lands below the entry's published
  searched bound (`extra.below_published_bound`: the bound, the quoted comment and the indices).
- **Files**: buttons open the artifact's text files (`.md`, `.txt`, `.csv`, `.json`, `.gp`, `.py`) in
  an inline viewer, which starts empty for each file (it used to show the last file's text while the next
  one loaded).
- **This tab only shows.** Its caption no longer says the page is read-only (it did until slice 4):
  it says `The dashboard never submits anything. This page only shows: the To submit tab is where a
  result is checked, marked and closed, and oeisbot review set <id> <status> changes a status from a
  terminal (and is the only way to reopen one).` It has no button that writes.

**The To submit tab is where a review is acted on** (history item 58, Part B, built in four slices
on 2026-11-25; commit `7687773` since 2026-12-01, not pushed): [its own section](#the-to-submit-tab-slice-4). The inbox does not show
the stored live answer; the To submit card does.

### Run history

- **Tiles**: machine hours, program runs, wins (the share of runs, and how many more were rejected in
  review), hours per win. On 2026-11-17: 1 win, 2 rejected, 18.6 hours per win (it read 3 wins and 6.2).
- **"Runs and wins per day"**: stacked columns, wins in blue, runs whose win was rejected in review in
  orange (the series appears only when there are any), and every other program run in gray ("Other runs"),
  including superseded and `recheck_pending` runs, which did find new terms. Runs are dated by when they
  started, **by UTC day**, which the captions say: an evening run in a zone west of Greenwich falls on the
  next day's column (session 10 started Sep 24, 8:20 PM local and is charted on 09-25).
- **One column per calendar day** from the first run to the last (`scale.dayColumns`): a day without runs is
  an empty slot, and a run of more than three such days is one "…" marker whose tooltip gives the dates, so
  that columns side by side are days side by side. Labels carry the year only when the chart spans more than
  one.
- **"Machine hours per day"**: columns, the same days.
- **Sessions table**: id, start, finish (or "running"), attempts, wins, machine time, settings note. **Wins
  are counted from the session's attempts when the page asks** (`app.history`), not read from
  `sessions.wins`: the stored figure was written when the session ended and still counts a win rejected
  since (session 9's stored 2 reads "0 (2 rejected)"), and it misses a `recheck_pending` win resolved later,
  which the count from attempts includes. Attempts and machine time are the stored figures. A line says so
  when more sessions exist than the 100 loaded.

Skip rows are excluded from the header's run count and from the Run history tiles and per-day charts.
They are included elsewhere: the Attempts table (filter the outcome to exclude `skipped`), the "Why
sequences were skipped" chart, and the Sessions table's Attempts column (`sessions.attempts`).

## API

**Every endpoint but three is a `GET`.** The GETs return JSON (except file contents and the b-file
download) and open a fresh read-only connection (`/api/daemon` opens none). The three others are the
POSTs at the end of the table, which write (history item 58, Part B, slice 3; until then this
sentence read "All endpoints are `GET`"). A
missing database returns 503 (not from `/api/daemon`, which does not need one), and so does a Pick map pool that cannot be built (below). A request addressed to a host name the server does not answer to
is a 400, and an API request a browser says another page made is a 403 (both under
[safety properties](#safety-properties)).

**A body or a parameter that is not what a route takes is a 422 that does not repeat the input**
(`app.invalid`, since slice 3; it applies to every route, the GETs' numbers out of range included).
The body is `{"detail": [{"loc": [...], "msg": "..."}, ...]}`: for each fault, where it is (`["path",
"review_id"]`, `["body", "note"]`) and pydantic's sentence about it, and never the value that was
sent. FastAPI's own 422 echoes the input back, megabytes of it when megabytes were sent, and could
not be written at all for a `NaN` or a lone surrogate, which was a 500. The response carries
`Cache-Control: no-store` and `nosniff`.

**There is no `/api/docs` any more** (`docs_url=None` since slice 3; ReDoc was already off).
Swagger UI is a page served from this origin that loads its script from a CDN, so that script would
be "the dashboard's own page" to every check a write must pass. The description at
`/api/openapi.json` stays. `test_only_the_root_is_the_page_and_everything_unknown_is_a_404` holds
all three: `/api/docs` is a 404, `/api/openapi.json` a 200, and `/` carries `no-cache` (the first
mutant of the `slice3` set puts the docs page back and is killed).

**The page file is served `Cache-Control: no-cache`** (`app.spa`, 2026-11-25): the browser asks each
time whether `index.html` has changed. Its scripts carry a hash in their names and can be kept, but
this file names them, and a browser that kept it went on showing the page from before a rebuild (seen
that day: the new tab appeared only on a hard reload).

| Endpoint | Parameters | Returns |
|---|---|---|
| `/api/summary` | | `candidates` (sequences with keyword `more`), `attempts` (non-skip), `skipped`, `wins` and `new_terms` (of runs that are wins: `extended`, review neither rejected nor refused), `rejected_wins` (the other `extended` runs), `open_reviews` (new + reviewing), `machine_hours`, `oeisdata_commit`, `synced_at` |
| `/api/daemon` | | `daemon.status()` (history item 58): `running` (true when the writers' lock is held and its description names `daemon`, or is held with no readable description beside a heartbeat that is not `stopped`), `other_command` (the name of a different command holding the lock, else null), `heartbeat` (the contents of `data/daemon/heartbeat.json`, or null when it is missing or unreadable), `armed` (whether `data/daemon/armed` exists, that is, whether the user has run `oeisbot daemon --arm`; false until they have, and the page then says so). The lock is probed without creating or writing anything, and the database is not opened, so it answers 200 where the rest of the API answers 503 for a missing database. The host and other-page refusals apply to it as to the rest |
| `/api/estimator` | | `points`: prediction rows with a positive prediction and an actual or censored time, joined with sequence and strategy, each with `finished` (it has a positive actual time; a zero is not one), `fit_trustworthy` and `rate_drift` (null on a row stored before the fit's own verdict was kept); `stats`: `finished`, `censored`, `within_2x`, `median_ratio`, `mean_abs_log10_error`, `in_reported_range_2x`, `underestimated_censored` |
| `/api/queue` | `alpha` (1.0; 0 to 6, as the Pick map's), `pari_only` (true), `limit` (500; 0 to 30,000), `sort` (`weight`, `difficulty`, `a_number`) | `total`, `alpha`, `rows` with difficulty, weight, pick probability, languages, keywords, b-file status, known terms, credits, search flag |
| `/api/attempts` | `failure_mode` (`none` selects runs with no stop reason), `outcome`, `strategy`, `limit` (300; 0 to 5,000) | `rows` (newest first, each with `win_rejected`: an `extended` run that is not a win, and `review_refused`: for such a run that was never given a review, the number of the rejected review that stood in the way, or `true` when the row does not record a whole number; null otherwise), `total` (how many match in all), `failure_counts` (non-skip; a missing reason under `none`), `skip_counts`, `outcome_counts`, `strategies` |
| `/api/reviews` | | `rows`, ordered new, then reviewing, then the rest, newest first; each with `status`, `note`, attempt facts (`strategy`, `program_origin`, `new_terms`, `runtime_s`, ...), sequence name, `files`, `weak_verification`, `rewrites`, `below_bound` (the published bound a new term lands below, or null). Since history item 60 (2026-12-08) each row also has `ended_in_error`, `real_arithmetic` (the fixed markers found in a gp program, or an empty list) and `rounds_real`, from `submission.inbox_warnings`, and the Review inbox draws a warning for each; the run's `detail`, which is the program's own stderr, is read for the first and not sent. Since history item 58, Part B, slice 2 (2026-11-25; commit `7687773` since 2026-12-01, not pushed) each row also has `live_checked_at`, `live_state` and `live_last_index`, the stored live check as the `reviews` row holds it, and the answer has a second key beside `rows`: `migrated`, whether this database's `reviews` table has those columns (`db.reviews_migrated`). **On a database from before the migration the three fields are sent as nulls and `migrated` is false**, so the page gets one shape and can tell "never checked" from "cannot be checked here". That is the answer the real database gives until the user runs the migration ([operations](operations.md#migrating-the-reviews-table-once)) |
| `/api/reviews/{id}/files/{name}` | `id` from 1 to 2⁶³ − 1 | plain text of one artifact file |
| `/api/reviews/{id}/submission` | `id` from 1 to 2⁶³ − 1 | the "To submit" card for one review, as JSON, with `Cache-Control: no-store` (history item 58, Part B, slice 1; fields [below](#the-to-submit-card-item-58-part-b-slice-1)). A review that does not exist is a 404; a review whose result cannot be pasted still gets a 200, with the reasons in `blocked` |
| `/api/reviews/{id}/bfile` | `id` as above; `eol` (`crlf`, the default, or `lf`; anything else is a 422); `expect` (optional: 64 lower-case hexadecimal digits, the SHA-256 the card gave for this download; any other form is a 422) | the b-file to upload, as bytes: `Content-Type: text/plain; charset=us-ascii`, `Content-Disposition: attachment; filename="b<number>.txt"`, `Cache-Control: no-store`. A **409** with `detail` `not offered for download: <the first reason>` while anything blocks the card, and when `expect` is given and is not the hash of the bytes the folder now gives; a 404 for a review that does not exist |
| `/api/history` | `session_limit` (100; 0 to 5,000) | `days` (per UTC day: runs, `wins`, `rejected_wins`, skipped, machine hours); `sessions` (the latest, with `wins` and `rejected_wins` counted from their attempts); `sessions_total` |
| `/api/pickmap` | `pool` (`pari` or `model`, default `pari`; anything else is a 422), `alpha` (1.0; outside 0 to 6, or `nan`, is a 422), `refresh` (false: rebuild the live pool now instead of using the cache) | `pool`, `alpha`, `n`, `bands` (per non-empty band: `band`, `label`, `n`, `share`), `built_at`, `age_s`, `note` (what the pool left out), `running_session`, `snapshots` (how many are stored for this pool), `baseline` (`id`, `taken_at`, `n`, `session_id`, `budgets_differ`, `rules_differ`; null when there is nothing to compare with), `entered` (`n`, `share`), `gone` (`n`, `share`, `reasons`, `top`), `rows` (largest first: `a`, `name`, `d`, `band`, `p`, `p0`, `ratio`, `new`). **When the live pool cannot be built** (any exception from `session_pool`, a locked or unreadable database among them) the answer is a 503 with the body `{"error": "pool_build_failed", "reason": "<ExceptionType>: <message>"}` (the message on one line, cut at 200 characters) and the traceback goes to the `oeisbot.dashboard` logger; nothing is cached for it. A missing database keeps FastAPI's own 503 body (`no database at …`), which the tab shows as `Could not load: …` (also with the retry button) |
| **`POST /api/reviews/{id}/status`** | `id` from 1 to 2⁶³ − 1; a JSON body `{"status": "reviewing" \| "submitted" \| "rejected", "note": text or null}`, no other key (`StatusBody`, `extra="forbid"`); the note at most 2,000 characters (`MAX_NOTE_CHARS`) | `{"id", "status"}` with `Cache-Control: no-store`. Moves the review to that status, from the statuses `PAGE_MOVES` allows; details [below](#the-three-writes-slice-3) |
| **`POST /api/reviews/{id}/check`** | `id` as above; the body `{}` and nothing else (`NoBody`) | `{"id", "state", "last_index", "detail", "notes"}`, the live check's answer, stored on the review. Takes the writers' lock without waiting; a held lock is a 409 whose body is `{"detail": <the lock's sentence>, "reason": "lock_held", "holder": <the holding command's name, or null>}` |
| **`POST /api/reviews/{id}/publish`** | `id` as above; `{"note": text or null}`, no other key (`NoteBody`) | `{"id", "status": "published"}`. The checked close, `db.publish_review` with `livecheck.mirror_behind` |

The three POSTs answer, besides their 200: **400** for another host name; **403** from `write_refusal`
(a wildcard host, a client that is not this machine, a missing or other `Sec-Fetch-Site`); **415**
for a body not declared `application/json`; **411** for no usable `Content-Length` and **413** for
one over 16,384; **422** for a body or id of the wrong shape, a note with a character that does not
show, and a rejection without a note; **404** `no such review`; **409** for a move the page may not
make, a second `submitted` review of a sequence, a closed review given to `check`, an unmigrated
database given to `check` or `publish`, a held writers' lock, and each condition `publish` refuses
on; **502** when oeis.org gave no answer that could be read (nothing is stored); **503** for no
database, an empty or unusable file, a database another writer holds, and a lock file that cannot be
opened. Any other method on those paths is refused by the same guard or is a 405.

### Safety properties

- **A GET never writes the database, and exactly three routes are not GETs.** Until 2026-11-25 this
  bullet read "Never writes the database"; it is now true of every GET and false of the three POSTs,
  which the next bullets cover. Every GET's query runs on a `mode=ro` connection. (SQLite itself rewrites the
  `-shm` file beside a WAL database on every read: [known limitations](known-limitations.md#the-pick-map).)
  **`test_the_write_routes_are_exactly_these_three_and_every_other_route_only_reads` enumerates the
  routes from the app itself**: those that take any method other than GET and HEAD must be exactly
  `/api/reviews/{review_id}/check`, `/publish` and `/status`, and every GET route is called once and
  must open only read-only connections and leave the database file's modification time and every
  file under the test's home unchanged. A fourth write therefore fails that test until it is named
  there, and a new GET is proved read-only by it without being listed by hand. The older
  `test_api_never_writes` still checks that the
  database file is unchanged after calling seven JSON endpoints (`/api/pickmap` twice; not the file endpoint), that every
  connection they opened was read-only (a spy on `db.connect`, which also covers the Pick map's pool build
  and the start-up warm-up), and that the read-only connection refuses an `UPDATE`. The Pick map reads
  the snapshot tables but never writes them; only `oeisbot run`, `oeisbot snapshot`, `oeisbot sync` and
  `oeisbot daemon` (through the same two functions) do. `/api/daemon` (history item 58) has its own two
  tests: asking it creates nothing, not even the data directory or the lock file (`lock.held` opens the
  lock file only if it exists), it answers without a database, and it keeps the host and other-page
  refusals below.
- **Artifact files are confined.** The artifact folder must resolve inside `artifacts/`, and the file
  name must be one of that folder's own text files. Tested: path traversal (`..%2F...`, `..\...`) and
  unknown names return 404. **Since 2026-11-25 a stored path that cannot be a path is "no folder", not
  a 500** (`app._artifact_dir`): something that is not text, an empty string, more than 1,024
  characters, a NUL, a stream name such as `artifacts::$DATA`, and anything else for which resolving
  raises `OSError` or `ValueError`. **A path that starts with two slashes of either kind is refused
  before it is resolved**, because resolving a UNC path asks the server it names (`\\server\share\x`,
  `//server/share/x`, `\\?\C:\Windows`; a test replaces `Path.resolve` with a failure and gets `None`
  for each). The three routes that use the function all gained this: `/api/reviews` lists no files for
  such a row, the file route answers 404, and the card says `the artifact folder was not found`
  (`test_an_artifact_path_that_is_not_a_folder_under_artifacts_gives_a_blocked_card_and_no_file`, 13
  stored paths). The confinement is of the folder, not of each file in it:
  [known limitations](known-limitations.md#the-to-submit-card).
- **The two card endpoints read and nothing else** (history item 58, Part B, slice 1).
  `test_the_card_endpoints_read_only_and_keep_the_api_guard` calls `/api/reviews/1/submission` and the
  download in both line endings and checks that every connection opened was read-only (the same spy on
  `db.connect`), that no file anywhere under the test's home was created or changed in size or
  modification time (SQLite's `-shm` and `-wal` left out), that each is refused for another host and
  for another page, and that a POST to either is a 405. `oeisbot/submission.py` holds no function
  that makes a request, which two tests in `tests/test_submission.py` pin (below). Slices 1 and 2 left the
  invariant "the dashboard is read-only" as it was: the card's endpoints only read the stored live
  check (`test_a_database_from_before_the_migration_still_serves_every_review_endpoint`
  also checks that serving the review endpoints leaves an unmigrated database's file unchanged).
  **Slice 3 changed the invariant**: the stored check is now also made and written by the server, in
  `POST .../check`, and the next bullets are the new rule.
- **The three writes change one review and nothing else** (history item 58, Part B, slice 3). `status`
  and `publish` change that row's `status`, `note` and `updated_at`; `check` changes its three live
  columns. The tests compare the row before and after column by column and compare every row of
  every other table (`everything_but_reviews`). Each request opens one writable connection and
  closes it (`app._writing`); every other route keeps `ro()`. A body can name nothing else: each
  model forbids unknown keys, so `{"status": "reviewing", "artifact_path": "C:\\"}` is a 422.
- **A write must pass `app.write_refusal` first, in the middleware, before any endpoint runs and
  before the body is read.** It is called for every request whose method is not GET or HEAD, on any
  path, so no endpoint can forget it. The host-name check comes before it (a 400). Its conditions, in
  the order they are tested, with the door each closes:

  | Condition | Refusal | What it closes |
  |---|---|---|
  | the host check is on (`ALLOWED_HOSTS` is not `None`, which a wildcard `--host` makes it) | 403 `this server was started on a wildcard host and accepts no writes` | without the name check a page on another site can reach the server under a name of its own (DNS rebinding) and be "same-origin" to itself |
  | the client's address is in `WRITE_CLIENTS` (`127.0.0.1`, `::1`); a request with no client address is refused | 403 `writes are accepted from this machine only` | another machine, whatever name it used. The address is the socket's: uvicorn is started with `proxy_headers=False`, because its default takes the address from `X-Forwarded-For` whenever `FORWARDED_ALLOW_IPS` trusts the peer |
  | `Sec-Fetch-Site` is **present** and, trimmed and lower-cased, exactly `same-origin` | 403 `writes are accepted from the dashboard's own page only` | a page on another site (`cross-site`), on another port of this machine (`same-site`), an address typed in (`none`), and a script or form that sends no such header. A GET tolerates the header's absence, for curl; a write does not. A page's script cannot set this header |
  | the content type, before any `;`, is exactly `application/json` | 415 `a write must be sent as application/json` | a form on another site: it cannot send that type without a preflight, and no preflight is ever answered (an OPTIONS request is refused here with a 403 and no CORS header) |
  | `Content-Length` is ASCII digits | 411 `a write must say how long its body is` | a body of unknown length |
  | and at most 16,384 (`MAX_WRITE_BYTES`, 16 KiB) | 413 `a write's body is at most 16384 bytes` | megabytes sent to be parsed; a status and a 2,000-character note fit many times over |

  After it, the middleware's older rule still applies to `/api` paths (any `Sec-Fetch-Site` but
  `same-origin` or `none` is a 403). Refused requests open no database, take no lock and make no
  request (`test_a_write_that_does_not_come_from_the_dashboards_own_page_is_refused` replaces all
  three with failures). The server sends no CORS header on any response.
- **What the write guard does not protect against** (each also in
  [known limitations](known-limitations.md#the-dashboards-three-writes-and-the-to-submit-page)):
  **any program running on this machine**, which can send the four headers (there is no secret; such
  a program could also write the database file itself; the project's own sandboxed programs have no
  network and cannot); a server started by another launcher than `oeisbot dashboard`, which does not
  get `proxy_headers=False`; and a person at the keyboard, which is the point. It also makes two
  things impossible that might be wanted: writing from another machine, and writing from a browser
  that sends no `Sec-Fetch-Site`.
- **A note is plain text** (`app._note`): stripped, stored as nothing when that leaves nothing, and a
  422 naming up to five code points when it holds a character of Unicode category Cc (other than
  line feed and tab), Cf, Cs, Co, Zl or Zp. `oeisbot review list` prints notes to a console, where
  an escape sequence clears the screen or renames the window and a right-to-left override makes a
  note read as something else; and a note that does not show must not satisfy "a rejection needs a
  note".
- **The page moves a review forward and never back** (`PAGE_MOVES`): to `reviewing` from `new`; to
  `submitted` or `rejected` from `new` or `reviewing`; `published` only through `publish`. The check
  is made inside the transaction that writes (`set_review_status(only_from=...)`), so two requests
  cannot both pass it. Reopening a review, a `rejected` one above all (which lifts the refusal of
  every later review for the sequence), is done at a console, and the 409 says so.
- **Nothing here submits, and only `check` makes a request.**
  `test_only_check_now_makes_a_request_and_the_server_has_no_way_to_send_anything_else` records the
  URLs asked (`https://oeis.org/search?q=id:A...&fmt=text`, then the b-file's), finds none for
  `status` and `publish`, and searches the source of `app.py` and `livecheck.py` for any other way
  to open a connection.
- **Only `/` is the page; every other path that no route claims is a 404** (history item 56). The tabs are
  addressed by the URL's fragment, which never reaches the server, so nothing else has a page behind it.
  `/api`, `/API/summary`, `/docs`, `/openapi.json` and `/index.html` used to come back as the page with a
  200, and `/redoc` as FastAPI's second set of API docs, now turned off. The route is registered whether or
  not the frontend is built, and tested.
- **The server answers only to its own names** (`app.ALLOWED_HOSTS`: `127.0.0.1`, `localhost`, `::1`, and
  whatever `--host` names; the `Host` header is compared without its port, in lower case, an IPv6 literal
  without its brackets, and a header that is not a host and an optional port is refused). A request under any
  other name is a **400**. This is what stops a page on another site from reading the API through the
  user's own browser by pointing a host name it controls at 127.0.0.1 (DNS rebinding); the API holds
  unsubmitted terms. **`--host 0.0.0.0` or `::` turns the check off**, with a printed warning, because a
  wildcard address is reachable under names nobody can list.
- **An API request made by another page is refused** with a **403**: any `Sec-Fetch-Site` other than
  `same-origin` (the dashboard's own page, the Vite dev server's proxied one included) or `none` (an address
  typed in). An `<img>` on any site, or on another port of this machine, could otherwise make the server build
  a pool or serialize the whole queue. curl and other clients that send no such header are unaffected, and
  the page itself (`/`) can be linked to from anywhere.
- **Every response carries `X-Content-Type-Options: nosniff`**, the 500 of an endpoint that raised included:
  the file route serves text that programs wrote.
- **Numbers are bounded**: `alpha` 0 to 6 on both endpoints that take it (`nan` and `inf` included in the
  refusal; the queue's used to return a 500 from about 598 up and to invert the weighting below 0), `limit`
  and `session_limit` not negative (a negative `LIMIT` is "no limit" to SQLite), a review id within SQLite's
  integers.

The server binds to `127.0.0.1` by default and has no authentication. Do not expose it on a network.

## The "To submit" card (item 58, Part B, slice 1)

Built 2026-11-25, reviewed; committed on 2026-12-01 as `7687773`, not pushed. **This is the server's half of the To submit page.** Part B
is the dashboard's "To submit" page: one card per result that waits to be submitted by
hand, with the lines to paste into oeis.org's own forms. It was built in four slices, all on
2026-11-25 and all in that one commit: the card's contents, assembled on request and read-only (slice 1, this
section); the stored live check, which the card reads (slice 2,
[its own subsection](#the-stored-live-check-on-the-card-slice-2)); the three narrow write
endpoints (slice 3, [below](#the-three-writes-slice-3)); and the page itself (slice 4,
[below](#the-to-submit-tab-slice-4)). **A server started before this code does not have the
endpoints** ([operations](operations.md#dashboard)). Nothing in this section sends anything to oeis.org:
`oeisbot/submission.py` has no function that makes a request, and
[invariant 1](development.md#invariants) is unchanged.

Everything below was read from `oeisbot/submission.py` and `oeisbot/dashboard/app.py` on 2026-11-25.

### How a card is made

`GET /api/reviews/{id}/submission` reads three rows through one read-only connection
(`app._submission_rows`: the review, the attempt it names, and the entry's row in `sequences`, which
may be missing), finds the artifact folder (`app._artifact_dir`, which gives nothing for a path that is
not a folder under `artifacts/`), reads the user's name (`submission.read_name`) and calls
`submission.build`. `build` is `assemble` without its second result; `assemble` returns the card and
the b-file terms it checked. Three rules hold throughout, each from a review finding of that day:

- **The folder is read once.** The b-file is parsed one time per request, and the download is made
  from those parsed terms and from nothing else. The card carries the size and the SHA-256 of each
  download, so that the page can ask for exactly the bytes it described (`expect`).
- **A term is never turned into a number.** Its text is checked to be one canonical decimal integer
  (no leading zero, no `-0`, no `+`) and is then carried as text, to the DATA line, to the card and to
  the download. `int()` and `str()` cost the square of the digit count and the server has one thread
  for this; a browser's numbers stop at 2^53 anyway. Sizes are capped for the same reason: a b-file of
  more than 4 MiB is not read (`MAX_BFILE_BYTES`), a term of more than 10,000 digits blocks the card
  (`MAX_VALUE_DIGITS`), an index has at most 12 digits (`MAX_INDEX_DIGITS`), a program file of more
  than 256 KiB is not shown (`MAX_PROGRAM_BYTES`), and the card lists at most 500 new terms
  (`MAX_NEW_TERMS_SHOWN`; `new_terms_total` says how many there are, and the download is always whole).
- **Text that came from an entry, a model or a hand-edited row is made visible before it goes into a
  sentence** (`submission.visible`): control and format characters (Unicode categories `Cc`, `Cf`,
  `Zl`, `Zp`, which include the bidirectional overrides and the zero-width marks) are written out as
  `\uXXXX`, and the text is cut at a length given per use, with `...` after it. A right-to-left
  override in an entry's comment cannot reorder a warning.

### What the card says about a result: flags and blocks

**`flags`** is a list of `{"kind", "text"}` objects (a `below_bound` flag with a readable record also
has `quote`). A flag is what should make a person hesitate. **A flag never disables anything**:
deciding is the person's job. The kinds, in the order `submission._flags` adds them:

| `kind` | When |
|---|---|
| `record_unreadable` | the attempt's `extra` is not a JSON object, or its `rewrites` is not a list of strings: the run's own warnings may be missing from the card |
| `below_bound` | `extra.below_published_bound` is set. With a record of the expected shape (whole-number `indices`, a text `quote`) the text names the bound and the first 20 indices, and the entry's own words are in `quote`, cut at 400 characters, never inside the sentence. A record of any other shape is still flagged, with a text that points to the artifact's README |
| `weak_verification` | `extra.weak_verification` is set |
| `rewritten` | one flag for each of the first 10 entries of `extra.rewrites` |
| `model_program` | the attempt's strategy starts with `python:model` |
| `ended_in_error` | (history item 59, 2026-12-01) the attempt's `failure_mode` is `ended_in_error`, or its `detail` ends with the fixed words `; the program had already stopped on an error of its own` (`submission.ALREADY_FAILED_NOTE`, the same text as `verify.ALREADY_FAILED_NOTE`: a run we stopped after the program had failed by itself). The text says a resource limit, such as a stack overflow, leaves the terms before it as they were and any other error is a reason to doubt the last of them, and points to why it stopped and to `stderr_tail` in the artifact's `run.json`. The error's own words are in `stopped.detail`, beside it. **A row stored before item 59 as `finished` is not flagged**: review #9's attempt #886 ended on a stack overflow and its card has no flag |
| `real_arithmetic` | (item 59) the program file is a gp program in which `pari.real_arithmetic` finds real-number arithmetic and `pari.rounds_a_real` finds nothing that makes an integer (that case is the block below). The text lists the markers, names in backticks and the phrases `a decimal literal`, `a fractional exponent`, `a precision setting` as words, and says that gp works at a fixed precision (38 digits unless the program sets more) and that reproducing the known terms does not show a comparison, a test or a loop bound taken from a real came out right for the new ones. Only the program file is read for this flag, not the executed file, and never a Python program |
| `conjectural` | the program's own text calls it conjectural (`submission.disclaimer`). A GP program is read by the pipeline's own rule, `pari.conjectural`: the word in a comment or a string, never in live code. A Python program is searched whole for the same words. Checked in the program file and, separately, in the executed file |
| `odd_characters` | the program file or the executed file holds a control character other than tab and the line endings, or a Unicode format character; up to five are named (`U+202E RIGHT-TO-LEFT OVERRIDE`) |
| `not_ascii` | the program file or the executed file is not plain ASCII |
| `entry_unknown` | the entry has no row in `sequences`, so its name, its offset and its keywords could not be checked |
| `not_more` | the entry's keywords in the local mirror no longer include `more` |
| `entry_has_bfile` | the attempt's `known_source` is `bfile`, or `sequences.bfile_status` is `present`: uploading replaces the entry's b-file, its existing link line is to be edited and not joined by a second, and the suggested DATA may hold terms that so far were only in that b-file |
| `long_terms` | a term of the b-file has more than 1,000 digits (`MAX_TERM_DIGITS`), the length https://oeis.org/SubmitB.html asks b-files to avoid |

**`blocked`** is a list of sentences. A block is what makes the card's own text unsafe to paste: the
folder and the database rows disagree, the b-file is not a b-file, or the local mirror already holds
terms where the new ones start. None is a judgment about the mathematics. **While there is one, the
card holds no line and no download**: `data_line`, `e_line`, `h_line` and `bfile.downloads` are null,
`new_terms` is empty, and the b-file endpoint answers 409. (The page's Copy buttons, downloads
and links to oeis.org stay disabled then, whatever is ticked: `submit.gate` reads `card.blocked`.) The blocks:

- **The review row.** `a_number` is not `A` followed by 6 or 7 ASCII digits (then no URL is built and
  no file is looked for); `first_new_index`, `last_new_index` or `attempt_id` is not a whole number;
  the status is not `new` or `reviewing`.
- **The run.** Its `outcome` is not `extended` (a review whose attempt row is gone reads `None`);
  `extra.review_refused` is set; its `a_number` is not the review's.
- **The folder.** It was not found; its name is not `attempt-<attempt_id>`; the review's
  `artifact_path` and the attempt's differ (compared with either slash, without a trailing slash and
  without regard to case); it holds `.incomplete`, the mark of an interrupted write; or it could not
  be looked at.
- **The b-file**, read strictly because it is the project's own output (`submission.read_bfile`): not
  in the folder; larger than the cap; unreadable; not plain ASCII (a byte-order mark included); a
  carriage return that is not part of a line ending; CRLF and LF mixed; a line that is not `n value`
  with one space; a number not in canonical form (`011`, `-0`, an index of more than 12 digits); a
  term of more than 10,000 digits; an index given twice; an index skipped; lines out of index order;
  no terms. After five problems the list ends with `... has more problems than are listed here`.
- **The b-file against the rows**, checked when the file read clean: the review's last new index is
  not the file's last; the new terms do not follow at least one known term from the file's first
  index; the attempt's `new_terms` is not the number of indices the review covers; the attempt's
  `known_terms` is not the number of lines before the first new one; the entry's `offset` is not the
  file's first index.
- **A stale result.** The local mirror already has a term at or past the first new index. The
  mirror's last index is the larger of `offset + data_terms - 1` and `bfile_last_index`, each used only
  when it is a whole number. This was a flag in the first build and a reviewer made it a block: the
  DATA line would overwrite terms someone else has published since the run. It sees only what the last
  sync saw. Since slice 2 the stored live check is a second guard, which sees oeis.org itself as of
  its last answer ([below](#the-stored-live-check-on-the-card-slice-2)); on a database that is not
  migrated, as the real one is on 2026-11-25, this block is still the only one.
- **The stored live check** (slice 2): the result was seen `live`, `partly_live` or `disagrees`; or,
  where the database can hold a check, the result has never been checked or its `still_new` answer is
  more than a day old. The sentences and the exact rule are
  [below](#the-stored-live-check-on-the-card-slice-2).
- **The program.** The strategy's family (the part before the colon) is neither `pari` nor `python`,
  so nothing says which file to read; or the file it names (`program.gp`, `program.py`) is not in the
  folder, is larger than the cap or cannot be read. **The program shown is chosen by the run's
  strategy, never by which file happens to be in the folder.**
- **A program that rounds a real** (history item 59, 2026-12-01). For a gp program, the program file
  and then the executed file are given to `pari.rounds_a_real`, the pipeline's own rule
  ([strategies](strategies.md#programs-that-make-integers-from-real-number-arithmetic)); the first of
  the two that both computes with reals and makes an integer blocks the card with one sentence:
  `<file> makes integers in a program that computes with real numbers (it uses <how>, and computes
  with <what>): gp computes with reals at a fixed precision, and reproducing the known terms does not
  show that a new term was rounded the right way. Recompute the new terms exactly, or at a much higher
  precision, before anything is submitted`. Every word of `<how>` and `<what>` is from the rule's fixed
  lists, never from the program's text. **This is a block and not a flag on a reviewer's evidence, and
  it is the one block that is about the arithmetic**: review #7's program (A331877, attempt #741) is
  `round(C*intnum(...))` at gp's default precision, reproduced all 15 known terms, and carried a wrong
  a(37) into what this card would have offered as its DATA line and both downloads. The pipeline
  refuses such a program before it runs now; this block covers a result made before that. **It has
  no exit on the page**: nothing ticked or pressed lifts it. The person's choices are to reject the
  review, or to submit by hand from values recomputed independently of the artifact
  ([operations](operations.md#a-card-blocked-because-its-program-rounds-a-real)). **Do not weaken the
  rule to unblock a card.** A Python program is not read. Where the executed file rounds and the
  program file only computes with reals (possible only in a hand-made folder), the block and the
  `real_arithmetic` flag both appear.

### The card's fields

| Field | Contents |
|---|---|
| `id`, `a_number`, `status`, `note`, `name` | the review's, and the entry's name (null when the entry is not in the table). An `a_number` that is not one is given through `visible` |
| `attempt_id`, `first_new_index`, `last_new_index` | the review's, or null where the stored value is not a whole number |
| `flags`, `blocked` | above |
| `live`, `live_available`, `live_fresh` | the stored live check (slice 2, [below](#the-stored-live-check-on-the-card-slice-2)) |
| `stopped` | `mode` and `detail`: the attempt's `failure_mode` and `detail`, why the run ended where it did |
| `program` | `file`, `language` (`gp` or `python`), `text` (verbatim, undecodable bytes replaced), `origin` (`attempts.program_origin`), `strategy`; null when a block names the program |
| `oeis_name`, `name_is_placeholder`, `name_problem` | the user's name (below) |
| `urls` | `entry` (`https://oeis.org/A...`), `edit` (`https://oeis.org/edit?seq=A...`), `bfile_help` (`https://oeis.org/SubmitB.html`); null without an A-number |
| `offset`, `known_count` | the b-file's first index, and how many terms precede the first new one |
| `new_terms`, `new_terms_total` | `[index, "value"]` pairs, the value as text, at most 500 of them; and how many new terms there are |
| `data_line` | the suggested DATA field (next section) |
| `e_line` | the extensions line, `a(25)-a(42) from _Name_, Sep 08 2026` (one term is `a(25) from ...`; the day always two digits and the month in English whatever the machine's locale). **It names only the terms DATA gains**; when DATA gains none there is no line (null) |
| `h_line` | the link line for the b-file, `_Name_, <a href="/A385331/b385331.txt">Table of n, a(n) for n = 1..42</a>` |
| `bfile` | `name` (`b<number>.txt`); the artifact copy as found: `artifact_eol` (`crlf`, `lf`, `mixed` or null), `artifact_ends_with_blank_line`, `artifact_bytes`; `first_index`, `last_index`, `terms` (how many); `same_terms_as_data` (true when DATA holds every term); `downloads`: for `crlf` and for `lf`, `bytes` and `sha256` of exactly what the download endpoint returns |

The `e_line` carries the server's local date at the moment of the request (`datetime.now().date()`).

### The DATA line

`submission.data_line` joins the b-file's terms from its first index with `", "`. The OEIS style
sheet's "about three screen lines, maybe 260 characters" is a guide (`DATA_GUIDE_CHARS`, 260) and its
upper limit is 500 (`DATA_LIMIT_CHARS`; both as read for `data/review1/SUBMISSION.md` on 2026-09-28).
`state` says which of four things `text` is:

| `state` | `text` |
|---|---|
| `fits` | every term, known and new, within 260 characters |
| `cut` | the longest run from the first term that stays within 260 characters, and it reaches at least one new term |
| `over_guide` | no new term fits within 260 characters (the published terms alone come to it, or the first new term crosses it), so the run is taken up to 500 characters instead and labelled; the person decides how much of it DATA should gain |
| `none` | not one new term fits within 500 characters either. `text` is null: DATA is not to be changed, and the new terms go in the b-file only |

DATA is never suggested shorter than what is published: every state but `none` holds all the known
terms. The object also has `chars`, `included` and `total` (terms), `new_included` and `new_total`,
`published_chars` (the length of the known terms alone), `guide_chars` and `limit_chars`. The first
build said "do not change DATA" whenever a new term crossed 260 characters, which is wrong for an
entry with large terms; a reviewer's finding gave it the four states.

### The b-file download

`GET /api/reviews/{id}/bfile` returns `submission.download`: `n a(n)` lines in index order, each ended
with the line ending asked for, then one blank line, which https://oeis.org/SubmitB.html requires
because the last data line may otherwise be ignored. It is made from the terms the card's own checks
passed, so its content does not depend on the artifact copy's line endings or on whether that copy
ends with a blank line (an artifact written before 2026-09-28 does not). **Both line endings are
offered because the question is open**: review #1's prepared copy is CRLF, every published b-file
cached here is LF, and SubmitB.html states no rule
([known limitations](known-limitations.md#the-to-submit-card)).

The card and the download are two requests, and the folder can change between them. A request that
passes `expect`, the hash the card gave, gets a 409 (`the b-file in the artifact folder is not the one
this page described; reload the page`) when the bytes are no longer those. Without `expect` the
download is whatever the folder now gives, if nothing blocks it.

### The name on the lines

The `%E` and `%H` lines carry the submitter's name between underscores. It is **the first line of
`data/oeis_name.txt`**, read on every request, so setting it needs no restart
([operations](operations.md#the-name-on-the-to-submit-card)). `submission.read_name` reads at most the
first 4,096 bytes, as UTF-8 (a byte-order mark is dropped) or as UTF-16 when the file starts with that
byte-order mark, strips the line and normalises it to NFC. A name is letters and digits with spaces
and `. , ' ’ - ( )` between them, starting with a letter or digit, at most 80 characters: never an
underscore, an angle bracket or a line break, because the line is markup to OEIS.

- **No file**: `oeis_name` is null, `name_is_placeholder` is true, `name_problem` is null, and the
  lines carry `Your Name`. That is the state on this machine on 2026-11-25 (`ls data/oeis_name.txt`:
  no such file); the user has no OEIS account name yet.
- **A file with a usable name**: the lines carry it and `name_is_placeholder` is false.
- **A file with nothing usable**: the lines carry the placeholder and `name_problem` says why (`... is
  empty`, `... is not text in UTF-8`, `... holds more than 80 characters on its first line`, `... holds
  something other than a name: ...`), so that a card that went back to the placeholder does not look
  as if the file had not been read.

### On the real data

Read-only, by the session that built the slice, on 2026-11-25 (the documentation pass did not repeat
it: it re-read the files named here). Review #1's card has no block and no flag; its DATA line is the
191-character line of `data/review1/SUBMISSION.md` (the same text is the constant `DATA` in
`tests/test_submission.py`, asserted there at 191 characters), and its `crlf` download is byte for byte
`data/review1/b385331-submit.txt`, 312 bytes (`ls -l`: 312, and 310 for the artifact copy, which lacks
the blank line). Reviews #2 and #3 are blocked, `this review is `rejected`, not waiting to be
submitted`, and both carry the `conjectural` flag, from `program.gp` and again from the executed file
(the first line of each `program.gp` has "conjectured to be exact for all n" in its comment).

**On 2026-12-01 there are nine reviews** (`oeisbot review list`: #1 and #4 to #9 `new`, #2 and #3
`rejected`), and under history item 59's rules **one card is blocked for rounding a real: review #7,
A331877**. The other eight get neither the block nor the `real_arithmetic` flag. That is the item's
second reviewer's result, from running the two functions over each folder's `program.gp` and
`executed.gp` (`data/item59/review.md`); it was not repeated for this page, which may not run the
code, but `data/item59/measure.txt` (read for this page) lists A331877 among the refused entries
(`` `round`, and computes with a decimal literal, `intnum` and `log` ``) and none of A385331, A303261,
A133380, A054133, A214033 or A379152 in either of its lists. No card has the `ended_in_error` flag:
the two runs that ended on an error, #741 and #886, are stored as `finished` and their details do not
end with the fixed words (read-only query, 2026-12-01). **No card was requested from the real server
for this page, and none has been seen in a browser with the new block or flags.**

### The stored live check on the card (slice 2)

Built 2026-11-25, reviewed; commit `7687773` since 2026-12-01, not pushed. The card says whether the result's new terms were on
oeis.org the last time anyone asked, from the answer stored on the review's row. **Reading the card
makes no request and writes nothing**: the answer is made by `oeisbot/livecheck.py` when the daemon
runs its nightly pass, when the user runs `oeisbot review check ID`
([pipeline](pipeline.md#the-stored-live-check-oeisbotlivecheck)), or, since slice 3, when someone
presses the page's **Check now**, which is the server's `POST /api/reviews/{id}/check`
([below](#the-three-writes-slice-3)). `oeisbot/submission.py` still
imports nothing that can make a request. Everything in this subsection was read from
`submission.live_summary`, `submission.assemble` and `app.py` on 2026-11-25.

**On this machine's real database, today, all of it is dormant**: the `reviews` table is unmigrated,
so every card has `live: null`, `live_available: false`, `live_fresh: false`, and no block from this
subsection can appear. That changes on the day the user runs the migration
([operations](operations.md#migrating-the-reviews-table-once)), and **from that moment the card of
an open review is blocked until its first check has been stored** (the second rule below): press
Check now on the card, run `oeisbot review check ID`, or wait for the night's pass.

Three fields:

| Field | Contents |
|---|---|
| `live` | null when the review has never been checked, when the stored state is not one of the four, or when the database has no place to keep an answer. Otherwise `{"state", "last_index", "checked_at", "stale"}`: the state (`still_new`, `partly_live`, `live`, `disagrees`); the stored last live index (null unless it is a whole number); the stored time as text; and `stale`, true when the answer is more than one day old (`LIVE_CHECK_STALE`) **or dated more than 5 minutes in the future** (`LIVE_CHECK_CLOCK_SLACK`: a clock was wrong, and the answer is not trusted), false otherwise, and null when the time cannot be read or the caller gave no clock. Exactly one day old is not yet stale. A stored time without a zone is read as UTC |
| `live_available` | whether this database can hold a live check at all: true when the review row has a `live_state` column, false on a `reviews` table from before the migration |
| `live_fresh` | true only when the state is `still_new` and `stale` is false. It is the one condition under which the page may say "not yet published", **decided on the server so that the rule is not a line of the page's own code** |

The blocks it adds (`assemble`). Like every block, each empties the card of its lines and downloads,
and the b-file endpoint answers 409 with the same sentence, because `download` goes through the same
`assemble` with the same clock:

| When | The sentence |
|---|---|
| the state is `disagrees` | `the last check against oeis.org found a live term that differs from this result, or a changed offset: check again (an entry can be corrected), and find out which is wrong before anything is submitted` |
| the state is `live` | `the last check against oeis.org found every new term of this result already published: there is nothing left to submit, and the review can be closed` |
| the state is `partly_live` | `the last check against oeis.org found some of this result's new terms already published (up to a(N)): the lines here were written for all of them and would claim terms that are not new` (without the parenthesis when no last index is stored) |
| `live_available` is true, the review is `new` or `reviewing`, a clock was given, and the review has never been checked | `this result has not been checked against oeis.org yet: check now, so that what is submitted is known to be unpublished` |
| the same, and the stored answer is `still_new` but not fresh (stale, or its time cannot be read) | `this result has not been checked against oeis.org within the last day: check now, so that what is submitted is known to be unpublished` |

Three things follow from the code and are easy to miss:

- **The first three rows do not look at the answer's age.** A `live`, `partly_live` or `disagrees`
  answer blocks however old it is, until a newer check replaces it.
- **The last two rows need a clock.** Both endpoints pass one (`datetime.now(timezone.utc)`), so
  through the API the rule always applies. `submission.build` or `download` called without `now`
  judges nothing about age: `stale` is null, `live_fresh` is false, and neither of the two blocks is
  added.
- **On an unmigrated database the last two rows cannot fire** (`live_available` is false), and the
  card is not blocked for want of a check. The mirror's own stale-result block (above) is then the
  only guard, as it was in slice 1. A reviewer asked for the rule to hold the card back wherever a
  check can be stored; it deliberately does not hold it back where none can.

With the nightly pass at the start of each window, a `still_new` answer stored at about 22:00 stays
fresh until about 22:00 the next day. A night whose check of that review failed (oeis.org could not be
read) leaves the older answer, which then goes stale, and the card is blocked until a check succeeds.

What the answer cannot see, and what `live` does not mean, are in
[known limitations](known-limitations.md#the-stored-live-check).

### Tests

`tests/test_submission.py` (88 functions, 215 collected since history item 59 added seven on 2026-12-01: the block for a program that rounds a real, from the program file and from the executed file alone; the `real_arithmetic` flag blocking nothing; a Python program not read; review #1's own program exact; the `ended_in_error` flag, for the stop and for the fixed words on a stop of ours; 81 and 208 until then) for the module and the two sections of
`tests/test_dashboard.py` headed "the "To submit" card" and "slice 2: the stored live check" for the endpoints (slice 1: 10 functions, 28 collected; slice 2: 2
functions, 2 collected); what each covers is in
[development](development.md#tests). Until slice 2 `test_submission.py` had 72 functions and 190
collected: the 9 functions and 18 cases more are its last section, "the stored live check on the
card". Counts from `python -m pytest --collect-only -q -p no:cacheprovider` and from `def test_` at
the start of a line, 2026-11-25. **A new block or flag needs a test in `tests/test_submission.py`.**
Two tests there pin that the module cannot make a request: one lists its imports exactly (the standard
library's `hashlib`, `json`, `re`, `unicodedata`, `dataclasses`, `datetime`, `pathlib`, `typing`, and
from this package `config` and `strategies.pari` only), and one imports it in a fresh interpreter and
finds no `socket`, `ssl`, `http`, `urllib.request`, `oeisbot.ingest.bfile`, `oeisbot.ingest.oeisdata`
or `oeisbot.attempt` loaded.

The three writes are tested in the two slice 3 sections of `tests/test_dashboard.py` (37 functions,
111 collected; the file is 73 and 202) and the last two sections of `tests/test_reviews_partB.py`;
the page's decisions in `dashboard/test/submit.test.ts` (29 `test(` calls). Counts taken the same
way on 2026-11-25 after slices 3 and 4.

## The three writes (slice 3)

Built 2026-11-25, reviewed by two adversarial reviewers, mutation-checked on a copy; commit `7687773` since 2026-12-01, not pushed.
Everything here was read from `oeisbot/dashboard/app.py` (from the comment "the three writes" to
`review_publish`) and `oeisbot/db.py` that day. The guard every one of them passes first is under
[safety properties](#safety-properties); the record of the slice is `data/item58/partB-slice3.md`.

**What the three share.** Each opens one writable connection for the request and closes it
(`app._writing`). The database must already exist as a file of more than 0 bytes, or the answer is a
503 `no database at ...`: a writable `db.connect` creates a missing database and fills an empty file
with a schema, and a dashboard that did so would then report an empty project. Connecting is inside
the same `try`, because a writable `db.connect` itself writes (it runs the schema script), so a
database that another writer holds is a 503 `the database is busy (...); try again` on every write,
and a file that is not a database a 503 `the database could not be used (...)`, with the file left
as it was. `db.NotMigrated` raised anywhere inside is a 409 with its own sentence, which names the
migration script. Every answer, refusals included, carries `Cache-Control: no-store`.

**`POST /api/reviews/{id}/status`** marks a review `reviewing`, `submitted` or `rejected`.

- The note is cleaned first (`_note`: stripped; plain text or a 422). **A rejection needs a note**: a
  422 `a rejection needs a note saying why`, decided before the database is opened. A rejection
  refuses every later review for the sequence, and the note is what tells the next reader why.
- The move is `db.set_review_status(conn, id, status, note, only_from=PAGE_MOVES[status],
  append_note=True)`, one `BEGIN IMMEDIATE` transaction that reads the row, checks the status it is
  at, and writes.
- **The note appends.** A note given with a mark is added on a new line under the note the review
  has; no note leaves the old one. (The page's first note says how the independent check was done,
  and the next mark must not erase it. `oeisbot review set ... --note` still replaces, as it always
  has.)
- Refusals: no such review, 404; a review not at a status the move may start from, 409 with
  ``review #N is `<status>`; it is moved to `<move>` only from `new` or `reviewing`; at a console,
  `oeisbot review set N STATUS [--note ...]` moves a review anywhere``; a second `submitted` review
  of one sequence, 409 `A... already has a submitted review (#M); not marking twice`. `reviewing`
  for a review that is already `reviewing` is such a 409.
- **It takes no writers' lock**: it makes no request and runs no program, as `oeisbot review set`
  does not, so it works while the daemon runs (tested with the lock held).
- **It needs no migration**: the three statuses are ones the old table allows, and the test that
  rebuilds the old table marks a review `reviewing` and then `submitted` on it.
- **It has no condition about the card.** The server does not ask whether anything blocks the card
  or what the live check says before marking a review `submitted`: the mark records what a person
  did on oeis.org. The page's rule (the two boxes) is the page's.

**`POST /api/reviews/{id}/check`** is the page's "Check now": the live check
([pipeline](pipeline.md#the-stored-live-check-oeisbotlivecheck)), stored on the review.

- What needs no request is settled before the lock is touched, in this order: an unmigrated database
  (409, the migration sentence; **not** "the daemon is running", because on such a database the
  daemon checks nothing), no such review (404), and a review that is `rejected` or `published` (409
  ``review #N is `<status>`; only a new, reviewing or submitted review is checked``: nobody is
  waiting for its answer, and oeis.org is not asked on its account).
- Then `lock.writer("review check")`, **without waiting**. While the daemon or another locked
  command holds the lock the answer is a 409 whose `detail` is the sentence a console would print
  and which also carries `"reason": "lock_held"` and `"holder"`, the holding command's name
  (`daemon`, `sync`, ...) or null, so that the page can say what it means for the person without
  matching a sentence. No request is made. A lock file that cannot be opened is a 503 that names it.
- Under the lock, `livecheck.check_review` makes the two GETs through the rate-limited
  `bfile.http_get` and stores the answer through `db.set_review_live`: the three live columns and
  nothing else (`updated_at` does not move, and no status moves). An answer that could not be read
  is a 502 with `livecheck.Unreadable`'s sentence, **and stores nothing**, so the answer the review
  had stays.
- The body must be `{}`; anything else is a 422.

**`POST /api/reviews/{id}/publish`** is the page's "Close as published": `db.publish_review(conn,
id, behind=livecheck.mirror_behind, note=...)`, the same checked close as `oeisbot review set ID
published` without `--force`. It is refused with a 409 and `publish_review`'s own sentence unless
the review is `new`, `reviewing` or `submitted`; its stored check says `live`; **that answer is at
most a day old** (`db.LIVE_ANSWER_KEEPS`, added in this slice: a check that fails stores nothing and
so leaves an old answer standing; an answer with no readable time, or dated more than 5 minutes
ahead, is refused too); and an attempt started now would read the new terms as known
(`livecheck.mirror_behind`, usually "after the next sync"). On success the note becomes the old note,
then `published (was <status>)`, then the note given, each on its own line, in the one transaction.
It takes no writers' lock. Nothing closes a review but this request and the console command: not the
daemon, not the check.

**What ran against what.** Every test uses a fake `http_get`. By the building session's account the
first real requests the endpoint made were in the browser pass below, against a scratch copy; the
real database has had none of the three.

## The "To submit" tab (slice 4)

Built 2026-11-25, reviewed by one adversarial reviewer; commit `7687773` since 2026-12-01, not pushed. Two files: `dashboard/src/submit.ts`,
the page's decisions, with no imports so that node can test them, and `dashboard/src/submitview.tsx`,
which draws. Everything here was read from those two files that day; the record of the slice is
`data/item58/partB-slice4.md`, and the steps for a person are in
[operations](operations.md#submitting-a-result-through-the-to-submit-page).

**What binds the page** (the header comment of `submitview.tsx`, checked against the code below it):

- The page submits nothing and sends nothing to oeis.org. "Open" is two ordinary links.
- Every string that can be copied, and every link, is the server's. The page builds no line and no
  URL from the program's text, a flag, a note or a name; those are shown as text nodes.
- The two boxes are never ticked by the page and are stored nowhere.
- The three writes go to the three POST routes and nowhere else. A review is closed only by a
  person's press, and rejected only by two.
- What is enabled is decided in `submit.ts` from `card.blocked`, never from what the page chooses to
  show (`shownBlocks` is for display only).

**The groups** (`groupReviews`, from `/api/reviews`):

| Group | Which reviews | Where |
|---|---|---|
| to submit | `new` or `reviewing`, and the stored check has not seen their terms (`live_state` is not `live` or `partly_live`). A review whose state is `disagrees` comes first, then by id | the cards under "To submit" |
| no longer new | `new` or `reviewing` whose stored state is `live` or `partly_live` | not among the cards: counted in one line under them, `N result(s) ... no longer new: oeis.org was seen to hold some or all of its/their terms`, which opens to show their cards |
| submitted | `submitted`, a `disagrees` one first | a second box, "Submitted, not yet closed", drawn only when there is one |

`rejected` and `published` reviews are the Review inbox's, and a status the page does not know is in
no group. When nothing is waiting the page says `Nothing is waiting to be submitted.`, or `Nothing
else is waiting to be submitted; see below.` when the no-longer-new line has something. When
`/api/reviews` says `migrated: false` a notice says that no check can be stored and no review closed
as published from here, and names the script.

**A card**, in the order it is drawn (`SubmitCard`; each card asks
`/api/reviews/{id}/submission` and asks again every 15 s and after each of its own writes):

1. The status, the A-number, the name and `review #N`. The A-number is a link only when the
   server's `urls.entry` passes `oeisHref`; otherwise it is plain text.
2. `N new terms, a(F)..a(L), from <program origin or strategy>, attempt #K`, and why the run
   stopped. The count comes from the review's two indices (`newTermCount`), because a blocked card's
   list of terms is empty.
3. The review's note, with its line breaks kept.
4. If the card's last refresh failed: a `Blocked:` line saying it is the last answer that arrived
   and nothing is offered from it.
5. **The blocks**, each beginning `Blocked:` (`shownBlocks`: all of `card.blocked` for an open
   review; for a `submitted` one, all but its own status sentence and the "every new term already
   published" sentence, which there is the news it was waiting for).
6. **The flags**, each with the entry's quoted words when there are any. A flag disables nothing.
7. **The line about oeis.org** (`liveLine`), with **Check now** and, when offered, **Close as
   published**. It says one of: this server is older than the page; this database cannot store a
   check yet, open the entry yourself; not checked yet; a live term differs or the offset changed
   (prefixed `Disagrees:`, and the card gets a rule in the critical colour down its side); all of the terms are on
   oeis.org already; some are, up to a(N); `Not on oeis.org as of the last check (checked ...). A
   draft waiting in someone else's queue would not show.`; or that it was not there when last
   checked but that was too long ago, check again. **"Not on oeis.org" is said only for a fresh
   `still_new`** (`live_fresh`, decided on the server), and always with the time of the check.
8. A refused write, in red, and a short status text (`Checked against oeis.org.`).
9. **The program**, as text, open on an open review, under `<file> (<strategy>, <origin>): read it
   until you can say why it computes this sequence`. **There is no Copy button for the program.**
10. The new terms, closed, when the card has them.
11. For an open review: the two boxes and the method; the list of reasons why something is still
    locked; DATA, Extensions and the link line, each with a Copy button and each shown whether or
    not it may be copied; the two downloads; the two links to oeis.org.
12. The row of marks: a Note field, **Mark submitted**, and apart from it **Reject…**. For a
    `submitted` review the row holds only the note for closing, and only when a close is offered.

**The two boxes.** "I have read and understand the program" and "An independent check of the new
terms was done, by this method:" with a text field (at most 300 characters). They start unticked on
every page load, live in the card's own React state, and are stored nowhere: not in the database,
not in the browser's storage. Nothing in the code ticks one. They count as ticked only when both are
ticked **and the method holds at least one letter or digit** (`ticked`, `hasWords`: spaces or a
character that does not show are not a method). **They are cleared when the card's `fingerprint`
changes**: the review's id and A-number, the program's text, the DATA, extensions and link lines,
and the two downloads' hashes. So ticks made for one program and one set of lines do not outlive
them (the folder edited, the name file changed, the server restarted on another database); the page
then says `What this card offers changed, so the two boxes were cleared: read it again.`

**What `gate` enables, and when.** `gate(card, ticks, stale)` gives two answers and a list of
reasons:

- `lines` (DATA's Copy button, the two downloads, the two links to oeis.org): the card refreshed,
  `card.blocked` is empty, and both boxes are ticked with a method. All three, always.
- `signed` (the Copy buttons of the extensions line and the link line): `lines`, and the name is
  not the placeholder. A line that says `Your Name` is never offered for copying.
- `reasons`, in the order a person deals with them: the card could not be refreshed; `One thing
  blocks this result (listed above)` or `N things block ...`; tick that you have read the program;
  tick that an independent check was done, or say how it was done; and, once everything else holds,
  the name file's problem or `No OEIS name is set (data/oeis_name.txt), so the two signed lines are
  not offered`. The first reason is shown beside each locked Copy button.

**The Copy buttons** copy the card's `data_line.text`, `e_line` and `h_line` exactly as the server
sent them (`navigator.clipboard.writeText`), and say `Copied` for 2.5 seconds, or that the text must
be selected by hand when the browser offers no clipboard. A locked line is still shown, with a
dashed border and not selectable. When there is no extensions line because DATA gains no new term,
the page says so (`noLineReason`). Under DATA is the sentence for its state (`dataCaption`: all
terms; cut at the guide; over the guide; not to be changed). Under the link line is `bfileCaption`:
for an entry that already has a b-file, upload in its place and edit the existing link line, **and
never that uploading is optional**; otherwise that nobody sees an uploaded b-file without a link
line, and, when the b-file holds the same terms as DATA, that uploading is optional and the link
line is then not to be pasted.

**The two downloads** are links to the server's own route, `/api/reviews/{id}/bfile?eol=crlf|lf&expect=<sha256>`
(`bfileHref`: built only for a whole positive id and a 64-digit lower-case hash the card gave, else
there is no link), with the size in bytes on the chip. `expect` makes the server refuse with a 409
if the folder no longer gives those bytes. Locked, each is a dashed chip that is not a link.

**The two links to oeis.org**, "Open the entry's edit page" and "Open the b-file page", are the
card's `urls.edit` and `urls.bfile_help`, each used only if it passes `oeisHref` (it must be
`https://oeis.org/` followed by letters, digits and `? = / .` only), opened in a new tab with
`rel="noopener noreferrer"`. They are two links, not one button that opens two windows. Under them:
`These open oeis.org in new tabs. This page sends nothing there: paste the lines and press OEIS's
own Submit.`

**Check now** posts `{}` to `.../check`. It is disabled when the database cannot store a check
(`live_available` false, with `Check now needs the migration (docs/operations.md).` beside it), while
any write of this card is in flight, and on a card that could not be refreshed. It is offered on
submitted cards too. A held lock is worded for the person (`submit.failure`, from `reason` and
`holder`): the daemon will check tonight, or another named command is running.

**Mark submitted** posts `{"status": "submitted", "note": ...}`. `canMark`: the review is `new` or
`reviewing`, both boxes are ticked with a method, and the card refreshed. **It is not held back by
`blocked`** (the plan's rule, kept after review): it records what the person did on oeis.org, and a
card blocked because its check went stale since must not stop that being written down. The note is
`independent check: <method>` and then, on a second line, the Note field's text (`submittedNote`);
the two fields' limits, 300 and 1,500 characters, keep it under the server's 2,000.

**Reject** posts `{"status": "rejected", "note": ...}`. It needs text in the Note field and is
pressed twice: `Reject…` shows `Really reject: this is not a result` (its border in the page's critical colour) and `Keep
it`; a tick, a change of the note, Mark submitted or a changed card takes the first press back. It
stands at the far end of the row from Mark submitted. While the Note field is empty the page says
`Rejecting needs a note that says why; it can only be undone at a console.`

**Close as published** is drawn when `closable` (the stored state is `live` and the review is
`new`, `reviewing` or `submitted`) and the card refreshed. It posts the Note field, if any, to
`.../publish`; the server decides again (the answer's age, the mirror).

**The tick that posts `reviewing`.** When both boxes become ticked for the first time on a review
that is `new`, the page posts `{"status": "reviewing"}` once, quietly: it is skipped while another
write of the card is in flight or the card is stale, and a refusal of it is not shown (the review
moved on meanwhile; the refresh shows where it stands). It is never posted for a review that is not
`new`.

**Writes in flight** are a list, not one flag, so a tick's own POST ending during a slow check does
not re-enable the buttons: every button of the card is disabled while the list is not empty.

**A card that cannot be refreshed enables nothing.** When the newest request for the card failed,
the page keeps showing the last answer, says so in a `Blocked:` line, and `gate`, `canMark`, Check
now, Reject and Close are all off until an answer arrives.

**The error boundary.** Each card is drawn inside `CardBoundary`: a card whose data has a shape the
page does not expect is replaced by `Review #N could not be drawn from what the server sent. Nothing
is offered for it here.`, and the rest of the dashboard stays.

**Styling that carries meaning** (`styles.css`, its last block): a block and a disagreement are
marked by a word (`Blocked:`, `Disagrees:`) and a rule, never by colour alone; a locked chip is
marked by a dashed border and is not dimmed (an older rule dimmed `aria-disabled` chips to about
2.4:1 by slice 4's reviewer's measurement).

### Seen in a browser, and not seen

**All of this was done by the session that built the page, in Chrome, on 2026-11-25, and cannot be
repeated by a documentation pass: it is recorded here from that session's account.** Two passes, one
before the page's review and one after its fixes.

**Against a scratch copy, never the real data.** The writes were made on a migrated **copy** of the
database and of `artifacts/`, served by a second dashboard on port 8766 with `OEISBOT_HOME` pointing
at the copy. The real database was never written: 7,008,256 bytes dated Nov 25 11:15 before and
after, and review #1 still `new` (the size and date were read again for this page with `ls -l`; they
are as stated). On the copy:

- **Check now made the two real GET requests to oeis.org for A385331 and stored `still_new`.** So at
  13:54 local time on 2026-11-25 oeis.org did not have a(25)..a(42). **That answer is in the scratch
  copy only, not in the real database**, which cannot store one. By the project's records it is the
  first request the live check made to the real oeis.org (slice 2's record says none had been made).
- The card unblocked. Ticking both boxes with a method moved the review to `reviewing`.
- DATA unlocked while the two signed lines stayed locked (there is no `data/oeis_name.txt`). The
  downloads and the two links enabled.
- **Mark submitted** moved the card to "Submitted, not yet closed", with the method in the note.
- With the copy's review set to `live` by SQL, **Close as published** closed it, and the Review
  inbox showed Published 1.
- In the second pass the two-step Reject showed `Really reject: this is not a result` and `Keep it`.
  The second press was not made.

Defects the first pass found, all fixed before the second: `? new terms` on a blocked card (now
counted from the indices); a two-line note drawn on one line (now `white-space: pre-line`); a
submitted card showing its own status as a red `Blocked:` line (`shownBlocks`); and the Note field
saying "required to reject" on a card that has no Reject.

**The real dashboard, port 8765**, was then restarted on the final code and looked at **without
clicking a write**: the To submit tab shows the migration notice, review #1, and Check now disabled.
An ordinary reload still showed the old page until a hard reload, which is why the page file is now
served `no-cache`.

**Not seen in a browser by anyone:**

- the light theme, a narrow window, a keyboard-only pass, a screen reader;
- a card whose answer is `disagrees`, the "no longer new" group, a card with flags (review #1 has
  none);
- what the Copy button puts on the clipboard;
- the bytes of a downloaded file as the browser saved it (the server's bytes are tested; the
  browser's save was not looked at);
- the second press of Reject;
- the two signed lines unlocked (no name is set);
- and, as far as the account handed to this page goes, no refused write as the page words it (the
  held-lock sentence, a 409, a 503): none was reported as seen, so treat them as unseen;
- anything at all against the real, unmigrated database beyond that one look.

## Frontend layout

| File | Role |
|---|---|
| `src/main.tsx` | app shell, tabs, header summary, and `DaemonStrip`, the daemon's line under the header |
| `src/daemonline.ts` | what the daemon's line says: `daemonLine` (text, tone and notes from an `/api/daemon` answer and the present time), `ago`, `clock`, `NO_STEP_MS`, `NO_BEAT_MS`. **No imports**, like `submit.ts` and the four modules below it, so that node can test it; `test/daemonline.test.ts` |
| `src/views.tsx` | five of the seven views (the Pick map and To submit have their own files) |
| `src/submit.ts` | the To submit page's decisions (history item 58, Part B, slice 4): `groupReviews`, `newTermCount`, `shownBlocks`, `ticked`, `hasWords`, `fingerprint`, `gate`, `dataCaption`, `closable`, `canMark`, `noLineReason`, `bfileCaption`, `liveLine`, `submittedNote`, `failure`, `bfileHref`, `oeisHref`, and the card's types. **No imports**; it builds no line, URL or file, only the b-file link to the server's own route. `test/submit.test.ts` |
| `src/submitview.tsx` | the To submit view: `SubmitView` (the groups, the migration notice), `SubmitCard`, `Copy`, `CardBoundary`, and `send`, the one function that POSTs. Node cannot run `.tsx`, so this file has no automated test; it was looked at in a browser ([above](#seen-in-a-browser-and-not-seen)) |
| `src/pickmap.tsx` | the Pick map view: controls, band tabs, the SVG treemap with its roving-tabindex keyboard handling and tooltip ownership, the "Too small to draw to scale here" chips, the failure message with its retry button, legend, table view, "Left the pool" card. Node cannot run `.tsx`, so this file has no automated test |
| `src/treemap.ts` | pure layout, colour binning and request building for the Pick map: squarified treemap, nested layout at one common scale with lumping (`layoutGroups`, `commonScale`, `fairRects`), the seven change classes and `fmtChange`, `parseAlpha` (the Queue uses it too), `pickmapPath`, and the logic the keyboard and the footer chip rest on (`undrawn`, `focusOrder`, `neighbour`, `failureReason`). No React and no imports, so `npm test` (`test/treemap.test.ts`, run by node itself) covers it |
| `src/tabs.ts` | pure decisions shared by the views: `tabAfter` (the arrow keys along a row of tabs), `tapActs` (the two-tap rule on a touch screen), `notAWin` (the label of an `extended` run that is not a win), `trustOf` and `passesTrust` (the three levels of trust). No imports; `test/tabs.test.ts` |
| `src/scale.ts` | pure scale arithmetic for the charts: the time-tick ladder and `timeDomain`, `logFraction`, the 2× band's corners, label thinning, `niceStep`, `actualOrBound`, `dayColumns`. No imports; `test/scale.test.ts` |
| `src/format.ts` | pure formatting: `fmtSeconds`, `sigFixed`, `fmtBytes`, `fmtPct`, `fmtInt`, `fmtTime` (the year shown when it is not this one), `fmtShare`, `describeError`. No imports; `test/format.test.ts`. Nothing in it may print exponent notation |
| `src/charts.tsx` | SVG charts: `LogScatter`, `BarList`, `StackedColumns` (with empty-day slots and gap markers), tooltips, legend keys |
| `src/lib.tsx` | `useApi` (polling fetch; `pollPath` is what the repeats ask for, so a forced rebuild is asked once; it keeps the raw error text, which `failureReason` parses), `useWidth` (responsive width via a callback ref), the formatters re-exported from `format.ts`, `Tile`, sortable `DataTable` |
| `src/styles.css` | color tokens for light and dark themes (follows the OS setting), layout |

There is no chart library; charts are hand-written SVG. Series colors are validated for color-vision
deficiency in both themes. The estimator chart has a table view and the bar charts label every value,
but the per-day history columns show exact values only in their tooltips. The Pick map's red-to-blue
scale (`--chg-0` to `--chg-6` in `styles.css`, with a matching `--chg-ink-*` text colour, each defined for
both themes) is a diverging scale, which that check (written for categorical palettes) fails by design:
run on the light set it reports the three pale classes near the middle as below the chroma floor, its
worst adjacent pair (gray and light red) at ΔE 11 against a floor of 15 in normal vision (colour-vision
separation passes, at 9.4), and five classes as under 3:1 against the surface (the gray "within 1%" one
at 1.1:1), and it requires relief for that. The relief is that the map does
not rely on colour alone: a tile large enough carries its change as text, a new tile is hatched, and the
tooltip and the table view give every value. The dark set was not run through the validator.
Text is rendered through React, never as HTML.
