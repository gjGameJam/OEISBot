"""The stored live check's classifier and fetcher (oeisbot.livecheck; item 58, Part B, slice 2).

Nothing here contacts oeis.org: `fetch` is given a fake `http_get`, and the real one is refused under a
test by `oeisbot.guard` anyway.
"""
from __future__ import annotations

import http.client
import urllib.error

import pytest

from oeisbot import attempt, livecheck
from oeisbot.ingest import bfile
from oeisbot.ingest.seqfile import parse
from oeisbot.terms import KnownTerms

A = "A385331"
KNOWN = {1: 1, 2: 11, 3: 3, 4: 4447}
NEW = {5: 7823, 6: 3, 7: 7}
OURS = {**KNOWN, **NEW}


def entry_text(values=KNOWN, offset=1, keywords="nonn,more", a=A):
    data = ",".join(str(values[n]) for n in sorted(values))
    return (f"%I {a} #7 Jun 25 2025\n%S {a} {data}\n%N {a} A test entry.\n%K {a} {keywords}\n"
            f"%O {a} {offset},2\n")


def bfile_text(values):
    return "".join(f"{n} {v}\n" for n, v in sorted(values.items()))


def verdict(live_data=KNOWN, live_b=None, offset=1, keywords="nonn,more", ours=OURS, first=5, last=7, at=1):
    entry = parse(entry_text(live_data, offset=offset, keywords=keywords))
    b = bfile.parse_bfile(A, bfile_text(live_b)) if live_b is not None else None
    return livecheck.classify(ours, at, first, last, entry, b)


# ---- the four states ---------------------------------------------------------------------------------------

def test_nothing_new_is_live():
    v = verdict()
    assert (v.state, v.last_index, v.notes) == ("still_new", None, ())
    assert v.detail == "none of the 3 new terms a(5)..a(7) is on oeis.org"


def test_all_of_them_live_in_data():
    v = verdict(live_data=OURS)
    assert (v.state, v.last_index) == ("live", 7) and v.detail == "all 3 new terms are on oeis.org and agree"


def test_all_of_them_live_only_in_the_bfile():
    v = verdict(live_b=OURS)
    assert (v.state, v.last_index) == ("live", 7)


def test_some_of_them_live_and_the_range_left_is_said():
    v = verdict(live_data={**KNOWN, 5: 7823})
    assert (v.state, v.last_index) == ("partly_live", 5)
    assert v.detail == "1 of 3 new terms are on oeis.org and agree; a(6)..a(7) are left"
    v = verdict(live_b={**KNOWN, 5: 7823, 6: 3})
    assert (v.state, v.last_index) == ("partly_live", 6) and v.detail.endswith("a(7)..a(7) are left")


def test_live_terms_with_a_hole_before_them_are_partly_live_with_no_reach():
    """A live b-file that has a(7) and not a(5): nothing from the first new index on is live in a row."""
    v = verdict(live_b={1: 1, 2: 11, 7: 7})
    assert (v.state, v.last_index) == ("partly_live", None)
    assert v.detail == "1 of 3 new terms are on oeis.org and agree"
    v = verdict(live_b={**KNOWN, 5: 7823, 7: 7})
    assert (v.state, v.last_index) == ("partly_live", 5) and "are left" not in v.detail


@pytest.mark.parametrize("live_data, live_b, where", [
    ({**KNOWN, 5: 7824}, None, "the live DATA has a different a(5), a new term of this result"),
    ({**KNOWN, 5: 7823, 6: 4}, None, "the live DATA has a different a(6), a new term of this result"),
    (KNOWN, {**OURS, 7: 8}, "the live b-file has a different a(7), a new term of this result"),
    ({**KNOWN, 2: 12}, None, "the live DATA has a different a(2), a known term of this result"),
    (KNOWN, {**KNOWN, 4: 1}, "the live b-file has a different a(4), a known term of this result"),
    ({**OURS, 1: 2}, OURS, "the live DATA has a different a(1), a known term of this result"),
])
def test_any_live_term_that_differs_is_a_disagreement_whatever_else_agrees(live_data, live_b, where):
    v = verdict(live_data=live_data, live_b=live_b)
    assert (v.state, v.last_index, v.detail) == ("disagrees", None, where)


def test_a_changed_offset_is_a_disagreement_even_when_the_values_would_line_up():
    v = verdict(offset=0)
    assert (v.state, v.detail) == ("disagrees", "the live entry's offset is 0; this run used 1")
    # the same terms one index down would otherwise read as "nothing live, nothing wrong"
    assert verdict(live_data={0: 1, 1: 11, 2: 3, 3: 4447}, offset=0).state == "disagrees"


def test_the_detail_never_carries_a_terms_value():
    for v in (verdict(live_data={**KNOWN, 5: 987654321}), verdict(live_b={**OURS, 7: 123456789}),
              verdict(live_data=OURS), verdict()):
        assert "987654321" not in v.detail and "123456789" not in v.detail and "7823" not in v.detail


def test_terms_are_compared_as_text_so_ours_may_be_text_or_numbers():
    as_text = {n: str(v) for n, v in OURS.items()}
    assert verdict(live_data=OURS, ours=as_text).state == "live"
    assert verdict(live_data={**KNOWN, 5: 7824}, ours=as_text).state == "disagrees"
    big = 10 ** 60 + 7
    assert verdict(live_b={**KNOWN, 5: big}, ours={**KNOWN, 5: str(big)}, first=5, last=5).state == "live"
    assert verdict(live_b={**KNOWN, 5: big + 1}, ours={**KNOWN, 5: str(big)}, first=5, last=5).state == "disagrees"


def test_negative_terms_and_a_negative_offset():
    ours = {-2: -5, -1: 0, 0: 7, 1: -9}
    assert verdict(live_data={-2: -5, -1: 0}, offset=-2, ours=ours, first=0, last=1, at=-2).state == "still_new"
    assert verdict(live_data=ours, offset=-2, ours=ours, first=0, last=1, at=-2).state == "live"
    assert verdict(live_data={-2: -5, -1: 0, 0: -7}, offset=-2, ours=ours, first=0, last=1, at=-2).state == "disagrees"


def test_live_terms_beyond_ours_change_nothing():
    v = verdict(live_data={**OURS, 8: 99, 9: 100})
    assert (v.state, v.last_index) == ("live", 7)


@pytest.mark.parametrize("keywords, notes", [
    ("nonn", ("the live entry no longer carries the keyword `more`",)),
    ("nonn,more,dead", ("the live entry is marked `dead`",)),
    ("dead", ("the live entry no longer carries the keyword `more`", "the live entry is marked `dead`")),
    ("nonn,nomore", ("the live entry no longer carries the keyword `more`",)),
])
def test_a_keyword_change_is_a_note_on_whatever_the_state_is(keywords, notes):
    assert verdict(keywords=keywords).notes == notes and verdict(keywords=keywords).state == "still_new"
    assert verdict(keywords=keywords, live_data=OURS).notes == notes
    assert verdict(keywords=keywords, offset=3).notes == notes


def test_the_states_are_the_ones_the_table_allows():
    from oeisbot import db
    assert livecheck.STATES == db.LIVE_STATES


# ---- the fetcher --------------------------------------------------------------------------------------------

SAME = object()         # the b-file oeis.org synthesizes from DATA for an entry nobody uploaded one for


def synthesized(entry):
    values = parse(entry).data_values
    a = parse(entry).a_number
    return f"# {a} (b-file synthesized from sequence entry)\n" + bfile_text(values)


def getter(entry=entry_text(), b=SAME, calls=None):
    def get(url, timeout=60):
        if calls is not None:
            calls.append(url)
        body = (synthesized(entry) if b is SAME else b) if url.endswith(".txt") else entry
        if isinstance(body, BaseException):
            raise body
        return body.encode() if isinstance(body, str) else body
    return get


def test_two_gets_the_entry_then_the_bfile_and_nothing_written(tmp_path, monkeypatch):
    from oeisbot import config
    monkeypatch.setattr(config, "BFILE_CACHE", tmp_path / "bfiles")
    calls: list[str] = []
    entry, live = livecheck.fetch(A, getter(b=bfile_text(OURS), calls=calls))
    assert calls == ["https://oeis.org/search?q=id:A385331&fmt=text", "https://oeis.org/A385331/b385331.txt"]
    assert entry.a_number == A and entry.data_values == KNOWN and live.values == OURS
    assert not (tmp_path / "bfiles").exists()               # the pipeline's cache is not refreshed from here


def test_the_bfile_oeis_synthesizes_from_data_is_read_like_any_other():
    """oeis.org serves a b-file for every entry; for one with no upload it is made from DATA and begins
    with a comment line saying so (five such files are in this project's cache)."""
    entry, live = livecheck.fetch(A, getter())
    assert entry.offset == 1 and live.values == KNOWN and live.malformed == []
    assert livecheck.check(A, OURS, 1, 5, 7, getter()).state == "still_new"
    assert livecheck.check(A, OURS, 1, 5, 7, getter(b=bfile_text(OURS))).state == "live"


@pytest.mark.parametrize("body, said", [
    (None, "has no b-file for A385331 (404), though it serves one for every entry"),
    ("Too many requests. Please slow down.\n", "has a line that is not `n value`"),
    ("", "does not end with a line ending: the body was cut off"),
    ("\n", "holds no terms"),
    ("# A385331 (b-file synthesized from sequence entry)\n", "holds no terms"),
    ('{"error": "rate limited"}\n', "has a line that is not `n value`"),
    ("<!-- " + "x" * 600 + " -->\n<html><body>busy</body></html>\n", "a page instead of the b-file"),
    ("<!DOCTYPE HTML PUBLIC>\n", "a page instead of the b-file"),
    ("1 1\n2 11\n3 3\n4 4447\n5", "does not end with a line ending: the body was cut off"),
    ("1 1\n2 11\n3 3\n4 4447\n5 78", "does not end with a line ending: the body was cut off"),
    ("1 1\n2 11\n3 3\n4 4447\n5\n", "has a line that is not `n value`"),
    ("1 1\n2 11\n3 3\n4 4447\n5 7823 oops\n", "has a line that is not `n value`"),
    ("1 1\n2 11\n3 3\n", "ends at a(3), before the entry's own DATA does (a(4)): it is not the whole file"),
    ("1 1\n2 11\n3 3\n4 4447\n5 " + "7" * 10_050 + "\n", "has a line of more than 10,040 characters"),
])
def test_a_bfile_response_that_is_not_the_whole_bfile_is_unreadable_and_never_still_new(body, said):
    """The blocker of the slice's review: each of these was read as "no b-file", and the answer, made
    from DATA alone, was `still_new`. DATA is cut short on a long entry, so that is the answer that
    invites submitting what is already published."""
    with pytest.raises(livecheck.Unreadable) as e:
        livecheck.check(A, OURS, 1, 5, 7, getter(b=body))
    assert said in str(e.value)


def test_a_term_line_at_the_cap_is_read_and_a_comment_line_is_not_a_fault():
    body = "# a comment\n1 1\n2 11\n3 3\n4 4447\n5 " + "7" * 10_000 + " # trailing\n"
    _, live = livecheck.fetch(A, getter(b=body))
    assert live.last_index == 5 and live.malformed == []


@pytest.mark.parametrize("o_line", ["", "%O A385331 ?\n", "%O A385331\n", "%O A000001 1,2\n"])
def test_an_entry_whose_offset_line_cannot_be_read_is_unreadable_not_a_disagreement(o_line):
    text = entry_text().replace("%O A385331 1,2\n", o_line)
    with pytest.raises(livecheck.Unreadable, match="has no offset line that could be read"):
        livecheck.check(A, OURS, 1, 5, 7, getter(text, bfile_text(KNOWN)))


@pytest.mark.parametrize("o_line, offset", [("%O A385331 1,2\n", 1), ("%O A385331 0\n", 0), ("%O A385331 -2,1\n", -2)])
def test_an_offset_line_in_any_of_its_real_forms_is_read(o_line, offset):
    text = entry_text().replace("%O A385331 1,2\n", o_line)
    assert livecheck.fetch(A, getter(text, bfile_text(parse(text).data_values)))[0].offset == offset


@pytest.mark.parametrize("entry, b, said", [
    (None, None, "oeis.org has no entry A385331 (404)"),
    ("<html><body>Too many requests</body></html>", None, "oeis.org did not answer with the entry A385331"),
    ("", None, "oeis.org did not answer with the entry A385331"),
    (entry_text(a="A000001"), None, "oeis.org did not answer with the entry A385331"),
    (entry_text().replace("%S A385331 1,11,3,4447\n", ""), None, "has no DATA terms that could be read"),
    (entry_text().replace("1,11,3,4447", "1,x,3"), None, "has no DATA terms that could be read"),
    (entry_text(), "<!DOCTYPE html><HTML><body>error</body></html>", "a page instead of the b-file"),
    (entry_text(), "1 1\n2 11\n2 12\n", "the live b-file of A385331 gives a(2) twice"),
    (urllib.error.URLError("timed out"), None, "oeis.org could not be read (URLError"),
    (TimeoutError("read timed out"), None, "oeis.org could not be read (TimeoutError"),
    (urllib.error.HTTPError("u", 503, "Service Unavailable", None, None), None, "oeis.org could not be read (HTTPError"),
    (entry_text(), urllib.error.HTTPError("u", 429, "Too Many Requests", None, None), "oeis.org could not be read (HTTPError"),
    (entry_text(), ConnectionResetError("reset"), "oeis.org could not be read (ConnectionResetError"),
    (http.client.IncompleteRead(b""), None, "oeis.org could not be read (IncompleteRead"),
    (entry_text(), http.client.IncompleteRead(b"1 1\n"), "oeis.org could not be read (IncompleteRead"),
    (http.client.BadStatusLine("x"), None, "oeis.org could not be read (BadStatusLine"),
])
def test_what_is_not_an_answer_is_unreadable_and_never_a_state(entry, b, said):
    with pytest.raises(livecheck.Unreadable) as e:
        livecheck.check(A, OURS, 1, 5, 7, getter(entry, b))
    assert said in str(e.value)


def test_a_live_bfile_past_the_size_cap_is_not_parsed(monkeypatch):
    monkeypatch.setattr(livecheck, "MAX_LIVE_BFILE_BYTES", 10)
    with pytest.raises(livecheck.Unreadable, match="more than is read here"):
        livecheck.fetch(A, getter(b=bfile_text(OURS)))


def test_a_fault_that_is_not_the_networks_is_not_swallowed():
    with pytest.raises(ZeroDivisionError):
        livecheck.fetch(A, getter(entry=ZeroDivisionError()))


def test_the_default_getter_is_the_pipelines_rate_limited_one(monkeypatch):
    """Invariant 2: oeis.org only through `bfile.http_get`. Looked up at call time, so a test (and the
    guard) that replaces it is what `fetch` uses."""
    calls: list[str] = []
    monkeypatch.setattr(bfile, "http_get", getter(calls=calls))
    assert livecheck.check(A, OURS, 1, 5, 7).state == "still_new" and len(calls) == 2


def test_the_real_getter_is_refused_under_a_test():
    # the wall in conftest.py answers first; behind it `guard.refuse_network` would. Either way no request
    with pytest.raises(Exception, match="replace bfile.http_get|RealProjectRefused|refused"):
        livecheck.fetch(A)


def test_the_module_sends_nothing_but_gets_through_http_get():
    import ast
    import inspect
    tree = ast.parse(inspect.getsource(livecheck))
    names = {n.attr if isinstance(n, ast.Attribute) else n.id for n in ast.walk(tree)
             if isinstance(n, (ast.Attribute, ast.Name))}
    assert not {"urlopen", "Request", "socket", "requests", "httpx", "post", "put", "write_bytes", "write_text",
                "open", "unlink", "mkdir"} & names
    assert "http_get" in names


# ---- the pipeline's own re-check gives the same answer where the two overlap ---------------------------------

@pytest.mark.parametrize("live_data, live_b, state, still_new", [
    (KNOWN, None, "still_new", True),
    (KNOWN, KNOWN, "still_new", True),
    (OURS, None, "live", False),
    ({**KNOWN, 5: 7823}, None, "partly_live", False),
    (KNOWN, {**KNOWN, 5: 7823, 6: 3}, "partly_live", False),
    ({**KNOWN, 5: 1}, None, "disagrees", False),
    (KNOWN, {**OURS, 7: 1}, "disagrees", False),
])
def test_recheck_and_the_live_check_agree_on_whether_the_terms_are_new(monkeypatch, live_data, live_b, state, still_new):
    """`attempt.recheck` is left as it is and not reused (it answers yes or no in a sentence, and counts
    "could not read" as "not new"). On what both can express they must not differ."""
    text = entry_text(live_data)
    parsed_b = bfile.parse_bfile(A, bfile_text(live_b)) if live_b is not None else None
    monkeypatch.setattr(bfile, "fetch", lambda a, refresh=False: parsed_b)
    monkeypatch.setattr(bfile, "fetch_entry_text", lambda a: text)
    ok, _ = attempt.recheck(KnownTerms(A, 1, dict(KNOWN), "data"), 5, dict(NEW))
    v = livecheck.check(A, OURS, 1, 5, 7, getter(text, bfile_text(live_b) if live_b is not None else SAME))
    assert v.state == state and ok is still_new and (v.state == "still_new") is ok


# ---- a stored review: check, store, and the daemon's pass -----------------------------------------------------

@pytest.fixture
def home(tmp_path, monkeypatch):
    """A database with one open review (A000001, a(2)..a(3) after a(0), a(1)) and its artifact b-file."""
    from oeisbot import config, db, lock
    from .test_db import make_result
    monkeypatch.setattr(config, "ROOT", tmp_path)
    monkeypatch.setattr(config, "DATA", tmp_path / "data")
    monkeypatch.setattr(config, "ARTIFACTS", tmp_path / "artifacts")
    monkeypatch.setattr(config, "DB_PATH", tmp_path / "data" / "oeisbot.sqlite3")
    monkeypatch.setattr(config, "BFILE_CACHE", tmp_path / "data" / "bfiles")
    monkeypatch.setattr(lock, "ACQUIRE_PAUSE_S", 0.0)
    conn = db.connect(config.DB_PATH)
    db.upsert_sequences(conn, [db.SequenceRow("A000001", "Test sequence", 0, "nonn,more", 2, 3, "pari", 0, False)])
    aid = db.record_attempt(conn, make_result(), started_at=db.now())
    folder = tmp_path / "artifacts" / "A000001" / f"attempt-{aid}"
    folder.mkdir(parents=True)
    (folder / "b000001.txt").write_bytes(b"0 0\r\n1 1\r\n2 2\r\n3 3\r\n")
    rid = db.add_review(conn, "A000001", aid, f"artifacts\\A000001\\attempt-{aid}", 2, 3)
    conn.execute("UPDATE reviews SET created_at = '2026-09-21T01:42:11+00:00', updated_at = '2026-09-21T01:42:11+00:00'")
    conn.commit()
    # `cli` calls `db.connect()` with its default path, which is the real database's (bound when db.py was
    # imported): the commands below get this test's own connection instead
    monkeypatch.setattr(db, "connect", lambda *a, **k: conn)
    yield conn, rid, folder
    conn.close()


def live(values, a="A000001", offset=0):
    return getter(entry_text(values, offset=offset, a=a))


def stored(conn, rid):
    """(state, last index, checked?, status, updated_at untouched?). The fixture backdates both stamps, so
    a write that moved `updated_at` to now would show as 0 in the last place."""
    return tuple(conn.execute("SELECT live_state, live_last_index, live_checked_at IS NOT NULL, status, "
                              "updated_at = '2026-09-21T01:42:11+00:00' FROM reviews WHERE id = ?", (rid,)).fetchone())


@pytest.mark.parametrize("values, state, last", [
    ({0: 0, 1: 1}, "still_new", None), ({0: 0, 1: 1, 2: 2}, "partly_live", 2),
    ({0: 0, 1: 1, 2: 2, 3: 3}, "live", 3), ({0: 0, 1: 1, 2: 9}, "disagrees", None), ({0: 5, 1: 1}, "disagrees", None),
])
def test_a_reviews_check_is_stored_and_moves_nothing_else(home, values, state, last):
    conn, rid, _ = home
    v = livecheck.check_review(conn, rid, live(values))
    assert (v.state, v.last_index) == (state, last)
    assert stored(conn, rid) == (state, last, 1, "new", 1)          # the status and updated_at are the person's


def test_the_check_uses_the_artifacts_first_index_as_the_offset(home):
    conn, rid, _ = home
    assert livecheck.check_review(conn, rid, live({1: 0, 2: 1}, offset=1)).state == "disagrees"


def _unlink(conn, rid, f):
    (f / "b000001.txt").unlink()


def _gap(conn, rid, f):
    (f / "b000001.txt").write_bytes(b"0 0\n2 2\n")


def _short(conn, rid, f):
    (f / "b000001.txt").write_bytes(b"0 0\n1 1\n2 2\n")


def _no_known(conn, rid, f):
    (f / "b000001.txt").write_bytes(b"2 2\n3 3\n")


def _outside(conn, rid, f):
    conn.execute("UPDATE reviews SET artifact_path = ?", (str(f.parent.parent.parent),))


def _dots(conn, rid, f):
    conn.execute("UPDATE reviews SET artifact_path = ?", ("..\\..",))


def _nul(conn, rid, f):
    conn.execute("UPDATE reviews SET artifact_path = ?", ("artifacts\\A000001\\attempt-1\x00",))


@pytest.mark.parametrize("break_it, said", [
    (_unlink, "artifact b-file cannot be used: b000001.txt is not in the artifact folder"),
    (_gap, "artifact b-file cannot be used: b000001.txt skips an index"),
    (_short, "does not end with its new terms a(2)..a(3)"),
    (_no_known, "does not end with its new terms a(2)..a(3)"),
    (_outside, "artifact folder was not found under artifacts/"),
    (_dots, "artifact folder was not found under artifacts/"),
    (_nul, "artifact folder was not found under artifacts/"),
])
def test_an_artifact_that_cannot_be_trusted_is_refused_before_any_request(home, break_it, said):
    conn, rid, folder = home
    break_it(conn, rid, folder)
    conn.commit()
    calls: list[str] = []
    with pytest.raises(livecheck.Unreadable) as e:
        livecheck.check_review(conn, rid, getter(calls=calls))
    assert said in str(e.value) and calls == [] and stored(conn, rid)[:3] == (None, None, 0)


def test_no_such_review_and_an_unmigrated_database_make_no_request(home, monkeypatch):
    from oeisbot import db
    conn, rid, _ = home
    calls: list[str] = []
    with pytest.raises(KeyError):
        livecheck.check_review(conn, rid + 5, getter(calls=calls))
    monkeypatch.setattr(db, "reviews_migrated", lambda c: False)
    with pytest.raises(db.NotMigrated):
        livecheck.check_review(conn, rid, getter(calls=calls))
    assert calls == []
    assert livecheck.check_open_reviews(conn, pytest.fail, http_get=getter(calls=calls)) == (
        0, ["the live check is skipped: " + str(db.NotMigrated())])
    assert calls == []


def test_a_fetch_that_fails_stores_nothing_and_keeps_the_answer_there_was(home):
    conn, rid, _ = home
    livecheck.check_review(conn, rid, live({0: 0, 1: 1, 2: 2}))
    query = "SELECT live_state, live_last_index, live_checked_at FROM reviews WHERE id = ?"
    before = tuple(conn.execute(query, (rid,)).fetchone())
    with pytest.raises(livecheck.Unreadable):
        livecheck.check_review(conn, rid, getter(entry=urllib.error.URLError("down")))
    assert tuple(conn.execute(query, (rid,)).fetchone()) == before and before[0] == "partly_live"


def test_the_nightly_pass_checks_every_open_review_once_and_survives_each_failure(home):
    from oeisbot import db
    from .test_db import make_result
    conn, rid, folder = home
    ids = {"new": rid}
    for i, status in enumerate(("reviewing", "submitted", "rejected", "published"), 2):
        a = f"A00000{i}"
        aid = db.record_attempt(conn, make_result(sha_source=status), started_at=db.now())
        f = folder.parent.parent / a / f"attempt-{aid}"
        f.mkdir(parents=True)
        (f / f"b00000{i}.txt").write_bytes(b"0 0\n1 1\n2 2\n3 3\n")
        ids[status] = db.add_review(conn, a, aid, str(f), 2, 3)
        db.set_review_status(conn, ids[status], status)
    asked: list[str] = []

    def get(url, timeout=60):
        asked.append(url)
        a = url.split("id:")[1][:7] if "id:" in url else url.split("/")[3]
        if a == "A000002":
            raise urllib.error.URLError("down")
        text = entry_text({0: 0, 1: 1, 2: 2, 3: 3} if a == "A000003" else {0: 0, 1: 1}, offset=0, a=a)
        return (synthesized(text) if url.endswith(".txt") else text).encode()

    lines: list[str] = []
    done, failed = livecheck.check_open_reviews(conn, lines.append, http_get=get)
    assert done == 2 and len(failed) == 1
    assert failed[0].startswith(f"review #{ids['reviewing']} was not checked against oeis.org: oeis.org could not be read (URLError")
    assert lines == [f"review #{ids['new']}: still_new (none of the 2 new terms a(2)..a(3) is on oeis.org)",
                     f"review #{ids['submitted']}: live (all 2 new terms are on oeis.org and agree)"]
    assert [u.split("id:")[1][:7] for u in asked if "id:" in u] == ["A000001", "A000002", "A000003"]   # never a closed one
    assert [stored(conn, ids[s])[0] for s in ("new", "reviewing", "submitted", "rejected", "published")] == [
        "still_new", None, "live", None, None]
    assert [stored(conn, i)[3] for i in ids.values()] == list(ids)                 # no status moved: closing is a person's
    assert not conn.in_transaction


def test_one_reviews_fault_of_any_kind_does_not_cost_the_reviews_after_it(home, monkeypatch):
    """`Unreadable` is the expected failure. A fault of another kind on the first review (here a row whose
    index was hand-edited to text, and then an error nobody listed) must not leave the second unchecked."""
    from oeisbot import db
    from .test_db import make_result
    conn, rid, folder = home
    aid = db.record_attempt(conn, make_result(sha_source="second"), started_at=db.now())
    f = folder.parent.parent / "A000002" / f"attempt-{aid}"
    f.mkdir(parents=True)
    (f / "b000002.txt").write_bytes(b"0 0\n1 1\n2 2\n3 3\n")
    second = db.add_review(conn, "A000002", aid, str(f), 2, 3)
    conn.execute("UPDATE reviews SET first_new_index = 'abc' WHERE id = ?", (rid,))
    conn.commit()
    answer = getter(entry_text({0: 0, 1: 1}, offset=0, a="A000002"))
    done, failed = livecheck.check_open_reviews(conn, lambda s: None, http_get=answer)
    assert done == 1 and failed == [f"review #{rid} was not checked against oeis.org: review #{rid}'s indices are not whole numbers"]
    assert stored(conn, second)[0] == "still_new"

    real = livecheck.check_review
    monkeypatch.setattr(livecheck, "check_review", lambda c, i, g=None: (_ for _ in ()).throw(ZeroDivisionError("x"))
                        if i == rid else real(c, i, g))
    done, failed = livecheck.check_open_reviews(conn, lambda s: None, http_get=answer)
    assert done == 1 and failed == [f"review #{rid} was not checked against oeis.org: ZeroDivisionError: x"]


def test_a_stop_asked_for_during_one_review_leaves_the_next_untouched(home):
    from oeisbot import db
    from .test_db import make_result
    conn, rid, folder = home
    aid = db.record_attempt(conn, make_result(sha_source="second"), started_at=db.now())
    second = db.add_review(conn, "A000002", aid, str(folder), 2, 3)
    stop: list[bool] = []
    inner = live({0: 0, 1: 1})

    def get(url, timeout=60):
        stop.append(True)                                   # the stop request arrives while review 1 is asked
        return inner(url)

    done, failed = livecheck.check_open_reviews(conn, lambda s: None, should_stop=lambda: bool(stop), http_get=get)
    assert (done, failed) == (1, []) and stored(conn, rid)[0] == "still_new" and stored(conn, second)[0] is None
    assert len(stop) == 2


def test_the_nightly_pass_stops_between_reviews_when_asked(home):
    conn, rid, _ = home
    calls: list[str] = []
    assert livecheck.check_open_reviews(conn, pytest.fail, should_stop=lambda: True, http_get=getter(calls=calls)) == (0, [])
    assert calls == [] and stored(conn, rid)[0] is None


def test_a_keyword_note_is_part_of_the_nights_line(home):
    conn, rid, _ = home
    lines: list[str] = []
    livecheck.check_open_reviews(conn, lines.append,
                                 http_get=getter(entry_text({0: 0, 1: 1}, offset=0, a="A000001", keywords="nonn")))
    assert lines == [f"review #{rid}: still_new (none of the 2 new terms a(2)..a(3) is on oeis.org); "
                     "the live entry no longer carries the keyword `more`"]


# ---- `oeisbot review check` -----------------------------------------------------------------------------------

def test_the_command_checks_under_the_writers_lock_and_prints_the_answer(home, monkeypatch, capsys):
    from oeisbot import cli, db, lock
    conn, rid, _ = home
    held: list[bool] = []

    def get(url, timeout=60):
        held.append(lock.held())
        text = entry_text({0: 0, 1: 1, 2: 2, 3: 3}, offset=0, a="A000001", keywords="nonn")
        return (synthesized(text) if url.endswith(".txt") else text).encode()

    monkeypatch.setattr(bfile, "http_get", get)
    real_store = db.set_review_live
    monkeypatch.setattr(db, "set_review_live", lambda *a: (held.append(lock.held()), real_store(*a))[1])
    assert cli.main(["review", "check", str(rid)]) == 0
    assert capsys.readouterr().out == (f"review #{rid}: live (all 2 new terms are on oeis.org and agree)\n"
                                       "  note: the live entry no longer carries the keyword `more`\n")
    assert held == [True, True, True] and not lock.held()       # both requests, and the store
    assert stored(conn, rid)[:2] == ("live", 3)


def test_the_command_is_refused_while_a_daemon_holds_the_lock_and_list_and_set_are_not(home, monkeypatch, capsys):
    from oeisbot import cli, lock
    conn, rid, _ = home
    monkeypatch.setattr(bfile, "http_get", lambda *a, **k: pytest.fail("a request was made"))
    with lock.writer("daemon"):
        with pytest.raises(SystemExit) as e:
            cli.main(["review", "check", str(rid)])
        assert "daemon" in str(e.value)
        assert cli.main(["review", "list"]) == 0
        assert cli.main(["review", "set", str(rid), "reviewing", "--note", "reading"]) == 0
    assert stored(conn, rid)[0] is None and stored(conn, rid)[3] == "reviewing"
    assert "review" not in cli.LOCKED


def test_the_command_says_what_it_could_not_do(home, monkeypatch):
    from oeisbot import cli, db
    conn, rid, _ = home
    with pytest.raises(SystemExit, match="no review 99"):
        cli.main(["review", "check", "99"])
    with pytest.raises(SystemExit):
        cli.main(["review", "set", str(rid), "bogus"])                 # argparse: not one of the statuses
    monkeypatch.setattr(bfile, "http_get", getter(entry=urllib.error.URLError("down")))
    with pytest.raises(SystemExit, match=f"review #{rid} not checked: oeis.org could not be read"):
        cli.main(["review", "check", str(rid)])
    monkeypatch.setattr(db, "reviews_migrated", lambda c: False)
    with pytest.raises(SystemExit, match="not checked: the reviews table has not been migrated"):
        cli.main(["review", "check", str(rid)])
    with pytest.raises(SystemExit, match="not changed: the reviews table has not been migrated"):
        cli.main(["review", "set", str(rid), "published"])
    assert cli.main(["review", "set", str(rid), "reviewing"]) == 0
    assert stored(conn, rid)[3] == "reviewing"


def test_review_set_published_is_the_checked_close_unless_forced(home, monkeypatch, capsys):
    """`oeisbot review set ID published` has the two conditions the dashboard's button will have: the
    stored check says `live`, and an attempt would not start from stale terms. Until review it went
    through the plain status write and skipped both. `--force` is the hand override, and the refusal
    names it."""
    from oeisbot import attempt, cli, db
    from oeisbot.terms import KnownTerms
    conn, rid, _ = home
    monkeypatch.setattr(attempt, "offline_known_terms",
                        lambda a: (object(), KnownTerms(a, 0, {0: 0, 1: 1}, "data")))        # the mirror ends at a(1)
    with pytest.raises(SystemExit) as e:
        cli.main(["review", "set", str(rid), "published"])
    assert "says `not checked`, not `live`" in str(e.value) and "`--force` closes it anyway" in str(e.value)
    db.set_review_live(conn, rid, "live", 3)
    with pytest.raises(SystemExit, match="close this review after the next sync"):
        cli.main(["review", "set", str(rid), "published"])
    assert stored(conn, rid)[3] == "new"
    monkeypatch.setattr(attempt, "offline_known_terms",
                        lambda a: (object(), KnownTerms(a, 0, {0: 0, 1: 1, 2: 2, 3: 3}, "data")))
    assert cli.main(["review", "set", str(rid), "published", "--note", "seen on the entry"]) == 0
    row = conn.execute("SELECT status, note FROM reviews WHERE id = ?", (rid,)).fetchone()
    assert tuple(row) == ("published", "published (was new)\nseen on the entry")
    assert cli.main(["review", "set", str(rid), "new"]) == 0                                  # reopened by hand
    conn.execute("UPDATE reviews SET live_state = 'disagrees', live_last_index = NULL WHERE id = ?", (rid,))
    conn.commit()
    assert cli.main(["review", "set", str(rid), "published", "--force", "--note", "by hand"]) == 0
    assert tuple(conn.execute("SELECT status, note FROM reviews WHERE id = ?", (rid,)).fetchone()) == ("published", "by hand")
    assert set(db.REVIEW_STATUSES) == {"new", "reviewing", "submitted", "rejected", "published"}


def test_review_set_says_what_it_could_not_do_instead_of_a_traceback(home):
    from oeisbot import cli, db
    from .test_db import make_result
    conn, rid, _ = home
    with pytest.raises(SystemExit, match="^no review 99$"):
        cli.main(["review", "set", "99", "reviewing"])
    with pytest.raises(SystemExit, match="^no review 99$"):
        cli.main(["review", "set", "99", "published"])
    aid = db.record_attempt(conn, make_result(sha_source="second"), started_at=db.now())
    second = db.add_review(conn, "A000001", aid, "artifacts/x", 2, 3)
    assert cli.main(["review", "set", str(rid), "submitted"]) == 0
    with pytest.raises(SystemExit, match=f"review #{second} not changed: A000001 already has a submitted review"):
        cli.main(["review", "set", str(second), "submitted"])


def test_a_lock_file_that_cannot_be_opened_is_said(home, monkeypatch):
    from oeisbot import cli, lock

    def no_lock(command):
        raise PermissionError(13, "Access is denied")

    monkeypatch.setattr(lock, "writer", no_lock)
    with pytest.raises(SystemExit, match="not checked: could not open the writers' lock"):
        cli.main(["review", "check", "1"])


# ---- after the slice's mutation run: what no test had held --------------------------------------------------------

def test_an_artifact_that_starts_at_one_is_checked_at_offset_one(home):
    """Every artifact in these tests started at a(0), so a check that passed 0 for the offset was never
    wrong. The offset is the artifact's first index."""
    conn, rid, folder = home
    (folder / "b000001.txt").write_bytes(b"1 5\n2 6\n3 7\n4 8\n")
    conn.execute("UPDATE reviews SET first_new_index = 3, last_new_index = 4 WHERE id = ?", (rid,))
    conn.commit()
    assert livecheck.check_review(conn, rid, live({1: 5, 2: 6}, offset=1)).state == "still_new"
    assert livecheck.check_review(conn, rid, live({1: 5, 2: 6, 3: 7, 4: 8}, offset=1)).state == "live"
    assert livecheck.check_review(conn, rid, live({0: 5, 1: 6}, offset=0)).state == "disagrees"


def test_an_artifact_that_runs_past_the_reviews_last_term_is_not_the_reviews_artifact(home):
    conn, rid, folder = home
    (folder / "b000001.txt").write_bytes(b"0 0\n1 1\n2 2\n3 3\n4 4\n")          # the review covers a(2)..a(3)
    calls: list[str] = []
    with pytest.raises(livecheck.Unreadable, match=r"does not end with its new terms a\(2\)\.\.a\(3\)"):
        livecheck.check_review(conn, rid, getter(calls=calls))
    assert calls == []
