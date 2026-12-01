from __future__ import annotations

import argparse

import pytest

fastapi = pytest.importorskip("fastapi")
from fastapi.testclient import TestClient  # noqa: E402

from datetime import datetime  # noqa: E402

from oeisbot import config, db, submission  # noqa: E402
from oeisbot.dashboard import app as dashboard  # noqa: E402

from .test_db import make_result  # noqa: E402


@pytest.fixture
def client(tmp_path, monkeypatch):
    path = tmp_path / "t.sqlite3"
    monkeypatch.setattr(config, "DB_PATH", path)
    monkeypatch.setattr(config, "ARTIFACTS", tmp_path / "artifacts")
    monkeypatch.setattr(config, "ROOT", tmp_path)
    # its own data directory too: a card reads `data/oeis_name.txt`, and without this every card test would
    # read the real one from the day the user creates it
    monkeypatch.setattr(config, "DATA", tmp_path / "data")
    conn = db.connect(path)
    db.upsert_sequences(conn, [db.SequenceRow("A000001", "Test sequence", 0, "nonn,more", 20, 3, "pari", 0, False),
                               db.SequenceRow("A000002", "Other sequence", 0, "nonn,more", 20, 3, "pari", 0, False)])
    aid = db.record_attempt(conn, make_result(), started_at="2026-09-17T10:00:00+00:00")
    folder = tmp_path / "artifacts" / "A000001" / f"attempt-{aid}"
    folder.mkdir(parents=True)
    (folder / "README.md").write_text("# hello")
    (tmp_path / "secret.txt").write_text("nope")
    db.add_review(conn, "A000001", aid, f"artifacts/A000001/attempt-{aid}", 2, 3)
    conn.close()
    return TestClient(dashboard.app)


def test_endpoints(client):
    assert client.get("/api/summary").json()["wins"] == 1
    est = client.get("/api/estimator").json()
    assert est["stats"]["finished"] == 2 and est["stats"]["within_2x"] == 1.0
    assert [r["a_number"] for r in client.get("/api/queue").json()["rows"]] == ["A000002"]   # open review excluded
    att = client.get("/api/attempts?outcome=extended").json()
    assert len(att["rows"]) == 1 and att["failure_counts"] == {"max_new_terms": 1}
    reviews = client.get("/api/reviews").json()["rows"]
    assert reviews[0]["files"] == ["README.md"]
    assert client.get("/api/history").json()["days"][0]["wins"] == 1


def test_artifact_files_are_confined(client):
    rid = client.get("/api/reviews").json()["rows"][0]["id"]
    assert client.get(f"/api/reviews/{rid}/files/README.md").text == "# hello"
    for evil in ("..%2F..%2F..%2Fsecret.txt", r"..\..\..\secret.txt"):
        r = client.get(f"/api/reviews/{rid}/files/{evil}")
        assert r.status_code == 404 and "nope" not in r.text
    assert client.get(f"/api/reviews/{rid}/files/nope.md").status_code == 404


def test_api_never_writes(client, monkeypatch):
    """Every connection an endpoint opens is read-only and the database file itself is not touched. What this
    does not cover: SQLite rewrites the `-shm` file beside a WAL database on every read, read-only or not
    (docs/known-limitations.md), so "nothing on disk changes" is not the claim."""
    from oeisbot import attempt, select
    monkeypatch.setattr(attempt, "session_pool", lambda conn, budgets, *, model, alpha=1.0: (
        [select.Candidate("A000001", "Test sequence", 1.0, 1.0, "pari"), select.Candidate("A000002", "Other sequence", 2.0, 0.5, "pari")],
        attempt.Runnable(conn, budgets, model)))
    monkeypatch.setattr(dashboard, "_live", {})
    opened = []
    real_connect = db.connect

    def spy(*args, **kwargs):
        opened.append(kwargs.get("readonly", False))
        return real_connect(*args, **kwargs)

    monkeypatch.setattr(db, "connect", spy)
    before = config.DB_PATH.stat().st_mtime_ns
    for path in ["/api/summary", "/api/estimator", "/api/queue", "/api/attempts", "/api/reviews", "/api/history",
                 "/api/pickmap", "/api/pickmap?pool=model&alpha=2&refresh=true"]:
        assert client.get(path).status_code == 200
    assert opened and all(opened)                                        # every connection the endpoints made was read-only
    conn = real_connect(config.DB_PATH, readonly=True)
    with pytest.raises(Exception):
        conn.execute("UPDATE reviews SET status = 'submitted'")
    assert config.DB_PATH.stat().st_mtime_ns == before


# ---------------------------------------------------------------- item 56: the defect sweep of 2026-11-17

def _extended(conn, a_number="A000002"):
    """A second `extended` attempt, for another sequence, with its review."""
    aid = db.record_attempt(conn, make_result(), started_at="2026-09-18T10:00:00+00:00")
    conn.execute("UPDATE attempts SET a_number = ? WHERE id = ?", (a_number, aid))
    conn.commit()
    return aid, db.add_review(conn, a_number, aid, f"artifacts/{a_number}/attempt-{aid}", 2, 3)


def test_a_rejected_win_is_not_a_win_anywhere(client):
    conn = db.connect(config.DB_PATH)
    sid = db.start_session(conn, "count=2")
    aid, rid = _extended(conn)
    conn.execute("UPDATE attempts SET session_id = ? WHERE id = ?", (sid, aid))
    conn.execute("UPDATE sessions SET wins = 1, attempts = 1 WHERE id = ?", (sid,))     # as the session wrote it
    conn.commit()
    assert client.get("/api/summary").json()["wins"] == 2
    db.set_review_status(conn, rid, "rejected", "conjectural")
    conn.close()
    s = client.get("/api/summary").json()
    assert (s["wins"], s["rejected_wins"], s["new_terms"]) == (1, 1, 2)
    h = client.get("/api/history").json()
    assert [(d["day"], d["wins"], d["rejected_wins"]) for d in h["days"]] == [("2026-09-17", 1, 0), ("2026-09-18", 0, 1)]
    # the stored sessions.wins still says 1; the page is given the count from the attempts
    assert [(x["id"], x["wins"], x["rejected_wins"]) for x in h["sessions"]] == [(sid, 0, 1)]
    assert h["sessions_total"] == 1
    by_id = {r["id"]: r for r in client.get("/api/attempts").json()["rows"]}
    assert by_id[aid]["outcome"] == "extended" and by_id[aid]["win_rejected"] is True
    assert [r["win_rejected"] for i, r in by_id.items() if i != aid] == [False]
    # its own review was rejected: that is not a refusal, and no row here is one
    assert [r["review_refused"] for r in by_id.values()] == [None, None]


def test_a_refused_win_is_not_a_win_either(client):
    # db.record_win leaves such an attempt `extended` with no review row and extra.review_refused set
    conn = db.connect(config.DB_PATH)
    aid = db.record_attempt(conn, make_result(), started_at="2026-09-19T10:00:00+00:00")
    conn.execute("UPDATE attempts SET extra = json_set(COALESCE(extra, '{}'), '$.review_refused', json(?)) WHERE id = ?",
                 ('{"prior_review": 1}', aid))
    conn.commit()
    conn.close()
    s = client.get("/api/summary").json()
    assert (s["wins"], s["rejected_wins"], s["new_terms"]) == (1, 1, 2)
    last = client.get("/api/history").json()["days"][-1]
    assert (last["day"], last["attempts"], last["wins"], last["rejected_wins"]) == ("2026-09-19", 1, 0, 1)
    # the Attempts table is told which kind of not-a-win this is, and which review stood in the way (item 57)
    by_id = {r["id"]: r for r in client.get("/api/attempts").json()["rows"]}
    assert (by_id[aid]["win_rejected"], by_id[aid]["review_refused"]) == (True, 1)
    assert [(r["win_rejected"], r["review_refused"]) for i, r in by_id.items() if i != aid] == [(False, None)]
    assert "refused" not in by_id[aid] and "refused_prior" not in by_id[aid]


@pytest.mark.parametrize("stored, sent", [
    ('{"prior_review": 3, "reason": "x"}', 3),      # as db.record_win writes it
    ('{"reason": "x"}', True),                      # refused, and the row does not say by which review
    ('{"prior_review": "3"}', True),                # hand-edited: only a whole number is passed on as a number
    ('{"prior_review": 2.5}', True),
    ('{"prior_review": true}', True),
    ('"yes"', True),                                # not an object at all
    ('7', True),
])
def test_a_refusal_is_reported_whatever_shape_its_record_has(client, stored, sent):
    conn = db.connect(config.DB_PATH)
    aid = db.record_attempt(conn, make_result(), started_at="2026-09-19T10:00:00+00:00")
    conn.execute("UPDATE attempts SET extra = json_set(COALESCE(extra, '{}'), '$.review_refused', json(?)) WHERE id = ?",
                 (stored, aid))
    conn.commit()
    conn.close()
    row = {r["id"]: r for r in client.get("/api/attempts").json()["rows"]}[aid]
    assert row["win_rejected"] is True and row["review_refused"] == sent and type(row["review_refused"]) is type(sent)


def test_a_refusal_recorded_on_a_run_that_is_not_extended_is_not_reported(client):
    """`review_refused` is only ever written beside `extended` (db.record_win). A row that carries it with
    another outcome was edited by hand, is not a win that was refused, and must not be labelled as one."""
    conn = db.connect(config.DB_PATH)
    aid = db.record_attempt(conn, make_result(), started_at="2026-09-19T10:00:00+00:00")
    conn.execute("UPDATE attempts SET outcome = 'verified', extra = json_set(COALESCE(extra, '{}'), '$.review_refused', "
                 "json('{\"prior_review\": 1}')) WHERE id = ?", (aid,))
    conn.commit()
    conn.close()
    row = {r["id"]: r for r in client.get("/api/attempts").json()["rows"]}[aid]
    assert (row["win_rejected"], row["review_refused"]) == (False, None)


def test_the_attempts_table_survives_an_extra_that_is_not_json(client):
    conn = db.connect(config.DB_PATH)
    conn.execute("UPDATE attempts SET extra = '{not json'")
    conn.commit()
    conn.close()
    rows = client.get("/api/attempts").json()["rows"]
    assert [(r["win_rejected"], r["review_refused"]) for r in rows] == [(False, None)]


@pytest.mark.parametrize("query", ["alpha=nan", "alpha=inf", "alpha=-inf", "alpha=-1", "alpha=700", "alpha=6.01",
                                   "limit=-1", "limit=-30000", "limit=30001", "sort=name"])
def test_the_queue_refuses_what_it_cannot_weigh(client, query):
    assert client.get(f"/api/queue?{query}").status_code == 422


def test_the_queue_accepts_the_whole_documented_range(client):
    for query in ("alpha=0", "alpha=6", "limit=0", "limit=30000"):
        assert client.get(f"/api/queue?{query}").status_code == 200, query
    assert client.get("/api/queue?limit=0").json()["rows"] == []


@pytest.mark.parametrize("path", ["/api/attempts?limit=-1", "/api/attempts?limit=-9223372036854775809",
                                  "/api/attempts?limit=5001", "/api/reviews/99999999999999999999999/files/README.md",
                                  "/api/reviews/0/files/README.md", "/api/reviews/-1/files/README.md",
                                  "/api/history?session_limit=-1"])
def test_numbers_out_of_range_are_refused_not_crashed_on(client, path):
    assert client.get(path).status_code == 422


def test_attempts_say_how_many_there_are_and_count_a_missing_reason_as_none(client):
    conn = db.connect(config.DB_PATH)
    for _ in range(3):
        aid = db.record_attempt(conn, make_result(verified=False), started_at="2026-09-20T10:00:00+00:00")
    conn.execute("UPDATE attempts SET failure_mode = NULL WHERE id = ?", (aid,))
    conn.commit()
    conn.close()
    out = client.get("/api/attempts?limit=2").json()
    assert len(out["rows"]) == 2 and out["total"] == 4
    assert out["failure_counts"] == {"max_new_terms": 3, "none": 1}
    none = client.get("/api/attempts?failure_mode=none").json()
    assert [r["id"] for r in none["rows"]] == [aid] and none["total"] == 1
    assert client.get("/api/attempts?outcome=failed").json()["total"] == 3


def test_the_estimator_says_which_points_finished_and_survives_a_missing_high(client):
    conn = db.connect(config.DB_PATH)
    ids = [r[0] for r in conn.execute("SELECT id FROM predictions ORDER BY id")]
    conn.execute("UPDATE predictions SET actual_s = 0, censored_s = 30 WHERE id = ?", (ids[0],))
    conn.execute("UPDATE predictions SET predicted_s_high = NULL WHERE id = ?", (ids[1],))
    conn.commit()
    conn.close()
    est = client.get("/api/estimator").json()
    assert [(p["id"], p["finished"]) for p in est["points"]] == [(ids[0], False), (ids[1], True)]
    assert est["stats"]["finished"] == 1 and est["stats"]["censored"] == 1
    assert est["stats"]["in_reported_range_2x"] == 0.0          # no range to be inside; it used to raise


def test_the_estimator_sends_the_cost_fits_own_verdict(client):
    """`trustworthy` is the kill's flag: the cost fit's verdict AND the rate-drift test. The page can only
    tell a sound fit withdrawn for drift from an unsound one if it is given both (item 57)."""
    conn = db.connect(config.DB_PATH)
    ids = [r[0] for r in conn.execute("SELECT id FROM predictions ORDER BY id")]
    conn.execute("UPDATE predictions SET trustworthy = 0, fit_trustworthy = 1, rate_drift = 1.5 WHERE id = ?", (ids[0],))
    conn.execute("UPDATE predictions SET trustworthy = 0, fit_trustworthy = NULL, rate_drift = NULL WHERE id = ?", (ids[1],))
    conn.commit()
    conn.close()
    points = client.get("/api/estimator").json()["points"]
    assert [(p["id"], p["trustworthy"], p["fit_trustworthy"], p["rate_drift"]) for p in points] == [
        (ids[0], 0, 1, 1.5), (ids[1], 0, None, None)]


def test_only_the_root_is_the_page_and_everything_unknown_is_a_404(client, monkeypatch, tmp_path):
    static = tmp_path / "static"
    static.mkdir()
    (static / "index.html").write_text("<!doctype html><title>page</title>")
    monkeypatch.setattr(dashboard, "STATIC", static)
    root = client.get("/")
    assert root.status_code == 200 and "page" in root.text
    # asked for again each time: a browser that kept this file went on showing the page from before a rebuild
    assert root.headers["cache-control"] == "no-cache"
    for path in ("/api", "/api/", "/api/nope", "/API/summary", "/Api/summary", "/docs", "/redoc", "/openapi.json",
                 "/index.html", "/estimator", "/favicon.ico"):
        r = client.get(path)
        assert r.status_code == 404 and "page" not in r.text, path
    # no interactive docs page since the API has writes (item 58, Part B): its script comes from a CDN and
    # would be this origin's own page. The machine-readable description stays.
    assert client.get("/api/docs").status_code == 404
    assert client.get("/api/openapi.json").status_code == 200
    monkeypatch.setattr(dashboard, "STATIC", tmp_path / "not-built")
    assert client.get("/").status_code == 404                   # and without a build there is no page at all


@pytest.mark.parametrize("header, name", [
    ("127.0.0.1:8765", "127.0.0.1"), ("localhost", "localhost"), ("LocalHost:80", "localhost"),
    ("[::1]:8765", "::1"), ("[::1]", "::1"), ("  example.com:1 ", "example.com"), ("", ""), ("[::1", ""),
    # not a host and a port and nothing else: no host at all
    ("[::1]evil.example", ""), ("127.0.0.1:evil", ""), ("localhost:8765@evil.example", ""), ("user@127.0.0.1", ""),
    ("127.0.0.1:8765:1", ""), ("::1", ""), ("localhost/x", ""), ("local host", ""), ("localhost:", "localhost"),
])
def test_the_host_of_a_host_header(header, name):
    assert dashboard.host_name(header) == name


def test_a_request_addressed_to_another_name_is_refused(client, monkeypatch):
    monkeypatch.setattr(dashboard, "ALLOWED_HOSTS", {"127.0.0.1", "localhost", "::1"})
    for host in ("127.0.0.1:8765", "localhost:8765", "LOCALHOST", "[::1]:8765"):
        assert client.get("/api/summary", headers={"Host": host}).status_code == 200, host
    for host in ("attacker.example", "attacker.example:8765", "127.0.0.1.attacker.example", "testserver", "[::2]:8765"):
        r = client.get("/api/summary", headers={"Host": host})
        assert r.status_code == 400 and "wins" not in r.text, host
    assert client.get("/api/reviews/1/files/README.md", headers={"Host": "attacker.example"}).status_code == 400
    monkeypatch.setattr(dashboard, "ALLOWED_HOSTS", None)       # what a wildcard --host does
    assert client.get("/api/summary", headers={"Host": "anything.example"}).status_code == 200


def test_the_dashboard_command_allows_the_host_it_binds_and_no_other(monkeypatch, capsys):
    import uvicorn

    from oeisbot import cli
    monkeypatch.setattr(uvicorn, "run", lambda *a, **k: None)
    monkeypatch.setattr(dashboard, "warm_live_pool", lambda *a, **k: None)
    args = lambda host: argparse.Namespace(host=host, port=8765)
    monkeypatch.setattr(dashboard, "ALLOWED_HOSTS", {"127.0.0.1", "localhost", "::1"})
    cli.cmd_dashboard(args("192.168.1.20"))
    assert dashboard.ALLOWED_HOSTS == {"127.0.0.1", "localhost", "::1", "192.168.1.20"}
    assert "warning" not in capsys.readouterr().out
    for wildcard in ("0.0.0.0", "::", "[::]", "0:0:0:0:0:0:0:0", "::0", "0"):
        monkeypatch.setattr(dashboard, "ALLOWED_HOSTS", {"127.0.0.1", "localhost", "::1"})
        cli.cmd_dashboard(args(wildcard))
        assert dashboard.ALLOWED_HOSTS is None
        assert "Host check is off" in capsys.readouterr().out


def test_a_request_from_another_page_is_refused_on_the_api_only(client, monkeypatch, tmp_path):
    for site in ("cross-site", "Cross-Site", "same-site", "anything-new"):   # same-site: another port of this machine
        assert client.get("/api/summary", headers={"Sec-Fetch-Site": site}).status_code == 403, site
    assert client.get("/API/summary", headers={"Sec-Fetch-Site": "cross-site"}).status_code == 403
    for site in ("same-origin", "none", " Same-Origin "):
        assert client.get("/api/summary", headers={"Sec-Fetch-Site": site}).status_code == 200, site
    assert client.get("/api/summary").status_code == 200        # curl, the CLI, this test client
    # the page itself may be linked to from anywhere
    static = tmp_path / "static"
    static.mkdir()
    (static / "index.html").write_text("<!doctype html><title>page</title>")
    monkeypatch.setattr(dashboard, "STATIC", static)
    assert client.get("/", headers={"Sec-Fetch-Site": "cross-site"}).status_code == 200


def test_a_row_whose_extra_is_not_json_does_not_take_the_counts_down(client):
    conn = db.connect(config.DB_PATH)
    conn.execute("UPDATE attempts SET extra = '{not json'")
    conn.commit()
    conn.close()
    assert client.get("/api/summary").json()["wins"] == 1
    assert client.get("/api/history").status_code == 200 and client.get("/api/attempts").status_code == 200


def test_an_endpoint_that_raises_still_answers_with_the_header(client, monkeypatch):
    def boom():
        raise RuntimeError("boom")
    monkeypatch.setattr(dashboard, "ro", boom)
    r = TestClient(dashboard.app, raise_server_exceptions=False).get("/api/summary")
    assert r.status_code == 500 and "boom" not in r.text
    assert r.headers["x-content-type-options"] == "nosniff"
    with pytest.raises(RuntimeError):                            # and a failure is still loud where it is asked to be
        client.get("/api/summary")


def test_every_response_forbids_content_type_guessing(client):
    rid = client.get("/api/reviews").json()["rows"][0]["id"]
    for path, headers in (("/api/summary", {}), (f"/api/reviews/{rid}/files/README.md", {}), ("/api/nope", {}),
                          ("/api/queue?alpha=nan", {}), ("/api/summary", {"Host": "attacker.example"}),
                          ("/api/summary", {"Sec-Fetch-Site": "cross-site"})):
        assert client.get(path, headers=headers).headers["x-content-type-options"] == "nosniff", path


# ------------------------------------------------------------------ the daemon's line (item 58)

def test_the_daemon_endpoint_answers_from_the_lock_and_the_heartbeat(client, tmp_path, monkeypatch):
    import json

    from oeisbot import daemon, lock
    monkeypatch.setattr(config, "DATA", tmp_path / "daemon-data")
    monkeypatch.setattr(lock, "ACQUIRE_PAUSE_S", 0.0)
    monkeypatch.setattr(lock, "PROBE_PAUSE_S", 0.0)
    assert client.get("/api/daemon").json() == {"running": False, "other_command": None, "heartbeat": None,
                                                "armed": False}
    assert not (tmp_path / "daemon-data").exists()               # asking wrote nothing: the dashboard only reads
    daemon.daemon_dir().mkdir(parents=True)
    daemon.heartbeat_path().write_text(json.dumps({"state": "running", "a_number": "A000045", "warnings": []}))
    report = client.get("/api/daemon").json()
    assert report["running"] is False and report["heartbeat"]["a_number"] == "A000045"   # a killed daemon's leftovers
    with lock.writer("daemon"):
        assert client.get("/api/daemon").json()["running"] is True
    with lock.writer("sync"):
        assert client.get("/api/daemon").json() | {"heartbeat": None} == \
            {"running": False, "other_command": "sync", "heartbeat": None, "armed": False}
    daemon.arm()
    assert client.get("/api/daemon").json()["armed"] is True


def test_the_daemon_endpoint_needs_no_database_and_keeps_the_api_guard(tmp_path, monkeypatch):
    from oeisbot import lock
    monkeypatch.setattr(config, "DATA", tmp_path / "data")
    monkeypatch.setattr(config, "DB_PATH", tmp_path / "data" / "none.sqlite3")
    c = TestClient(dashboard.app)
    assert c.get("/api/summary").status_code == 503              # no database: the rest of the API says so
    assert c.get("/api/daemon").status_code == 200               # ... and this still answers
    assert c.get("/api/daemon", headers={"Sec-Fetch-Site": "cross-site"}).status_code == 403
    assert c.get("/api/daemon", headers={"Host": "evil.example"}).status_code in (400, 403, 421)
    assert not lock.lock_path().exists()


# ---------------------------------------------------------------- item 58, Part B: the "To submit" card

def _submittable(tmp_path, nl=b"\r\n"):
    """Give the fixture's review (A000001, a(2)..a(3) after a(0), a(1)) what a card needs: the b-file, the
    program its run's strategy names, and the artifact path on the run's own row, as `record_win` leaves it."""
    folder = tmp_path / "artifacts" / "A000001" / "attempt-1"
    (folder / "b000001.txt").write_bytes(nl.join([b"0 0", b"1 1", b"2 2", b"3 3", b""]))
    (folder / "program.py").write_text("def a(n): return n\n")
    conn = db.connect(config.DB_PATH)
    conn.execute("UPDATE attempts SET artifact_path = 'artifacts/A000001/attempt-1' WHERE id = 1")
    conn.execute("UPDATE sequences SET data_terms = 2 WHERE a_number = 'A000001'")
    conn.commit()
    if db.reviews_migrated(conn) and conn.execute("SELECT status FROM reviews WHERE id = 1").fetchone()[0] == "new":
        db.set_review_live(conn, 1, "still_new", None)               # checked a moment ago: the card may be used
    conn.close()
    return folder


def _tree(root):
    """Every file under `root` with its size and modification time: what "nothing was written" means."""
    return {str(p.relative_to(root)): (p.stat().st_size, p.stat().st_mtime_ns)
            for p in sorted(root.rglob("*")) if p.is_file() and not p.name.endswith(("-shm", "-wal"))}


def test_the_submission_card_is_built_from_the_rows_and_the_folder(client, tmp_path):
    _submittable(tmp_path)                                           # no data/oeis_name.txt in the fixture's home
    r = client.get("/api/reviews/1/submission")
    c = r.json()
    assert r.headers["cache-control"] == "no-store" and r.headers["x-content-type-options"] == "nosniff"
    assert c["blocked"] == [] and c["a_number"] == "A000001" and c["name"] == "Test sequence"
    assert c["new_terms"] == [[2, "2"], [3, "3"]] and c["data_line"]["text"] == "0, 1, 2, 3"
    today = datetime.now().date()
    assert c["name_is_placeholder"] is True and c["name_problem"] is None
    assert c["e_line"] == f"a(2)-a(3) from _Your Name_, {submission.oeis_date(today)}"
    assert c["program"]["text"] == "def a(n): return n\n"
    (tmp_path / "data").mkdir(exist_ok=True)
    (tmp_path / "data" / "oeis_name.txt").write_text("Grant Example\n")
    c = client.get("/api/reviews/1/submission").json()             # read on each request: no restart to set it
    assert c["name_is_placeholder"] is False and c["h_line"].startswith("_Grant Example_, <a href=\"/A000001/b000001.txt\">")
    (tmp_path / "data" / "oeis_name.txt").write_text("<Grant>\n")
    c = client.get("/api/reviews/1/submission").json()
    assert c["name_is_placeholder"] is True and "something other than a name" in c["name_problem"]


def test_a_review_with_nothing_to_paste_still_gets_a_card_that_says_why(client):
    c = client.get("/api/reviews/1/submission").json()             # the fixture's folder holds a README only
    assert c["blocked"] == ["b000001.txt is not in the artifact folder",
                            "the review and its run name different artifact folders",
                            "the local mirror already has terms up to a(19), and this result's new terms start at "
                            "a(2): some or all of them are published, and the lines here would overwrite them",
                            "this result has not been checked against oeis.org yet: check now, so that what is "
                            "submitted is known to be unpublished",
                            "program.py is not in the artifact folder, so there is nothing to read"]
    assert c["data_line"] is None and c["new_terms"] == []
    r = client.get("/api/reviews/1/bfile")
    assert r.status_code == 409 and r.headers["cache-control"] == "no-store"
    assert r.json()["detail"] == "not offered for download: b000001.txt is not in the artifact folder"


@pytest.mark.parametrize("artifact_nl", [b"\r\n", b"\n"])
@pytest.mark.parametrize("query, body", [
    ("", b"0 0\r\n1 1\r\n2 2\r\n3 3\r\n\r\n"),
    ("?eol=crlf", b"0 0\r\n1 1\r\n2 2\r\n3 3\r\n\r\n"),
    ("?eol=lf", b"0 0\n1 1\n2 2\n3 3\n\n"),
])
def test_the_bfile_download_is_bytes_under_the_required_name(client, tmp_path, query, body, artifact_nl):
    folder = _submittable(tmp_path, nl=artifact_nl)                  # whatever the artifact's own endings are
    (folder / "b000001.txt").write_bytes((folder / "b000001.txt").read_bytes()[:-len(artifact_nl)] + artifact_nl)
    r = client.get(f"/api/reviews/1/bfile{query}")
    assert r.status_code == 200 and r.content == body
    assert r.headers["content-disposition"] == 'attachment; filename="b000001.txt"'
    assert r.headers["content-type"] == "text/plain; charset=us-ascii"
    assert r.headers["x-content-type-options"] == "nosniff" and r.headers["cache-control"] == "no-store"


def test_the_card_and_the_download_are_tied_by_the_hash_the_card_gives(client, tmp_path):
    folder = _submittable(tmp_path)
    c = client.get("/api/reviews/1/submission").json()
    for eol in ("crlf", "lf"):
        d = c["bfile"]["downloads"][eol]
        r = client.get(f"/api/reviews/1/bfile?eol={eol}&expect={d['sha256']}")
        assert r.status_code == 200 and len(r.content) == d["bytes"]
        assert r.content.count(b"\n") == c["bfile"]["terms"] + 1 == 5
        assert r.content.split()[-2:] == [str(c["bfile"]["last_index"]).encode(), b"3"]
    stale = c["bfile"]["downloads"]["crlf"]["sha256"]
    (folder / "b000001.txt").write_bytes(b"0 0\r\n1 1\r\n2 2\r\n3 4\r\n")       # the folder changes under the page
    r = client.get(f"/api/reviews/1/bfile?expect={stale}")
    assert r.status_code == 409 and "not the one this page described" in r.json()["detail"]
    assert client.get("/api/reviews/1/bfile").content.endswith(b"3 4\r\n\r\n")
    for bad in ("abc", stale.upper(), stale + "0", ""):
        assert client.get(f"/api/reviews/1/bfile?expect={bad}").status_code == 422


def test_the_bfile_download_is_refused_for_a_closed_review_and_an_unknown_ending(client, tmp_path):
    _submittable(tmp_path)
    for bad in ("cr", "LF", "", "lf%0A", "crlf%00"):
        assert client.get(f"/api/reviews/1/bfile?eol={bad}").status_code == 422
    conn = db.connect(config.DB_PATH)
    db.set_review_status(conn, 1, "rejected", "not a win")
    conn.close()
    r = client.get("/api/reviews/1/bfile")
    assert r.status_code == 409 and "`rejected`" in r.json()["detail"]
    assert client.get("/api/reviews/1/submission").json()["blocked"] == [
        "this review is `rejected`, not waiting to be submitted"]


@pytest.mark.parametrize("path", ["/api/reviews/2/submission", "/api/reviews/2/bfile"])
def test_the_card_of_a_review_that_does_not_exist_is_a_404(client, path):
    assert client.get(path).status_code == 404
    assert client.get(path.replace("/2/", "/0/")).status_code == 422
    assert client.get(path.replace("/2/", "/x/")).status_code == 422


def test_the_card_endpoints_read_only_and_keep_the_api_guard(client, tmp_path, monkeypatch):
    _submittable(tmp_path)
    (tmp_path / "data").mkdir(exist_ok=True)
    (tmp_path / "data" / "oeis_name.txt").write_text("Grant Example\n")
    opened = []
    real_connect = db.connect

    def spy(*args, **kwargs):
        opened.append(kwargs.get("readonly", False))
        return real_connect(*args, **kwargs)

    monkeypatch.setattr(db, "connect", spy)
    before = _tree(tmp_path)
    for path in ("/api/reviews/1/submission", "/api/reviews/1/bfile", "/api/reviews/1/bfile?eol=lf"):
        assert client.get(path).status_code == 200
        assert client.get(path, headers={"Sec-Fetch-Site": "cross-site"}).status_code == 403
        assert client.get(path, headers={"Host": "evil.example"}).status_code in (400, 403, 421)
        assert client.post(path).status_code == 403                 # refused as a write before it is routed
        assert client.post(path, json={}, headers={"Sec-Fetch-Site": "same-origin"}).status_code == 405
        assert "access-control-allow-origin" not in client.get(path, headers={"Origin": "http://evil.example"}).headers
    assert opened and all(opened)
    assert _tree(tmp_path) == before                     # no file anywhere in the home was written or created


@pytest.mark.parametrize("stored", [
    "{home}", "{home}\\..", "artifacts\\..\\..", "..\\artifacts\\A000001\\..\\..", "C:outside", "\\\\?\\C:\\Windows",
    "\\\\server\\share\\x", "//server/share/x", "CON", "artifacts\\A000001\\attempt-1\x00", "artifacts::$DATA",
    "{long}", "",
])
def test_an_artifact_path_that_is_not_a_folder_under_artifacts_gives_a_blocked_card_and_no_file(client, tmp_path, stored):
    """Each of these is a path a hand-edited row could hold. None reads a file, and none is a 500 (a NUL,
    a stream name and a 40,000-character path were, on `/api/reviews` too, until 2026-11-25)."""
    _submittable(tmp_path)
    (tmp_path / "b000001.txt").write_bytes(b"0 0\n1 1\n2 2\n3 3\n")       # beside the database, not under artifacts/
    (tmp_path / "program.py").write_text("secret = 1\n")
    conn = db.connect(config.DB_PATH)
    conn.execute("UPDATE reviews SET artifact_path = ? WHERE id = 1", (stored.replace("{home}", str(tmp_path)).replace("{long}", "a" * 40_000),))
    conn.commit()
    conn.close()
    r = client.get("/api/reviews/1/submission")
    assert r.status_code == 200
    c = r.json()
    assert c["blocked"][0] == "the artifact folder was not found" and c["program"] is None
    assert "secret" not in r.text
    assert client.get("/api/reviews/1/bfile").status_code == 409
    assert client.get("/api/reviews").status_code == 200 and client.get("/api/reviews").json()["rows"][0]["files"] == []
    assert client.get("/api/reviews/1/files/program.py").status_code == 404


def test_a_review_whose_run_row_is_gone_gets_a_card_not_an_error(client, tmp_path):
    _submittable(tmp_path)
    conn = db.connect(config.DB_PATH)
    conn.execute("PRAGMA foreign_keys = OFF")
    conn.execute("DELETE FROM predictions")
    conn.execute("DELETE FROM attempts WHERE id = 1")
    conn.commit()
    conn.close()
    r = client.get("/api/reviews/1/submission")
    assert r.status_code == 200 and "the run behind this review is recorded as `None`, not `extended`" in r.json()["blocked"]
    assert client.get("/api/reviews/1/bfile").status_code == 409


def test_a_network_path_is_refused_before_it_is_resolved(monkeypatch):
    """Resolving a UNC path asks the server it names. The refusal comes first, so nothing is resolved."""
    from pathlib import Path
    monkeypatch.setattr(Path, "resolve", lambda self, *a, **k: pytest.fail(f"{self} was resolved"))
    for path in (r"\\server\share\x", "//server/share/x", r"\\?\C:\Windows", r"/\server/x"):
        assert dashboard._artifact_dir(path) is None
    for not_a_path in (None, "", 5, b"artifacts", "a" * 1025):
        assert dashboard._artifact_dir(not_a_path) is None


# ---------------------------------------------------------------- item 58, Part B, slice 2: the stored live check

def test_the_reviews_listing_and_the_card_carry_the_stored_live_answer(client, tmp_path):
    _submittable(tmp_path)
    listing = client.get("/api/reviews").json()
    assert listing["migrated"] is True and listing["rows"][0]["live_state"] == "still_new"
    c = client.get("/api/reviews/1/submission").json()
    assert (c["live"]["state"], c["live"]["stale"], c["live_available"], c["live_fresh"], c["blocked"]) == (
        "still_new", False, True, True, [])
    conn = db.connect(config.DB_PATH)
    conn.execute("UPDATE reviews SET live_state = NULL, live_checked_at = NULL WHERE id = 1")
    conn.commit()
    never = client.get("/api/reviews/1/submission").json()             # never checked: held back, and so is the file
    assert never["live"] is None and never["blocked"] == [
        "this result has not been checked against oeis.org yet: check now, so that what is submitted is known "
        "to be unpublished"]
    assert client.get("/api/reviews/1/bfile").status_code == 409
    conn.execute("UPDATE reviews SET live_state = 'still_new', live_checked_at = '2026-01-01T00:00:00+00:00' WHERE id = 1")
    conn.commit()
    stale = client.get("/api/reviews/1/submission").json()
    assert stale["live"]["stale"] is True and "within the last day" in stale["blocked"][0]
    assert client.get("/api/reviews/1/bfile").status_code == 409
    db.set_review_live(conn, 1, "partly_live", 2)
    conn.close()
    row = client.get("/api/reviews").json()["rows"][0]
    assert (row["live_state"], row["live_last_index"]) == ("partly_live", 2) and row["live_checked_at"]
    c = client.get("/api/reviews/1/submission").json()
    assert c["live"] == {"state": "partly_live", "last_index": 2, "checked_at": row["live_checked_at"], "stale": False}
    assert c["live_fresh"] is False
    assert "already published (up to a(2))" in c["blocked"][0]
    assert client.get("/api/reviews/1/bfile").status_code == 409


def test_a_database_from_before_the_migration_still_serves_every_review_endpoint(client, tmp_path):
    """The dashboard must work between the day this code lands and the day the user runs the migration:
    the listing sends the three live fields as nulls and says it is not migrated, and the card has no
    live answer. Nothing here writes, so nothing here migrates."""
    _submittable(tmp_path)
    conn = db.connect(config.DB_PATH)
    conn.executescript("""
        ALTER TABLE reviews RENAME TO reviews_new;
        CREATE TABLE reviews (
            id INTEGER PRIMARY KEY, a_number TEXT NOT NULL, attempt_id INTEGER NOT NULL UNIQUE REFERENCES attempts(id),
            artifact_path TEXT NOT NULL, first_new_index INTEGER NOT NULL, last_new_index INTEGER NOT NULL,
            status TEXT NOT NULL DEFAULT 'new' CHECK (status IN ('new', 'reviewing', 'submitted', 'rejected')),
            note TEXT, created_at TEXT NOT NULL, updated_at TEXT NOT NULL);
        INSERT INTO reviews SELECT id, a_number, attempt_id, artifact_path, first_new_index, last_new_index, status,
                                   note, created_at, updated_at FROM reviews_new;
        DROP TABLE reviews_new;
    """)
    conn.commit()
    assert not db.reviews_migrated(conn)
    conn.close()
    before = config.DB_PATH.stat().st_mtime_ns
    listing = client.get("/api/reviews").json()
    assert listing["migrated"] is False and listing["rows"][0]["live_state"] is None
    assert "live_checked_at" in listing["rows"][0] and "live_last_index" in listing["rows"][0]
    c = client.get("/api/reviews/1/submission").json()
    assert c["live"] is None and c["blocked"] == [] and c["data_line"]["text"] == "0, 1, 2, 3"
    assert c["live_available"] is False and c["live_fresh"] is False
    assert client.get("/api/reviews/1/bfile").status_code == 200
    for path in ("/api/summary", "/api/attempts", "/api/history", "/api/queue"):
        assert client.get(path).status_code == 200
    assert config.DB_PATH.stat().st_mtime_ns == before
    check = db.connect(config.DB_PATH, readonly=True)
    assert not db.reviews_migrated(check)
    check.close()


# ---------------------------------------------------------------- item 58, Part B, slice 3: the three writes

PAGE = {"Sec-Fetch-Site": "same-origin"}            # what the dashboard's own page sends with a fetch


def post(client, path, body=None, **headers):
    return client.post(path, json={} if body is None else body, headers={**PAGE, **headers})


def review_row(rid=1):
    conn = db.connect(config.DB_PATH, readonly=True)
    try:
        return dict(conn.execute("SELECT * FROM reviews WHERE id = ?", (rid,)).fetchone())
    finally:
        conn.close()


def everything_but_reviews():
    """Every row of every other table, to show that a write touched a review and nothing else."""
    conn = db.connect(config.DB_PATH, readonly=True)
    try:
        tables = [r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table' AND name != 'reviews' "
                                             "AND name NOT LIKE 'sqlite_%' ORDER BY name")]
        return {t: [tuple(r) for r in conn.execute(f"SELECT * FROM {t} ORDER BY 1")] for t in tables}
    finally:
        conn.close()


def test_the_page_marks_a_review_and_writes_only_the_review(client):
    conn = db.connect(config.DB_PATH)
    conn.execute("UPDATE reviews SET created_at = '2026-09-21T01:42:11+00:00', updated_at = '2026-09-21T01:42:11+00:00'")
    conn.commit()
    conn.close()
    before, others = review_row(), everything_but_reviews()
    r = post(client, "/api/reviews/1/status", {"status": "reviewing", "note": "  read the program  "})
    assert r.status_code == 200 and r.json() == {"id": 1, "status": "reviewing"}
    assert r.headers["cache-control"] == "no-store" and r.headers["x-content-type-options"] == "nosniff"
    after = review_row()
    assert (after["status"], after["note"]) == ("reviewing", "read the program") and after["updated_at"] > "2026-11-01"
    changed = {k for k in before if before[k] != after[k]}
    assert changed <= {"status", "note", "updated_at"}
    assert everything_but_reviews() == others
    r = post(client, "/api/reviews/1/status", {"status": "submitted"})          # no note: the old one is kept
    assert r.status_code == 200 and (review_row()["status"], review_row()["note"]) == ("submitted", "read the program")
    assert {k for k in before if before[k] != review_row()[k]} == {"status", "note", "updated_at"}
    assert everything_but_reviews() == others


@pytest.mark.parametrize("start, move, allowed", [
    ("new", "reviewing", True), ("new", "submitted", True), ("new", "rejected", True),
    ("reviewing", "submitted", True), ("reviewing", "rejected", True),
    ("reviewing", "reviewing", False),
    ("submitted", "reviewing", False), ("submitted", "rejected", False), ("submitted", "submitted", False),
    ("rejected", "reviewing", False), ("rejected", "submitted", False), ("rejected", "rejected", False),
    ("published", "reviewing", False), ("published", "submitted", False), ("published", "rejected", False),
])
def test_the_page_moves_a_review_forward_and_never_back(client, start, move, allowed):
    """A `rejected` review reopened lifts the refusal of every later review for its sequence, and a
    `submitted` one reopened is a second submission waiting to happen: both are done at a console."""
    conn = db.connect(config.DB_PATH)
    conn.execute("UPDATE reviews SET status = ?, note = 'as it was' WHERE id = 1", (start,))
    conn.commit()
    conn.close()
    before = review_row()
    r = post(client, "/api/reviews/1/status", {"status": move, "note": "because"})
    if allowed:
        assert r.status_code == 200 and (review_row()["status"], review_row()["note"]) == (move, "as it was\nbecause")
    else:
        assert r.status_code == 409 and f"review #1 is `{start}`; it is moved to `{move}` only from" in r.json()["detail"]
        # what the page will not do a person still can, and the refusal says how
        assert r.json()["detail"].endswith("; at a console, `oeisbot review set 1 STATUS [--note ...]` moves a review anywhere")
        assert review_row() == before


@pytest.mark.parametrize("body, status", [
    ({"status": "rejected"}, 422), ({"status": "rejected", "note": "   "}, 422), ({"status": "rejected", "note": ""}, 422),
    ({"status": "published"}, 422), ({"status": "new"}, 422), ({"status": "bogus"}, 422), ({"status": None}, 422), ({}, 422),
    ({"status": "reviewing", "note": "x" * 2001}, 422), ({"status": "reviewing", "note": 5}, 422),
    ({"status": "reviewing", "artifact_path": "C:\\"}, 422), ({"status": "reviewing", "id": 2}, 422),
    ([], 422), ("reviewing", 422),
])
def test_a_body_that_is_not_one_of_the_three_moves_changes_nothing(client, body, status):
    before, others = review_row(), everything_but_reviews()
    r = client.post("/api/reviews/1/status", json=body, headers=PAGE)
    assert r.status_code == status
    assert review_row() == before and everything_but_reviews() == others


def test_a_note_of_exactly_the_limit_is_kept_whole(client):
    assert post(client, "/api/reviews/1/status", {"status": "rejected", "note": "x" * 2000}).status_code == 200
    assert review_row()["note"] == "x" * 2000 and dashboard.MAX_NOTE_CHARS == 2000


def test_a_second_submitted_review_of_one_sequence_is_refused_by_the_page_too(client):
    conn = db.connect(config.DB_PATH)
    conn.execute("UPDATE attempts SET a_number = 'A000001' WHERE id = ?", (_extended(conn, "A000001")[0],))
    conn.commit()
    conn.close()
    assert post(client, "/api/reviews/1/status", {"status": "submitted"}).status_code == 200
    r = post(client, "/api/reviews/2/status", {"status": "submitted"})
    assert r.status_code == 409 and "already has a submitted review (#1)" in r.json()["detail"]
    assert review_row(2)["status"] == "new"


@pytest.mark.parametrize("path", ["/api/reviews/9/status", "/api/reviews/9/check", "/api/reviews/9/publish"])
def test_a_write_to_a_review_that_does_not_exist_is_a_404(client, path):
    body = {"status": "reviewing"} if path.endswith("status") else {}
    assert post(client, path, body).status_code == 404
    assert post(client, path.replace("/9/", "/0/"), body).status_code == 422
    assert post(client, path.replace("/9/", "/x/"), body).status_code == 422


WRITES = [("/api/reviews/1/status", {"status": "rejected", "note": "from another page"}),
          ("/api/reviews/1/check", {}), ("/api/reviews/1/publish", {})]


@pytest.mark.parametrize("path, body", WRITES)
@pytest.mark.parametrize("headers, status, said", [
    ({}, 403, "the dashboard's own page only"),                                           # no Sec-Fetch-Site at all
    ({"Sec-Fetch-Site": "cross-site"}, 403, "requests from other pages are refused|own page only"),
    ({"Sec-Fetch-Site": "same-site"}, 403, "requests from other pages are refused|own page only"),
    ({"Sec-Fetch-Site": "none"}, 403, "the dashboard's own page only"),                   # typed into the address bar
    ({"Sec-Fetch-Site": ""}, 403, "the dashboard's own page only"),
    ({"Sec-Fetch-Site": "same-origin", "Host": "evil.example"}, 400, "does not answer to that host name"),
])
def test_a_write_that_does_not_come_from_the_dashboards_own_page_is_refused(client, monkeypatch, path, body, headers, status, said):
    """Each refusal comes before any endpoint runs: no connection is opened, no lock taken, no request made."""
    from oeisbot import lock
    from oeisbot.ingest import bfile
    monkeypatch.setattr(db, "connect", lambda *a, **k: pytest.fail("the database was opened"))
    monkeypatch.setattr(lock, "writer", lambda *a, **k: pytest.fail("the writers' lock was taken"))
    monkeypatch.setattr(bfile, "http_get", lambda *a, **k: pytest.fail("a request was made"))
    r = client.post(path, json=body, headers=headers)
    assert r.status_code == status and __import__("re").search(said, r.json()["detail"])
    assert r.headers["x-content-type-options"] == "nosniff" and "access-control-allow-origin" not in r.headers


@pytest.mark.parametrize("path, body", WRITES)
def test_a_write_is_refused_from_another_machine_under_a_wildcard_host_and_as_a_form(client, monkeypatch, path, body):
    before = config.DB_PATH.stat().st_mtime_ns
    form = client.post(path, data={"status": "rejected", "note": "a form on another site"}, headers=PAGE)
    assert form.status_code == 415 and form.json()["detail"] == "a write must be sent as application/json"
    text = client.post(path, content='{"status": "rejected", "note": "x"}', headers={**PAGE, "Content-Type": "text/plain"})
    assert text.status_code == 415
    assert post(client, path, body, **{"Content-Type": "application/json; charset=utf-8"}).status_code != 415
    conn = db.connect(config.DB_PATH)
    conn.execute("UPDATE reviews SET status = 'new', note = NULL WHERE id = 1")
    conn.commit()
    conn.close()
    before = review_row()
    monkeypatch.setattr(dashboard, "WRITE_CLIENTS", {"127.0.0.1", "::1"})                  # as a real server has it
    far = post(client, path, body)
    assert far.status_code == 403 and far.json()["detail"] == "writes are accepted from this machine only"
    monkeypatch.setattr(dashboard, "WRITE_CLIENTS", {"127.0.0.1", "::1", "testclient"})
    monkeypatch.setattr(dashboard, "ALLOWED_HOSTS", None)                                  # `--host 0.0.0.0`
    wild = post(client, path, body)
    assert wild.status_code == 403 and "wildcard host" in wild.json()["detail"]
    assert client.get("/api/reviews").status_code == 200                                   # reading still works there
    assert review_row() == before


def test_no_preflight_is_answered_so_no_other_origin_is_ever_allowed(client):
    r = client.options("/api/reviews/1/status", headers={"Origin": "http://evil.example", "Access-Control-Request-Method": "POST",
                                                         "Access-Control-Request-Headers": "content-type"})
    assert r.status_code == 403 and "access-control-allow-origin" not in r.headers       # the guard, before any route
    for method in ("put", "patch", "delete"):
        r = getattr(client, method)("/api/reviews/1/status", headers=PAGE)
        assert r.status_code == 415 and review_row()["status"] == "new"                  # the guard again: no JSON body
        r = client.request(method.upper(), "/api/reviews/1/status", json={"status": "rejected", "note": "x"}, headers=PAGE)
        assert r.status_code == 405 and review_row()["status"] == "new"                  # past the guard, no such route
    assert client.head("/api/reviews/1/status").status_code == 405


def test_the_write_routes_are_exactly_these_three_and_every_other_route_only_reads(client, tmp_path, monkeypatch):
    """Enumerated from the app, so that a route added later is either read-only (and proved so here) or
    one of the three (and named here): the list of paths this test used to carry by hand would have gone
    on passing with a fourth write beside it."""
    from oeisbot import attempt, select
    _submittable(tmp_path)
    writes = sorted(route.path for route in dashboard.app.routes
                    if getattr(route, "methods", None) and route.methods - {"GET", "HEAD"})
    assert writes == ["/api/reviews/{review_id}/check", "/api/reviews/{review_id}/publish", "/api/reviews/{review_id}/status"]
    reads = sorted(route.path for route in dashboard.app.routes if getattr(route, "methods", None) and "GET" in route.methods)
    assert len(reads) >= 12 and all(not (route.methods - {"GET", "HEAD"}) or "GET" not in route.methods
                                    for route in dashboard.app.routes if getattr(route, "methods", None))
    monkeypatch.setattr(attempt, "session_pool", lambda conn, budgets, *, model, alpha=1.0: (
        [select.Candidate("A000002", "Other sequence", 2.0, 0.5, "pari")], attempt.Runnable(conn, budgets, model)))
    monkeypatch.setattr(dashboard, "_live", {})
    opened = []
    real_connect = db.connect
    monkeypatch.setattr(db, "connect", lambda *a, **k: (opened.append(k.get("readonly", False)), real_connect(*a, **k))[1])
    before, tree = config.DB_PATH.stat().st_mtime_ns, _tree(tmp_path)
    for path in reads:
        url = path.replace("{review_id}", "1").replace("{name}", "README.md").replace("{path:path}", "")
        r = client.get(url)
        # the page itself is a file made by `npm run build`, which is not in git: on a fresh clone `/` is a 404,
        # and either way it opens no database (that it is the only route served there has its own test)
        assert r.status_code == 200 or (path == "/{path:path}" and r.status_code == 404), (url, r.status_code)
    assert opened and all(opened)                         # every connection a GET opened was read-only
    assert config.DB_PATH.stat().st_mtime_ns == before and _tree(tmp_path) == tree


def test_a_write_never_creates_a_database_that_is_not_there(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DATA", tmp_path / "data")
    monkeypatch.setattr(config, "DB_PATH", tmp_path / "data" / "none.sqlite3")
    c = TestClient(dashboard.app)
    for path, body in WRITES:
        r = post(c, path, body)
        assert r.status_code == 503 and "no database at" in r.json()["detail"]
    assert not (tmp_path / "data").exists()


def test_a_database_another_writer_holds_is_a_503_to_try_again(client, monkeypatch):
    """The daemon holds the write lock for moments while it records a run. Raw, that was an
    `OperationalError: database is locked` and a 500."""
    import sqlite3
    real = db.connect

    def impatient(*a, **k):
        conn = real(*a, **k)
        conn.execute("PRAGMA busy_timeout=50")
        return conn

    monkeypatch.setattr(db, "connect", impatient)
    other = sqlite3.connect(config.DB_PATH, isolation_level=None)
    other.execute("BEGIN IMMEDIATE")
    try:
        r = post(client, "/api/reviews/1/status", {"status": "reviewing"})
        assert r.status_code == 503 and "the database is busy" in r.json()["detail"] and "try again" in r.json()["detail"]
    finally:
        other.execute("ROLLBACK")
        other.close()
    assert review_row()["status"] == "new"
    assert post(client, "/api/reviews/1/status", {"status": "reviewing"}).status_code == 200


# ---- check now ---------------------------------------------------------------------------------------------------

def _oeis(values, keywords="nonn,more"):
    """A fake `bfile.http_get` answering for A000001 at offset 0, with the b-file oeis.org synthesizes."""
    data = ",".join(str(values[n]) for n in sorted(values))
    entry = f"%I A000001 #1\n%S A000001 {data}\n%N A000001 Test.\n%K A000001 {keywords}\n%O A000001 0,2\n"
    bfile_text = "# A000001 (b-file synthesized from sequence entry)\n" + "".join(f"{n} {v}\n" for n, v in sorted(values.items()))
    asked = []

    def get(url, timeout=60):
        asked.append(url)
        return (bfile_text if url.endswith(".txt") else entry).encode()
    get.asked = asked
    return get


def test_check_now_asks_oeis_under_the_writers_lock_and_stores_the_answer(client, tmp_path, monkeypatch):
    from oeisbot import lock
    from oeisbot.ingest import bfile
    _submittable(tmp_path)
    conn = db.connect(config.DB_PATH)
    conn.execute("UPDATE reviews SET live_state = NULL, live_checked_at = NULL WHERE id = 1")
    conn.commit()
    conn.close()
    get, held = _oeis({0: 0, 1: 1, 2: 2}), []
    monkeypatch.setattr(bfile, "http_get", lambda url, timeout=60: (held.append(lock.held()), get(url))[1])
    before, others = review_row(), everything_but_reviews()
    r = post(client, "/api/reviews/1/check")
    assert r.status_code == 200 and r.headers["cache-control"] == "no-store"
    assert r.json() == {"id": 1, "state": "partly_live", "last_index": 2, "notes": [],
                        "detail": "1 of 2 new terms are on oeis.org and agree; a(3)..a(3) are left"}
    assert held == [True, True] and not lock.held() and len(get.asked) == 2
    after = review_row()
    assert (after["live_state"], after["live_last_index"]) == ("partly_live", 2) and after["live_checked_at"]
    assert {k for k in before if before[k] != after[k]} == {"live_state", "live_last_index", "live_checked_at"}
    assert everything_but_reviews() == others
    assert "already published (up to a(2))" in client.get("/api/reviews/1/submission").json()["blocked"][0]


def test_check_now_while_the_daemon_holds_the_lock_names_it_and_asks_nothing(client, tmp_path, monkeypatch):
    from oeisbot import lock
    from oeisbot.ingest import bfile
    _submittable(tmp_path)
    monkeypatch.setattr(lock, "ACQUIRE_PAUSE_S", 0.0)
    monkeypatch.setattr(bfile, "http_get", lambda *a, **k: pytest.fail("a request was made"))
    before = review_row()
    with lock.writer("daemon"):
        r = post(client, "/api/reviews/1/check")
        assert r.status_code == 409 and "`oeisbot daemon`" in r.json()["detail"]
        # for the page: who holds it, as a field and not as a sentence to be matched
        assert (r.json()["reason"], r.json()["holder"]) == ("lock_held", "daemon") and r.headers["cache-control"] == "no-store"
    with lock.writer("sync"):
        assert post(client, "/api/reviews/1/check").json()["holder"] == "sync"
    with lock.writer("daemon"):
        assert post(client, "/api/reviews/1/status", {"status": "reviewing"}).status_code == 200   # no lock needed
    assert {k: v for k, v in review_row().items() if k.startswith("live_")} == {k: v for k, v in before.items() if k.startswith("live_")}


def test_check_now_that_cannot_read_oeis_is_a_502_and_keeps_the_answer_there_was(client, tmp_path, monkeypatch):
    import urllib.error
    from oeisbot.ingest import bfile
    _submittable(tmp_path)
    before = review_row()

    def down(url, timeout=60):
        raise urllib.error.URLError("no route to host")

    monkeypatch.setattr(bfile, "http_get", down)
    r = post(client, "/api/reviews/1/check")
    assert r.status_code == 502 and "oeis.org could not be read (URLError" in r.json()["detail"]
    assert review_row() == before


def test_the_writes_that_need_the_migration_say_so_on_a_database_without_it(client, tmp_path, monkeypatch):
    from oeisbot.ingest import bfile
    _submittable(tmp_path)
    monkeypatch.setattr(db, "reviews_migrated", lambda conn: False)
    monkeypatch.setattr(bfile, "http_get", lambda *a, **k: pytest.fail("a request was made"))
    for path in ("/api/reviews/1/check", "/api/reviews/1/publish"):
        r = post(client, path)
        assert r.status_code == 409 and "migrate_reviews_partB.py" in r.json()["detail"]
    assert post(client, "/api/reviews/1/status", {"status": "reviewing"}).status_code == 200      # needs no migration


# ---- close as published ----------------------------------------------------------------------------------------------

def test_publish_closes_a_review_seen_live_once_an_attempt_would_see_its_terms(client, tmp_path, monkeypatch):
    from oeisbot import attempt
    from oeisbot.terms import KnownTerms
    _submittable(tmp_path)
    known = {"last": 1}
    monkeypatch.setattr(attempt, "offline_known_terms",
                        lambda a: (object(), KnownTerms(a, 0, {n: n for n in range(known["last"] + 1)}, "data")))
    r = post(client, "/api/reviews/1/publish")
    assert r.status_code == 409 and "last live check says `still_new`, not `live`" in r.json()["detail"]
    conn = db.connect(config.DB_PATH)
    db.set_review_status(conn, 1, "submitted", "sent by hand")
    db.set_review_live(conn, 1, "live", 3)
    conn.close()
    r = post(client, "/api/reviews/1/publish")
    assert r.status_code == 409 and "close this review after the next sync" in r.json()["detail"]
    assert review_row()["status"] == "submitted"
    known["last"] = 3
    others = everything_but_reviews()
    r = post(client, "/api/reviews/1/publish", {"note": "  accepted by an editor  "})
    assert r.status_code == 200 and r.json() == {"id": 1, "status": "published"}
    assert (review_row()["status"], review_row()["note"]) == ("published", "sent by hand\npublished (was submitted)\naccepted by an editor")
    assert everything_but_reviews() == others
    again = post(client, "/api/reviews/1/publish")
    assert again.status_code == 409 and "is `published`" in again.json()["detail"]
    assert post(client, "/api/reviews/1/publish", {"note": "x", "status": "new"}).status_code == 422


def test_only_check_now_makes_a_request_and_the_server_has_no_way_to_send_anything_else(client, tmp_path, monkeypatch):
    """Invariant 1. `status` and `publish` ask oeis.org nothing; `check` makes its two GETs through
    `bfile.http_get`, the one function that reaches oeis.org and can only GET. And neither the server
    module nor the live check holds anything that could make a request of its own."""
    import ast
    import inspect
    from oeisbot import attempt, livecheck
    from oeisbot.ingest import bfile
    from oeisbot.terms import KnownTerms
    _submittable(tmp_path)
    monkeypatch.setattr(attempt, "offline_known_terms", lambda a: (object(), KnownTerms(a, 0, {0: 0, 1: 1, 2: 2, 3: 3}, "data")))
    get = _oeis({0: 0, 1: 1, 2: 2, 3: 3})
    monkeypatch.setattr(bfile, "http_get", get)
    assert post(client, "/api/reviews/1/status", {"status": "reviewing"}).status_code == 200
    assert get.asked == []
    assert post(client, "/api/reviews/1/check").json()["state"] == "live"
    assert get.asked == ["https://oeis.org/search?q=id:A000001&fmt=text", "https://oeis.org/A000001/b000001.txt"]
    assert post(client, "/api/reviews/1/publish").status_code == 200 and len(get.asked) == 2
    for module in (dashboard, livecheck):
        tree = ast.parse(inspect.getsource(module))
        names = {n.attr if isinstance(n, ast.Attribute) else n.id for n in ast.walk(tree) if isinstance(n, (ast.Attribute, ast.Name))}
        imported = {a.name for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names}
        imported |= {n.module or "" for n in ast.walk(tree) if isinstance(n, ast.ImportFrom)}
        assert not {"urlopen", "socket", "requests", "httpx", "HTTPConnection", "HTTPSConnection"} & names
        assert not {"urllib.request", "socket", "requests", "httpx", "smtplib", "ftplib"} & imported


# ---- slice 3 after its two reviews --------------------------------------------------------------------------------

def test_the_method_of_the_independent_check_survives_the_marks_that_follow(client):
    """The page's notes append. The first says how the terms were checked; replaced by "submitted on ...",
    the one thing the row is meant to remember about the review was gone at the next click."""
    assert post(client, "/api/reviews/1/status", {"status": "reviewing", "note": "independent check: recomputed in Sage"}).status_code == 200
    assert post(client, "/api/reviews/1/status", {"status": "submitted", "note": "sent 2026-11-26 as a draft"}).status_code == 200
    assert review_row()["note"] == "independent check: recomputed in Sage\nsent 2026-11-26 as a draft"
    conn = db.connect(config.DB_PATH)
    db.set_review_status(conn, 1, "reviewing", "the console replaces, as it always has")
    conn.close()
    assert review_row()["note"] == "the console replaces, as it always has"


@pytest.mark.parametrize("note, said", [
    ("\x1b[2J\x1b]0;title\x07 cleared", "U+0007, U+001B"), ("a\x00b", "U+0000"), ("exe.\u202egnp", "U+202E"),
    ("zero\u200bwidth", "U+200B"), ("line\u2028sep", "U+2028"), ("\u200b", "U+200B"), ("x\r\ny", "U+000D"),
    ("private \ue000 use", "U+E000"),
])
def test_a_note_is_plain_text(client, note, said):
    """`oeisbot review list` prints notes to a console: an escape sequence there clears the screen or
    renames the window, and an override makes a note read as another. And a note that does not show is
    not the note a rejection needs."""
    before = review_row()
    for path, body in (("/api/reviews/1/status", {"status": "rejected", "note": note}),
                       ("/api/reviews/1/status", {"status": "reviewing", "note": note}),
                       ("/api/reviews/1/publish", {"note": note})):
        r = post(client, path, body)
        assert r.status_code == 422 and r.json()["detail"] == f"a note is plain text; it holds {said}"
    assert review_row() == before


def test_a_note_may_have_lines_tabs_and_any_script(client):
    note = "first line\n\tsecond, \u00e9 \u4e2d \u05d0 \U0001f600"
    assert post(client, "/api/reviews/1/status", {"status": "rejected", "note": note}).status_code == 200
    assert review_row()["note"] == note


@pytest.mark.parametrize("raw", ['{"status": "reviewing", "note": "a\\ud800b"}', '{"status": "reviewing", "note": NaN}',
                                 '{"status": "reviewing", "note": Infinity}'])
def test_a_body_json_can_carry_but_text_cannot_is_refused_not_a_500(client, raw):
    r = client.post("/api/reviews/1/status", content=raw, headers={**PAGE, "Content-Type": "application/json"})
    assert r.status_code == 422 and review_row()["status"] == "new"


def test_a_refused_body_is_not_sent_back(client):
    """FastAPI's own 422 echoes the input: megabytes when megabytes were sent."""
    secret = "x" * 3000
    r = post(client, "/api/reviews/1/status", {"status": "reviewing", "note": secret})
    assert r.status_code == 422 and secret[:50] not in r.text and len(r.content) < 400
    assert r.json()["detail"] == [{"loc": ["body", "note"], "msg": "String should have at most 2000 characters"}]
    assert r.headers["cache-control"] == "no-store" and r.headers["x-content-type-options"] == "nosniff"
    assert client.get("/api/reviews/0/submission").json()["detail"][0]["loc"] == ["path", "review_id"]     # GETs too


@pytest.mark.parametrize("path, body", WRITES)
def test_a_write_says_its_length_and_the_length_is_small(client, path, body):
    big = client.post(path, content=b"{" + b" " * dashboard.MAX_WRITE_BYTES + b"}", headers={**PAGE, "Content-Type": "application/json"})
    assert big.status_code == 413 and big.json()["detail"] == "a write's body is at most 16384 bytes"
    for length in ("abc", "-1", "1e3", "2 "):
        r = client.post(path, content=b"{}", headers={**PAGE, "Content-Type": "application/json", "Content-Length": length})
        assert r.status_code == 411 and r.json()["detail"] == "a write must say how long its body is", length
    assert review_row()["status"] == "new" and dashboard.MAX_WRITE_BYTES == 16 * 1024


@pytest.mark.parametrize("content_type", ["text/plain; application/json", "application/jsonx", "application/json, text/plain",
                                          "application/ld+json", "text/json", "json", "", "multipart/form-data; boundary=application/json",
                                          "application/x-www-form-urlencoded"])
def test_only_application_json_itself_is_json(client, content_type):
    """`text/plain; application/json` is a content type a form on another site may send without a
    preflight. A check that looked for the words anywhere in the header would have let it in."""
    r = client.post("/api/reviews/1/status", content='{"status": "rejected", "note": "x"}', headers={**PAGE, "Content-Type": content_type})
    assert r.status_code == 415 and review_row()["status"] == "new"


@pytest.mark.parametrize("content_type", ["application/json", "application/json;", " Application/JSON ", "application/JSON; charset=utf-8"])
def test_application_json_in_any_of_its_spellings_is(client, content_type):
    r = client.post("/api/reviews/1/status", content='{"status": "reviewing"}', headers={**PAGE, "Content-Type": content_type})
    assert r.status_code == 200


@pytest.mark.parametrize("value", ["same-origin, cross-site", "cross-site, same-origin", "SAME-SITE", "same-origin\t"])
def test_a_sec_fetch_site_that_is_not_exactly_same_origin_is_refused(client, value):
    r = client.post("/api/reviews/1/status", json={"status": "reviewing"}, headers={"Sec-Fetch-Site": value})
    assert (r.status_code == 403) is (value.strip().lower() != "same-origin") and (r.status_code == 200) is (value.strip().lower() == "same-origin")


def test_a_request_with_no_client_address_is_not_from_this_machine():
    class NoClient:
        client = None
        headers = {"sec-fetch-site": "same-origin", "content-type": "application/json", "content-length": "2"}
    assert dashboard.write_refusal(NoClient()) == (403, "writes are accepted from this machine only")


def test_the_server_never_takes_the_clients_address_from_a_header(monkeypatch):
    """`uvicorn.run` trusts X-Forwarded-For from whatever FORWARDED_ALLOW_IPS names, and a write is accepted
    by client address. There is no proxy: the address is the socket's."""
    import uvicorn
    from oeisbot import cli
    seen = {}
    monkeypatch.setattr(uvicorn, "run", lambda app, **kwargs: seen.update(kwargs))
    monkeypatch.setattr(dashboard, "warm_live_pool", lambda *a, **k: None)
    cli.main(["dashboard"])
    assert seen["proxy_headers"] is False and seen["host"] == "127.0.0.1"


def test_check_now_is_for_a_review_someone_is_still_waiting_on(client, tmp_path, monkeypatch):
    from oeisbot import lock
    from oeisbot.ingest import bfile
    _submittable(tmp_path)
    monkeypatch.setattr(bfile, "http_get", lambda *a, **k: pytest.fail("a request was made"))
    monkeypatch.setattr(lock, "writer", lambda *a, **k: pytest.fail("the writers' lock was taken"))
    for status in ("rejected", "published"):
        conn = db.connect(config.DB_PATH)
        conn.execute("UPDATE reviews SET status = ? WHERE id = 1", (status,))
        conn.commit()
        conn.close()
        before = review_row()
        r = post(client, "/api/reviews/1/check")
        assert r.status_code == 409 and f"review #1 is `{status}`; only a new, reviewing or submitted review is checked" == r.json()["detail"]
        assert review_row() == before
    assert post(client, "/api/reviews/1/check", {"note": "ignored?"}).status_code == 422       # it takes nothing


def test_check_now_on_a_database_without_the_migration_touches_no_lock_and_names_the_migration(client, tmp_path, monkeypatch):
    """Built from the old table itself, not by patching the question: the real database is in this state.
    Asked while the daemon held the lock, the answer was "the daemon is running", and the page would
    have said the daemon will check tonight. On such a database the daemon checks nothing."""
    from oeisbot import lock
    from oeisbot.ingest import bfile
    from .test_reviews_partB import OLD_REVIEWS
    _submittable(tmp_path)
    conn = db.connect(config.DB_PATH)
    conn.executescript("ALTER TABLE reviews RENAME TO reviews_new;" + OLD_REVIEWS + ";"
                       "INSERT INTO reviews SELECT id, a_number, attempt_id, artifact_path, first_new_index, last_new_index, "
                       "status, note, created_at, updated_at FROM reviews_new; DROP TABLE reviews_new;")
    conn.commit()
    conn.close()
    monkeypatch.setattr(lock, "ACQUIRE_PAUSE_S", 0.0)
    monkeypatch.setattr(bfile, "http_get", lambda *a, **k: pytest.fail("a request was made"))
    assert not lock.lock_path().exists()
    r = post(client, "/api/reviews/1/check")
    assert r.status_code == 409 and "migrate_reviews_partB.py" in r.json()["detail"] and not lock.lock_path().exists()
    with lock.writer("daemon"):
        held = post(client, "/api/reviews/1/check")
    assert held.status_code == 409 and "migrate_reviews_partB.py" in held.json()["detail"] and "daemon" not in held.json()["detail"]
    assert post(client, "/api/reviews/1/publish").status_code == 409
    # the three moves the old table's CHECK allows still work, and nothing was altered
    assert post(client, "/api/reviews/1/status", {"status": "reviewing", "note": "read"}).status_code == 200
    assert post(client, "/api/reviews/1/status", {"status": "submitted"}).status_code == 200
    check = db.connect(config.DB_PATH, readonly=True)
    assert not db.reviews_migrated(check) and check.execute("SELECT sql FROM sqlite_master WHERE name = 'reviews'").fetchone()[0] == OLD_REVIEWS
    check.close()


def test_a_lock_file_that_cannot_be_opened_is_a_503_that_names_it(client, tmp_path, monkeypatch):
    from oeisbot import lock
    _submittable(tmp_path)

    def no_lock(command):
        raise PermissionError(13, "Access is denied")

    monkeypatch.setattr(lock, "writer", no_lock)
    r = post(client, "/api/reviews/1/check")
    assert r.status_code == 503 and "the writers' lock" in r.json()["detail"] and "PermissionError" in r.json()["detail"]


def test_the_page_checks_then_the_card_unblocks_then_the_file_downloads(client, tmp_path, monkeypatch):
    """The sequence a person follows, through the real endpoints: a result never checked is held back; Check
    now stores `still_new`; the card is then free, and the file it offers is the file that is served."""
    from oeisbot.ingest import bfile
    _submittable(tmp_path)
    conn = db.connect(config.DB_PATH)
    conn.execute("UPDATE reviews SET live_state = NULL, live_checked_at = NULL WHERE id = 1")
    conn.commit()
    conn.close()
    card = client.get("/api/reviews/1/submission").json()
    assert "has not been checked against oeis.org yet" in card["blocked"][0] and card["bfile"]["downloads"] is None
    assert client.get("/api/reviews/1/bfile").status_code == 409
    monkeypatch.setattr(bfile, "http_get", _oeis({0: 0, 1: 1}))
    assert post(client, "/api/reviews/1/check").json()["state"] == "still_new"
    card = client.get("/api/reviews/1/submission").json()
    assert card["blocked"] == [] and card["live_fresh"] is True
    sha = card["bfile"]["downloads"]["crlf"]["sha256"]
    r = client.get(f"/api/reviews/1/bfile?eol=crlf&expect={sha}")
    assert r.status_code == 200 and r.content == b"0 0\r\n1 1\r\n2 2\r\n3 3\r\n\r\n"
    assert post(client, "/api/reviews/1/status", {"status": "reviewing"}).status_code == 200
    assert client.get("/api/reviews/1/submission").json()["blocked"] == []                    # still free at `reviewing`


def test_a_review_is_not_closed_on_an_answer_of_weeks_ago(client, tmp_path, monkeypatch):
    """A check that fails stores nothing, so the old answer stands; `publish` took a `live` of any age."""
    import urllib.error
    from oeisbot import attempt
    from oeisbot.ingest import bfile
    from oeisbot.terms import KnownTerms
    _submittable(tmp_path)
    monkeypatch.setattr(attempt, "offline_known_terms", lambda a: (object(), KnownTerms(a, 0, {0: 0, 1: 1, 2: 2, 3: 3}, "data")))
    conn = db.connect(config.DB_PATH)
    db.set_review_live(conn, 1, "live", 3)
    conn.execute("UPDATE reviews SET live_checked_at = '2026-10-01T00:00:00+00:00' WHERE id = 1")
    conn.commit()
    conn.close()

    def down(url, timeout=60):
        raise urllib.error.URLError("down")

    monkeypatch.setattr(bfile, "http_get", down)
    assert post(client, "/api/reviews/1/check").status_code == 502
    r = post(client, "/api/reviews/1/publish")
    assert r.status_code == 409 and r.json()["detail"] == "review #1's `live` answer is more than a day old; check again, then close"
    assert review_row()["status"] == "new"
    monkeypatch.setattr(bfile, "http_get", _oeis({0: 0, 1: 1, 2: 2, 3: 3}))
    assert post(client, "/api/reviews/1/check").json()["state"] == "live"
    assert post(client, "/api/reviews/1/publish").status_code == 200


def test_a_file_that_is_empty_or_not_a_database_is_not_written_to(client):
    path = config.DB_PATH
    saved = path.read_bytes()
    for wal in (path.with_name(path.name + "-wal"), path.with_name(path.name + "-shm")):
        wal.unlink(missing_ok=True)
    path.write_bytes(b"")
    r = post(client, "/api/reviews/1/status", {"status": "reviewing"})
    assert r.status_code == 503 and "no database at" in r.json()["detail"] and path.read_bytes() == b""
    path.write_bytes(b"this is not a database, it is a text file of some length " * 40)
    garbage = path.read_bytes()
    r = post(client, "/api/reviews/1/status", {"status": "reviewing"})
    assert r.status_code == 503 and "could not be used" in r.json()["detail"] and path.read_bytes() == garbage
    path.write_bytes(saved)
    assert post(client, "/api/reviews/1/status", {"status": "reviewing"}).status_code == 200


@pytest.mark.parametrize("path, body", [("/api/reviews/1/publish", {}), ("/api/reviews/1/check", {})])
def test_every_write_answers_busy_and_not_a_500_when_another_writer_has_the_database(client, tmp_path, monkeypatch, path, body):
    import sqlite3
    from oeisbot.ingest import bfile
    _submittable(tmp_path)
    monkeypatch.setattr(bfile, "http_get", _oeis({0: 0, 1: 1}))
    real = db.connect

    def impatient(*a, **k):
        conn = real(*a, **k)
        conn.execute("PRAGMA busy_timeout=50")
        return conn

    other = sqlite3.connect(config.DB_PATH, isolation_level=None)
    other.execute("BEGIN IMMEDIATE")
    monkeypatch.setattr(db, "connect", impatient)
    try:
        r = post(client, path, body)
        assert r.status_code == 503 and "the database is busy" in r.json()["detail"]
    finally:
        other.execute("ROLLBACK")
        other.close()
    from oeisbot import lock
    assert not lock.held()


def test_the_page_and_the_nightly_check_do_not_undo_each_other(client, tmp_path, monkeypatch):
    """The daemon's pass stores what it saw and moves no status; the page moves a status and stores no
    answer. Run one after the other, in both orders, each leaves the other's column as it was."""
    from oeisbot import livecheck
    _submittable(tmp_path)
    assert post(client, "/api/reviews/1/status", {"status": "reviewing", "note": "mine"}).status_code == 200
    conn = db.connect(config.DB_PATH)
    done, failed = livecheck.check_open_reviews(conn, lambda s: None, http_get=_oeis({0: 0, 1: 1, 2: 2}))
    conn.close()
    assert (done, failed) == (1, [])
    row = review_row()
    assert (row["status"], row["note"], row["live_state"], row["live_last_index"]) == ("reviewing", "mine", "partly_live", 2)
    assert post(client, "/api/reviews/1/status", {"status": "submitted"}).status_code == 200
    row = review_row()
    assert (row["status"], row["live_state"], row["live_last_index"]) == ("submitted", "partly_live", 2)
