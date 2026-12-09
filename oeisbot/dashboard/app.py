"""Dashboard API (build step 8). Every GET reads only: it opens a mode=ro connection and writes nothing.

Since item 58, Part B there are three requests that write, all POSTs under `/api/reviews/{id}/`, and
they write a review and nothing else: `status` and `publish` change its status, note and `updated_at`;
`check` stores the answer of a live check in its three live columns. They are at the end of the reviews
section with their rules, and `write_refusal` is what every one of them must pass first. Nothing in this
module submits anything to oeis.org; the only requests it can cause are the live check's two GETs.
"""
from __future__ import annotations

import contextlib
import json
import logging
import math
import os
import re
import sqlite3
import statistics
import threading
import time
import unicodedata
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Literal, NamedTuple

from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.exceptions import RequestValidationError
from fastapi import Path as PathParam
from fastapi.responses import FileResponse, JSONResponse, PlainTextResponse, Response
from fastapi.staticfiles import StaticFiles

from pydantic import BaseModel, ConfigDict, Field

from .. import config, db, livecheck, lock, pickmap, select, submission

_log = logging.getLogger("oeisbot.dashboard")
STATIC = Path(__file__).parent / "static"
TEXT_SUFFIXES = {".md", ".txt", ".csv", ".json", ".gp", ".py"}
SQLITE_MAX_INT = 2 ** 63 - 1

# No interactive docs page since item 58, Part B gave the API three writes: Swagger UI is served from this
# origin and loads its script from a CDN, so that script would be "the dashboard's own page" to every
# check below. The machine-readable description stays.
app = FastAPI(title="OEISBot dashboard", docs_url=None, openapi_url="/api/openapi.json", redoc_url=None)

# The names a request may address this server by. The server has no authentication and binds to loopback, but a
# page on another site can still reach it from the user's own browser by pointing a host name it controls at
# 127.0.0.1 (DNS rebinding); such a request carries that name in `Host`, so it is refused here. Read on every
# request, so `oeisbot dashboard --host` (cli.cmd_dashboard) and the tests can change it; None turns the check
# off, which is what a wildcard bind does, with a printed warning. Starlette's own TrustedHostMiddleware is not
# used: it cuts `[::1]:8765` at the first colon, compares case-sensitively, and is fixed at the first request.
ALLOWED_HOSTS: set[str] | None = {"127.0.0.1", "localhost", "::1"}
# The addresses a write may come from: this machine's own. A request that changes a review is refused from
# anywhere else whatever name it used, and is refused outright while ALLOWED_HOSTS is None (a wildcard
# `--host`), because then the name check that stops DNS rebinding is off.
WRITE_CLIENTS: set[str] = {"127.0.0.1", "::1"}
MAX_NOTE_CHARS = 2000
MAX_WRITE_BYTES = 16 * 1024         # a write's whole body: a status, a note of at most MAX_NOTE_CHARS characters
# What the page may do to a review's status, and from where. It moves a review forward and never back:
# reopening one, and above all a `rejected` one (which lifts the refusal of every later review for the
# sequence), is done at a console with `oeisbot review set`. `published` has its own endpoint and rule.
PAGE_MOVES: dict[str, tuple[str, ...]] = {"reviewing": ("new",), "submitted": ("new", "reviewing"),
                                          "rejected": ("new", "reviewing")}


_HOST = re.compile(r"(?:\[([0-9a-f:.]+)\]|([^:\[\]@/\s]+))(?::\d*)?")


def host_name(header: str) -> str:
    """The host of a `Host` header, lower-cased, without its port and without an IPv6 literal's brackets; ""
    for anything that is not a host and an optional numeric port and nothing else, so that `[::1]evil.example`
    or `127.0.0.1:x` names no host at all."""
    m = _HOST.fullmatch(header.strip().lower())
    return (m.group(1) or m.group(2)) if m else ""


@app.middleware("http")
async def guard(request: Request, call_next):
    """Refuse a request addressed to a name that is not this server's (see ALLOWED_HOSTS), refuse an API
    request that a browser says some other page made, and tell the browser never to guess a content type,
    since the file route serves text that programs wrote.

    "Some other page" is any `Sec-Fetch-Site` but `same-origin` (the dashboard's own page, the Vite dev server's
    proxied one included) and `none` (an address typed in, a bookmark): an `<img>` on any site, or on another
    port of this machine (`same-site`), could otherwise make this process build a pool or serialize the whole
    queue. A client that is not a browser sends no such header and is not affected."""
    allowed = ALLOWED_HOSTS
    refused = write_refusal(request) if request.method not in ("GET", "HEAD") else None
    if allowed is not None and host_name(request.headers.get("host", "")) not in allowed:
        response = JSONResponse({"detail": "this server does not answer to that host name"}, status_code=400)
    elif refused is not None:
        response = JSONResponse({"detail": refused[1]}, status_code=refused[0])
    elif (request.url.path.lower().startswith("/api")
          and request.headers.get("sec-fetch-site", "same-origin").strip().lower() not in ("same-origin", "none")):
        response = JSONResponse({"detail": "requests from other pages are refused"}, status_code=403)
    else:
        response = await call_next(request)
    response.headers[NOSNIFF[0]] = NOSNIFF[1]
    return response


NOSNIFF = ("X-Content-Type-Options", "nosniff")


def write_refusal(request: Request) -> tuple[int, str] | None:
    """Why a request that is not a GET is refused before it reaches any endpoint, or None. Every one of
    these must hold for a write, and each closes a different door:

    * the host check is on (never under a wildcard `--host`): without it a page on another site can
      reach this server under a name of its own (DNS rebinding) and be "same-origin" to itself;
    * the request comes from this machine;
    * the browser says the dashboard's own page made it: `Sec-Fetch-Site: same-origin`, and PRESENT.
      A GET tolerates its absence, for curl; a write does not, so a script or a form on another page
      that sends no such header changes nothing;
    * the body is declared JSON: a form on another site cannot send that content type without a
      preflight this server never answers.

    Checked here, in the middleware, so that no endpoint can forget one and so that the refusal comes
    before the body is read."""
    if ALLOWED_HOSTS is None:
        return 403, "this server was started on a wildcard host and accepts no writes"
    if (request.client.host if request.client else "") not in WRITE_CLIENTS:
        return 403, "writes are accepted from this machine only"
    if request.headers.get("sec-fetch-site", "").strip().lower() != "same-origin":
        return 403, "writes are accepted from the dashboard's own page only"
    if request.headers.get("content-type", "").split(";")[0].strip().lower() != "application/json":
        return 415, "a write must be sent as application/json"
    length = request.headers.get("content-length", "")
    if not length.isascii() or not length.isdigit():
        return 411, "a write must say how long its body is"
    if int(length) > MAX_WRITE_BYTES:
        return 413, f"a write's body is at most {MAX_WRITE_BYTES} bytes"
    return None


@app.exception_handler(RequestValidationError)
async def invalid(request: Request, exc: RequestValidationError):
    """A body or a parameter that is not what the route takes: 422 with where and why, and without the
    value itself. FastAPI's own answer echoes the input back (megabytes of it, when megabytes were sent)
    and cannot be written at all when the input is a NaN or a lone surrogate, which was a 500."""
    said = [{"loc": [str(part) for part in e.get("loc", ())], "msg": str(e.get("msg", ""))} for e in exc.errors()]
    return JSONResponse({"detail": said}, status_code=422, headers={"Cache-Control": "no-store", NOSNIFF[0]: NOSNIFF[1]})


@app.exception_handler(Exception)
async def unhandled(request: Request, exc: Exception):
    """An endpoint that raised: the plain 500 Starlette would send, with the header every other response has
    (the middleware above never sees this response; an exception passes through it). Starlette still logs the
    traceback and re-raises, so a test client configured to raise still raises."""
    return PlainTextResponse("Internal Server Error", status_code=500, headers={NOSNIFF[0]: NOSNIFF[1]})


# A win, for every number the dashboard shows: a run recorded `extended` whose review was not rejected and
# was not refused. `extended` alone is not enough. Reviews #2 and #3 (A162762, A162764) were rejected as
# conjectural, their attempts stay `extended` because the terms and artifact are kept, and a later run of such
# a sequence is `extended` with no review row at all and `extra.review_refused` set (db.record_win). `a` is the
# attempts row.
# CASE, not AND: SQLite does not promise to skip json_extract when json_valid is false, and it raises on text
# that is not JSON, which would take every endpoint that counts wins down with one bad row.
REJECTED_WIN = ("(a.outcome = 'extended' AND ((CASE WHEN json_valid(a.extra) THEN json_extract(a.extra, '$.review_refused') END) "
                "IS NOT NULL OR EXISTS (SELECT 1 FROM reviews r WHERE r.attempt_id = a.id AND r.status = 'rejected')))")
WIN = f"(a.outcome = 'extended' AND NOT {REJECTED_WIN})"


def short_name(name: str | None, limit: int = 90) -> str:
    """A sequence name cut to about `limit` characters for the Pick map, at a word boundary where there is one
    and always with an ellipsis when anything was dropped, so that a cut name never reads as a whole one."""
    name = name or ""
    if len(name) <= limit:
        return name
    cut = name[:limit]
    space = cut.rfind(" ")
    if space >= limit * 0.6:
        cut = cut[:space]
    return cut.rstrip(" ,;:([{") + "…"


def ro():
    if not config.DB_PATH.exists():
        raise HTTPException(503, f"no database at {config.DB_PATH}; run `oeisbot setup` and `oeisbot sync`")
    return db.connect(config.DB_PATH, readonly=True)


def rows(cur) -> list[dict]:
    return [dict(r) for r in cur.fetchall()]


@app.get("/api/summary")
def summary():
    conn = ro()
    try:
        one = lambda q, *a: conn.execute(q, a).fetchone()[0]
        return {
            "candidates": one("SELECT COUNT(*) FROM sequences WHERE in_more = 1"),
            "attempts": one("SELECT COUNT(*) FROM attempts WHERE outcome != 'skipped'"),
            "skipped": one("SELECT COUNT(*) FROM attempts WHERE outcome = 'skipped'"),
            "wins": one(f"SELECT COUNT(*) FROM attempts a WHERE {WIN}"),
            "rejected_wins": one(f"SELECT COUNT(*) FROM attempts a WHERE {REJECTED_WIN}"),
            "new_terms": one(f"SELECT COALESCE(SUM(a.new_terms), 0) FROM attempts a WHERE {WIN}"),
            "open_reviews": one("SELECT COUNT(*) FROM reviews WHERE status IN ('new', 'reviewing')"),
            "machine_hours": one("SELECT COALESCE(SUM(runtime_s), 0) FROM attempts") / 3600,
            "oeisdata_commit": db.get_meta(conn, "oeisdata_commit"),
            "synced_at": db.get_meta(conn, "synced_at"),
        }
    finally:
        conn.close()


@app.get("/api/daemon")
def daemon_status():
    """Whether `oeisbot daemon` is running and what it last said it was doing (`daemon.status`), for the
    line under the header. `running` is read from the writers' lock -- a probe that creates nothing and
    writes nothing -- and the rest from the heartbeat file; the database is not opened at all, so this
    answers even while `ro()` would refuse (no database yet)."""
    from .. import daemon
    return daemon.status()


@app.get("/api/estimator")
def estimator():
    """Predicted vs actual cost of every projected term. Censored points ran out of time before
    finishing: their actual cost is at least censored_s."""
    conn = ro()
    try:
        points = rows(conn.execute("""
            SELECT p.id, p.attempt_id, a.a_number, a.strategy, p.n, p.cost_unit, p.model, p.trustworthy,
                   p.feasible, p.value_dependent, p.predicted_s, p.predicted_s_low, p.predicted_s_high,
                   p.actual_s, p.censored_s, a.started_at, p.fit_trustworthy, p.rate_drift
            FROM predictions p JOIN attempts a ON a.id = p.attempt_id
            WHERE p.predicted_s IS NOT NULL AND p.predicted_s > 0
              AND (p.actual_s IS NOT NULL OR p.censored_s IS NOT NULL)
            ORDER BY p.id"""))
    finally:
        conn.close()
    # A term is finished when it has a positive time; a zero is not a measurement. Each point says which it
    # is, so that the page does not decide for itself (it used to draw a zero as finished).
    for p in points:
        p["finished"] = bool(p["actual_s"] and p["actual_s"] > 0)
    finished = [p for p in points if p["finished"]]
    ratios = [p["actual_s"] / p["predicted_s"] for p in finished]
    in_range = [p for p in finished if p["predicted_s_low"] is not None and p["predicted_s_high"] is not None
                and p["predicted_s_low"] * 0.5 <= p["actual_s"] <= p["predicted_s_high"] * 2]
    return {
        "points": points,
        "stats": {
            "finished": len(finished),
            "censored": len(points) - len(finished),
            "within_2x": sum(1 for r in ratios if 0.5 <= r <= 2) / len(ratios) if ratios else None,
            "median_ratio": statistics.median(ratios) if ratios else None,
            "mean_abs_log10_error": statistics.fmean(abs(math.log10(r)) for r in ratios) if ratios else None,
            "in_reported_range_2x": len(in_range) / len(finished) if finished else None,
            "underestimated_censored": sum(1 for p in points if not p["actual_s"] and p["censored_s"]
                                           and p["censored_s"] > 2 * (p["predicted_s_high"] or p["predicted_s"])),
        },
    }


@app.get("/api/queue")
def queue(alpha: float = Query(1.0, ge=0, le=pickmap.MAX_ALPHA), pari_only: bool = True,
          limit: int = Query(500, ge=0, le=30000),
          sort: str = Query("weight", pattern="^(weight|difficulty|a_number)$")):
    conn = ro()
    try:
        pool = select.candidates(conn, alpha=alpha, require_langs={"pari"} if pari_only else None)
        extra = {r["a_number"]: r for r in rows(conn.execute(
            "SELECT a_number, keywords, bfile_status, bfile_terms, data_terms, more_credits, value_dependent FROM sequences"))}
    finally:
        conn.close()
    total = sum(c.weight for c in pool) or 1.0
    key = {"weight": lambda c: -c.weight, "difficulty": lambda c: c.difficulty, "a_number": lambda c: c.a_number}[sort]
    out = []
    for c in sorted(pool, key=key)[:limit]:
        e = extra.get(c.a_number, {})
        out.append({"a_number": c.a_number, "name": c.name, "difficulty": c.difficulty, "weight": c.weight,
                    "pick_probability": c.weight / total, "program_langs": c.program_langs,
                    "keywords": e.get("keywords"), "bfile_status": e.get("bfile_status"),
                    "known_terms": e.get("bfile_terms") or e.get("data_terms"),
                    "more_credits": e.get("more_credits"), "value_dependent": bool(e.get("value_dependent"))})
    return {"total": len(pool), "alpha": alpha, "rows": out}


# The Pick map's live pool is the one a session draws from (attempt.session_pool), which costs several
# seconds to build. It is built on demand, never on a timer, and kept while nothing it was built from has
# changed: the stamp is the database file's and WAL's (mtime, size) -- any commit moves one of them, including
# a `sync` or a rescore that no table-level count would notice -- and the budgets it was built under must be
# the ones asked for. POOL_TTL_S is only a backstop for what the stamp cannot see. The lock means two requests
# that arrive together (a page load and its Refresh) wait for one build instead of making two, and a request
# accepts a build that finished after it asked even if the database has moved since. A lookup that finds a
# servable entry does not take the lock, so it never waits behind another pool's build. One entry per pool:
# alpha is applied afterwards.
POOL_TTL_S = 3600.0
RUNNING_SESSION_MAX_AGE = timedelta(hours=24)       # an unfinished session older than this crashed


class _Live(NamedTuple):
    stamp: tuple                                    # _db_stamp() just before the build read the database
    budgets: str                                    # budgets_json of what it was built under
    built: float                                    # time.monotonic()
    built_at: str
    rows: list[tuple[str, str, float]]              # (a_number, name, difficulty)
    note: str
    generation: int                                 # which build this was, counting every pool's builds


_live: dict[str, _Live] = {}
_live_lock = threading.Lock()
_generation = 0     # builds finished so far: a request that asked at generation g accepts any build numbered above g


def _db_stamp() -> tuple:
    stamp = [str(config.DB_PATH)]
    for suffix in ("", "-wal"):
        try:
            st = os.stat(str(config.DB_PATH) + suffix)
            stamp.append((st.st_mtime_ns, st.st_size))
        except OSError:
            stamp.append(None)
    return tuple(stamp)


def live_pool(pool: str, budgets, refresh: bool = False) -> _Live:
    global _generation
    from ..attempt import budgets_json, session_pool
    asked = _generation
    now = time.monotonic()
    wanted = budgets_json(budgets)

    def servable(hit: _Live | None, stamp: tuple) -> bool:
        # built under these budgets, and either finished after this request asked (another request built it
        # while this one waited for the lock: while a session is running the database moves all the time, so
        # the stamp alone would send every waiter to build again; a counter, not a clock, because Windows'
        # monotonic clock ticks every 16 ms and a build and the next request can read the same tick) or
        # unchanged and recent
        return bool(hit) and hit.budgets == wanted and (
            hit.generation > asked or (not refresh and hit.stamp == stamp and now - hit.built < POOL_TTL_S))

    hit = _live.get(pool)
    if not refresh and servable(hit, _db_stamp()):                      # a lookup never waits behind a build
        return hit
    with _live_lock:
        stamp = _db_stamp()
        hit = _live.get(pool)
        if servable(hit, stamp):
            return hit
        conn = ro()
        try:
            cands, keep = session_pool(conn, budgets, model=pool == "model")
        finally:
            conn.close()
        _generation += 1
        _live[pool] = hit = _Live(stamp, wanted, time.monotonic(), db.now(),
                                  [(c.a_number, c.name, c.difficulty) for c in cands], keep.summary(), _generation)
        return hit


_rules: str | None = None


def rules_loaded() -> str:
    """The rules fingerprint of the code this process has loaded, taken once. The live pool is built by that
    code, so it is the one to compare a snapshot's with: re-reading the files per request would report "the
    rules changed" the moment someone edited a file the running server had not reloaded."""
    global _rules
    if _rules is None:
        from ..attempt import rules_fingerprint
        _rules = rules_fingerprint()
    return _rules


def warm_live_pool(pool: str = "pari") -> _Live:
    """Build `pool`'s live pool under the budgets the Pick map will ask for, so that the first visit finds it."""
    from ..attempt import budgets_of
    rules_loaded()
    conn = ro()
    try:
        headers = db.pick_snapshot_headers(conn, pool) if db.has_pick_snapshots(conn) else []
    finally:
        conn.close()
    return live_pool(pool, budgets_of(headers[0] if headers else None))


def _chunks(items: list, n: int = 500):
    for i in range(0, len(items), n):
        yield items[i:i + n]


def _departures(conn, gone: list[tuple[str, float]], since: str, *, rules_changed: bool,
                budgets_changed: bool) -> dict[str, str]:
    """Why each sequence in `gone` is no longer in the pool (pickmap.departure_reason), from what the
    database recorded at or after `since`."""
    attempt: dict[str, tuple[str, str | None]] = {}
    review: dict[str, str] = {}
    in_more: dict[str, bool] = {}
    names = [a for a, _ in gone]
    open_statuses = db.OPEN_REVIEW_STATUSES
    for chunk in _chunks(names):
        marks = ",".join("?" * len(chunk))
        # not a run its caller interrupted without a result (item 58): that takes nothing out of the
        # pool, and the daemon makes such rows every night, so it would be named as the reason for
        # whatever really happened to the sequence afterwards. An interrupted run that had found new
        # terms is another matter -- its outcome is a win, pending or recorded, and that is the reason
        for r in conn.execute(f"SELECT a_number, outcome, failure_mode FROM attempts WHERE a_number IN ({marks}) "
                              f"AND started_at >= ? AND NOT (COALESCE(failure_mode, '') = ? "
                              f"AND outcome IN ('failed', 'verified')) ORDER BY id",
                              [*chunk, since, db.INTERRUPTED]):
            attempt[r["a_number"]] = (r["outcome"], r["failure_mode"])
        # an open review, or since item 58 a rejected one: both keep a sequence out of the draw
        # (select.candidates), and a rejection is the reason whatever the run that led to it recorded
        for r in conn.execute(f"SELECT a_number, status FROM reviews WHERE a_number IN ({marks}) "
                              f"AND status IN ({','.join('?' * (len(open_statuses) + 1))}) ORDER BY id",
                              [*chunk, *open_statuses, "rejected"]):
            review[r["a_number"]] = r["status"]
        for r in conn.execute(f"SELECT a_number, in_more FROM sequences WHERE a_number IN ({marks})", chunk):
            in_more[r["a_number"]] = bool(r["in_more"])
    return {a: pickmap.departure_reason(attempt=attempt.get(a), review=review.get(a),
                                        in_more=in_more.get(a), rules_changed=rules_changed,
                                        budgets_changed=budgets_changed) for a in names}


@app.get("/api/pickmap")
def pickmap_data(pool: str = Query("pari", pattern="^(pari|model)$"),
                 alpha: float = Query(1.0, ge=0, le=pickmap.MAX_ALPHA), refresh: bool = False):
    """Every candidate of a session's pool with its pick chance, and the change since the newest snapshot
    that differs from the live pool (pickmap.baseline). The live pool is built under the budgets of the
    pool's newest snapshot (the defaults when there is none), so what differs from the baseline is what
    happened and not a change of budget. `refresh` rebuilds it now. Read-only, and costs a pool build
    (several seconds) when the database has changed since the last one. A pool that cannot be built is a 503
    with a JSON body naming the reason (`pool_build_failed`), the traceback going to the log; nothing is cached
    for it, so the next request tries again."""
    from ..attempt import budgets_json, budgets_of
    conn = ro()
    try:
        have = db.has_pick_snapshots(conn)
        headers = db.pick_snapshot_headers(conn, pool) if have else []
        newest = conn.execute("SELECT id, started_at, finished_at FROM sessions ORDER BY id DESC LIMIT 1").fetchone()
    finally:
        conn.close()
    # only the newest session can be running: an unfinished older one was killed before it could finish
    cutoff = (datetime.now(timezone.utc) - RUNNING_SESSION_MAX_AGE).isoformat(timespec="seconds")
    running = newest if newest and newest["finished_at"] is None and newest["started_at"] >= cutoff else None
    budgets = budgets_of(headers[0] if headers else None)
    try:
        built = live_pool(pool, budgets, refresh)
    except HTTPException:       # no database: FastAPI's own 503, whose body names the file
        raise
    except Exception as e:      # noqa: BLE001 -- anything the pool build raised; the rest of this function is not guarded
        _log.exception("the %s pool could not be built for the Pick map", pool)
        reason = " ".join(f"{type(e).__name__}: {e}".split())[:200]
        return JSONResponse({"error": "pool_build_failed", "reason": reason}, status_code=503)
    live = {a: d for a, _, d in built.rows}
    names = {a: n for a, n, _ in built.rows}
    base_header = pickmap.baseline(headers, db.pick_digest(live.items()))
    conn = ro()
    try:
        base = db.pick_snapshot_difficulties(conn, base_header["id"]) if base_header else None
        cmp = pickmap.compare(live, base, alpha)
        budgets_differ = bool(base_header) and base_header["budgets"] is not None \
            and base_header["budgets"] != budgets_json(budgets)
        taken, loaded = (base_header["rules"] if base_header else None), rules_loaded()
        rules_differ = None if taken in (None, "unknown") or loaded == "unknown" else taken != loaded   # None: cannot tell
        why = _departures(conn, cmp["gone"], base_header["taken_at"], rules_changed=bool(rules_differ),
                          budgets_changed=budgets_differ) if base_header else {}
        top = cmp["gone"][:10]
        gone_names = {r["a_number"]: r["name"] for r in conn.execute(
            f"SELECT a_number, name FROM sequences WHERE a_number IN ({','.join('?' * len(top))})", [a for a, _ in top])}
    finally:
        conn.close()
    reasons: dict[str, list] = {}
    for a, p0 in cmp["gone"]:
        entry = reasons.setdefault(why[a], [0, 0.0])
        entry[0] += 1
        entry[1] += p0
    out = sorted(cmp["rows"], key=lambda r: -r["p"])
    for r in out:
        r["name"] = short_name(names[r["a"]])
    return {"pool": pool, "alpha": alpha, "n": len(out), "bands": pickmap.band_summary(out),
            "built_at": built.built_at, "age_s": time.monotonic() - built.built, "note": built.note,
            "running_session": {"id": running["id"], "started_at": running["started_at"]} if running else None,
            "snapshots": len(headers),
            "baseline": {**{k: base_header[k] for k in ("id", "taken_at", "n", "session_id")},
                         "budgets_differ": budgets_differ, "rules_differ": rules_differ} if base_header else None,
            "entered": cmp["entered"],
            "gone": {"n": len(cmp["gone"]), "share": sum(p0 for _, p0 in cmp["gone"]),
                     "reasons": [{"reason": k, "n": n, "share": s} for k, (n, s) in
                                 sorted(reasons.items(), key=lambda kv: -kv[1][1])],
                     "top": [{"a": a, "p0": p0, "name": short_name(gone_names.get(a)), "reason": why[a]}
                             for a, p0 in top]},
            "rows": out}


@app.get("/api/attempts")
def attempts(failure_mode: str | None = None, outcome: str | None = None, strategy: str | None = None,
             limit: int = Query(300, ge=0, le=5000)):
    """The newest `limit` attempts that match, with `total`, how many match in all, so that the page can say
    when it shows only some. A run with no stop reason is counted and filtered under `none` (a NULL key would
    reach the page as the string "null", which then filters on nothing). `win_rejected` marks an `extended`
    row that is not a win (REJECTED_WIN). `review_refused` says which kind when no review was ever opened for
    the run (db.record_win): the number of the rejected review that stood in the way, or true when the row
    does not record one; null for a run whose own review was rejected, and for every other row."""
    conn = ro()
    try:
        where, params = [], []
        for col, val in (("failure_mode", failure_mode), ("outcome", outcome), ("strategy", strategy)):
            if col == "failure_mode" and val == "none":
                where.append("a.failure_mode IS NULL")
            elif val:
                where.append(f"a.{col} = ?")
                params.append(val)
        clause = f"WHERE {' AND '.join(where)}" if where else ""
        data = rows(conn.execute(f"""
            SELECT a.id, a.session_id, a.a_number, a.strategy, a.program_origin, a.started_at, a.verified, a.known_terms,
                   a.known_source, a.reproduced, a.new_terms, a.runtime_s, a.cpu_s, a.peak_mem_bytes, a.cost_unit,
                   a.projected_next_s_high, a.outcome, a.failure_mode, a.detail, a.artifact_path,
                   {REJECTED_WIN} AS win_rejected,
                   (CASE WHEN json_valid(a.extra) THEN json_extract(a.extra, '$.review_refused') END) IS NOT NULL AS refused,
                   CASE WHEN json_valid(a.extra) THEN
                     CASE WHEN json_type(a.extra, '$.review_refused.prior_review') = 'integer'
                          THEN json_extract(a.extra, '$.review_refused.prior_review') END END AS refused_prior
            FROM attempts a {clause} ORDER BY a.id DESC LIMIT ?""", (*params, limit)))
        total = conn.execute(f"SELECT COUNT(*) FROM attempts a {clause}", params).fetchone()[0]
        failure_counts = dict(conn.execute(
            "SELECT COALESCE(failure_mode, 'none'), COUNT(*) FROM attempts WHERE outcome != 'skipped' GROUP BY 1").fetchall())
        skip_counts = dict(conn.execute(
            "SELECT COALESCE(failure_mode, 'none'), COUNT(*) FROM attempts WHERE outcome = 'skipped' GROUP BY 1").fetchall())
        outcome_counts = dict(conn.execute("SELECT outcome, COUNT(*) FROM attempts GROUP BY outcome").fetchall())
        strategies = [r[0] for r in conn.execute("SELECT DISTINCT strategy FROM attempts ORDER BY strategy")]
    finally:
        conn.close()
    for r in data:
        r["win_rejected"] = bool(r["win_rejected"])
        refused, prior = r.pop("refused"), r.pop("refused_prior")
        # `extra` is hand-editable JSON: only a JSON integer is passed on as a review's number (json_type, in
        # the query, because json_extract hands a JSON `true` back as the integer 1)
        r["review_refused"] = (None if not (refused and r["win_rejected"])
                               else prior if type(prior) is int else True)
    return {"rows": data, "total": total, "failure_counts": failure_counts, "skip_counts": skip_counts,
            "outcome_counts": outcome_counts, "strategies": strategies}


def _artifact_dir(path: str | None) -> Path | None:
    """The folder a review names, if it is a folder under `artifacts/`; None for anything else, a path
    that cannot be a path included (a NUL, a stream name, 40,000 characters: each was a 500 until
    2026-11-25). A path starting with two slashes is refused before it is resolved: resolving a UNC
    path asks the named server."""
    if not isinstance(path, str) or not path or len(path) > 1024 or path.replace("\\", "/").startswith("//"):
        return None
    try:
        p = Path(path)
        p = (p if p.is_absolute() else config.ROOT / p).resolve()
        root = config.ARTIFACTS.resolve()
        if not p.is_relative_to(root) or not p.is_dir():
            return None
    except (OSError, ValueError):
        return None
    return p


@app.get("/api/reviews")
def reviews():
    conn = ro()
    try:
        # the live-check columns exist only once the reviews table has been migrated (item 58, Part B);
        # until then the three fields are sent as nulls, so the page needs one shape, not two
        live = ("r.live_checked_at, r.live_state, r.live_last_index" if db.reviews_migrated(conn)
                else "NULL AS live_checked_at, NULL AS live_state, NULL AS live_last_index")
        data = rows(conn.execute(f"""
            SELECT r.id, r.a_number, r.attempt_id, r.artifact_path, r.first_new_index, r.last_new_index, r.status,
                   r.note, r.created_at, r.updated_at, {live}, a.strategy, a.program_origin, a.new_terms, a.runtime_s,
                   a.known_terms, a.known_source, a.extra, a.failure_mode, a.detail, s.name
            FROM reviews r JOIN attempts a ON a.id = r.attempt_id LEFT JOIN sequences s ON s.a_number = r.a_number
            ORDER BY CASE r.status WHEN 'new' THEN 0 WHEN 'reviewing' THEN 1 ELSE 2 END, r.id DESC"""))
    finally:
        conn.close()
    for r in data:
        folder = _artifact_dir(r["artifact_path"])
        r["files"] = sorted(f.name for f in folder.iterdir() if f.suffix in TEXT_SUFFIXES) if folder else []
        extra = json.loads(r.pop("extra") or "{}")
        r["weak_verification"] = bool(extra.get("weak_verification"))
        r["rewrites"] = extra.get("rewrites") or []
        r["below_bound"] = extra.get("below_published_bound")      # {"bound", "quote", "indices"} or None
        # the card's two item-59 warnings, repeated in the inbox (2026-12-08). The run's detail is the
        # program's own stderr and is not sent in the listing: only the fact is
        r.update(submission.inbox_warnings({"failure_mode": r.pop("failure_mode"), "detail": r.pop("detail"),
                                            "strategy": r["strategy"]}, folder))
    return {"rows": data, "migrated": live.startswith("r.")}


@app.get("/api/reviews/{review_id}/files/{name}", response_class=PlainTextResponse)
def review_file(name: str, review_id: int = PathParam(ge=1, le=SQLITE_MAX_INT)):
    conn = ro()
    try:
        row = conn.execute("SELECT artifact_path FROM reviews WHERE id = ?", (review_id,)).fetchone()
    finally:
        conn.close()
    folder = _artifact_dir(row["artifact_path"]) if row else None
    if folder is None:
        raise HTTPException(404, "artifact folder not found")
    allowed = {f.name: f for f in folder.iterdir() if f.is_file() and f.suffix in TEXT_SUFFIXES}
    if name not in allowed:
        raise HTTPException(404, "no such file")
    return allowed[name].read_text(encoding="utf-8", errors="replace")


def _submission_rows(review_id: int) -> tuple[dict, dict, dict | None, Path | None]:
    """The review, its attempt, the entry's row (or None) and the artifact folder (or None), read-only."""
    conn = ro()
    try:
        review = conn.execute("SELECT * FROM reviews WHERE id = ?", (review_id,)).fetchone()
        if review is None:
            raise HTTPException(404, "no such review")
        attempt = conn.execute("SELECT * FROM attempts WHERE id = ?", (review["attempt_id"],)).fetchone()
        sequence = conn.execute("SELECT * FROM sequences WHERE a_number = ?", (review["a_number"],)).fetchone()
    finally:
        conn.close()
    return (dict(review), dict(attempt) if attempt else {}, dict(sequence) if sequence else None,
            _artifact_dir(review["artifact_path"]))


@app.get("/api/reviews/{review_id}/submission")
def review_submission(review_id: int = PathParam(ge=1, le=SQLITE_MAX_INT)):
    """What the "To submit" card shows for one review (oeisbot.submission). Reads only: the lines are
    for a person to paste into oeis.org's own forms, and nothing here contacts oeis.org."""
    review, attempt, sequence, folder = _submission_rows(review_id)
    name, name_problem = submission.read_name()
    card = submission.build(review, attempt, sequence, folder, today=datetime.now().date(),
                            name=name, name_problem=name_problem, now=datetime.now(timezone.utc))
    return JSONResponse(card, headers={"Cache-Control": "no-store"})


@app.get("/api/reviews/{review_id}/bfile")
def review_bfile(review_id: int = PathParam(ge=1, le=SQLITE_MAX_INT), eol: str = Query("crlf", pattern="^(crlf|lf)$"),
                 expect: str | None = Query(None, pattern="^[0-9a-f]{64}$")):
    """The b-file to upload, under the name OEIS requires, ending with the blank line it requires. Bytes,
    with the line ending asked for. Refused (409) while anything blocks the card, and when `expect`, the
    SHA-256 the card gave for this download, is not what the folder now gives. Never cached: a copy from
    before the artifact changed must not be what gets uploaded."""
    review, attempt, sequence, folder = _submission_rows(review_id)
    try:
        body = submission.download(review, attempt, sequence, folder, eol, expect, now=datetime.now(timezone.utc))
    except submission.NotSubmittable as e:
        raise HTTPException(409, f"not offered for download: {e}", headers={"Cache-Control": "no-store"}) from None
    name = f"b{review['a_number'][1:]}.txt"      # an A-number: `download` refuses anything else
    return Response(body, media_type="text/plain; charset=us-ascii",
                    headers={"Content-Disposition": f'attachment; filename="{name}"', "Cache-Control": "no-store"})


# ---------------------------------------------------------------- the three writes (item 58, Part B, slice 3)
#
# Everything above reads. These three change a review, and only a review: its status, its note and
# `updated_at` (through `db.set_review_status` and `db.publish_review`), and its three live-check columns
# (through `db.set_review_live`, by way of `livecheck.check_review`). Nothing here sends anything to
# oeis.org but the live check's GETs, and nothing here submits: the page's Submit only opens oeis.org.

class StatusBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    status: Literal["reviewing", "submitted", "rejected"]
    note: str | None = Field(None, max_length=MAX_NOTE_CHARS)


class NoteBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    note: str | None = Field(None, max_length=MAX_NOTE_CHARS)


class NoBody(BaseModel):
    """`{}`: a write that takes nothing, and says so by refusing anything."""
    model_config = ConfigDict(extra="forbid")


NO_STORE = {"Cache-Control": "no-store"}


def _refuse(status: int, detail: str) -> HTTPException:
    return HTTPException(status, detail, headers=NO_STORE)


@contextlib.contextmanager
def _writing():
    """One writable connection for one request, closed after it. The database must exist already: a
    writable `db.connect` creates a missing one, and a dashboard that made an empty database would then
    report an empty project. What SQLite refuses because another writer has the file (the daemon in the
    middle of recording a run holds it for moments) is a 503, to be tried again, not a 500."""
    try:
        there = config.DB_PATH.is_file() and config.DB_PATH.stat().st_size > 0
    except OSError:
        there = False
    if not there:                           # an empty file counts as none: connecting would fill it with a schema
        raise _refuse(503, f"no database at {config.DB_PATH}")
    conn = None
    try:
        conn = db.connect(config.DB_PATH)       # inside the `try`: connecting itself writes (the schema script)
        yield conn
    except db.NotMigrated as e:
        raise _refuse(409, str(e)) from None
    except sqlite3.OperationalError as e:
        raise _refuse(503, f"the database is busy ({e}); try again") from None
    except sqlite3.DatabaseError as e:
        raise _refuse(503, f"the database could not be used ({type(e).__name__}: {e})") from None
    finally:
        if conn is not None:
            conn.close()


def _note(text: str | None) -> str | None:
    """A note as it is stored: stripped, and nothing at all when that leaves nothing. Refused (422) when it
    holds a character that does not show or that moves the text around it: `oeisbot review list` prints
    notes to a console, where an escape sequence clears the screen or renames the window, and a
    right-to-left override makes a note read as something else. A line break and a tab are text."""
    text = (text or "").strip()
    odd = sorted({f"U+{ord(ch):04X}" for ch in text
                  if ch not in "\n\t" and unicodedata.category(ch) in ("Cc", "Cf", "Cs", "Co", "Zl", "Zp")})
    if odd:
        raise _refuse(422, f"a note is plain text; it holds {', '.join(odd[:5])}")
    return text or None


CONSOLE = "at a console, `oeisbot review set {id} STATUS [--note ...]` moves a review anywhere"


@app.post("/api/reviews/{review_id}/status")
def review_set_status(body: StatusBody, review_id: int = PathParam(ge=1, le=SQLITE_MAX_INT)):
    """Mark a review `reviewing`, `submitted` or `rejected`, from the statuses `PAGE_MOVES` allows and
    from no other. Rejecting needs a note: a rejection refuses every later review for the sequence, and
    the note is what tells the next reader why. Takes no writers' lock: it makes no request and runs no
    program, as `oeisbot review set` does not, so it works while the daemon runs."""
    note = _note(body.note)
    if body.status == "rejected" and note is None:
        raise _refuse(422, "a rejection needs a note saying why")
    with _writing() as conn:
        try:
            db.set_review_status(conn, review_id, body.status, note, only_from=PAGE_MOVES[body.status], append_note=True)
        except KeyError:
            raise _refuse(404, "no such review") from None
        except db.MoveRefused as e:
            # the page moves a review forward only; what it will not do, a person can still do, and is told how
            raise _refuse(409, f"{e}; {CONSOLE.format(id=review_id)}") from None
        except ValueError as e:
            raise _refuse(409, str(e)) from None
    return JSONResponse({"id": review_id, "status": body.status}, headers=NO_STORE)


@app.post("/api/reviews/{review_id}/check")
def review_check(body: NoBody, review_id: int = PathParam(ge=1, le=SQLITE_MAX_INT)):
    """Ask oeis.org whether this review's new terms are published, and store the answer (two GETs through
    the rate-limited `bfile.http_get`). It makes requests, so it takes the writers' lock, without
    waiting: while the daemon or another command holds it this is a 409 that names the holder, and the
    page says the daemon will check tonight. An answer that could not be read stores nothing (502).

    What needs no request is settled before the lock is touched: a database that cannot store an answer
    (409 with the migration to run, not "the daemon is running", which on such a database checks
    nothing), no such review, and a review that is closed (`rejected` or `published`: nobody is waiting
    for its answer, and oeis.org is not asked on its account)."""
    with _writing() as conn:
        if not db.reviews_migrated(conn):
            raise db.NotMigrated()
        row = conn.execute("SELECT status FROM reviews WHERE id = ?", (review_id,)).fetchone()
        if row is None:
            raise _refuse(404, "no such review")
        if row["status"] not in livecheck.CHECKED_STATUSES:
            raise _refuse(409, f"review #{review_id} is `{row['status']}`; only a new, reviewing or submitted review is checked")
        try:
            with lock.writer("review check"):
                verdict = livecheck.check_review(conn, review_id)
        except lock.Held as e:
            # `reason` and `holder` are for the page, which says "the daemon will check tonight" and not what
            # a console is told; `detail` stays the sentence every other caller reads
            holder = (e.owner or {}).get("command")
            return JSONResponse({"detail": str(e), "reason": "lock_held", "holder": holder if isinstance(holder, str) else None},
                                status_code=409, headers=NO_STORE)
        except OSError as e:
            raise _refuse(503, f"the writers' lock {lock.lock_path()} could not be opened ({type(e).__name__}: {e})") from None
        except livecheck.Unreadable as e:
            raise _refuse(502, str(e)) from None
        except KeyError:
            raise _refuse(404, "no such review") from None
    return JSONResponse({"id": review_id, "state": verdict.state, "last_index": verdict.last_index,
                         "detail": verdict.detail, "notes": list(verdict.notes)}, headers=NO_STORE)


@app.post("/api/reviews/{review_id}/publish")
def review_publish(body: NoteBody, review_id: int = PathParam(ge=1, le=SQLITE_MAX_INT)):
    """Close a review whose terms were seen on oeis.org: status `published`, under `db.publish_review`'s
    conditions (the stored check says `live`; the review is open; an attempt would not start again from
    the old known terms). The person presses this; nothing closes a review by itself."""
    with _writing() as conn:
        try:
            db.publish_review(conn, review_id, behind=livecheck.mirror_behind, note=_note(body.note))
        except KeyError:
            raise _refuse(404, "no such review") from None
        except ValueError as e:
            raise _refuse(409, str(e)) from None
    return JSONResponse({"id": review_id, "status": "published"}, headers=NO_STORE)


@app.get("/api/history")
def history(session_limit: int = Query(100, ge=0, le=5000)):
    """Runs per UTC day (`started_at` is stored in UTC and the day is its first ten characters) and the newest
    sessions. Wins are counted by WIN, per day and per session: a session's `wins` here is counted from its
    attempts and not read from `sessions.wins`, which was written when the session ended and still counts
    wins whose review was rejected afterwards. `rejected_wins` is the other half of `extended`."""
    conn = ro()
    try:
        attempts_rows = rows(conn.execute(
            f"SELECT a.started_at, a.outcome, a.runtime_s, a.session_id, {WIN} AS win, {REJECTED_WIN} AS rejected "
            "FROM attempts a"))
        sessions = rows(conn.execute("SELECT * FROM sessions ORDER BY id DESC LIMIT ?", (session_limit,)))
        sessions_total = conn.execute("SELECT COUNT(*) FROM sessions").fetchone()[0]
    finally:
        conn.close()
    days: dict[str, Counter] = defaultdict(Counter)
    per_session: dict[int | None, Counter] = defaultdict(Counter)
    for r in attempts_rows:
        d = days[r["started_at"][:10]]
        d["attempts" if r["outcome"] != "skipped" else "skipped"] += 1
        d["wins"] += r["win"]
        d["rejected_wins"] += r["rejected"]
        d["machine_s"] += r["runtime_s"] or 0
        per_session[r["session_id"]]["wins"] += r["win"]
        per_session[r["session_id"]]["rejected_wins"] += r["rejected"]
    series = [{"day": day, "attempts": c["attempts"], "wins": c["wins"], "rejected_wins": c["rejected_wins"],
               "skipped": c["skipped"], "machine_hours": c["machine_s"] / 3600} for day, c in sorted(days.items())]
    for s in sessions:
        s["wins"] = per_session[s["id"]]["wins"]
        s["rejected_wins"] = per_session[s["id"]]["rejected_wins"]
    return {"days": series, "sessions": sessions, "sessions_total": sessions_total}


# check_dir=False: the folder is looked for at each request, as the page below is, so a frontend built while the
# server runs is served without a restart (decided at import, the page appeared and its scripts did not)
app.mount("/assets", StaticFiles(directory=STATIC / "assets", check_dir=False), name="assets")


@app.get("/{path:path}", include_in_schema=False)
def spa(path: str):
    """The page itself, at `/` only. The tabs are addressed by the URL's fragment, which never reaches the
    server, so no other path has a page behind it: every other path that no route above claimed is a 404,
    `/api`, `/API/...` and `/docs` included (they used to come back as this page, with a 200). Registered
    whether or not the frontend has been built, so that the rule does not depend on it."""
    index = STATIC / "index.html"
    if path == "" and index.is_file():
        # `no-cache`: the browser asks each time whether the page has changed. Its scripts carry a hash in
        # their names and can be kept for ever, but this file names them, and a browser that kept it went on
        # showing the page from before a rebuild (seen on 2026-11-25: the new tab appeared only on a hard reload).
        return FileResponse(index, headers={"Cache-Control": "no-cache"})
    raise HTTPException(404, "nothing here" if path else "dashboard not built: run `npm run build` in dashboard/")
