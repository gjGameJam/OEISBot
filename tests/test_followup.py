"""The longer run a result may get, and the other decisions of 2026-12-08.

The user's words: "If a term is found for a sequence, it should still search that sequence for more terms
if they exist." A sequence with an open review used to be out of every draw for as long as the review
stood. Now a result whose run stopped for lack of time gets one longer run per budget
(`db.followup_reviews`), the daemon starts one a night (`Daemon.followup`), and what it finds replaces the
review's result or is recorded `superseded` (`attempt._resolve`, `db.replace_review_result`).

Also here: the README's memory and "Searched to" lines, and the Review inbox's two warnings. No test in
this module launches the sandbox, so none is skipped without the runtime.
"""
from __future__ import annotations

import json
from datetime import timedelta

import pytest

from oeisbot import artifact, attempt, config, daemon, db, submission
from oeisbot.config import Budgets
from oeisbot.ingest import bfile, oeisdata
from oeisbot.sandbox import RunResult, Status
from oeisbot.strategies import pari
from oeisbot.terms import KnownTerms, Program
from oeisbot.verify import AttemptResult, Stop, TermRecord

from .test_daemon import Night, add_attempt, at, fresh_sync, home  # noqa: F401 -- `home` is a fixture
from .test_reviews_partB import OLD_REVIEWS

A = "A000001"
LONG = daemon.TIERS[-1].budgets
BASE = daemon.TIERS[0].budgets


def a_result(last_new: int, *, wrong_at: int | None = None, stop: Stop = Stop.EXTEND_BUDGET, sha: str = "p",
             language: str = "python", strategy: str = "python:test", scan_reached: int | None = None,
             job_peak: int = 50_000_000) -> AttemptResult:
    """A verified run of A000001 (known a(0), a(1)) with new terms a(2)..a(last_new), a(n) = n * n."""
    known = KnownTerms(A, 0, {0: 0, 1: 1}, "bfile")
    prog = Program(language, sha, origin="test", strategy=strategy)
    recs = [TermRecord(n, n * n + (1 if n == wrong_at else 0), 0.1 * n, 0.1 * n, n, 8_000_000, 0.1, 0.1, 1,
                       "known" if n < 2 else "new") for n in range(last_new + 1)]
    run = RunResult(Status.STOPPED, 1, 3.0, 2.5, job_peak, 1 << 30, "stop")
    return AttemptResult(prog, known, "extended", stop, "detail", True, 2, recs, [], run, verified_at_s=0.2,
                         scan_reached=scan_reached)


@pytest.fixture
def conn(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "ROOT", tmp_path)
    monkeypatch.setattr(config, "ARTIFACTS", tmp_path / "artifacts")
    monkeypatch.setattr(config, "DATA", tmp_path / "data")
    c = db.connect(tmp_path / "t.sqlite3")
    db.upsert_sequences(c, [db.SequenceRow(A, "Test sequence", 0, "nonn,more", 2, 3, "pari", 0, False)])
    yield c
    c.close()


def a_review(conn, last_new: int = 3, *, stop: Stop = Stop.EXTEND_BUDGET, extend_s: float = 1800, extra=None) -> int:
    """A win with its artifact folder and its review, as `_resolve` leaves one."""
    result = a_result(last_new, stop=stop, sha=f"first-{last_new}")
    aid = db.record_attempt(conn, result, started_at=db.now(), outcome="recheck_pending",
                            extra={"extend_wall_s": extend_s, "recheck": "not done yet", **(extra or {})})
    attempt._resolve(conn, result, aid, "Test sequence", Budgets(), True, "still new")
    return conn.execute("SELECT id FROM reviews WHERE attempt_id = ?", (aid,)).fetchone()[0]


def review_row(conn, rid: int) -> dict:
    return dict(conn.execute("SELECT * FROM reviews WHERE id = ?", (rid,)).fetchone())


def attempt_row(conn, aid: int) -> dict:
    row = dict(conn.execute("SELECT * FROM attempts WHERE id = ?", (aid,)).fetchone())
    row["extra"] = json.loads(row["extra"] or "{}")
    return row


def longer_run(conn, last_new: int, **kw) -> tuple[AttemptResult, int]:
    result = a_result(last_new, sha=f"longer-{last_new}", **kw)
    aid = db.record_attempt(conn, result, started_at=db.now(), outcome="recheck_pending",
                            extra={"extend_wall_s": 10800, "followup_of": 1, "recheck": "not done yet"})
    return result, aid


def waiting(conn, extend_s: float = 10800) -> list[int]:
    return [r["id"] for r in db.followup_reviews(conn, extend_s)]


# ------------------------------------------------------------------ which results get a longer run

@pytest.mark.parametrize("stop, listed", [
    (Stop.EXTEND_BUDGET, True), (Stop.INFEASIBLE, True), (Stop.INTERRUPTED, True),
    (Stop.MAX_NEW_TERMS, False), (Stop.FINISHED, False), (Stop.ENDED_IN_ERROR, False), (Stop.OVER_PREDICTION, False),
])
def test_only_a_run_that_stopped_for_lack_of_time_gets_a_longer_one(conn, stop, listed):
    rid = a_review(conn, stop=stop)
    assert waiting(conn) == ([rid] if listed else [])
    assert set(db.FOLLOWUP_STOPS) == {"extend_budget", "infeasible", "interrupted"}


def test_an_infeasible_verdict_reached_on_memory_alone_gains_nothing_from_time(conn):
    rid = a_review(conn, stop=Stop.INFEASIBLE, extra={"infeasible_on": "memory"})
    assert waiting(conn) == []
    for on in ("time", "time+memory"):
        conn.execute("UPDATE attempts SET extra = json_set(extra, '$.infeasible_on', ?)", (on,))
        assert waiting(conn) == [rid]
    conn.execute("UPDATE attempts SET extra = json_remove(extra, '$.infeasible_on')")   # a row from before item 51
    assert waiting(conn) == [rid]


def test_the_longer_run_must_be_longer_than_the_one_that_found_the_result(conn):
    rid = a_review(conn, extend_s=1800)
    assert waiting(conn, 1800) == [] and waiting(conn, 1800.5) == [rid]
    row = db.followup_reviews(conn, 10800)[0]
    assert row["prior_extend_s"] == 1800 and row["a_number"] == A and row["last_new_index"] == 3


@pytest.mark.parametrize("change", [
    "UPDATE reviews SET status = 'reviewing'", "UPDATE reviews SET status = 'submitted'",
    "UPDATE reviews SET status = 'rejected'", "UPDATE reviews SET status = 'published'",
    "UPDATE sequences SET in_more = 0", "UPDATE reviews SET live_state = 'live'",
    "UPDATE reviews SET live_state = 'partly_live'", "UPDATE reviews SET live_state = 'disagrees'",
    "UPDATE attempts SET extra = 'not json'", "UPDATE attempts SET extra = json_remove(extra, '$.extend_wall_s')",
])
def test_a_result_somebody_started_on_or_oeis_caught_up_with_is_left_alone(conn, change):
    rid = a_review(conn)
    assert waiting(conn) == [rid]
    with conn:
        conn.execute(change)
    assert waiting(conn) == []


def test_a_result_still_new_by_the_live_check_is_listed(conn):
    rid = a_review(conn)
    db.set_review_live(conn, rid, "still_new", None)
    assert waiting(conn) == [rid]


def test_a_win_waiting_for_its_recheck_holds_the_longer_run_back(conn):
    rid = a_review(conn)
    longer_run(conn, 5)                              # recorded `recheck_pending`, not resolved
    assert waiting(conn) == []
    with conn:
        conn.execute("DELETE FROM attempts WHERE outcome = 'recheck_pending'")
    assert waiting(conn) == [rid]


def test_each_result_gets_one_longer_run_per_budget_and_a_run_cut_short_is_tried_again(conn):
    rid = a_review(conn)
    now = at("2026-12-08 22:00:00")
    cut = add_attempt(conn, A, when=now, mode="interrupted", outcome="failed", verified=0, budgets=LONG)
    assert waiting(conn) == [rid]                    # the window closed on it: it says nothing
    short = add_attempt(conn, A, when=now, mode="extend_budget", budgets=BASE)
    assert waiting(conn) == [rid]                    # a run at the old budget is not the longer run
    add_attempt(conn, A, when=now, mode="extend_budget", budgets=LONG)
    assert waiting(conn) == []                       # tried at this budget: once is all it gets
    assert waiting(conn, LONG.extend_wall_s * 4) == [rid]      # ... and a larger budget is another question
    assert cut < short


@pytest.mark.parametrize("reason, tried", [
    ("bfile_error", False), ("daemon_error", False), ("open_review", False), ("recheck_pending", False),
    ("no_supported_program", True), ("all_programs_dead_ends", True), ("no_more_keyword", True),
])
def test_a_skip_counts_as_tried_only_when_it_says_the_sequence_had_nothing_to_run(conn, reason, tried):
    rid = a_review(conn)
    db.record_skip(conn, A, "pari", reason, "detail")
    assert waiting(conn) == ([] if tried else [rid])


def test_a_row_from_before_the_result_says_nothing_about_a_longer_run(conn):
    add_attempt(conn, A, when=at("2026-12-01 22:00:00"), mode="extend_budget", budgets=LONG)
    db.record_skip(conn, A, "pari", "no_supported_program", "detail")
    rid = a_review(conn)
    assert waiting(conn) == [rid]


def test_the_oldest_result_comes_first(conn):
    db.upsert_sequences(conn, [db.SequenceRow("A000002", "Other", 0, "nonn,more", 2, 3, "pari", 0, False)])
    first = a_review(conn)
    other = db.record_attempt(conn, a_result(3, sha="other"), started_at=db.now(), extra={"extend_wall_s": 1800})
    with conn:
        conn.execute("UPDATE attempts SET a_number = 'A000002' WHERE id = ?", (other,))
    second = db.add_review(conn, "A000002", other, "artifacts/A000002/attempt-x", 2, 3)
    assert waiting(conn) == [first, second]


def test_the_question_can_be_asked_of_a_database_that_is_not_migrated(conn):
    rid = a_review(conn)
    conn.executescript("ALTER TABLE reviews RENAME TO r2; " + OLD_REVIEWS + "; INSERT INTO reviews SELECT id, a_number, "
                       "attempt_id, artifact_path, first_new_index, last_new_index, status, note, created_at, updated_at "
                       "FROM r2; DROP TABLE r2;")
    assert not db.reviews_migrated(conn) and waiting(conn) == [rid]


# ------------------------------------------------------------------ what a longer run's result does

def test_a_longer_result_that_agrees_replaces_the_one_on_the_review(conn, tmp_path):
    rid = a_review(conn)
    before = review_row(conn, rid)
    db.set_review_live(conn, rid, "still_new", None)
    result, aid = longer_run(conn, 6)
    said: list[str] = []
    rel = attempt._resolve(conn, result, aid, "Test sequence", Budgets(), True, "still new", said.append)

    after = review_row(conn, rid)
    assert rel is not None and (tmp_path / rel / "README.md").is_file()
    assert (after["attempt_id"], after["artifact_path"], after["first_new_index"], after["last_new_index"]) == (aid, rel, 2, 6)
    assert (after["status"], after["created_at"]) == ("new", before["created_at"])
    # the stored answer was about the old range
    assert (after["live_checked_at"], after["live_state"], after["live_last_index"]) == (None, None, None)
    assert after["note"] == (f"replaced by a longer run (attempt #{aid}, a(2)..a(6)); it held attempt "
                             f"#{before['attempt_id']}, a(2)..a(3)")
    assert attempt_row(conn, aid)["outcome"] == "extended" and attempt_row(conn, aid)["artifact_path"] == rel
    old = attempt_row(conn, before["attempt_id"])
    assert old["outcome"] == "superseded" and old["extra"]["superseded_by"] == aid
    assert (tmp_path / before["artifact_path"]).is_dir()         # the old folder is kept
    assert any(f"review #{rid} now holds this longer result, a(2)..a(6)" in s for s in said)
    assert conn.execute("SELECT COUNT(*) FROM reviews").fetchone()[0] == 1
    assert waiting(conn) == []                       # found with 10800 s: not longer than itself


def test_a_note_already_on_the_review_is_kept_above_the_new_line(conn):
    rid = a_review(conn)
    db.set_review_status(conn, rid, "new", "checked by hand up to a(3)")
    result, aid = longer_run(conn, 4)
    attempt._resolve(conn, result, aid, "Test sequence", Budgets(), True, "still new")
    assert review_row(conn, rid)["note"].startswith("checked by hand up to a(3)\nreplaced by a longer run (attempt #")


@pytest.mark.parametrize("last_new", [2, 3])
def test_a_run_that_reaches_no_further_adds_nothing(conn, tmp_path, last_new):
    rid = a_review(conn)
    before = review_row(conn, rid)
    result, aid = longer_run(conn, last_new)
    said: list[str] = []
    assert attempt._resolve(conn, result, aid, "Test sequence", Budgets(), True, "still new", said.append) is None
    assert review_row(conn, rid) == before
    row = attempt_row(conn, aid)
    assert row["outcome"] == "superseded" and row["artifact_path"] is None
    assert row["extra"]["recheck"] == (f"still new; review #{rid} already holds a(2)..a(3) and this run reached "
                                       f"a({last_new}): nothing to add")
    assert not (tmp_path / "artifacts" / A / f"attempt-{aid}").exists()
    assert said == [row["extra"]["recheck"].removeprefix("still new; ")]
    assert attempt_row(conn, before["attempt_id"])["outcome"] == "extended"


def test_two_verified_runs_that_disagree_are_an_alarm_and_the_review_keeps_its_result(conn, tmp_path):
    rid = a_review(conn)
    before = review_row(conn, rid)
    result, aid = longer_run(conn, 6, wrong_at=3)    # a(3) differs from the review's own a(3)
    said: list[str] = []
    assert attempt._resolve(conn, result, aid, "Test sequence", Budgets(), True, "still new", said.append) is None
    assert review_row(conn, rid) == before
    row = attempt_row(conn, aid)
    assert row["outcome"] == "superseded" and "DISAGREES with review #1 at a(3)" in row["extra"]["recheck"]
    assert "neither result is to be trusted" in said[0]
    assert "9" not in said[0].replace("a(3)", "") and "10" not in said[0]      # indices, never a term's value
    assert not (tmp_path / "artifacts" / A / f"attempt-{aid}").exists()


@pytest.mark.parametrize("status", ["reviewing", "submitted"])
def test_a_review_somebody_has_started_on_keeps_its_result(conn, status):
    rid = a_review(conn)
    db.set_review_status(conn, rid, status)
    before = review_row(conn, rid)
    result, aid = longer_run(conn, 6)
    assert attempt._resolve(conn, result, aid, "Test sequence", Budgets(), True, "still new") is None
    assert review_row(conn, rid) == before
    assert attempt_row(conn, aid)["extra"]["recheck"] == f"still new; review #{rid} is `{status}` and keeps its result"


def test_a_review_whose_own_folder_is_gone_has_nothing_to_compare_with_and_is_replaced(conn, tmp_path):
    import shutil
    rid = a_review(conn)
    shutil.rmtree(tmp_path / review_row(conn, rid)["artifact_path"])
    result, aid = longer_run(conn, 6, wrong_at=3)
    assert attempt._resolve(conn, result, aid, "Test sequence", Budgets(), True, "still new") is not None
    assert review_row(conn, rid)["attempt_id"] == aid


def test_terms_oeis_already_has_are_superseded_as_before_whatever_the_review_holds(conn):
    rid = a_review(conn)
    before = review_row(conn, rid)
    result, aid = longer_run(conn, 6)
    assert attempt._resolve(conn, result, aid, "Test sequence", Budgets(), False, "already on oeis.org") is None
    assert review_row(conn, rid) == before
    assert attempt_row(conn, aid)["extra"]["recheck"] == "already on oeis.org"


def test_a_win_with_no_open_review_still_opens_one(conn):
    rid = a_review(conn)
    assert review_row(conn, rid)["status"] == "new" and review_row(conn, rid)["note"] is None
    assert attempt_row(conn, review_row(conn, rid)["attempt_id"])["outcome"] == "extended"


# ------------------------------------------------------------------ db.replace_review_result on its own

def an_attempt(conn, sha: str) -> int:
    return db.record_attempt(conn, a_result(6, sha=sha), started_at=db.now(), outcome="recheck_pending",
                             extra={"recheck": "not done yet"})


def test_the_replacement_reads_the_review_inside_its_own_transaction(conn):
    """`review set` takes no lock: the review can move between the decision and the write."""
    rid = a_review(conn)
    before = review_row(conn, rid)
    aid = an_attempt(conn, "x")
    db.set_review_status(conn, rid, "reviewing")
    assert db.replace_review_result(conn, rid, aid, "artifacts/x", 2, 6, "still new") is False
    assert {**review_row(conn, rid), "status": "new", "updated_at": before["updated_at"]} == before
    row = attempt_row(conn, aid)
    assert row["outcome"] == "superseded" and row["artifact_path"] == "artifacts/x"
    assert row["extra"]["recheck"] == f"still new; not put on a review: review #{rid} is `reviewing`"
    assert attempt_row(conn, before["attempt_id"])["outcome"] == "extended"


@pytest.mark.parametrize("last, why", [(3, "review #1 already reaches a(3)"), (2, "review #1 already reaches a(3)")])
def test_the_replacement_is_refused_for_a_result_that_reaches_no_further(conn, last, why):
    rid = a_review(conn)
    before = review_row(conn, rid)
    aid = an_attempt(conn, "x")
    assert db.replace_review_result(conn, rid, aid, "artifacts/x", 2, last, "still new") is False
    assert review_row(conn, rid) == before and why in attempt_row(conn, aid)["extra"]["recheck"]


def test_the_replacement_of_a_review_that_does_not_exist_changes_no_review(conn):
    aid = an_attempt(conn, "x")
    assert db.replace_review_result(conn, 99, aid, "artifacts/x", 2, 6, "still new") is False
    assert conn.execute("SELECT COUNT(*) FROM reviews").fetchone()[0] == 0
    assert "no such review" in attempt_row(conn, aid)["extra"]["recheck"]


def test_the_replacement_works_on_a_table_from_before_the_migration(conn):
    rid = a_review(conn)
    conn.executescript("ALTER TABLE reviews RENAME TO r2; " + OLD_REVIEWS + "; INSERT INTO reviews SELECT id, a_number, "
                       "attempt_id, artifact_path, first_new_index, last_new_index, status, note, created_at, updated_at "
                       "FROM r2; DROP TABLE r2;")
    aid = an_attempt(conn, "x")
    assert db.replace_review_result(conn, rid, aid, "artifacts/x", 2, 6, "still new") is True
    assert review_row(conn, rid)["last_new_index"] == 6


def test_an_old_attempt_whose_extra_was_edited_out_of_shape_is_still_marked(conn):
    rid = a_review(conn)
    old = review_row(conn, rid)["attempt_id"]
    with conn:
        conn.execute("UPDATE attempts SET extra = '[1, 2]' WHERE id = ?", (old,))
    aid = an_attempt(conn, "x")
    assert db.replace_review_result(conn, rid, aid, "artifacts/x", 2, 6, "still new") is True
    row = attempt_row(conn, old)
    assert row["outcome"] == "superseded" and row["extra"] == {"superseded_by": aid, "extra_was": "[1, 2]"}


def test_one_sequence_is_one_win_after_a_replacement(conn):
    """`dashboard.app.WIN` counts `extended` rows: the replaced run must stop being one."""
    from oeisbot.dashboard import app
    rid = a_review(conn)
    result, aid = longer_run(conn, 6)
    attempt._resolve(conn, result, aid, "Test sequence", Budgets(), True, "still new")
    wins = conn.execute(f"SELECT a.id, a.new_terms FROM attempts a WHERE {app.WIN}").fetchall()
    assert [tuple(w) for w in wins] == [(aid, 5)] and review_row(conn, rid)["attempt_id"] == aid


# ------------------------------------------------------------------ the gate in attempt_sequence

class _Entry:
    keywords = ("nonn", "more")


def gate(conn, monkeypatch, **kw) -> str:
    """Which gate an attempt of A000001 stops at, with the network standing in for "it got past them"."""
    monkeypatch.setattr(oeisdata, "load_entry", lambda a: _Entry())

    def no_network(a):
        raise OSError("past the gates")
    monkeypatch.setattr(bfile, "fetch", no_network)
    return attempt.attempt_sequence(conn, A, log=lambda m: None, **kw).skipped


def test_only_the_named_followup_passes_the_open_review_gate(conn, monkeypatch):
    rid = a_review(conn)
    assert gate(conn, monkeypatch) == "open_review"
    assert gate(conn, monkeypatch, followup=rid + 1) == "open_review"
    assert gate(conn, monkeypatch, followup=rid) == "bfile_error"
    db.set_review_status(conn, rid, "reviewing")
    assert gate(conn, monkeypatch, followup=rid) == "open_review"


def test_a_followup_still_waits_behind_a_pending_recheck(conn, monkeypatch):
    rid = a_review(conn)
    longer_run(conn, 5)
    assert gate(conn, monkeypatch, followup=rid) == "recheck_pending"


def test_a_session_passes_the_followup_to_its_pick_and_to_no_other(conn, monkeypatch):
    seen: list[tuple] = []

    def fake(c, a, budgets, **kw):
        seen.append((a, kw["followup"]))
        return attempt.SequenceReport(a)
    monkeypatch.setattr(attempt, "attempt_sequence", fake)
    from oeisbot import setup_tools
    monkeypatch.setattr(setup_tools, "runtime_versions", lambda: {"gp_version": "unknown", "sandbox_python_version": "unknown"})
    attempt.run_session(conn, 5, a_numbers=[A, "A000002"], followup={A: 7}, log=lambda m: None)
    attempt.run_session(conn, 5, a_numbers=[A], log=lambda m: None)
    assert seen == [(A, 7), ("A000002", None), (A, None)]


# ------------------------------------------------------------------ the daemon's one a night

class FollowNight(Night):
    """A `Night` whose sessions of one named pick are recorded apart, and write the row a real one would."""

    def __init__(self, conn, **kw):
        super().__init__(conn, **kw)
        self.followups: list[dict] = []
        self.followup_error: Exception | None = None
        # `run` sets this; the tests that call `followup` by itself need the window to close too
        self.window_end = self.window.ends_at(self.now())

    def run_session(self, budgets, **kw):
        if "a_numbers" not in kw:
            return super().run_session(budgets, **kw)
        if self.followup_error is not None:
            raise self.followup_error
        sid = db.start_session(self.conn, note=kw["note"])
        (a,) = kw["a_numbers"]
        assert kw["may_start"]() and not kw["should_stop"]() and kw["snapshot"] is False
        kw["before_attempt"](a)
        add_attempt(self.conn, a, when=self.clock, mode="extend_budget", session=sid, budgets=budgets,
                    extra={"followup_of": kw["followup"][a]}, call=f"f{sid}")
        self.clock += timedelta(seconds=budgets.extend_wall_s)
        db.finish_session(self.conn, sid)
        self.followups.append({"a": a, "tier": self.tier_of(budgets), "followup": kw["followup"], "note": kw["note"],
                               "sessions_before": len(self.sessions)})
        return sid


def result_waiting(conn) -> int:
    db.upsert_sequences(conn, [db.SequenceRow(A, "Test sequence", 0, "nonn,more", 2, 3, "pari", 0, False)])
    aid = add_attempt(conn, A, when=at("2026-12-01 22:00:00"), mode="extend_budget", outcome="extended", budgets=BASE)
    return db.add_review(conn, A, aid, f"artifacts/{A}/attempt-{aid}", 2, 3)


def test_a_night_starts_with_one_longer_run_at_the_top_tier(home):
    conn, _ = home
    fresh_sync(conn, at("2026-12-08 21:00:00"))
    rid = result_waiting(conn)
    night = FollowNight(conn, sync=False, start="2026-12-08 22:00:00")
    night.run()
    (f,) = night.followups
    assert (f["a"], f["tier"], f["followup"], f["sessions_before"]) == (A, "long", {A: rid}, 0)
    assert f["note"] == f"daemon=1 tier=long followup=review#{rid}"
    assert night.sessions and night.sessions[0]["tier"] == "base"        # the ordinary sessions follow
    assert any(f"a longer run for {A} (review #{rid}, a(2)..a(3) found with 1800 s), at tier long" in line
               for line in night.lines)
    assert review_row(conn, rid)["status"] == "new"                      # the daemon moves no review


def test_a_night_with_no_result_waiting_runs_as_it_always_did(home):
    conn, _ = home
    fresh_sync(conn, at("2026-12-08 21:00:00"))
    night = FollowNight(conn, sync=False, start="2026-12-08 22:00:00")
    night.run()
    assert night.followups == [] and night.sessions
    assert not any("longer run" in line for line in night.lines)


def test_one_longer_run_a_night_even_when_the_daemon_starts_twice(home):
    conn, _ = home
    fresh_sync(conn, at("2026-12-08 21:00:00"))
    db.upsert_sequences(conn, [db.SequenceRow("A000002", "Other", 0, "nonn,more", 2, 3, "pari", 0, False)])
    result_waiting(conn)
    other = add_attempt(conn, "A000002", when=at("2026-12-01 22:00:00"), mode="interrupted", outcome="extended",
                        budgets=BASE, sha="o", call="o")
    second = db.add_review(conn, "A000002", other, "artifacts/A000002/attempt-x", 2, 3)
    first = FollowNight(conn, sync=False, start="2026-12-08 22:00:00")
    first.followup()
    again = FollowNight(conn, sync=False, start="2026-12-08 23:30:00")
    again.followup()
    assert [f["a"] for f in first.followups] == [A] and again.followups == []
    next_night = FollowNight(conn, sync=False, start="2026-12-09 22:00:00")
    next_night.followup()
    assert [(f["a"], f["followup"]) for f in next_night.followups] == [("A000002", {"A000002": second})]
    assert daemon.FOLLOWUP_EVERY_S == 12 * 3600


def test_no_longer_run_is_started_that_the_window_cannot_hold(home):
    conn, _ = home
    fresh_sync(conn, at("2026-12-09 04:00:00"))
    result_waiting(conn)
    need = daemon.start_gate_s(LONG) + LONG.extend_wall_s
    late = FollowNight(conn, sync=False, start="2026-12-09 05:00:00")         # 3 h left; it needs 3 h 35
    late.followup()
    assert late.followups == [] and need == 3 * 600 + 300 + 10800
    assert any("could use a longer run, but 180 min are left in the window and one needs 215; not tonight" in line
               for line in late.lines)
    in_time = FollowNight(conn, sync=False, start="2026-12-09 04:25:00")      # exactly 215 min
    in_time.followup()
    assert len(in_time.followups) == 1


def test_no_longer_run_on_a_mirror_that_has_not_synced(home):
    conn, _ = home
    fresh_sync(conn, at("2026-11-20 22:00:00"))
    result_waiting(conn)
    night = FollowNight(conn, sync=False, start="2026-12-08 22:00:00")
    night.followup()
    assert night.followups == [] and any("not on stale data" in line for line in night.lines)


def test_a_longer_run_waits_for_the_machine_like_a_session(home):
    conn, _ = home
    fresh_sync(conn, at("2026-12-08 21:00:00"))
    result_waiting(conn)
    night = FollowNight(conn, sync=False, start="2026-12-08 22:00:00")
    night.disk = 1 * config.GiB

    def freed():
        night.disk = 100 * config.GiB
    night.on_sleep = freed
    night.followup()
    assert night.slept == [daemon.PAUSE_S] and len(night.followups) == 1


def test_a_stop_asked_for_before_the_longer_run_starts_nothing(home):
    conn, _ = home
    fresh_sync(conn, at("2026-12-08 21:00:00"))
    result_waiting(conn)
    night = FollowNight(conn, sync=False, start="2026-12-08 22:00:00")
    night.stop("stop requested")
    night.followup()
    assert night.followups == []


def test_a_longer_run_that_raises_does_not_cost_the_night(home):
    conn, _ = home
    fresh_sync(conn, at("2026-12-08 21:00:00"))
    result_waiting(conn)
    night = FollowNight(conn, sync=False, start="2026-12-08 22:00:00")
    night.followup_error = RuntimeError("boom")
    night.run()
    assert night.sessions and any("raised RuntimeError: boom" in line for line in night.lines)
    assert night.in_hand is None


# ------------------------------------------------------------------ item 59's question: an error run

def error_row(conn, mode="ended_in_error", *, extend=1800, cap=6 << 30, verified=1, new=0):
    conn.execute("""INSERT INTO attempts(a_number, strategy, program_sha, started_at, verified, known_terms, new_terms,
                                         runtime_s, cpu_s, outcome, failure_mode, detail, extra)
                    VALUES (?, 'pari:a(n)', 'sha', '2026-12-08T00:00:00+00:00', ?, 31, ?, 5.0, 5.0, 'verified', ?, 'd', ?)""",
                 (A, verified, new, mode, json.dumps({"extend_wall_s": extend, "mem_cap_bytes": cap})))


def test_a_verified_run_that_ended_in_error_with_nothing_new_is_retired_at_that_budget(conn):
    budgets = Budgets(verify_wall_s=60, extend_wall_s=1800)
    error_row(conn)
    dead = db.is_dead_end(conn, A, "sha", 31, budgets)
    assert dead is not None and dead["failure_mode"] == "ended_in_error" == db.ENDED_IN_ERROR
    # an error can be a resource limit: more of either budget runs it again
    assert db.is_dead_end(conn, A, "sha", 31, Budgets(verify_wall_s=60, extend_wall_s=1801)) is None
    assert db.is_dead_end(conn, A, "sha", 31, Budgets(verify_wall_s=60, extend_wall_s=1800, mem_bytes=(6 << 30) + 1)) is None
    assert db.is_dead_end(conn, A, "sha", 31, Budgets(verify_wall_s=60, extend_wall_s=600)) is not None
    assert db.is_dead_end(conn, A, "sha", 30, budgets) is None and db.is_dead_end(conn, A, "other", 31, budgets) is None


@pytest.mark.parametrize("kw", [{"verified": 0}, {"new": 2}, {"mode": "finished"}])
def test_only_a_verified_error_run_with_nothing_new_is_retired(conn, kw):
    error_row(conn, **kw)
    assert db.is_dead_end(conn, A, "sha", 31, Budgets(verify_wall_s=60, extend_wall_s=1800)) is None


def test_an_error_row_that_does_not_say_what_it_ran_under_retires_nothing(conn):
    conn.execute("""INSERT INTO attempts(a_number, strategy, program_sha, started_at, verified, known_terms, new_terms,
                                         runtime_s, cpu_s, outcome, failure_mode, detail, extra)
                    VALUES (?, 'pari:a(n)', 'sha', '2026-12-08T00:00:00+00:00', 1, 31, 0, 5.0, 5.0, 'verified',
                            'ended_in_error', 'd', '{}')""", (A,))
    assert db.is_dead_end(conn, A, "sha", 31, Budgets(verify_wall_s=60, extend_wall_s=1800)) is None


# ------------------------------------------------------------------ the README's two lines

def test_a_gp_readme_names_both_memory_figures(tmp_path):
    gp = a_result(4, language="gp", strategy="pari:a(n)", job_peak=5 << 30)
    line = artifact.memory_line(gp)
    assert line.startswith("8 MiB of gp stack between terms") and "the whole job peaked at 5120 MiB" in line
    text = (artifact.write(gp, 1, "Test sequence", Budgets(), "still new", root=tmp_path) / "README.md").read_text(encoding="utf-8")
    assert f"| Peak memory | {line} |\n| Why it stopped |" in text
    assert artifact.memory_line(a_result(4, job_peak=50 << 20)) == "50 MiB"      # Python: the job's figure, as before


def test_a_predicate_readme_says_how_far_the_search_went_or_that_nothing_says(tmp_path):
    silent = a_result(4, language="gp", strategy="pari:predicate")
    line = artifact.searched_line(silent)
    assert line.startswith("| Searched to | not recorded: the run ended before the driver's first progress report (10,000 "
                           "candidates).") and "no bound on the next term can be taken from this run" in line
    assert pari.HEARTBEAT_BLOCK0 == 10_000
    text = (artifact.write(silent, 1, "Test sequence", Budgets(), "still new", root=tmp_path / "s") / "README.md").read_text(encoding="utf-8")
    assert f"|\n{line}| Why it stopped |" in text
    reported = artifact.searched_line(a_result(4, language="gp", strategy="pari:predicate", scan_reached=70_000))
    assert reported == ("| Searched to | every k up to 70000 was tested, by the driver's own progress report (reported, "
                        "not witnessed) |\n")
    # elsewhere the loop variable is not the term: no row at all
    for strategy in ("pari:a(n)", "pari:print-loop", "python:model"):
        assert artifact.searched_line(a_result(4, strategy=strategy, scan_reached=70_000)) == ""


# ------------------------------------------------------------------ the inbox's two warnings

def program_folder(tmp_path, text: str):
    folder = tmp_path / "f"
    folder.mkdir()
    (folder / "program.gp").write_text(text, encoding="utf-8")
    return folder


def test_the_inbox_is_told_the_two_things_the_card_warns_about(tmp_path):
    folder = program_folder(tmp_path, "a(n) = if(sqrt(n) > 2, n, 0)")
    said = submission.inbox_warnings({"failure_mode": "ended_in_error", "detail": "x", "strategy": "pari:a(n)"}, folder)
    assert said == {"ended_in_error": True, "real_arithmetic": ["`sqrt`"], "rounds_real": False}
    stopped = {"failure_mode": "extend_budget", "detail": "budget used" + submission.ALREADY_FAILED_NOTE, "strategy": "pari:a(n)"}
    assert submission.inbox_warnings(stopped, folder)["ended_in_error"] is True
    clean = {"failure_mode": "extend_budget", "detail": None, "strategy": "pari:a(n)"}
    assert submission.inbox_warnings(clean, folder)["ended_in_error"] is False


def test_the_inbox_says_when_the_program_also_rounds(tmp_path):
    folder = program_folder(tmp_path, "a(n) = round(sqrt(n))")
    said = submission.inbox_warnings({"failure_mode": None, "detail": None, "strategy": "pari:a(n)"}, folder)
    assert said["rounds_real"] is True and "`sqrt`" in said["real_arithmetic"]


@pytest.mark.parametrize("strategy, folder_there", [("pari:a(n)", False), ("python:model", True), ("mystery", True), (None, True)])
def test_the_inbox_warnings_never_fail_on_a_row_or_folder_of_the_wrong_shape(tmp_path, strategy, folder_there):
    folder = program_folder(tmp_path, "a(n) = round(sqrt(n))") if folder_there else None
    assert submission.inbox_warnings({"strategy": strategy}, folder) == {
        "ended_in_error": False, "real_arithmetic": [], "rounds_real": False}


def test_the_review_listing_carries_the_warnings_and_not_the_runs_own_stderr(tmp_path, monkeypatch):
    pytest.importorskip("fastapi")
    from fastapi.testclient import TestClient

    from oeisbot.dashboard import app
    path = tmp_path / "t.sqlite3"
    monkeypatch.setattr(config, "DB_PATH", path)
    monkeypatch.setattr(config, "ARTIFACTS", tmp_path / "artifacts")
    monkeypatch.setattr(config, "ROOT", tmp_path)
    monkeypatch.setattr(config, "DATA", tmp_path / "data")
    c = db.connect(path)
    db.upsert_sequences(c, [db.SequenceRow(A, "Test sequence", 0, "nonn,more", 2, 3, "pari", 0, False)])
    result = a_result(3, language="gp", strategy="pari:a(n)", stop=Stop.ENDED_IN_ERROR)
    aid = db.record_attempt(c, result, started_at=db.now())
    folder = tmp_path / "artifacts" / A / f"attempt-{aid}"
    folder.mkdir(parents=True)
    (folder / "program.gp").write_text("a(n) = if(sqrt(n) > 2, n, 0)", encoding="utf-8")
    db.add_review(c, A, aid, f"artifacts/{A}/attempt-{aid}", 2, 3)
    c.close()
    (row,) = TestClient(app.app).get("/api/reviews", headers={"sec-fetch-site": "same-origin"}).json()["rows"]
    assert (row["ended_in_error"], row["real_arithmetic"], row["rounds_real"]) == (True, ["`sqrt`"], False)
    assert "detail" not in row and "failure_mode" not in row


# ------------------------------------------------------------------ after the item's independent review

@pytest.mark.parametrize("extra", ["not json", "", "[1, 2]", '"a string"', "7",
                                   '{"extend_wall_s": "abc", "mem_cap_bytes": "x"}',
                                   '{"extend_wall_s": 99999}', '{"extend_wall_s": null, "mem_cap_bytes": null}'])
def test_an_error_row_whose_extra_was_edited_out_of_shape_neither_raises_nor_retires(conn, extra):
    """The clause used to read `extra` unguarded: text that is not JSON raised inside the pool build, and
    a string compared as larger than any number, which retired the program at every budget."""
    conn.execute("""INSERT INTO attempts(a_number, strategy, program_sha, started_at, verified, known_terms, new_terms,
                                         runtime_s, cpu_s, outcome, failure_mode, detail, extra)
                    VALUES (?, 'pari:a(n)', 'sha', '2026-12-08T00:00:00+00:00', 1, 31, 0, 5.0, 5.0, 'verified',
                            'ended_in_error', 'd', ?)""", (A, extra))
    assert db.is_dead_end(conn, A, "sha", 31, Budgets(verify_wall_s=60, extend_wall_s=1800)) is None


@pytest.mark.parametrize("mode", ["disk_cap", "launch_error", "harness_error", "interrupted"])
def test_a_longer_run_the_machine_stopped_is_tried_again(conn, mode):
    rid = a_review(conn)
    add_attempt(conn, A, when=at("2026-12-08 22:00:00"), mode=mode, outcome="failed", verified=0, budgets=LONG)
    assert waiting(conn) == [rid]
    # every stop the daemon calls the machine's is neutral here, by a row or by a skip
    assert set(daemon.MACHINE_FAILURES) <= set(db._FOLLOWUP_NEUTRAL_STOPS) | set(db._FOLLOWUP_NEUTRAL_SKIPS)


@pytest.mark.parametrize("extra", ["not json", "[1]", '{"extend_wall_s": "long"}'])
def test_a_later_row_with_an_unreadable_extra_does_not_break_the_question(conn, extra):
    a_review(conn)
    aid = add_attempt(conn, A, when=at("2026-12-08 22:00:00"), mode="extend_budget", budgets=LONG)
    with conn:
        conn.execute("UPDATE attempts SET extra = ? WHERE id = ?", (extra, aid))
    assert isinstance(waiting(conn), list)           # whichever way it reads the row, it answers


def test_a_review_that_keeps_being_skipped_for_the_network_lets_the_others_go_first(conn):
    db.upsert_sequences(conn, [db.SequenceRow("A000002", "Other", 0, "nonn,more", 2, 3, "pari", 0, False)])
    first = a_review(conn)
    other = db.record_attempt(conn, a_result(3, sha="other"), started_at=db.now(), extra={"extend_wall_s": 1800})
    with conn:
        conn.execute("UPDATE attempts SET a_number = 'A000002' WHERE id = ?", (other,))
    second = db.add_review(conn, "A000002", other, "artifacts/A000002/attempt-x", 2, 3)
    assert waiting(conn) == [first, second]
    db.record_skip(conn, A, "pari", "bfile_error", "no network")
    assert waiting(conn) == [second, first]
    assert [r["neutral_skips"] for r in db.followup_reviews(conn, 10800)] == [0, 1]
    db.record_skip(conn, "A000002", "daemon", "daemon_error", "boom")
    db.record_skip(conn, "A000002", "daemon", "daemon_error", "boom")
    assert waiting(conn) == [first, second]


def test_a_replacement_made_without_the_comparison_says_so_on_the_review(conn, tmp_path):
    import shutil
    rid = a_review(conn)
    shutil.rmtree(tmp_path / review_row(conn, rid)["artifact_path"])
    result, aid = longer_run(conn, 6)
    said: list[str] = []
    attempt._resolve(conn, result, aid, "Test sequence", Budgets(), True, "still new", said.append)
    note = review_row(conn, rid)["note"]
    assert "; NOT compared with the result it replaced (review #1's artifact folder was not found under artifacts/)" in note
    assert any("NOT compared with the result it replaced" in s for s in said)


def test_a_comparison_that_was_made_leaves_no_remark(conn):
    rid = a_review(conn)
    result, aid = longer_run(conn, 6)
    attempt._resolve(conn, result, aid, "Test sequence", Budgets(), True, "still new")
    assert "NOT compared" not in review_row(conn, rid)["note"]
    assert attempt._keeps_its_result(conn.execute("SELECT * FROM reviews WHERE id = ?", (rid,)).fetchone(),
                                     a_result(9)) == (None, None)


def test_the_readme_does_not_say_no_report_was_sent_when_reports_were_sent_and_dropped():
    from dataclasses import replace
    dropped = replace(a_result(4, language="gp", strategy="pari:predicate"), heartbeats_ignored=3)
    line = artifact.searched_line(dropped)
    assert "the driver sent 3 progress report(s) and none could be believed" in line
    assert "before the driver's first progress report" not in line and line.endswith("|\n")


class _RunEntry:
    a_number, name, keywords, comments = A, "Test sequence", ("nonn", "more"), []


def test_a_followup_runs_the_program_that_found_the_result_first_and_marks_its_rows(conn, monkeypatch):
    rid = a_review(conn)
    won_sha = conn.execute("SELECT program_sha FROM attempts a JOIN reviews r ON r.attempt_id = a.id").fetchone()[0]
    other = Program("gp", "other program", origin="block 1", strategy="pari:a(n)")
    winner = a_result(3, sha="first-3").program
    assert winner.sha == won_sha and other.sha != won_sha
    plan = attempt.PariPlan([pari.Candidate(other, "a(n)"), pari.Candidate(winner, "a(n)")], [], [], [])
    monkeypatch.setattr(oeisdata, "load_entry", lambda a: _RunEntry())
    monkeypatch.setattr(bfile, "fetch", lambda a: None)
    monkeypatch.setattr(bfile, "known_terms", lambda entry, bf: KnownTerms(A, 0, {0: 0, 1: 1}, "data"))
    monkeypatch.setattr(attempt, "pari_plan", lambda *a, **k: plan)
    ran: list[str] = []

    def fake_run(prog, known, budgets, **kw):
        ran.append(prog.sha)
        nothing_new = a_result(1, sha="x")
        return AttemptResult(prog, known, "verified", Stop.EXTEND_BUDGET, "budget used", True, 2,
                             nothing_new.records, [], nothing_new.run, verified_at_s=0.2)
    monkeypatch.setattr(attempt, "run_attempt", fake_run)
    rep = attempt.attempt_sequence(conn, A, LONG, log=lambda m: None, followup=rid)
    assert ran == [won_sha]                          # it verified, so the other candidate was not run
    (aid,) = rep.attempt_ids
    extra = attempt_row(conn, aid)["extra"]
    assert extra["followup_of"] == rid and extra["extend_wall_s"] == LONG.extend_wall_s
    assert waiting(conn) == []                       # and that row is the result's one longer run


def test_an_ordinary_attempt_keeps_the_plans_own_order_and_marks_nothing(conn, monkeypatch):
    other = Program("gp", "other program", origin="block 1", strategy="pari:a(n)")
    second = Program("gp", "second program", origin="block 2", strategy="pari:a(n)")
    plan = attempt.PariPlan([pari.Candidate(other, "a(n)"), pari.Candidate(second, "a(n)")], [], [], [])
    monkeypatch.setattr(oeisdata, "load_entry", lambda a: _RunEntry())
    monkeypatch.setattr(bfile, "fetch", lambda a: None)
    monkeypatch.setattr(bfile, "known_terms", lambda entry, bf: KnownTerms(A, 0, {0: 0, 1: 1}, "data"))
    monkeypatch.setattr(attempt, "pari_plan", lambda *a, **k: plan)
    ran: list[str] = []

    def fake_run(prog, known, budgets, **kw):
        ran.append(prog.sha)
        nothing_new = a_result(1, sha="x")
        return AttemptResult(prog, known, "verified", Stop.EXTEND_BUDGET, "budget used", True, 2,
                             nothing_new.records, [], nothing_new.run, verified_at_s=0.2)
    monkeypatch.setattr(attempt, "run_attempt", fake_run)
    rep = attempt.attempt_sequence(conn, A, LONG, log=lambda m: None)
    assert ran == [other.sha] and "followup_of" not in attempt_row(conn, rep.attempt_ids[0])["extra"]


class DisagreeingNight(FollowNight):
    """The follow-up session leaves the row `_resolve` writes for two runs that differ."""

    def run_session(self, budgets, **kw):
        sid = super().run_session(budgets, **kw)
        if "a_numbers" in kw:
            with self.conn:
                self.conn.execute("UPDATE attempts SET outcome = 'superseded', extra = json_set(extra, '$.recheck', ?) "
                                  "WHERE session_id = ?", ("still new; DISAGREES with review #1 at a(3): two verified "
                                                           "runs give different values", sid))
        return sid


def test_two_runs_that_disagree_are_a_warning_in_the_heartbeat_not_only_a_log_line(home):
    conn, _ = home
    fresh_sync(conn, at("2026-12-08 21:00:00"))
    result_waiting(conn)
    night = DisagreeingNight(conn, sync=False, start="2026-12-08 22:00:00")
    night.followup()
    (warning,) = night.state["warnings"]
    assert warning.startswith(f"{A}: attempt #") and "DISAGREES with review #1 at a(3)" in warning
    assert attempt.DISAGREES == "DISAGREES"
    quiet = FollowNight(conn, sync=False, start="2026-12-09 22:00:00")
    quiet.followup()
    assert quiet.state["warnings"] == []


class RaisingNight(FollowNight):
    def run_session(self, budgets, **kw):
        if "a_numbers" in kw:
            kw["before_attempt"](kw["a_numbers"][0])
            raise RuntimeError("boom with a pick in hand")
        return super().run_session(budgets, **kw)


def test_a_longer_run_that_raises_with_its_pick_in_hand_is_charged_to_it_and_tried_again(home):
    conn, _ = home
    fresh_sync(conn, at("2026-12-08 21:00:00"))
    rid = result_waiting(conn)
    night = RaisingNight(conn, sync=False, start="2026-12-08 22:00:00")
    night.followup()
    skip = conn.execute("SELECT a_number, failure_mode FROM attempts WHERE outcome = 'skipped'").fetchone()
    assert tuple(skip) == (A, daemon.DAEMON_ERROR) and night.in_hand is None
    assert [r["id"] for r in db.followup_reviews(conn, LONG.extend_wall_s)] == [rid]     # a fault of ours: neutral
