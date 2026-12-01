"""The `reviews` table after item 58, Part B: the status `published`, the three live-check columns, the
functions that write them, and the one-time migration of a database made before them
(`scripts/migrate_reviews_partB.py`).
"""
from __future__ import annotations

import importlib.util
import sqlite3
import sys
import threading
from pathlib import Path

import pytest

from oeisbot import config, db, lock, select

from .test_db import make_result

ROOT = Path(__file__).resolve().parent.parent

# The table exactly as every database had it until 2026-11-25. Frozen text: it is what the migration must
# recognise, whatever `db.SCHEMA` says by then.
OLD_REVIEWS = """CREATE TABLE reviews (
    id              INTEGER PRIMARY KEY,
    a_number        TEXT NOT NULL,
    attempt_id      INTEGER NOT NULL UNIQUE REFERENCES attempts(id),
    artifact_path   TEXT NOT NULL,
    first_new_index INTEGER NOT NULL,
    last_new_index  INTEGER NOT NULL,
    status          TEXT NOT NULL DEFAULT 'new' CHECK (status IN ('new', 'reviewing', 'submitted', 'rejected')),
    note            TEXT,
    created_at      TEXT NOT NULL,
    updated_at      TEXT NOT NULL
)"""


def load_script():
    """Import the script by path: `scripts/` is not a package."""
    spec = importlib.util.spec_from_file_location("migrate_reviews_partB", ROOT / "scripts" / "migrate_reviews_partB.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


mig = load_script()


@pytest.fixture
def conn(tmp_path):
    c = db.connect(tmp_path / "t.sqlite3")
    db.upsert_sequences(c, [db.SequenceRow("A000001", "Test sequence", 0, "nonn,more", 2, 3, "pari", 0, False)])
    yield c
    c.close()


def review(conn, sha="a", a_number="A000001"):
    aid = db.record_attempt(conn, make_result(sha_source=sha), started_at=db.now())
    return db.add_review(conn, a_number, aid, f"artifacts/{a_number}/attempt-{aid}", 2, 3)


def row(conn, rid):
    return dict(conn.execute("SELECT * FROM reviews WHERE id = ?", (rid,)).fetchone())


def old_database(path: Path) -> None:
    """A database as it was before the migration: today's schema with the `reviews` table put back to
    its old text, three reviews in it, `schema_version` 2."""
    c = db.connect(path)
    db.upsert_sequences(c, [db.SequenceRow("A000001", "Test sequence", 0, "nonn,more", 2, 3, "pari", 0, False)])
    aids = [db.record_attempt(c, make_result(sha_source=s), started_at="2026-09-21T01:29:58+00:00") for s in "abc"]
    c.executescript("DROP TABLE reviews;" + OLD_REVIEWS + ";CREATE INDEX reviews_a ON reviews(a_number);")
    c.executemany("INSERT INTO reviews VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)", [
        (1, "A000001", aids[0], "artifacts\\A000001\\attempt-1", 2, 3, "new", None, "2026-09-21T01:42:11+00:00", "2026-09-21T01:42:11+00:00"),
        (2, "A000002", aids[1], "artifacts\\A000002\\attempt-2", 18, 217, "rejected", "conjectural: it's \"so\"\nsecond line", "2026-09-24T23:34:37+00:00", "2026-09-28T16:00:08+00:00"),
        (7, "A000003", aids[2], "artifacts\\A000003\\attempt-3", 16, 215, "submitted", "", "2026-09-24T23:38:40+00:00", "2026-09-28T16:00:20+00:00"),
    ])
    c.execute("UPDATE meta SET value = '2' WHERE key = 'schema_version'")
    c.commit()
    c.close()


# ---- a new database ------------------------------------------------------------------------------------------

def test_a_new_database_has_the_columns_and_the_status(conn):
    assert db.reviews_migrated(conn)
    assert [r[1] for r in conn.execute("PRAGMA table_info(reviews)")][-3:] == list(db.REVIEW_LIVE_COLUMNS)
    assert conn.execute("SELECT value FROM meta WHERE key = 'schema_version'").fetchone()[0] == "3"
    assert db.REVIEW_STATUSES == ("new", "reviewing", "submitted", "rejected", "published")
    rid = review(conn)
    assert (row(conn, rid)["live_checked_at"], row(conn, rid)["live_state"], row(conn, rid)["live_last_index"]) == (None, None, None)


def test_the_table_refuses_a_status_or_a_live_state_that_is_not_one(conn):
    rid = review(conn)
    for sql in ("UPDATE reviews SET status = 'accepted' WHERE id = ?", "UPDATE reviews SET live_state = 'accepted' WHERE id = ?",
                "UPDATE reviews SET live_state = '' WHERE id = ?"):
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute(sql, (rid,))
    conn.execute("UPDATE reviews SET status = 'published', live_state = NULL WHERE id = ?", (rid,))


# ---- the live check's answer ------------------------------------------------------------------------------------

def test_a_live_answer_is_stored_and_is_not_a_decision(conn):
    rid = review(conn)
    before = row(conn, rid)
    db.set_review_live(conn, rid, "partly_live", 2)
    after = row(conn, rid)
    assert (after["live_state"], after["live_last_index"]) == ("partly_live", 2) and after["live_checked_at"] >= before["created_at"]
    assert {k: after[k] for k in before if not k.startswith("live_")} == {k: before[k] for k in before if not k.startswith("live_")}
    assert not conn.in_transaction
    db.set_review_live(conn, rid, "still_new", None)
    assert (row(conn, rid)["live_state"], row(conn, rid)["live_last_index"]) == ("still_new", None)


def test_a_live_answer_for_no_review_or_of_no_kind_is_refused(conn):
    rid = review(conn)
    with pytest.raises(KeyError):
        db.set_review_live(conn, rid + 1, "live", 3)
    for bad in ("accepted", "", None, "LIVE"):
        with pytest.raises(ValueError):
            db.set_review_live(conn, rid, bad, 3)
    for state, index in (("partly_live", "abc"), ("partly_live", 2.0), ("still_new", True), ("live", None)):
        with pytest.raises(ValueError):
            db.set_review_live(conn, rid, state, index)
    assert row(conn, rid)["live_state"] is None and not conn.in_transaction


# ---- statuses ---------------------------------------------------------------------------------------------------

def test_a_status_that_is_not_one_is_refused_before_anything_is_read(conn):
    rid = review(conn)
    for bad in ("bogus", "", "Published", None):
        with pytest.raises(ValueError, match="is not a review status"):
            db.set_review_status(conn, rid, bad)
    with pytest.raises(KeyError):
        db.set_review_status(conn, rid + 1, "reviewing")
    assert row(conn, rid)["status"] == "new" and not conn.in_transaction


def test_set_status_keeps_the_note_unless_given_one_and_moves_updated_at(conn):
    rid = review(conn)
    conn.execute("UPDATE reviews SET updated_at = '2000-01-01T00:00:00+00:00' WHERE id = ?", (rid,))
    conn.commit()
    db.set_review_status(conn, rid, "reviewing", "reading it")
    db.set_review_status(conn, rid, "submitted")
    r = row(conn, rid)
    assert (r["status"], r["note"]) == ("submitted", "reading it") and r["updated_at"] > "2026"


def test_two_writers_cannot_both_mark_one_sequence_submitted(tmp_path):
    """The read that finds no other `submitted` review and the write are one `BEGIN IMMEDIATE`
    transaction. Before, each of two connections could pass the check and then both write."""
    path = tmp_path / "t.sqlite3"
    first = db.connect(path)
    r1, r2 = review(first, "a"), review(first, "b")
    first.close()
    gate, results = threading.Barrier(2), []

    def mark(rid):
        c = db.connect(path)
        try:
            gate.wait(timeout=10)
            db.set_review_status(c, rid, "submitted")
            results.append("ok")
        except ValueError as e:
            results.append(str(e))
        finally:
            c.close()

    threads = [threading.Thread(target=mark, args=(rid,)) for rid in (r1, r2)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=30)
    assert sorted(r == "ok" for r in results) == [False, True] and "not marking twice" in "".join(results)
    check = db.connect(path, readonly=True)
    assert check.execute("SELECT COUNT(*) FROM reviews WHERE status = 'submitted'").fetchone()[0] == 1
    check.close()


def test_a_caller_already_in_a_transaction_keeps_it(conn):
    rid = review(conn)
    conn.execute("UPDATE reviews SET note = 'half' WHERE id = ?", (rid,))
    assert conn.in_transaction
    db.set_review_status(conn, rid, "reviewing")                 # joins it, and commits both
    assert not conn.in_transaction and (row(conn, rid)["status"], row(conn, rid)["note"]) == ("reviewing", "half")


def test_a_refusal_inside_a_callers_transaction_undoes_only_itself(conn):
    """The body runs in a savepoint. Before, a refusal rolled the whole transaction back and took the
    caller's earlier, unrelated work with it."""
    rid = review(conn)
    other = review(conn, "b")
    db.set_review_status(conn, other, "submitted")
    conn.execute("UPDATE reviews SET note = 'mine' WHERE id = ?", (rid,))
    for refused in (lambda: db.set_review_status(conn, 999, "reviewing"),          # no such review
                    lambda: db.set_review_status(conn, rid, "submitted"),          # a second submitted
                    lambda: db.set_review_live(conn, 999, "still_new", None),
                    lambda: db.publish_review(conn, rid)):
        with pytest.raises((KeyError, ValueError)):
            refused()
        assert conn.in_transaction                                 # the caller's transaction is still its own
        assert conn.execute("SELECT note, status FROM reviews WHERE id = ?", (rid,)).fetchone()[:] == ("mine", "new")
    conn.commit()
    assert (row(conn, rid)["note"], row(conn, rid)["status"]) == ("mine", "new")


# ---- published ----------------------------------------------------------------------------------------------------

def published(conn, status="submitted", note=None, mirror_terms=4):
    rid = review(conn)
    if status != "new":
        db.set_review_status(conn, rid, status, note)
    elif note:
        db.set_review_status(conn, rid, "new", note)
    db.set_review_live(conn, rid, "live", 3)
    conn.execute("UPDATE sequences SET data_terms = ? WHERE a_number = 'A000001'", (mirror_terms,))
    conn.commit()
    return rid


@pytest.mark.parametrize("status, note, expected", [
    ("submitted", "sent 2026-12-01", "sent 2026-12-01\npublished (was submitted)"),
    ("new", None, "published (was new)"),                    # someone else published the terms first
    ("reviewing", "", "published (was reviewing)"),
])
def test_a_review_seen_live_is_closed_as_published_and_says_what_it_was(conn, status, note, expected):
    rid = published(conn, status, note)
    db.publish_review(conn, rid)
    r = row(conn, rid)
    assert (r["status"], r["note"]) == ("published", expected) and not conn.in_transaction
    assert (r["live_state"], r["live_last_index"]) == ("live", 3)


@pytest.mark.parametrize("state", [None, "still_new", "partly_live", "disagrees"])
def test_only_a_review_whose_stored_check_says_live_is_published(conn, state):
    rid = published(conn)
    conn.execute("UPDATE reviews SET live_state = ? WHERE id = ?", (state, rid))
    conn.commit()
    with pytest.raises(ValueError, match=f"says `{state or 'not checked'}`, not `live`"):
        db.publish_review(conn, rid)
    assert row(conn, rid)["status"] == "submitted" and not conn.in_transaction


@pytest.mark.parametrize("status", ["rejected", "published"])
def test_a_rejected_or_published_review_is_not_published(conn, status):
    rid = published(conn)
    conn.execute("UPDATE reviews SET status = ? WHERE id = ?", (status, rid))
    conn.commit()
    with pytest.raises(ValueError, match=f"is `{status}`"):
        db.publish_review(conn, rid)
    assert row(conn, rid)["status"] == status and row(conn, rid)["note"] is None


@pytest.mark.parametrize("mirror_terms, allowed", [(4, True), (5, True), (3, False), (2, False)])
def test_a_review_is_published_only_once_the_mirror_has_its_last_new_term(conn, mirror_terms, allowed):
    """Offset 0 and new terms a(2)..a(3): the mirror must reach a(3), four DATA terms. Until a sync brings
    them in, the sequence would be drawn with its old known terms and find the same terms again."""
    rid = published(conn, mirror_terms=mirror_terms)
    if allowed:
        db.publish_review(conn, rid)
        assert row(conn, rid)["status"] == "published"
    else:
        with pytest.raises(ValueError, match=r"does not have a\(3\) of A000001 yet \(it ends at a\(\d\)\); close this "
                                             "review after the next sync"):
            db.publish_review(conn, rid)
        assert row(conn, rid)["status"] == "submitted"


def test_the_mirrors_bfile_counts_toward_what_it_has(conn):
    rid = published(conn, mirror_terms=2)
    conn.execute("UPDATE sequences SET bfile_last_index = 3 WHERE a_number = 'A000001'")
    conn.commit()
    assert db.mirror_last_index(conn, "A000001") == 3 and db.mirror_last_index(conn, "A999999") is None
    db.publish_review(conn, rid)
    assert row(conn, rid)["status"] == "published"


def test_an_entry_that_left_more_or_the_table_is_not_made_to_wait_for_a_sync_that_never_refreshes_it(conn):
    """Found by review: when the terms are published and an editor drops `more`, a sync only marks the row
    `in_more = 0` and never refreshes its `data_terms` again, so "after the next sync" was never. Such an
    entry is not drawn at all, which is the only thing the wait protects."""
    rid = published(conn, mirror_terms=2)
    with pytest.raises(ValueError, match="after the next sync"):
        db.publish_review(conn, rid)
    conn.execute("UPDATE sequences SET in_more = 0 WHERE a_number = 'A000001'")
    conn.commit()
    db.publish_review(conn, rid)
    assert row(conn, rid)["status"] == "published"
    gone = review(conn, "z", a_number="A999999")                 # not in the table at all: never drawn either
    db.set_review_live(conn, gone, "live", 3)
    db.publish_review(conn, gone)
    assert row(conn, gone)["status"] == "published"


def test_the_gate_given_by_a_caller_is_the_one_asked_and_its_reason_is_the_refusal(conn):
    rid = published(conn, mirror_terms=2)
    asked = []
    with pytest.raises(ValueError, match="^not yet, because I say so$"):
        db.publish_review(conn, rid, behind=lambda c, r: asked.append((c, r["id"])) or "not yet, because I say so")
    assert asked == [(conn, rid)] and row(conn, rid)["status"] == "submitted" and not conn.in_transaction
    db.publish_review(conn, rid, behind=lambda c, r: None)      # and a gate that has no objection lets it through
    assert row(conn, rid)["status"] == "published"


@pytest.mark.parametrize("known_last, in_more, refused", [
    (3, 1, False), (4, 1, False), (2, 1, True), (1, 1, True),
    (None, 1, False),            # an attempt could not decide its terms offline: it would download, not rerun
    ("raises", 1, False),        # ... or would record a skip
    (1, 0, False),               # left `more`: not drawn
])
def test_the_gate_the_commands_use_asks_what_an_attempt_would_read(conn, monkeypatch, known_last, in_more, refused):
    """`livecheck.mirror_behind`: the known terms an attempt would start from (the mirror's entry and the
    b-file as decided offline), not the table's `data_terms` / `bfile_last_index`, which cannot move
    while a review is open (the other case review found in which the gate could never be passed)."""
    from oeisbot import attempt, livecheck
    from oeisbot.terms import KnownTerms
    rid = published(conn, mirror_terms=2)                        # the table says a(1); it is not what is asked
    conn.execute("UPDATE sequences SET in_more = ? WHERE a_number = 'A000001'", (in_more,))
    conn.commit()

    def offline(a_number):
        assert a_number == "A000001"
        if known_last == "raises":
            raise RuntimeError("b-file error")
        return None if known_last is None else (object(), KnownTerms(a_number, 0, {n: n for n in range(known_last + 1)}, "bfile"))

    monkeypatch.setattr(attempt, "offline_known_terms", offline)
    reason = livecheck.mirror_behind(conn, conn.execute("SELECT * FROM reviews WHERE id = ?", (rid,)).fetchone())
    if refused:
        assert reason == (f"the local mirror does not have a(3) of A000001 yet (it ends at a({known_last})); "
                          "close this review after the next sync")
        with pytest.raises(ValueError, match="after the next sync"):
            db.publish_review(conn, rid, behind=livecheck.mirror_behind)
    else:
        assert reason is None
        db.publish_review(conn, rid, behind=livecheck.mirror_behind)
        assert row(conn, rid)["status"] == "published"


def test_closing_twice_after_a_reopen_keeps_both_lines_of_the_note(conn):
    rid = published(conn, "submitted", "sent")
    db.publish_review(conn, rid)
    db.set_review_status(conn, rid, "reviewing")
    db.publish_review(conn, rid)
    assert row(conn, rid)["note"] == "sent\npublished (was submitted)\npublished (was reviewing)"


def test_publishing_no_review_is_a_key_error(conn):
    with pytest.raises(KeyError):
        db.publish_review(conn, 99)


def test_a_published_review_is_not_open_and_refuses_nothing(conn):
    """Why it is a status: every reader names the statuses it means. The sequence returns to the draw, a
    later win may open a review, the one-submitted rule does not see it, and nothing is refused the way a
    `rejected` review refuses."""
    rid = published(conn)
    assert db.open_review(conn, "A000001")["id"] == rid
    assert "A000001" not in {c.a_number for c in select.candidates(conn)}
    db.publish_review(conn, rid)
    assert db.open_review(conn, "A000001") is None and db.rejected_review(conn, "A000001") is None
    assert "A000001" in {c.a_number for c in select.candidates(conn)}
    again = review(conn, "later")                                # a later win opens a new review
    db.set_review_status(conn, again, "submitted")               # and may be marked submitted
    assert row(conn, again)["status"] == "submitted"
    assert "published" not in db.OPEN_REVIEW_STATUSES


def test_review_set_can_publish_and_can_reopen(conn):
    rid = review(conn)
    db.set_review_status(conn, rid, "published", "closed by hand")
    assert row(conn, rid)["status"] == "published"
    db.set_review_status(conn, rid, "reviewing")
    assert db.open_review(conn, "A000001")["id"] == rid


# ---- a database from before the migration -------------------------------------------------------------------------

def test_an_old_database_is_recognised_and_left_alone_by_connect(tmp_path):
    path = tmp_path / "old.sqlite3"
    old_database(path)
    plain = sqlite3.connect(path)
    master = plain.execute("SELECT type, name, tbl_name, sql FROM sqlite_master ORDER BY name").fetchall()
    plain.close()
    c = db.connect(path)                                         # runs SCHEMA: a no-op on the table that exists
    assert [tuple(r) for r in c.execute("SELECT type, name, tbl_name, sql FROM sqlite_master ORDER BY name")] == master
    assert not db.reviews_migrated(c)
    assert [r[1] for r in c.execute("PRAGMA table_info(reviews)")] == mig.OLD_COLUMNS
    assert c.execute("SELECT value FROM meta WHERE key = 'schema_version'").fetchone()[0] == "2"
    ro = db.connect(path, readonly=True)
    assert not db.reviews_migrated(ro)
    ro.close()
    # what worked before still works ...
    db.set_review_status(c, 1, "reviewing", "reading")
    assert db.open_review(c, "A000001")["id"] == 1
    assert [r["id"] for r in db.review_rows(c)] == [7, 2, 1]
    # ... and what needs the migration says so, changing nothing
    for call in (lambda: db.set_review_live(c, 1, "live", 3), lambda: db.publish_review(c, 1),
                 lambda: db.set_review_status(c, 1, "published")):
        with pytest.raises(db.NotMigrated, match="migrate_reviews_partB.py"):
            call()
    assert c.execute("SELECT status FROM reviews WHERE id = 1").fetchone()[0] == "reviewing" and not c.in_transaction
    c.close()


def test_the_migration_keeps_every_row_and_makes_the_table_a_new_databases_table(tmp_path):
    path, backup = tmp_path / "old.sqlite3", tmp_path / "backup.sqlite3"
    old_database(path)
    before = sqlite3.connect(path)
    rows_before = before.execute("SELECT * FROM reviews ORDER BY id").fetchall()
    counts_before = {t: before.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] for t in ("attempts", "predictions", "sequences", "meta")}
    before.close()
    said: list[str] = []
    assert mig.migrate(path, backup, log=said.append) is True
    assert "backup written and checked" in said[0] and "3 rows kept, 3 columns added" in said[1]

    c = db.connect(path)
    assert db.reviews_migrated(c)
    assert [tuple(r)[:10] for r in c.execute("SELECT * FROM reviews ORDER BY id")] == rows_before
    assert [tuple(r)[10:] for r in c.execute("SELECT * FROM reviews ORDER BY id")] == [(None, None, None)] * 3
    assert {t: c.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] for t in counts_before} == counts_before
    assert c.execute("SELECT value FROM meta WHERE key = 'schema_version'").fetchone()[0] == "3"
    fresh = db.connect(tmp_path / "fresh.sqlite3")
    for kind, name in (("table", "reviews"), ("index", "reviews_a")):
        q = "SELECT sql FROM sqlite_master WHERE type = ? AND name = ?"
        assert c.execute(q, (kind, name)).fetchone()[0] == fresh.execute(q, (kind, name)).fetchone()[0]
    assert c.execute("SELECT name FROM sqlite_master WHERE name = 'reviews_old'").fetchone() is None
    assert c.execute("PRAGMA foreign_key_check").fetchall() == [] and c.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
    # ids continue after the highest kept one, and the new functions work
    new = review(c, "new")
    assert new == 8
    db.set_review_live(c, 7, "live", 215)
    db.set_review_status(c, 1, "published")
    fresh.close()
    c.close()

    b = sqlite3.connect(backup)                                  # the backup is the database as it was
    assert b.execute("SELECT * FROM reviews ORDER BY id").fetchall() == rows_before
    assert b.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
    assert {t: b.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] for t in counts_before} == {**counts_before}
    assert [r[1] for r in b.execute("PRAGMA table_info(reviews)")] == mig.OLD_COLUMNS
    b.close()


def test_a_second_run_changes_nothing_and_writes_no_backup(tmp_path):
    path = tmp_path / "old.sqlite3"
    old_database(path)
    assert mig.migrate(path, tmp_path / "b1.sqlite3", log=lambda s: None) is True
    stamp = path.stat().st_mtime_ns
    said: list[str] = []
    assert mig.migrate(path, tmp_path / "b2.sqlite3", log=said.append) is False
    assert "already migrated; nothing was changed" in said[0] and not (tmp_path / "b2.sqlite3").exists()
    assert path.stat().st_mtime_ns == stamp
    db.connect(tmp_path / "new.sqlite3").close()                 # a database made today needs no migration
    assert mig.migrate(tmp_path / "new.sqlite3", tmp_path / "b3.sqlite3", log=said.append) is False
    assert not (tmp_path / "b3.sqlite3").exists()


def test_an_existing_backup_is_never_overwritten(tmp_path):
    path, backup = tmp_path / "old.sqlite3", tmp_path / "backup.sqlite3"
    old_database(path)
    backup.write_bytes(b"an earlier backup")
    with pytest.raises(mig.Refused, match="already exists"):
        mig.migrate(path, backup, log=lambda s: None)
    assert backup.read_bytes() == b"an earlier backup"
    c = db.connect(path, readonly=True)
    assert not db.reviews_migrated(c)
    c.close()


def test_a_table_that_is_not_the_old_one_is_refused_untouched(tmp_path):
    path = tmp_path / "old.sqlite3"
    old_database(path)
    c = sqlite3.connect(path)
    c.execute("ALTER TABLE reviews ADD COLUMN closed_at TEXT")
    c.commit()
    c.close()
    with pytest.raises(mig.Refused, match="not the ten this migration expects"):
        mig.migrate(path, tmp_path / "b.sqlite3", log=lambda s: None)
    assert not (tmp_path / "b.sqlite3").exists()
    with pytest.raises(mig.Refused, match="is not a database file"):
        mig.migrate(tmp_path / "absent.sqlite3", tmp_path / "b.sqlite3", log=lambda s: None)
    assert not (tmp_path / "absent.sqlite3").exists()


def tampering(monkeypatch, before: str, do: str | None, skip: bool = False):
    """Make the migration's own connection run `do` just before its first statement that starts with
    `before` (and, with `skip`, leave that statement out): a way to make one check fail at a time."""
    class Tampered(sqlite3.Connection):
        def execute(self, sql, *args):
            if isinstance(sql, str) and sql.startswith(before):
                if do:
                    super().execute(do)
                if skip:
                    return super().execute("SELECT 1")
            return super().execute(sql, *args)

    real = sqlite3.connect
    monkeypatch.setattr(mig.sqlite3, "connect", lambda *a, **k: real(*a, **{"factory": Tampered, **k}))


def _columns(monkeypatch):
    monkeypatch.setattr(mig, "NEW_COLUMNS", mig.NEW_COLUMNS + ["closed_at"])


def _migrated(monkeypatch):
    monkeypatch.setattr(db, "reviews_migrated", lambda conn: False)


def _table_sql(monkeypatch):
    monkeypatch.setattr(mig, "fresh_sql", lambda: {"reviews": "CREATE TABLE reviews (x)", "reviews_a": "CREATE INDEX reviews_a ON reviews(a_number)"})


def _index_sql(monkeypatch):
    real = mig.fresh_sql
    monkeypatch.setattr(mig, "fresh_sql", lambda: {**real(), "reviews_a": "CREATE INDEX reviews_a ON reviews(id)"})


def _counts(monkeypatch):
    calls, real = iter(range(100)), mig.counts
    monkeypatch.setattr(mig, "counts", lambda conn: {**real(conn), **({"attempts": -1} if next(calls) == 3 else {})})


def _changed_between(monkeypatch):
    calls, real = iter(range(100)), mig.counts
    monkeypatch.setattr(mig, "counts", lambda conn: {**real(conn), **({"attempts": -1} if next(calls) == 2 else {})})


def _a_row_the_new_table_refuses(monkeypatch):
    """The new table is made to refuse review #7, so the copy itself fails: an error from SQLite, not one
    of the script's own checks."""
    real = mig.schema_statement
    monkeypatch.setattr(mig, "schema_statement", lambda pattern: real(pattern).replace(
        "id              INTEGER PRIMARY KEY,", "id              INTEGER PRIMARY KEY CHECK (id != 7),"))


SABOTAGE = [
    (_columns, "the new table's columns are not the thirteen expected"),
    (_migrated, "db.reviews_migrated still says no"),
    (_table_sql, "the stored CREATE TABLE is not what a new database gets"),
    (_index_sql, "the stored CREATE INDEX is not what a new database gets"),
    (_counts, "another table's row count changed"),
    (_changed_between, "the database changed between the backup and the migration"),
    (lambda m: tampering(m, "SELECT COUNT(*) FROM reviews n JOIN", "UPDATE reviews SET note = 'tampered' WHERE id = 1"),
     "a review row changed on one of its old columns, or was lost"),
    (lambda m: tampering(m, "DROP TABLE reviews_old", "DELETE FROM reviews WHERE id = 7"),
     "a review row changed on one of its old columns, or was lost"),
    (lambda m: tampering(m, "DROP TABLE reviews_old", "UPDATE reviews SET live_last_index = 3 WHERE id = 1"),
     "a new column is not NULL"),
    (lambda m: tampering(m, "DROP TABLE reviews_old", None, skip=True), "reviews_old is still there"),
    (lambda m: tampering(m, "DROP TABLE reviews_old", "UPDATE reviews SET attempt_id = 99999 WHERE id = 1"),
     "PRAGMA foreign_key_check reports a broken reference"),
    (lambda m: tampering(m, "INSERT INTO meta(key, value) VALUES ('schema_version'", None, skip=True),
     "schema_version was not set"),
    (_a_row_the_new_table_refuses, "rolled back, the database is as it was (IntegrityError"),
]


@pytest.mark.parametrize("sabotage, problem", SABOTAGE, ids=[p[:44] for _, p in SABOTAGE])
def test_a_check_that_fails_rolls_everything_back_and_leaves_no_backup_in_the_way(tmp_path, monkeypatch, sabotage, problem):
    """Each check is made to fail in turn (and the copy itself, by a row the new table refuses). The
    database afterwards still has the old table, the old rows and schema_version 2, and the backup this
    run wrote is gone, so the next run is not refused for it: run again untampered, it migrates."""
    path, backup = tmp_path / "old.sqlite3", tmp_path / "b.sqlite3"
    old_database(path)
    before = sqlite3.connect(path)
    rows_before = before.execute("SELECT * FROM reviews ORDER BY id").fetchall()
    sql_before = before.execute("SELECT type, name, sql FROM sqlite_master ORDER BY name").fetchall()
    before.close()
    with monkeypatch.context() as only_here:
        sabotage(only_here)
        with pytest.raises(mig.Refused) as e:
            mig.migrate(path, backup, log=lambda s: None)
    assert problem in str(e.value)
    assert "the database is as it was" in str(e.value) or "nothing was changed by this" in str(e.value)
    after = sqlite3.connect(path)
    assert after.execute("SELECT * FROM reviews ORDER BY id").fetchall() == rows_before
    assert after.execute("SELECT type, name, sql FROM sqlite_master ORDER BY name").fetchall() == sql_before
    assert after.execute("SELECT value FROM meta WHERE key = 'schema_version'").fetchone()[0] == "2"
    assert after.execute("PRAGMA integrity_check").fetchone()[0] == "ok" and after.execute("PRAGMA foreign_key_check").fetchall() == []
    after.close()
    assert not backup.exists()
    assert mig.migrate(path, backup, log=lambda s: None) is True and backup.exists()


def test_a_backup_that_is_not_a_faithful_copy_stops_the_migration_before_it_starts(tmp_path, monkeypatch):
    path, backup = tmp_path / "old.sqlite3", tmp_path / "b.sqlite3"
    old_database(path)
    calls, real = iter(range(100)), mig.counts
    monkeypatch.setattr(mig, "counts", lambda conn: {**real(conn), **({"attempts": -1} if next(calls) == 1 else {})})
    with pytest.raises(mig.Refused, match="the backup's row counts are not the database's"):
        mig.migrate(path, backup, log=lambda s: None)
    assert not backup.exists()
    c = db.connect(path, readonly=True)
    assert not db.reviews_migrated(c)
    c.close()


def test_another_connection_holding_the_write_lock_is_said_and_costs_nothing(tmp_path, monkeypatch):
    """A `review set` or another writer mid-transaction: until review this was a traceback, with the
    backup left behind to refuse the next run."""
    path, backup = tmp_path / "old.sqlite3", tmp_path / "b.sqlite3"
    old_database(path)
    real = sqlite3.connect
    monkeypatch.setattr(mig.sqlite3, "connect", lambda *a, **k: real(*a, **{"timeout": 0.1, **k}))
    other = real(path, isolation_level=None)
    other.execute("BEGIN IMMEDIATE")
    try:
        with pytest.raises(mig.Refused, match=r"the database is as it was \(OperationalError: database is locked\)"):
            mig.migrate(path, backup, log=lambda s: None)
    finally:
        other.execute("ROLLBACK")
        other.close()
    assert not backup.exists()
    assert mig.migrate(path, backup, log=lambda s: None) is True


@pytest.mark.parametrize("extra", [
    "CREATE VIEW open_reviews AS SELECT * FROM reviews WHERE status = 'new'",
    "CREATE TRIGGER t AFTER UPDATE ON reviews BEGIN SELECT 1; END",
    "CREATE INDEX reviews_status ON reviews(status)",
    "CREATE VIEW unrelated AS SELECT 1 AS one",
])
def test_anything_attached_to_the_table_stops_the_migration_untouched(tmp_path, extra):
    """The rename would rewrite a view to point at a table that is then dropped, and a trigger or another
    index would go with the old table: all the checks passed in both cases."""
    path, backup = tmp_path / "old.sqlite3", tmp_path / "b.sqlite3"
    old_database(path)
    c = sqlite3.connect(path)
    c.execute(extra)
    c.commit()
    c.close()
    with pytest.raises(mig.Refused, match="objects this migration would break or lose"):
        mig.migrate(path, backup, log=lambda s: None)
    assert not backup.exists()


def test_a_note_python_cannot_decode_is_compared_and_kept(tmp_path):
    path, backup = tmp_path / "old.sqlite3", tmp_path / "b.sqlite3"
    old_database(path)
    c = sqlite3.connect(path)
    c.execute("UPDATE reviews SET note = CAST(x'4100ff42' AS TEXT) WHERE id = 2")
    c.commit()
    c.close()
    assert mig.migrate(path, backup, log=lambda s: None) is True
    c = sqlite3.connect(path)
    assert c.execute("SELECT hex(note) FROM reviews WHERE id = 2").fetchone()[0] == "4100FF42"
    c.close()


def test_a_table_with_no_reviews_and_one_with_a_gap_in_its_ids_migrate(tmp_path):
    path = tmp_path / "old.sqlite3"
    old_database(path)                                           # ids 1, 2, 7
    c = sqlite3.connect(path)
    c.execute("DELETE FROM reviews")
    c.commit()
    c.close()
    assert mig.migrate(path, tmp_path / "b.sqlite3", log=lambda s: None) is True
    c = db.connect(path)
    assert db.reviews_migrated(c) and c.execute("SELECT COUNT(*) FROM reviews").fetchone()[0] == 0
    c.close()


def test_the_real_database_named_with_db_still_takes_the_lock(tmp_path, monkeypatch, capsys):
    """`--db data\\oeisbot.sqlite3` is the real database by another spelling. Keyed on "no --db given", the
    lock was skipped and the table rebuilt under a running daemon."""
    monkeypatch.setattr(config, "DATA", tmp_path / "data")
    monkeypatch.setattr(config, "DB_PATH", tmp_path / "data" / "oeisbot.sqlite3")
    monkeypatch.setattr(lock, "ACQUIRE_PAUSE_S", 0.0)
    (tmp_path / "data").mkdir()
    old_database(config.DB_PATH)
    spelled = str(tmp_path / "data" / ".." / "data" / "oeisbot.sqlite3")
    with lock.writer("daemon"):
        assert mig.main(["--db", spelled]) == 1
    assert "not migrated:" in capsys.readouterr().out
    check = db.connect(config.DB_PATH, readonly=True)
    assert not db.reviews_migrated(check)
    check.close()
    assert mig.main(["--db", spelled]) == 0 and not lock.held()


def test_the_command_takes_the_writers_lock_for_the_real_database_and_stops_when_it_is_held(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(config, "DATA", tmp_path / "data")
    monkeypatch.setattr(config, "DB_PATH", tmp_path / "data" / "oeisbot.sqlite3")
    monkeypatch.setattr(lock, "ACQUIRE_PAUSE_S", 0.0)
    (tmp_path / "data").mkdir()
    old_database(config.DB_PATH)
    with lock.writer("daemon"):
        assert mig.main([]) == 1
    assert "not migrated:" in capsys.readouterr().out
    check = db.connect(config.DB_PATH, readonly=True)
    assert not db.reviews_migrated(check)
    check.close()
    assert not (tmp_path / "data" / mig.BACKUP_NAME).exists()
    seen = []
    real = mig.migrate
    monkeypatch.setattr(mig, "migrate", lambda path, backup, log=print: seen.append(lock.held()) or real(path, backup, log))
    assert mig.main([]) == 0 and seen == [True]                  # held while it ran
    assert (tmp_path / "data" / mig.BACKUP_NAME).exists() and not lock.held()
    assert "reviews migrated (3 rows kept" in capsys.readouterr().out
    assert mig.main([]) == 0 and "already migrated" in capsys.readouterr().out


def test_a_copy_named_on_the_command_line_is_migrated_beside_itself(tmp_path, capsys):
    copy = tmp_path / "copy" / "oeisbot.sqlite3"
    copy.parent.mkdir()
    old_database(copy)
    assert mig.main(["--db", str(copy)]) == 0
    assert (copy.parent / mig.BACKUP_NAME).exists() and "reviews migrated" in capsys.readouterr().out
    (copy.parent / "refused.sqlite3").write_bytes(b"")
    assert mig.main(["--db", str(copy.parent / "nothing-here.sqlite3")]) == 1
    assert "not migrated: " in capsys.readouterr().out


# ---- after the slice's mutation run: what no test had held --------------------------------------------------------

def test_a_note_given_with_the_close_is_written_in_the_same_transaction(conn):
    rid = published(conn, "submitted", "sent")
    db.publish_review(conn, rid, note="seen on the entry")
    assert row(conn, rid)["note"] == "sent\npublished (was submitted)\nseen on the entry" and not conn.in_transaction
    other = published_other = review(conn, "b", a_number="A999999")
    db.set_review_live(conn, other, "live", 3)
    with pytest.raises(ValueError):
        db.publish_review(conn, other, behind=lambda c, r: "not yet", note="never written")
    assert row(conn, published_other)["note"] is None


def test_closing_a_review_moves_updated_at_and_never_created_at(conn):
    rid = published(conn)
    conn.execute("UPDATE reviews SET created_at = '2026-01-01T00:00:00+00:00', updated_at = '2026-01-02T00:00:00+00:00' "
                 "WHERE id = ?", (rid,))
    conn.commit()
    db.publish_review(conn, rid)
    assert row(conn, rid)["created_at"] == "2026-01-01T00:00:00+00:00" and row(conn, rid)["updated_at"] > "2026-11"


HALF = OLD_REVIEWS.replace("'submitted', 'rejected')", "'submitted', 'rejected', 'published')")


@pytest.mark.parametrize("table, migrated", [
    (OLD_REVIEWS, False),
    # the status and no columns; the columns and no status: half of a migration is not one
    (HALF, False),
    (OLD_REVIEWS.replace("    updated_at      TEXT NOT NULL\n", "    updated_at      TEXT NOT NULL,\n    live_checked_at TEXT,\n"
                         "    live_state      TEXT,\n    live_last_index INTEGER\n"), False),
    (HALF.replace("    updated_at      TEXT NOT NULL\n", "    updated_at      TEXT NOT NULL,\n    live_checked_at TEXT,\n"
                  "    live_state      TEXT,\n    live_last_index INTEGER\n"), True),
    (HALF.replace("    updated_at      TEXT NOT NULL\n", "    updated_at      TEXT NOT NULL,\n    live_checked_at TEXT,\n"
                  "    live_state      TEXT\n"), False),
])
def test_a_table_is_migrated_only_with_the_status_and_all_three_columns(tmp_path, table, migrated):
    c = sqlite3.connect(tmp_path / "x.sqlite3")
    c.execute(table)
    assert db.reviews_migrated(c) is migrated
    c.close()


def test_a_database_with_no_reviews_table_is_not_migrated(tmp_path):
    c = sqlite3.connect(tmp_path / "empty.sqlite3")
    assert db.reviews_migrated(c) is False
    c.close()


def test_the_migration_takes_the_write_lock_before_it_reads_what_it_will_compare(tmp_path, monkeypatch):
    """`BEGIN IMMEDIATE`, not `BEGIN`: with a deferred transaction another writer could change a row
    between the counts this run compares against and its first write."""
    path = tmp_path / "old.sqlite3"
    old_database(path)
    ran: list[str] = []

    class Recording(sqlite3.Connection):
        def execute(self, sql, *args):
            ran.append(sql if isinstance(sql, str) else "?")
            return super().execute(sql, *args)

    real = sqlite3.connect
    monkeypatch.setattr(mig.sqlite3, "connect", lambda *a, **k: real(*a, **{"factory": Recording, **k}))
    assert mig.migrate(path, tmp_path / "b.sqlite3", log=lambda s: None) is True
    begin = ran.index("BEGIN IMMEDIATE")
    assert "BEGIN" not in ran and ran.index("PRAGMA foreign_keys=OFF") < begin < ran.index("ALTER TABLE reviews RENAME TO reviews_old")
    assert ran[begin + 1].startswith("SELECT name FROM sqlite_master")           # the counts, read under the lock
    assert ran[-1] == "COMMIT" or "COMMIT" in ran


# ---- slice 3: the moves a caller allows ----------------------------------------------------------------------------

def test_a_move_can_be_limited_to_the_statuses_it_may_start_from(conn):
    rid = review(conn)
    db.set_review_status(conn, rid, "reviewing", only_from=("new",))
    with pytest.raises(ValueError, match=r"review #1 is `reviewing`; it is moved to `reviewing` only from `new`$"):
        db.set_review_status(conn, rid, "reviewing", only_from=("new",))
    with pytest.raises(ValueError, match="only from `new` or `submitted`"):
        db.set_review_status(conn, rid, "rejected", "no", only_from=("new", "submitted"))
    assert (row(conn, rid)["status"], row(conn, rid)["note"]) == ("reviewing", None) and not conn.in_transaction
    db.set_review_status(conn, rid, "rejected", "why", only_from=("new", "reviewing"))
    with pytest.raises(ValueError):
        db.set_review_status(conn, rid, "reviewing", only_from=())               # nothing is allowed from nowhere
    db.set_review_status(conn, rid, "reviewing")                                 # the console: no limit, as before
    assert row(conn, rid)["status"] == "reviewing"
    with pytest.raises(KeyError):
        db.set_review_status(conn, 99, "reviewing", only_from=("new",))          # no such review comes first


def test_the_limit_is_checked_inside_the_transaction_that_writes(tmp_path):
    """Two requests to reject one review: the second finds it already `rejected` and is refused, whichever
    order they arrive in. Checked outside the transaction, both could pass and the second note would win."""
    path = tmp_path / "t.sqlite3"
    first = db.connect(path)
    rid = review(first)
    first.close()
    gate, results = threading.Barrier(2), []

    def reject(note):
        c = db.connect(path)
        try:
            gate.wait(timeout=10)
            db.set_review_status(c, rid, "rejected", note, only_from=("new", "reviewing"))
            results.append(note)
        except ValueError:
            results.append(None)
        finally:
            c.close()

    threads = [threading.Thread(target=reject, args=(note,)) for note in ("first", "second")]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=30)
    winners = [r for r in results if r]
    assert len(results) == 2 and len(winners) == 1
    check = db.connect(path, readonly=True)
    assert check.execute("SELECT note FROM reviews WHERE id = ?", (rid,)).fetchone()[0] == winners[0]
    check.close()


# ---- slice 3 after its reviews: notes that append, and an answer that is not kept for ever ---------------------------

def test_a_note_can_be_appended_and_a_first_note_is_just_the_note(conn):
    rid = review(conn)
    db.set_review_status(conn, rid, "reviewing", "how it was checked", append_note=True)
    assert row(conn, rid)["note"] == "how it was checked"
    db.set_review_status(conn, rid, "submitted", "sent", append_note=True)
    assert row(conn, rid)["note"] == "how it was checked\nsent"
    db.set_review_status(conn, rid, "reviewing", None, append_note=True)        # nothing to add: nothing changes
    assert row(conn, rid)["note"] == "how it was checked\nsent"
    db.set_review_status(conn, rid, "reviewing", "replaced")                    # the default, as before
    assert row(conn, rid)["note"] == "replaced"


def test_a_move_that_is_refused_is_its_own_kind_of_refusal(conn):
    rid = review(conn)
    db.set_review_status(conn, rid, "rejected", "no")
    with pytest.raises(db.MoveRefused):
        db.set_review_status(conn, rid, "reviewing", only_from=("new",))
    assert issubclass(db.MoveRefused, ValueError)
    other = review(conn, "b", a_number="A000002")
    db.set_review_status(conn, other, "submitted")
    third = review(conn, "c", a_number="A000002")
    with pytest.raises(ValueError) as e:                                         # a second `submitted` is not a move refused
        db.set_review_status(conn, third, "submitted", only_from=("new",))
    assert not isinstance(e.value, db.MoveRefused)


@pytest.mark.parametrize("checked_at, said", [
    ("2026-10-01T00:00:00+00:00", "more than a day old"), (None, "of no readable date"), ("yesterday", "of no readable date"),
    ("2099-01-01T00:00:00+00:00", "dated in the future"),
])
def test_a_live_answer_closes_a_review_only_while_it_is_fresh(conn, checked_at, said):
    rid = published(conn)
    conn.execute("UPDATE reviews SET live_checked_at = ? WHERE id = ?", (checked_at, rid))
    conn.commit()
    with pytest.raises(ValueError, match=f"review #{rid}'s `live` answer is {said}; check again, then close"):
        db.publish_review(conn, rid)
    assert row(conn, rid)["status"] == "submitted" and not conn.in_transaction


def test_an_answer_just_inside_a_day_still_closes(conn):
    from datetime import datetime, timedelta, timezone
    rid = published(conn)
    almost = (datetime.now(timezone.utc) - timedelta(hours=23, minutes=59)).isoformat(timespec="seconds")
    conn.execute("UPDATE reviews SET live_checked_at = ? WHERE id = ?", (almost, rid))
    conn.commit()
    db.publish_review(conn, rid)
    assert row(conn, rid)["status"] == "published" and db.LIVE_ANSWER_KEEPS == timedelta(days=1)
