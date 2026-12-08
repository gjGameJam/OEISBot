"""oeisbot command line. Nothing here submits anything anywhere."""
from __future__ import annotations

import argparse
import contextlib
import random
import sys
from collections import Counter
from dataclasses import replace

from . import config, db
from .config import GiB


# The commands that run programs, rewrite the mirror or the runtimes, or contact oeis.org: one of them at
# a time (oeisbot.lock says why, command by command). `main` takes the writers' lock around each and
# refuses a second with a message naming the first. `snapshot` is among them although it runs nothing: it
# builds the pool from the mirror and *stores* it, and a pool read while `sync` is half way through
# rewriting the mirror would be kept. Everything else only reads, or writes one row to a database that
# serves concurrent writers already (`review set`), and is never refused. `daemon` takes the lock itself.
LOCKED = frozenset({"run", "attempt", "sync", "recheck", "fetch-bfiles", "setup", "snapshot"})


def _budgets(args) -> config.Budgets:
    b = config.DEFAULT_BUDGETS
    if getattr(args, "verify_s", None) is not None:
        b = replace(b, verify_wall_s=args.verify_s)
    if getattr(args, "extend_s", None) is not None:
        b = replace(b, extend_wall_s=args.extend_s)
    if getattr(args, "mem_gib", None) is not None:
        b = replace(b, mem_bytes=int(args.mem_gib * GiB))
    if getattr(args, "max_new", None) is not None:
        b = replace(b, max_new_terms=args.max_new)
    return b


def _add_budget_args(p):
    p.add_argument("--verify-s", type=float, help=f"seconds to reproduce all known terms (default {config.DEFAULT_BUDGETS.verify_wall_s:g})")
    p.add_argument("--extend-s", type=float, help=f"seconds to look for new terms (default {config.DEFAULT_BUDGETS.extend_wall_s:g})")
    p.add_argument("--mem-gib", type=float, help=f"memory cap per job (default {config.DEFAULT_BUDGETS.mem_bytes / GiB:g})")
    p.add_argument("--max-new", type=int, help="stop after this many new terms")


def cmd_setup(args):
    from .setup_tools import setup
    setup()


def cmd_sync(args):
    from .attempt import snapshot_after_sync
    from .ingest import oeisdata
    with db.connect() as conn:
        oeisdata.sync(conn, pull=not args.no_pull)
        snapshot_after_sync(conn)


def form_bucket(cands, rejected) -> str:
    """Which `stats --forms` row a sequence counts in, given what `pari.build_candidates` returned.

    A pure function so it can be tested: the inline version of this had a mis-filed bucket twice --
    once caught by a critic in history item 33, once by item 47's auditor, because `stats --forms` has
    never had a test and a wrong bucket looks exactly like a real measurement. Order matters: the
    reasons are not mutually exclusive on a multi-block entry, and the first match wins."""
    from .strategies import pari

    if cands:
        return cands[0].form
    if any("list-printing" in r.reason for r in rejected):
        return "list printer only (unsupported)"
    if any("another OEIS entry" in r.reason for r in rejected):
        return "calls another entry's helper (unrunnable)"
    if pari.rejected_as_conjectural(rejected):
        # its own bucket, because "no usable function" would be a lie for most of them: 5 of the 7
        # flagged parts define a perfectly good a(n) or predicate and are refused for what their
        # author said about the program, not for its shape (item 47)
        return "author calls it conjectural (refused)"
    if pari.rejected_as_real_rounding(rejected):
        # refused for what its arithmetic is, not for its shape (item 59)
        return "rounds a real-number result (refused)"
    return "no usable function (unsupported)"


def cmd_stats(args):
    from .ingest import oeisdata
    from .ingest.bfile import InconsistentTerms
    from .strategies import pari
    from .terms import KnownTerms

    conn = db.connect()
    counts = oeisdata.program_stats(conn)
    total = counts.pop("(total)", 0)
    print(f"{total} candidates (keyword 'more'), by program language present:")
    for lang, c in counts.most_common(15):
        print(f"  {lang:<14} {c:>6}  {100 * c / max(total, 1):5.1f}%")
    if args.forms:
        forms: Counter = Counter()
        for (a,) in conn.execute("SELECT a_number FROM sequences WHERE in_more = 1 AND program_langs LIKE '%pari%'"):
            entry = oeisdata.load_entry(a)
            if entry is None or not entry.data:
                continue
            known = KnownTerms(a, entry.offset, entry.data_values, "data")
            forms[form_bucket(*pari.build_candidates(entry, known))] += 1
        print("PARI-bearing candidates by the best supported program form:")
        for form, c in forms.most_common():
            print(f"  {form:<42} {c:>6}")


def _session_pool(conn, args):
    """The pool `oeisbot run` would pick from with default budgets (`--all` = the `--model` pool)."""
    from .attempt import session_pool
    return session_pool(conn, config.DEFAULT_BUDGETS, model=not args.pari, alpha=args.alpha)


def cmd_queue(args):
    conn = db.connect()
    pool, keep = _session_pool(conn, args)
    total_w = sum(c.weight for c in pool) or 1
    key = {"difficulty": lambda c: c.difficulty, "weight": lambda c: -c.weight, "a": lambda c: c.a_number}[args.sort]
    summary = keep.summary()
    print(f"{len(pool)} candidates; alpha={args.alpha}" + (f"; {summary}" if summary else ""))
    print(f"{'A-number':<9} {'difficulty':>10} {'pick %':>8}  {'programs':<24} name")
    for c in sorted(pool, key=key)[: args.limit]:
        print(f"{c.a_number:<9} {c.difficulty:>10.3f} {100 * c.weight / total_w:>8.4f}  {c.program_langs[:24]:<24} {c.name[:70]}")


def cmd_snapshot(args):
    from .attempt import pool_name, record_snapshot, session_pool
    conn = db.connect()
    for model in (False, True) if args.all else (False,):
        pool, keep = session_pool(conn, config.DEFAULT_BUDGETS, model=model)
        name = pool_name(model)
        sid = record_snapshot(conn, pool, model=model, budgets=config.DEFAULT_BUDGETS)
        kept = len(db.pick_snapshot_headers(conn, name))
        print(f"{name}: {len(pool)} candidates; " + (f"snapshot #{sid} stored ({kept} kept)" if sid is not None
              else f"unchanged since the newest of {kept} snapshots, nothing stored"))


def cmd_pick(args):
    from . import select
    conn = db.connect()
    pool, _ = _session_pool(conn, args)
    for c in select.pick(pool, args.k, random.Random(args.seed)):
        print(f"{c.a_number}  d={c.difficulty:.3f}  {c.program_langs:<20} {c.name[:80]}")


def _model(args):
    if not getattr(args, "model", False):
        return None
    from .model import LocalModel
    m = LocalModel()
    problem = m.available()
    if problem:
        raise SystemExit(f"--model: {problem}")
    return m


def cmd_attempt(args):
    from .attempt import attempt_sequence
    conn = db.connect()
    model = _model(args)
    for a in args.a_numbers:
        attempt_sequence(conn, a.upper(), _budgets(args), do_recheck=not args.no_recheck, model=model)


def cmd_run(args):
    from .attempt import run_session
    conn = db.connect()
    run_session(conn, args.n, _budgets(args), alpha=args.alpha, seed=args.seed, model=_model(args))


def cmd_recheck(args):
    from .attempt import ReleaseRefused, release_pending, retry_pending_rechecks
    conn = db.connect()
    if args.release is not None:
        try:
            release_pending(conn, args.release)
        except ReleaseRefused as e:
            raise SystemExit(f"not released: {e}")
        return
    if not db.pending_rechecks(conn):
        print("no wins are waiting for a re-check")
        return
    left = retry_pending_rechecks(conn)
    if left:
        raise SystemExit(f"{left} win(s) still waiting for a re-check")


def cmd_model_check(args):
    from .model import LocalModel
    m = LocalModel()
    problem = m.available()
    if problem:
        print(problem)
        raise SystemExit(1)
    reply = m.chat([{"role": "user", "content": "Reply with the single word: ready"}], max_tokens=10)
    print(f"{m.name} at {m.url} ({m.api}): {reply.strip()!r}")


def cmd_fetch_bfiles(args):
    from . import select
    from .ingest import bfile
    conn = db.connect()
    pool = sorted(select.candidates(conn, alpha=1.0, require_langs={"pari"} if args.pari else None),
                  key=lambda c: c.difficulty)
    done = 0
    for c in pool:
        if done >= args.limit:
            break
        row = conn.execute("SELECT bfile_status FROM sequences WHERE a_number = ?", (c.a_number,)).fetchone()
        if row["bfile_status"] in ("present", "absent"):
            continue
        try:
            bf = bfile.fetch(c.a_number)
        except Exception as e:
            db.update_bfile_info(conn, c.a_number, "error")
            print(f"{c.a_number}: error {e}")
            continue
        if bf is None:
            db.update_bfile_info(conn, c.a_number, "absent")
        else:
            last = bf.values[bf.last_index]
            db.update_bfile_info(conn, c.a_number, "present", len(bf.values), bf.last_index, len(str(abs(last))))
        new_row = conn.execute("SELECT * FROM sequences WHERE a_number = ?", (c.a_number,)).fetchone()
        db.set_difficulty(conn, c.a_number, select.difficulty(new_row))
        done += 1
        print(f"{c.a_number}: {'no b-file' if bf is None else f'{len(bf.values)} terms to a({bf.last_index})'}")


def cmd_attempts(args):
    conn = db.connect()
    q = "SELECT * FROM attempts"
    params: list = []
    if args.failure:
        q += " WHERE failure_mode = ?"
        params.append(args.failure)
    q += " ORDER BY id DESC LIMIT ?"
    params.append(args.limit)
    for r in conn.execute(q, params):
        print(f"#{r['id']:<5} {r['a_number']} {r['strategy']:<16} {r['outcome']:<10} {r['failure_mode'] or '':<22} "
              f"new={r['new_terms']:<3} {(r['runtime_s'] or 0):7.1f}s  {(r['detail'] or '')[:70]}")
    print("\nfailure modes:", dict(conn.execute("SELECT failure_mode, COUNT(*) FROM attempts GROUP BY failure_mode").fetchall()))


def cmd_dashboard(args):
    import threading

    import uvicorn
    from .dashboard import app as dashboard_app
    from .dashboard.app import STATIC, app, warm_live_pool

    # The server answers only to the names it is known by (dashboard.app.ALLOWED_HOSTS). The address it is
    # asked to bind to is one of them; a wildcard address is reachable under names nobody can list, so the
    # check is off for it, and said so.
    import ipaddress

    host = args.host.strip().lower().strip("[]")    # a bind address, not a Host header: "::1" has no brackets
    try:
        wildcard = ipaddress.ip_address(host).is_unspecified       # 0.0.0.0 and :: however they are spelled
    except ValueError:
        wildcard = host in ("", "0")
    if wildcard:
        dashboard_app.ALLOWED_HOSTS = None
        print(f"warning: --host {args.host} listens on every interface; the Host check is off and the dashboard "
              "has no authentication")
    elif dashboard_app.ALLOWED_HOSTS is not None:
        dashboard_app.ALLOWED_HOSTS.add(host)

    def warm():
        try:
            warm_live_pool("pari")
        except Exception as e:      # noqa: BLE001 -- the tab reports its own error when it is opened
            print(f"Pick map warm-up failed: {type(e).__name__}: {e}")

    if not STATIC.is_dir():
        print("dashboard not built: run `npm install` and `npm run build` in dashboard/ (API still available)")
    print(f"OEISBot dashboard on http://{args.host}:{args.port} (it reads; its To submit page can mark, check "
          "and close a review, and submits nothing)")
    # build the Pick map's pool now, so the first visit to that tab does not wait the several seconds it takes
    threading.Thread(target=warm, daemon=True).start()
    # proxy_headers off: uvicorn would otherwise take the client's address from X-Forwarded-For whenever
    # FORWARDED_ALLOW_IPS trusts the peer, and the server's writes are accepted by client address
    # (dashboard.app.WRITE_CLIENTS). There is no proxy in front of this server; the socket's peer is the client.
    uvicorn.run(app, host=args.host, port=args.port, log_level="warning", proxy_headers=False)


def daemon_window_default() -> str:
    from .daemon import DEFAULT_WINDOW
    return DEFAULT_WINDOW


def cmd_daemon(args):
    """Not in LOCKED: the daemon takes the writers' lock itself, under its own name and for its whole
    window, and `--stop` / `--status` must work while it holds it."""
    from . import daemon
    return daemon.command(args)


def review_block(r) -> str:
    """The three-line identity of a review, the same facts the dashboard inbox shows (item 51):
    what sequence, what the addition is and where it came from, then status bookkeeping."""
    n = r["new_terms"] if r["new_terms"] is not None else r["last_new_index"] - r["first_new_index"] + 1
    return (f"#{r['id']:<4} {r['a_number']}  {r['status']:<10} {r['name'] or '(name not synced)'}\n"
            f"      {n} new term{'' if n == 1 else 's'}, a({r['first_new_index']})..a({r['last_new_index']}), "
            f"from {r['program_origin'] or r['strategy']}, attempt #{r['attempt_id']}\n"
            f"      {r['artifact_path']}  {r['note'] or ''}".rstrip())


def cmd_review(args):
    conn = db.connect()
    if args.action == "list":
        for r in db.review_rows(conn):
            print(review_block(r))
    elif args.action == "check":
        return _review_check(conn, args.id)
    else:
        try:
            if args.status == "published" and not args.force:
                # the same two conditions the dashboard's button has: the stored live check says `live`,
                # and the local mirror has the terms. `--force` is the hand override, and says what it skips
                from . import livecheck
                db.publish_review(conn, args.id, behind=livecheck.mirror_behind, note=args.note)
            else:
                db.set_review_status(conn, args.id, args.status, args.note)
        except db.NotMigrated as e:
            raise SystemExit(f"review #{args.id} not changed: {e}")
        except KeyError:
            raise SystemExit(f"no review {args.id}")
        except ValueError as e:
            hint = (" (`--force` closes it anyway: the sequence then returns to the draw with whatever known terms "
                    "the local mirror has)" if args.status == "published" and not args.force else "")
            raise SystemExit(f"review #{args.id} not changed: {e}{hint}")
        print(f"review #{args.id} -> {args.status}")


def _review_check(conn, review_id: int) -> int:
    """`oeisbot review check ID`: ask oeis.org whether the review's new terms are published, and store the
    answer. It makes requests, so it takes the writers' lock, here and not in `main`: the lock there is
    keyed on the top-level command, and `review list` and `review set` must go on working while a
    daemon runs."""
    from . import livecheck, lock
    try:
        with lock.writer("review check"):
            verdict = livecheck.check_review(conn, review_id)
    except lock.Held as e:
        raise SystemExit(str(e))
    except OSError as e:
        raise SystemExit(f"review #{review_id} not checked: could not open the writers' lock "
                         f"{lock.lock_path()} ({type(e).__name__}: {e})")
    except (livecheck.Unreadable, db.NotMigrated) as e:
        raise SystemExit(f"review #{review_id} not checked: {e}")
    except KeyError:
        raise SystemExit(f"no review {review_id}")
    print(f"review #{review_id}: {verdict.state} ({verdict.detail})")
    for note in verdict.notes:
        print(f"  note: {note}")
    return 0


def main(argv: list[str] | None = None) -> int:
    sys.set_int_max_str_digits(0)
    p = argparse.ArgumentParser(prog="oeisbot", description=__doc__)
    sub = p.add_subparsers(dest="cmd", required=True)

    sub.add_parser("setup", help="install sandbox runtimes, grant sandbox access, create the database").set_defaults(fn=cmd_setup)

    s = sub.add_parser("sync", help="git pull oeisdata and rebuild the candidate table")
    s.add_argument("--no-pull", action="store_true")
    s.set_defaults(fn=cmd_sync)

    s = sub.add_parser("stats", help="program languages among candidates")
    s.add_argument("--forms", action="store_true", help="also classify PARI program forms (slower)")
    s.set_defaults(fn=cmd_stats)

    for name, fn, help_ in (("queue", cmd_queue, "candidates with difficulty and pick probability"),
                            ("pick", cmd_pick, "weighted random pick")):
        s = sub.add_parser(name, help=help_)
        s.add_argument("--alpha", type=float, default=1.0)
        s.add_argument("--all", dest="pari", action="store_false",
                       help="the `run --model` pool: include sequences without a PARI program")
        if name == "queue":
            s.add_argument("--limit", type=int, default=40)
            s.add_argument("--sort", choices=["difficulty", "weight", "a"], default="difficulty")
        else:
            s.add_argument("-k", type=int, default=10)
            s.add_argument("--seed", type=int)
        s.set_defaults(fn=fn)

    s = sub.add_parser("snapshot", help="record the pick pool for the dashboard's Pick map (a session and a sync do this too)")
    s.add_argument("--all", action="store_true", help="also the `run --model` pool")
    s.set_defaults(fn=cmd_snapshot)

    s = sub.add_parser("attempt", help="attempt specific sequences")
    s.add_argument("a_numbers", nargs="+")
    s.add_argument("--no-recheck", action="store_true", help="skip the oeis.org re-check (testing only)")
    s.add_argument("--model", action="store_true", help="fall back to local-model code generation")
    _add_budget_args(s)
    s.set_defaults(fn=cmd_attempt)

    s = sub.add_parser("run", help="pick and attempt sequences")
    s.add_argument("-n", type=int, default=5,
                   help=f"how many sequences to attempt (capped at {config.DEFAULT_BUDGETS.session_attempt_cap}; "
                        "the session log says so when it bites)")
    s.add_argument("--alpha", type=float, default=1.0)
    s.add_argument("--seed", type=int)
    s.add_argument("--model", action="store_true", help="also pick sequences without PARI and use the local model")
    _add_budget_args(s)
    s.set_defaults(fn=cmd_run)

    s = sub.add_parser("recheck", help="retry the oeis.org re-check of wins left as recheck_pending")
    s.add_argument("--release", type=int, metavar="ATTEMPT_ID",
                   help="give up on one pending win whose saved result can no longer be read, so its sequence "
                        "can be attempted again; refused while the saved result still loads")
    s.set_defaults(fn=cmd_recheck)

    sub.add_parser("model-check", help="check the local model server").set_defaults(fn=cmd_model_check)

    s = sub.add_parser("fetch-bfiles", help="prefetch b-files for the easiest candidates (1 request/s)")
    s.add_argument("--limit", type=int, default=100)
    s.add_argument("--all", dest="pari", action="store_false")
    s.set_defaults(fn=cmd_fetch_bfiles)

    s = sub.add_parser("attempts", help="recent attempts")
    s.add_argument("--limit", type=int, default=30)
    s.add_argument("--failure")
    s.set_defaults(fn=cmd_attempts)

    s = sub.add_parser("dashboard", help="web dashboard (reads; three review writes; submits nothing)")
    s.add_argument("--host", default="127.0.0.1")
    s.add_argument("--port", type=int, default=8765)
    s.set_defaults(fn=cmd_dashboard)

    s = sub.add_parser("daemon", help="run sessions back to back, unattended, inside a nightly window")
    s.add_argument("--window", default=daemon_window_default(),
                   help="local hours it may run in, HH:MM-HH:MM (default %(default)s), or `always`")
    s.add_argument("--no-sync", action="store_true", help="do not pull the mirror before the first session")
    s.add_argument("--stop", action="store_true",
                   help="ask the running daemon to stop: it interrupts the run in hand, retiring nothing")
    s.add_argument("--status", action="store_true", help="say whether a daemon is running and what it is doing")
    s.add_argument("--arm", action="store_true",
                   help="allow the daemon to run nights here. Until this is done, by a person, a start does nothing")
    s.add_argument("--disarm", action="store_true", help="take that back: the next start does nothing")
    s.add_argument("--task-xml", nargs="?", const="-", metavar="FILE",
                   help="write a Task Scheduler definition to FILE (UTF-16, as it declares) that starts the daemon "
                        "when the window opens and wakes the machine for it; without FILE, print it. You import it "
                        "yourself (docs/daemon.md)")
    s.set_defaults(fn=cmd_daemon)

    s = sub.add_parser("review", help="review inbox")
    rs = s.add_subparsers(dest="action", required=True)
    rs.add_parser("list")
    st = rs.add_parser("set")
    st.add_argument("id", type=int)
    st.add_argument("status", choices=list(db.REVIEW_STATUSES))
    st.add_argument("--note")
    st.add_argument("--force", action="store_true",
                    help="with `published`: close the review without the live check saying `live` and without "
                         "the local mirror having the terms")
    ck = rs.add_parser("check", help="ask oeis.org whether a review's new terms are published, and store the answer")
    ck.add_argument("id", type=int)
    s.set_defaults(fn=cmd_review)

    args = p.parse_args(argv)
    if args.cmd not in LOCKED:
        return args.fn(args) or 0       # `daemon` says how it ended (130: ended at once; 1: a fault)
    from . import lock
    # entered apart from the body, so that only a failure to *take* the lock is turned into a message:
    # an OSError the command itself raises must stay what it is
    with contextlib.ExitStack() as held:
        try:
            held.enter_context(lock.writer(args.cmd))
        except lock.Held as e:
            raise SystemExit(str(e))
        except OSError as e:
            raise SystemExit(f"`oeisbot {args.cmd}` not started: could not open the writers' lock "
                             f"{lock.lock_path()} ({type(e).__name__}: {e})")
        args.fn(args)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
