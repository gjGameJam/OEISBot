"""Whether a review's new terms are on oeis.org already (item 58, Part B, slice 2).

The "To submit" page lists results that are not published yet, and says so from a *stored* answer, never
from a request on each poll. This module makes that answer: it fetches the live entry and the live
b-file, GET-only through `ingest.bfile.http_get` (the rule "oeis.org traffic only through `http_get`", and
its one-request-a-second limit), and
classifies what it found against the terms in the review's artifact.

It is deliberately not `attempt.recheck`. That function serves the moment before a win is recorded: it
answers yes or no with a sentence, counts "could not read the live entry" as "not new", refreshes the
b-file cache as it goes, and never compares offsets. Here the four outcomes are distinct values, a
failure to read is an exception that stores nothing, and nothing is written anywhere:

* `still_new`: none of the new terms is live.
* `partly_live`: some are, and every live one agrees with ours.
* `live`: all of them are, and agree.
* `disagrees`: a live term differs from ours at any index, known or new, or the entry's offset is no
  longer the one the run used. Checked first, so no agreement elsewhere can hide it.

"Live" means seen on oeis.org, by whoever put it there: it is never "accepted". And a result that is
`still_new` may have a draft waiting in another submitter's queue, which no request shows.
"""
from __future__ import annotations

import http.client
import re
import urllib.error
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Mapping

from . import config, db, submission
from .ingest import bfile
from .ingest.seqfile import Entry, parse

STILL_NEW, PARTLY_LIVE, LIVE, DISAGREES = "still_new", "partly_live", "live", "disagrees"
STATES = (STILL_NEW, PARTLY_LIVE, LIVE, DISAGREES)
MAX_LIVE_BFILE_BYTES = 16 * 1024 * 1024
# a line of a b-file is an index, a space and a term; `parse_bfile` turns each term into a number, which
# costs the square of its digits (a million digits took 3.6 s when measured, on the daemon's one thread)
MAX_LIVE_LINE_CHARS = submission.MAX_VALUE_DIGITS + 40


class Unreadable(RuntimeError):
    """The live entry or its b-file could not be read. Nothing was learned, so nothing is stored."""


@dataclass(frozen=True)
class Verdict:
    state: str
    last_index: int | None          # the largest n with every new index up to n live; None when the first is not
    detail: str                     # one sentence for a person; carries indices, never a term's value
    notes: tuple[str, ...] = field(default_factory=tuple)   # e.g. the keyword `more` is gone


def classify(terms: Mapping[int, object], offset: int, first_new: int, last_new: int,
             entry: Entry, live_bfile: bfile.BFile | None) -> Verdict:
    """What the live entry says about a result. `terms` are the artifact's, known and new, index to
    value (text or int; compared as canonical decimal text). Pure: no request, no clock."""
    notes = []
    if "more" not in entry.keywords:
        notes.append("the live entry no longer carries the keyword `more`")
    if "dead" in entry.keywords:
        notes.append("the live entry is marked `dead`")
    if entry.offset != offset:
        return Verdict(DISAGREES, None, f"the live entry's offset is {entry.offset}; this run used {offset}",
                       tuple(notes))
    sources = [("DATA", entry.data_values)]
    if live_bfile is not None and live_bfile.values:
        sources.append(("b-file", live_bfile.values))
    live: set[int] = set()
    for label, values in sources:
        for n in sorted(values):
            if n not in terms:
                continue
            if str(values[n]) != str(terms[n]):
                where = "a new term" if first_new <= n <= last_new else "a known term"
                return Verdict(DISAGREES, None, f"the live {label} has a different a({n}), {where} of this result",
                               tuple(notes))
            live.add(n)
    new_live = [n for n in range(first_new, last_new + 1) if n in live]
    total = last_new - first_new + 1
    reach = first_new - 1
    while reach + 1 <= last_new and reach + 1 in live:
        reach += 1
    last_index = reach if reach >= first_new else None
    if not new_live:
        return Verdict(STILL_NEW, None, f"none of the {total} new terms a({first_new})..a({last_new}) is on oeis.org",
                       tuple(notes))
    if len(new_live) == total:
        return Verdict(LIVE, last_index, f"all {total} new terms are on oeis.org and agree", tuple(notes))
    return Verdict(PARTLY_LIVE, last_index,
                   f"{len(new_live)} of {total} new terms are on oeis.org and agree"
                   + (f"; a({last_index + 1})..a({last_new}) are left" if last_index is not None and
                      len(new_live) == last_index - first_new + 1 else ""), tuple(notes))


def fetch(a_number: str, http_get: Callable[[str], bytes | None] | None = None) -> tuple[Entry, bfile.BFile | None]:
    """The live entry and its live b-file (there always is one: see `_live_bfile`). Two GETs through `bfile.http_get`.
    Writes nothing: the b-file cache belongs to the pipeline and is not refreshed from here.
    `Unreadable` for anything that is not an answer: no such entry, an HTML page, a network fault."""
    get = http_get or bfile.http_get
    try:
        body = get(f"{config.OEIS_URL}/search?q=id:{a_number}&fmt=text")
        if body is None:
            raise Unreadable(f"oeis.org has no entry {a_number} (404)")
        entry_text = body.decode("utf-8", errors="replace")
        entry = parse(entry_text)
        if entry is None or entry.a_number != a_number:
            raise Unreadable(f"oeis.org did not answer with the entry {a_number}")
        if not entry.data:
            raise Unreadable(f"the live entry {a_number} has no DATA terms that could be read")
        if not re.search(rf"^%O {a_number} -?[0-9]+(,|\s|$)", entry_text, re.M):
            # `parse` reads a missing or unreadable %O as offset 0, which would then be stored as a
            # disagreement with a run at any other offset: a false statement kept as a fact
            raise Unreadable(f"the live entry {a_number} has no offset line that could be read")
        raw = get(bfile.bfile_url(a_number))
    except Unreadable:
        raise
    except (urllib.error.URLError, http.client.HTTPException, OSError, ValueError) as e:
        # HTTPError and timeouts are URLError / OSError; a connection dropped inside a body
        # (IncompleteRead) and a broken status line are HTTPException, which is neither
        raise Unreadable(f"oeis.org could not be read ({type(e).__name__}: {str(e)[:200]})") from None
    return entry, _live_bfile(a_number, raw, entry)


def _live_bfile(a_number: str, raw: bytes | None, entry: Entry) -> bfile.BFile:
    """The live b-file, or `Unreadable`. Strict on purpose: DATA is cut short on a long entry, so the
    b-file is the only place its later terms show, and a b-file response that is not one (a rate-limit
    sentence with status 200, an empty body, a page, a body cut off before the new terms) read as "no
    b-file" would make the whole answer `still_new`. That is the direction that invites submitting what
    is already published. oeis.org serves a b-file for every entry, synthesized from DATA when none was
    uploaded (the five such files in this project's cache begin `# A... (b-file synthesized from
    sequence entry)`), so no b-file at all is not an answer either."""
    if raw is None:
        raise Unreadable(f"oeis.org has no b-file for {a_number} (404), though it serves one for every entry")
    if len(raw) > MAX_LIVE_BFILE_BYTES:
        raise Unreadable(f"the live b-file of {a_number} is {len(raw):,} bytes, more than is read here")
    text = raw.decode("utf-8", errors="replace")
    lowered = text.lower()
    if "<html" in lowered or "<!doctype" in lowered:
        raise Unreadable(f"oeis.org answered with a page instead of the b-file of {a_number}")
    if not text.endswith("\n"):
        raise Unreadable(f"the live b-file of {a_number} does not end with a line ending: the body was cut off")
    if any(len(line) > MAX_LIVE_LINE_CHARS for line in text.splitlines()):
        raise Unreadable(f"the live b-file of {a_number} has a line of more than {MAX_LIVE_LINE_CHARS:,} characters")
    live = bfile.parse_bfile(a_number, text)
    if live.malformed:
        raise Unreadable(f"the live b-file of {a_number} has a line that is not `n value`")
    if live.duplicates:
        raise Unreadable(f"the live b-file of {a_number} gives a({live.duplicates[0]}) twice")
    if not live.values:
        raise Unreadable(f"the live b-file of {a_number} holds no terms")
    data_last = max(entry.data_values)
    if live.last_index < data_last:
        raise Unreadable(f"the live b-file of {a_number} ends at a({live.last_index}), before the entry's own "
                         f"DATA does (a({data_last})): it is not the whole file")
    return live


def check(a_number: str, terms: Mapping[int, object], offset: int, first_new: int, last_new: int,
          http_get: Callable[[str], bytes | None] | None = None) -> Verdict:
    entry, live = fetch(a_number, http_get)
    return classify(terms, offset, first_new, last_new, entry, live)


# ---- a stored review --------------------------------------------------------------------------------------

CHECKED_STATUSES = db.OPEN_REVIEW_STATUSES      # new, reviewing, submitted: the ones a person still has to close


def artifact_terms(row: Mapping) -> dict[int, str]:
    """The terms in a review's artifact b-file, read as strictly as the "To submit" card reads them.
    `Unreadable` when the folder is not under `artifacts/`, or the file is not a clean b-file: a check
    against terms that cannot be trusted would be an answer about something else."""
    try:
        path = Path(str(row["artifact_path"] or ""))
        folder = (path if path.is_absolute() else config.ROOT / path).resolve()
        inside = folder.is_relative_to(config.ARTIFACTS.resolve()) and folder.is_dir()
    except (OSError, ValueError):
        inside = False
    if not inside:
        raise Unreadable(f"review #{row['id']}'s artifact folder was not found under artifacts/")
    found = submission.read_bfile(folder, str(row["a_number"]))
    if found.problems:
        raise Unreadable(f"review #{row['id']}'s artifact b-file cannot be used: {found.problems[0]}")
    return found.terms


def check_review(conn, review_id: int, http_get: Callable[[str], bytes | None] | None = None) -> Verdict:
    """Run the live check for one review and store its answer (`db.set_review_live`). Everything that
    can be refused without a request is refused before one is made: a database not migrated
    (`db.NotMigrated`), no such review (`KeyError`), an artifact that cannot be read (`Unreadable`).
    The caller holds the writers' lock: this makes requests, and the one-request-a-second limit is
    counted per process."""
    if not db.reviews_migrated(conn):
        raise db.NotMigrated()
    row = conn.execute("SELECT * FROM reviews WHERE id = ?", (review_id,)).fetchone()
    if row is None:
        raise KeyError(f"no review {review_id}")
    terms = artifact_terms(row)
    first_new, last_new = row["first_new_index"], row["last_new_index"]
    if not all(isinstance(n, int) and not isinstance(n, bool) for n in (first_new, last_new)):
        raise Unreadable(f"review #{review_id}'s indices are not whole numbers")
    if not (min(terms) < first_new <= last_new == max(terms)):
        raise Unreadable(f"review #{review_id}'s artifact b-file does not end with its new terms "
                         f"a({first_new})..a({last_new})")
    verdict = check(row["a_number"], terms, min(terms), first_new, last_new, http_get)
    db.set_review_live(conn, review_id, verdict.state, verdict.last_index)
    return verdict


def mirror_behind(conn, row: Mapping) -> str | None:
    """Why a review seen `live` cannot be closed as `published` yet, or None when it can: the gate
    `db.publish_review` is given by the command line and the dashboard.

    Closing lets the sequence back into the draw. If the next attempt would still start from the old
    known terms, it would run for as long as the first one did and find the same terms again. So the
    question is what an attempt would read, asked the way the attempt asks it
    (`attempt.offline_known_terms`: the mirror's entry, and the b-file when that is decided offline):

    * the entry no longer carries `more` in the local table: it is not drawn at all, so nothing to wait for;
    * an attempt could not decide its known terms offline (it would download the b-file, or skip): it
      would not start from stale terms either;
    * otherwise its known terms must reach the review's last new term.

    The table's own `data_terms` / `bfile_last_index` are not used: a sync never refreshes them for an
    entry that left `more`, and `bfile_last_index` cannot move while the review is open (both were
    found by review on 2026-11-25, as cases in which this gate could never be passed)."""
    from . import attempt                        # here, not at import: `attempt` is the heavy end of the pipeline
    a_number, last_new = row["a_number"], row["last_new_index"]
    seq = conn.execute("SELECT in_more FROM sequences WHERE a_number = ?", (a_number,)).fetchone()
    if seq is None or not seq["in_more"]:
        return None
    try:
        known = attempt.offline_known_terms(a_number)
    except Exception:                            # noqa: BLE001 -- an attempt would record a skip for it
        return None
    if known is None or known[1].last_index >= last_new:
        return None
    return (f"the local mirror does not have a({last_new}) of {a_number} yet (it ends at a({known[1].last_index})); "
            "close this review after the next sync")


def check_open_reviews(conn, log: Callable[[str], None], should_stop: Callable[[], bool] = lambda: False,
                       http_get: Callable[[str], bytes | None] | None = None) -> tuple[int, list[str]]:
    """The daemon's once-a-window pass: every review a person still has to close, oldest first, one try
    each. Returns (how many were checked, what could not be). Never raises for one review: a review that
    cannot be checked tonight is said and left with the answer it had."""
    if not db.reviews_migrated(conn):
        return 0, ["the live check is skipped: " + str(db.NotMigrated())]
    marks = ",".join("?" * len(CHECKED_STATUSES))
    ids = [r[0] for r in conn.execute(f"SELECT id FROM reviews WHERE status IN ({marks}) ORDER BY id", CHECKED_STATUSES)]
    done, failed = 0, []
    for review_id in ids:
        if should_stop():
            break
        try:
            verdict = check_review(conn, review_id, http_get)
        except Exception as e:                  # noqa: BLE001 -- one review's fault is not the next one's
            # `Unreadable` is the expected one. Anything else (a hand-edited row of the wrong shape, a
            # database briefly locked) would otherwise end the pass and leave every later review
            # unchecked, that night and, for a fault that does not go away, every night after
            said = str(e) if isinstance(e, Unreadable) else f"{type(e).__name__}: {str(e)[:200]}"
            failed.append(f"review #{review_id} was not checked against oeis.org: {said}")
            if conn.in_transaction:
                conn.rollback()
            continue
        done += 1
        log(f"review #{review_id}: {verdict.state} ({verdict.detail})" + "".join(f"; {n}" for n in verdict.notes))
    return done, failed
