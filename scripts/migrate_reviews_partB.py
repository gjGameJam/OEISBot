"""One-time migration of the `reviews` table for item 58, Part B. Run once, by hand, by day:

    .venv\\Scripts\\python scripts\\migrate_reviews_partB.py            (the real database)
    .venv\\Scripts\\python scripts\\migrate_reviews_partB.py --db COPY   (a copy, to see it work first)

What it changes: `reviews` gains `live_checked_at`, `live_state`, `live_last_index` (all NULL) and its
status CHECK gains `published`; `meta.schema_version` becomes 3. Nothing else: every row keeps its id and
every other column's value, and no other table is touched.

Why a script and not `db.connect`: SQLite cannot alter a CHECK constraint, so the table is rebuilt, and
that is not something the first process to connect after an upgrade should do on its own (it could be
the daemon at 22:00, with no backup). So it is done here, once, with these protections:

1. The writers' lock is taken (`oeisbot.lock`) whenever the file is the real database, however it was
   named on the command line, so no daemon, session or sync is running and none starts while this runs.
   If one is, this stops and says who holds the lock.
2. Nothing is touched unless the table is exactly the old one, with nothing else attached to it: no view
   and no trigger anywhere in the database, no index on `reviews` but its own two.
3. A backup is written first with `VACUUM INTO`, beside the database, never over an existing file, and
   is opened and checked (integrity, every table's row count) before anything is changed.
4. Everything happens in one transaction. Before it commits it checks: every row of `reviews` is
   unchanged on its old columns and NULL on the new ones; every other table has the row count it had;
   `PRAGMA foreign_key_check` and `integrity_check` are clean; the table and its index are, character
   for character, what a brand-new database gets from `db.SCHEMA`; `schema_version` reads 3. Any failure
   rolls the whole thing back, removes the backup this run wrote, and leaves the database as it was.

Run on a database that is already migrated, it says so and changes nothing.

What it does not check: the *contents* of the other tables (only their row counts), and objects other
than `reviews` and its index against a new database (`attempts` and `predictions` already differ from
one textually, from earlier `ADD COLUMN`s, and are left exactly as they are).
"""
from __future__ import annotations

import argparse
import re
import sqlite3
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from oeisbot import config, db, guard, lock  # noqa: E402

OLD_COLUMNS = ["id", "a_number", "attempt_id", "artifact_path", "first_new_index", "last_new_index", "status",
               "note", "created_at", "updated_at"]
NEW_COLUMNS = OLD_COLUMNS + list(db.REVIEW_LIVE_COLUMNS)
BACKUP_NAME = "oeisbot-before-partB.sqlite3"
OWN_OBJECTS = {("table", "reviews"), ("index", "reviews_a"), ("index", "sqlite_autoindex_reviews_1")}


class Refused(RuntimeError):
    """The migration did not run, or ran and was rolled back. The database is as it was."""


def schema_statement(pattern: str) -> str:
    m = re.search(pattern, db.SCHEMA, re.S)
    if m is None:
        raise Refused(f"db.SCHEMA no longer holds a statement matching {pattern!r}; this script is out of date")
    return m.group(0)


def stored_sql(conn: sqlite3.Connection, kind: str, name: str) -> str | None:
    row = conn.execute("SELECT sql FROM sqlite_master WHERE type = ? AND name = ?", (kind, name)).fetchone()
    return row[0] if row else None


def fresh_sql() -> dict[str, str]:
    """What a brand-new database stores for the table and its index, from `db.SCHEMA` itself."""
    fresh = sqlite3.connect(":memory:")
    try:
        fresh.executescript(db.SCHEMA)
        return {"reviews": stored_sql(fresh, "table", "reviews"), "reviews_a": stored_sql(fresh, "index", "reviews_a")}
    finally:
        fresh.close()


def counts(conn: sqlite3.Connection) -> dict[str, int]:
    tables = [r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%' "
                                         "AND name NOT IN ('reviews', 'reviews_old') ORDER BY name")]
    return {t: conn.execute(f'SELECT COUNT(*) FROM "{t}"').fetchone()[0] for t in tables}


def check_backup(backup: Path, expected: dict[str, int], reviews: int) -> None:
    """The backup is opened and looked at before anything is changed: a file that is there is not yet a
    copy that can be gone back to."""
    copy = sqlite3.connect(f"file:{backup.as_posix()}?mode=ro", uri=True)
    try:
        if copy.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
            raise Refused("the backup does not pass PRAGMA integrity_check")
        if counts(copy) != expected or copy.execute("SELECT COUNT(*) FROM reviews").fetchone()[0] != reviews:
            raise Refused("the backup's row counts are not the database's")
    finally:
        copy.close()


def migrate(path: Path, backup: Path, log=print) -> bool:
    """Migrate the database at `path`, writing `backup` first. True when it migrated, False when the
    database was already migrated. `Refused` for anything else, with the database unchanged and no
    backup of this run left behind."""
    guard.refuse_if_real(path, "migrating the reviews table")       # never from a test (oeisbot.guard)
    if not path.is_file():
        raise Refused(f"{path} is not a database file")
    conn = sqlite3.connect(path, isolation_level=None)              # autocommit: the transaction below is explicit
    wrote_backup = committed = False
    try:
        conn.execute("PRAGMA busy_timeout=5000")
        if db.reviews_migrated(conn):
            log(f"{path}: the reviews table is already migrated; nothing was changed")
            return False
        old_columns = [r[1] for r in conn.execute("PRAGMA table_info(reviews)")]
        if old_columns != OLD_COLUMNS:
            raise Refused(f"the reviews table has the columns {old_columns}, not the ten this migration expects")
        if stored_sql(conn, "table", "reviews_old") is not None:
            raise Refused("a table named reviews_old exists: an earlier attempt was interrupted outside a transaction")
        # A view on `reviews` would be rewritten by the rename to point at a table that is then dropped,
        # and a trigger or another index on it would go with the old table. None exists today; one that
        # appears later must not be lost quietly.
        extra = [f"{kind} {name}" for kind, name, table in
                 conn.execute("SELECT type, name, tbl_name FROM sqlite_master ORDER BY name")
                 if kind in ("view", "trigger") or (table == "reviews" and (kind, name) not in OWN_OBJECTS)]
        if extra:
            raise Refused("the database has objects this migration would break or lose (" + ", ".join(extra)
                          + "); nothing was changed")
        if backup.exists():
            raise Refused(f"{backup} already exists; move it away first (it is never overwritten). If an earlier "
                          "run of this script was killed, that file is its backup and the database is unchanged")
        if conn.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
            raise Refused("the database does not pass PRAGMA integrity_check as it is; nothing was changed")
        before_counts = counts(conn)
        total = conn.execute("SELECT COUNT(*) FROM reviews").fetchone()[0]
        conn.execute("VACUUM INTO ?", (str(backup),))
        wrote_backup = True
        check_backup(backup, before_counts, total)
        log(f"backup written and checked: {backup} ({backup.stat().st_size:,} bytes)")

        create_table = schema_statement(r"CREATE TABLE IF NOT EXISTS reviews \(.*?\n\);")
        create_index = schema_statement(r"CREATE INDEX IF NOT EXISTS reviews_a ON reviews\(a_number\);")
        expected = fresh_sql()
        old_list = ", ".join(OLD_COLUMNS)
        # compared inside SQLite, with IS (NULL equals NULL), so that a note Python cannot decode is still compared
        same_row = " AND ".join(f"n.{c} IS o.{c}" for c in OLD_COLUMNS)
        conn.execute("PRAGMA foreign_keys=OFF")                      # must be set outside the transaction
        conn.execute("BEGIN IMMEDIATE")
        if counts(conn) != before_counts or conn.execute("SELECT COUNT(*) FROM reviews").fetchone()[0] != total:
            raise Refused("the database changed between the backup and the migration; nothing was changed by this")
        conn.execute("ALTER TABLE reviews RENAME TO reviews_old")
        conn.execute("DROP INDEX IF EXISTS reviews_a")
        conn.execute(create_table)
        conn.execute(f"INSERT INTO reviews ({old_list}) SELECT {old_list} FROM reviews_old ORDER BY id")
        unchanged = conn.execute(f"SELECT COUNT(*) FROM reviews n JOIN reviews_old o ON n.id = o.id WHERE {same_row}").fetchone()[0]
        conn.execute("DROP TABLE reviews_old")
        conn.execute(create_index)
        conn.execute("INSERT INTO meta(key, value) VALUES ('schema_version', ?) "
                     "ON CONFLICT(key) DO UPDATE SET value = excluded.value", (str(db.SCHEMA_VERSION),))

        problems = []
        if [r[1] for r in conn.execute("PRAGMA table_info(reviews)")] != NEW_COLUMNS:
            problems.append("the new table's columns are not the thirteen expected")
        if unchanged != total or conn.execute("SELECT COUNT(*) FROM reviews").fetchone()[0] != total:
            problems.append("a review row changed on one of its old columns, or was lost")
        if conn.execute("SELECT COUNT(*) FROM reviews WHERE live_checked_at IS NOT NULL OR live_state IS NOT NULL "
                        "OR live_last_index IS NOT NULL").fetchone()[0]:
            problems.append("a new column is not NULL")
        if counts(conn) != before_counts:
            problems.append("another table's row count changed")
        if stored_sql(conn, "table", "reviews") != expected["reviews"]:
            problems.append("the stored CREATE TABLE is not what a new database gets")
        if stored_sql(conn, "index", "reviews_a") != expected["reviews_a"]:
            problems.append("the stored CREATE INDEX is not what a new database gets")
        if stored_sql(conn, "table", "reviews_old") is not None:
            problems.append("reviews_old is still there")
        if conn.execute("PRAGMA foreign_key_check").fetchall():
            problems.append("PRAGMA foreign_key_check reports a broken reference")
        if conn.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
            problems.append("PRAGMA integrity_check is not ok")
        if conn.execute("SELECT value FROM meta WHERE key = 'schema_version'").fetchone()[0] != str(db.SCHEMA_VERSION):
            problems.append("schema_version was not set")
        if not db.reviews_migrated(conn):
            problems.append("db.reviews_migrated still says no")
        if problems:
            raise Refused("; ".join(problems))
        conn.execute("COMMIT")
        committed = True
        log(f"{path}: reviews migrated ({total} rows kept, 3 columns added, status `published` allowed, "
            f"schema_version {db.SCHEMA_VERSION})")
        return True
    except BaseException as e:
        if conn.in_transaction:
            conn.execute("ROLLBACK")
        if wrote_backup and not committed:
            # it is a copy of a database that was not changed: left behind, it would only refuse the next run
            conn.close()
            backup.unlink(missing_ok=True)
        if isinstance(e, sqlite3.Error):
            raise Refused(f"rolled back, the database is as it was ({type(e).__name__}: {e})") from None
        if isinstance(e, Refused) and wrote_backup:
            raise Refused(f"rolled back, the database is as it was: {e}") from None
        raise
    finally:
        conn.close()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--db", type=Path, default=None, help="a database other than the real one (a copy, to try it)")
    args = parser.parse_args(argv)
    path = args.db or config.DB_PATH
    backup = path.with_name(BACKUP_NAME)
    try:
        is_real = path.resolve() == config.DB_PATH.resolve()        # however it was spelled on the command line
    except OSError:
        is_real = True
    try:
        if is_real:
            with lock.writer("migrate"):                            # no daemon, session or sync while this runs
                migrate(path, backup)
        else:
            migrate(path, backup)                                   # a copy: nothing else has it open
    except lock.Held as e:
        print(f"not migrated: {e}")
        return 1
    except Refused as e:
        print(f"not migrated: {e}")
        return 1
    except OSError as e:
        print(f"not migrated, the database is as it was ({type(e).__name__}: {e})")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
