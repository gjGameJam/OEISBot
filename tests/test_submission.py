"""The "To submit" card's contents (oeisbot.submission; item 58, Part B, slice 1).

The golden case is review #1 (A385331, a(25)..a(42)) with its terms written out here: the real folder is
under `artifacts/`, which is not in git, and a b-file kept as a fixture file would have its line endings
rewritten by `.gitattributes` (`* text=auto`), which is the one property these tests must hold still.
"""
from __future__ import annotations

import hashlib
import json
import subprocess
import sys
import time
from datetime import date, datetime, timezone

import pytest

from oeisbot import submission

A = "A385331"
TERMS = [1, 11, 3, 4447, 7823, 3, 7, 13, 3, 61, 31, 3, 11, 7, 3, 9281, 19163, 3, 17, 53861, 3, 599, 397, 3,
         174443251, 1423, 3, 7, 1019, 3, 19, 13086683, 3, 13, 7, 3, 8157599, 21777149, 3, 37, 1291, 3]
VALUES = dict(enumerate(TERMS, 1))
TEXTS = {n: str(v) for n, v in VALUES.items()}
# data/review1/SUBMISSION.md, "Suggested DATA (all of a(1)..a(42))": 191 characters
DATA = ("1, 11, 3, 4447, 7823, 3, 7, 13, 3, 61, 31, 3, 11, 7, 3, 9281, 19163, 3, 17, 53861, 3, 599, 397, 3, "
        "174443251, 1423, 3, 7, 1019, 3, 19, 13086683, 3, 13, 7, 3, 8157599, 21777149, 3, 37, 1291, 3")
PROGRAM = ("a(n) = if(n>1, forprime(p=3, oo, if(sum(k=1, n, Mod(10, p)^(n!-k!))==0, return(p))), 1); "
           "\\\\ _Jinyuan Wang_, Jun 25 2025\n")
TODAY = date(2026, 9, 8)


def artifact_bytes(values=VALUES, nl=b"\r\n", blank=False) -> bytes:
    """The b-file as `artifact.write` left it on Windows before 2026-09-28: CRLF, no blank line."""
    return b"".join(f"{n} {v}".encode() + nl for n, v in values.items()) + (nl if blank else b"")


@pytest.fixture
def folder(tmp_path):
    f = tmp_path / "attempt-139"
    f.mkdir()
    (f / "b385331.txt").write_bytes(artifact_bytes())
    (f / "program.gp").write_bytes(PROGRAM.encode())
    return f


def rows(**changes):
    review = {"id": 1, "a_number": A, "attempt_id": 139, "artifact_path": "artifacts\\A385331\\attempt-139",
              "first_new_index": 25, "last_new_index": 42, "status": "new", "note": None}
    attempt = {"id": 139, "a_number": A, "strategy": "pari:a(n)", "program_origin": "A385331 %o (PARI) block 1",
               "known_terms": 24, "known_source": "data", "new_terms": 18, "outcome": "extended",
               "failure_mode": "infeasible", "detail": "projected 1.22e+03 s exceeds remaining budget 1.07e+03 s",
               "artifact_path": "artifacts\\A385331\\attempt-139",
               "extra": json.dumps({"rewrites": [], "weak_verification": False})}
    sequence = {"a_number": A, "name": "a(1) = 1 and ...", "offset": 1, "keywords": "nonn,base,more",
                "data_terms": 24, "bfile_status": "absent", "bfile_last_index": None}
    for key, value in changes.items():
        table, _, column = key.partition("__")
        {"review": review, "attempt": attempt, "sequence": sequence}[table][column] = value
    return review, attempt, sequence


def card(folder, name=None, **changes):
    return submission.build(*rows(**changes), folder, today=TODAY, name=name)


def kinds(c):
    return [f["kind"] for f in c["flags"]]


def texts(first, last, digits=10):
    """`last - first + 1` distinct terms of `digits` digits each, as a b-file's values."""
    return {n: 10 ** (digits - 1) + n for n in range(first, last + 1)}


# ---- review #1, as it is ---------------------------------------------------------------------------------

def test_review_one_gives_the_lines_its_prepared_package_gives(folder):
    c = card(folder, name="Grant Example")
    assert c["blocked"] == [] and c["flags"] == []
    assert c["data_line"] == {"state": "fits", "text": DATA, "chars": 191, "included": 42, "total": 42,
                              "new_included": 18, "new_total": 18, "published_chars": 97, "guide_chars": 260,
                              "limit_chars": 500}
    assert c["e_line"] == "a(25)-a(42) from _Grant Example_, Sep 08 2026"
    assert c["h_line"] == '_Grant Example_, <a href="/A385331/b385331.txt">Table of n, a(n) for n = 1..42</a>'
    assert c["offset"] == 1 and c["known_count"] == 24
    assert c["new_terms"][0] == [25, "174443251"] and c["new_terms"][-1] == [42, "3"]
    assert len(c["new_terms"]) == c["new_terms_total"] == 18
    assert c["program"] == {"file": "program.gp", "language": "gp", "text": PROGRAM,
                            "origin": "A385331 %o (PARI) block 1", "strategy": "pari:a(n)"}
    assert c["urls"] == {"entry": "https://oeis.org/A385331", "edit": "https://oeis.org/edit?seq=A385331",
                         "bfile_help": "https://oeis.org/SubmitB.html"}
    crlf, lf = artifact_bytes() + b"\r\n", artifact_bytes(nl=b"\n") + b"\n"
    assert c["bfile"] == {"name": "b385331.txt", "artifact_eol": "crlf", "artifact_ends_with_blank_line": False,
                          "artifact_bytes": 310, "first_index": 1, "last_index": 42, "terms": 42,
                          "same_terms_as_data": True,
                          "downloads": {"crlf": {"bytes": 312, "sha256": hashlib.sha256(crlf).hexdigest()},
                                        "lf": {"bytes": 269, "sha256": hashlib.sha256(lf).hexdigest()}}}
    assert c["name_is_placeholder"] is False and c["oeis_name"] == "Grant Example" and c["name_problem"] is None
    assert c["stopped"] == {"mode": "infeasible",
                            "detail": "projected 1.22e+03 s exceeds remaining budget 1.07e+03 s"}
    assert (c["id"], c["a_number"], c["status"], c["attempt_id"]) == (1, A, "new", 139)
    assert (c["first_new_index"], c["last_new_index"], c["name"]) == (25, 42, "a(1) = 1 and ...")


def test_without_a_name_the_lines_carry_the_placeholder_and_say_so(folder):
    c = submission.build(*rows(), folder, today=TODAY, name=None, name_problem="oeis_name.txt is empty")
    assert c["name_is_placeholder"] is True and c["oeis_name"] is None
    assert c["name_problem"] == "oeis_name.txt is empty"
    assert c["e_line"] == "a(25)-a(42) from _Your Name_, Sep 08 2026"
    assert c["h_line"].startswith("_Your Name_, <a ")


def test_one_new_term_is_not_written_as_a_range(folder):
    (folder / "b385331.txt").write_bytes(artifact_bytes(dict(list(VALUES.items())[:25])))
    c = card(folder, review__last_new_index=25, attempt__new_terms=1)
    assert c["blocked"] == [] and c["e_line"] == "a(25) from _Your Name_, Sep 08 2026"


def test_one_known_term_is_enough_and_none_is_not(folder):
    (folder / "b385331.txt").write_bytes(b"1 1\n2 11\n3 3\n")
    c = card(folder, review__first_new_index=2, review__last_new_index=3, attempt__known_terms=1,
             attempt__new_terms=2, sequence__data_terms=1)
    assert c["blocked"] == [] and c["known_count"] == 1 and c["e_line"].startswith("a(2)-a(3) from")


def test_a_negative_offset_goes_through_every_line(folder):
    (folder / "b385331.txt").write_bytes(b"-3 5\n-2 -7\n-1 0\n0 4\n1 9\n")
    c = card(folder, review__first_new_index=-1, review__last_new_index=1, attempt__known_terms=2,
             attempt__new_terms=3, sequence__offset=-3, sequence__data_terms=2)
    assert c["blocked"] == [] and c["offset"] == -3
    assert c["data_line"]["text"] == "5, -7, 0, 4, 9" and c["e_line"].startswith("a(-1)-a(1) from")
    assert c["h_line"].endswith("Table of n, a(n) for n = -3..1</a>")
    assert c["new_terms"] == [[-1, "0"], [0, "4"], [1, "9"]]


def test_the_day_is_two_digits_and_the_month_is_english():
    assert submission.oeis_date(date(2026, 3, 4)) == "Mar 04 2026"
    assert submission.oeis_date(date(2025, 12, 31)) == "Dec 31 2025"
    assert [submission.oeis_date(date(2026, m, 1))[:3] for m in range(1, 13)] == list(submission.MONTHS)


# ---- the b-file's bytes --------------------------------------------------------------------------------

def test_the_download_is_the_artifact_plus_the_blank_line_oeis_requires(folder):
    """Byte for byte what `data/review1/b385331-submit.txt` is: the artifact's 310 bytes and one CRLF."""
    out = submission.download(*rows(), folder, "crlf")
    assert out == artifact_bytes() + b"\r\n" and len(out) == 312
    assert out.endswith(b"42 3\r\n\r\n") and not out.endswith(b"\r\n\r\n\r\n")
    assert out == submission.bfile_bytes(VALUES, "crlf") == submission.bfile_bytes(TEXTS, "crlf")


def test_the_lf_download_has_no_carriage_return_and_the_same_terms(folder):
    out = submission.download(*rows(), folder, "lf")
    assert b"\r" not in out and out.endswith(b"42 3\n\n") and not out.endswith(b"\n\n\n")
    assert out == artifact_bytes().replace(b"\r\n", b"\n") + b"\n"


def test_an_unknown_line_ending_is_not_guessed():
    with pytest.raises(KeyError):
        submission.bfile_bytes(VALUES, "cr")


def test_the_download_is_in_index_order_whatever_order_the_terms_arrive_in():
    assert submission.bfile_bytes({2: "5", -1: "-7", 0: "3", 1: "4"}, "lf") == b"-1 -7\n0 3\n1 4\n2 5\n\n"


def test_the_card_describes_the_bytes_the_download_gives(folder):
    c = card(folder)
    for eol in ("crlf", "lf"):
        body = submission.download(*rows(), folder, eol, expect=c["bfile"]["downloads"][eol]["sha256"])
        assert len(body) == c["bfile"]["downloads"][eol]["bytes"]
        assert body.count(b"\n") == c["bfile"]["terms"] + 1
        assert hashlib.sha256(body).hexdigest() == c["bfile"]["downloads"][eol]["sha256"]


def test_a_folder_that_changed_after_the_card_was_shown_is_not_downloaded(folder):
    """The card and the download are two requests. The page sends back the hash the card gave, and a
    b-file that is no longer that one is refused, even though it is a good b-file."""
    expect = card(folder)["bfile"]["downloads"]["crlf"]["sha256"]
    (folder / "b385331.txt").write_bytes(artifact_bytes({**VALUES, 42: 5}))
    assert submission.download(*rows(), folder, "crlf").endswith(b"42 5\r\n\r\n")            # still a fine b-file
    with pytest.raises(submission.NotSubmittable, match="not the one this page described"):
        submission.download(*rows(), folder, "crlf", expect=expect)
    with pytest.raises(submission.NotSubmittable):
        submission.download(*rows(), folder, "lf", expect=expect)                           # the other download's hash


def test_the_folder_is_read_once_and_the_download_is_what_was_checked(folder, monkeypatch):
    """Until 2026-11-25 the download read the folder a second time and returned that read unchecked: a
    file swapped between the two reads was served with its last term silently dropped."""
    real, reads = submission.read_bfile, []

    def once(f, a):
        reads.append(a)
        if len(reads) > 1:
            (f / "b385331.txt").write_bytes(b"1 1\n3 999\n3 5\nfoo\n")
        return real(f, a)

    monkeypatch.setattr(submission, "read_bfile", once)
    assert submission.download(*rows(), folder, "lf") == artifact_bytes(nl=b"\n") + b"\n"
    assert reads == [A]                                  # one read: a second would have been the swapped file


def test_a_term_past_two_to_the_53_keeps_every_digit(folder):
    values = {**VALUES, 42: 2 ** 53 + 1}
    (folder / "b385331.txt").write_bytes(artifact_bytes(values))
    c = card(folder)
    assert c["blocked"] == [] and c["new_terms"][-1] == [42, "9007199254740993"]
    assert c["data_line"]["text"].endswith(", 9007199254740993")
    assert submission.download(*rows(), folder, "lf").endswith(b"42 9007199254740993\n\n")


def test_a_term_is_never_turned_into_a_number(folder, monkeypatch):
    """`int()` and `str()` cost the square of the digits and the server has one thread: a 5,001-digit
    term (past Python's default 4,300-digit limit, which this module must not need lifted) goes through
    as text."""
    huge = "1" + "0" * 4999 + "7"
    (folder / "b385331.txt").write_bytes(artifact_bytes({**VALUES, 42: huge}))
    lifted = sys.get_int_max_str_digits()                # other modules lift it to 0 for the whole process
    sys.set_int_max_str_digits(4300)                     # put Python's default back: `int(huge)` would now raise
    try:
        with pytest.raises(ValueError):
            int(huge)
        c = card(folder)
        body = submission.download(*rows(), folder, "lf")
    finally:
        sys.set_int_max_str_digits(lifted)
    assert body.endswith(f"42 {huge}\n\n".encode())
    assert c["new_terms"][-1][1] == huge and kinds(c) == ["long_terms"]


# ---- size caps -------------------------------------------------------------------------------------------

def test_a_term_past_the_digit_cap_blocks_and_costs_nothing(folder):
    (folder / "b385331.txt").write_bytes(artifact_bytes({**VALUES, 42: "9" * 10_001}))
    began = time.perf_counter()
    c = card(folder)
    assert time.perf_counter() - began < 2
    assert c["blocked"][0] == "b385331.txt line 42 holds a term of more than 10,000 digits"
    (folder / "b385331.txt").write_bytes(artifact_bytes({**VALUES, 42: "-" + "9" * 10_000}))
    assert card(folder)["blocked"] == []


def test_a_bfile_past_the_size_cap_is_not_read(folder, monkeypatch):
    monkeypatch.setattr(submission, "MAX_BFILE_BYTES", 300)
    b = submission.read_bfile(folder, A)
    assert b.problems == ["b385331.txt is 310 bytes, more than the 300 this page reads"] and b.terms == {}
    monkeypatch.setattr(submission, "MAX_BFILE_BYTES", 310)
    assert submission.read_bfile(folder, A).problems == []


def test_an_index_past_its_cap_is_a_short_problem_not_an_echo(folder):
    (folder / "b385331.txt").write_bytes(b"1 1\n" + b"9" * 5000 + b" 2\n")
    b = submission.read_bfile(folder, A)
    assert b.problems == ["b385331.txt line 2 writes a number in a form that is not canonical"]
    (folder / "b385331.txt").write_bytes(b"999999999999 1\n")                   # twelve digits: the cap itself
    assert submission.read_bfile(folder, A).terms == {999999999999: "1"}
    (folder / "b385331.txt").write_bytes(b"1000000000000 1\n")
    assert submission.read_bfile(folder, A).terms == {}


def test_a_file_of_nothing_but_bad_lines_lists_five_and_stops(folder):
    (folder / "b385331.txt").write_bytes(b"x\n" * 1000)
    problems = submission.read_bfile(folder, A).problems
    assert len(problems) == 6 and problems[-1] == "b385331.txt has more problems than are listed here"


def test_the_card_lists_a_bounded_number_of_new_terms_and_says_how_many_there_are(folder, monkeypatch):
    monkeypatch.setattr(submission, "MAX_NEW_TERMS_SHOWN", 5)
    c = card(folder)
    assert [n for n, _ in c["new_terms"]] == [25, 26, 27, 28, 29] and c["new_terms_total"] == 18
    assert c["bfile"]["terms"] == 42 and c["bfile"]["downloads"]["crlf"]["bytes"] == 312     # the download is whole


def test_a_program_too_large_to_show_blocks_and_is_not_swapped_for_another(folder):
    (folder / "program.gp").write_bytes(b"a" * (submission.MAX_PROGRAM_BYTES + 1))
    (folder / "program.py").write_text("def a(n): return n\n")
    c = card(folder)
    assert c["blocked"] == ["program.gp is 262,145 bytes, too large to show here"] and c["program"] is None
    (folder / "program.gp").write_bytes(b"a" * submission.MAX_PROGRAM_BYTES)
    assert card(folder)["blocked"] == []


# ---- reading the artifact's b-file -------------------------------------------------------------------------

@pytest.mark.parametrize("raw, eol, blank", [
    (artifact_bytes(), "crlf", False),
    (artifact_bytes(blank=True), "crlf", True),
    (artifact_bytes(nl=b"\n"), "lf", False),
    (artifact_bytes(nl=b"\n", blank=True), "lf", True),
    (artifact_bytes()[:-2], "crlf", False),             # the last line not terminated at all
])
def test_the_artifact_copy_is_described_as_it_is(folder, raw, eol, blank):
    (folder / "b385331.txt").write_bytes(raw)
    b = submission.read_bfile(folder, A)
    assert (b.problems, b.eol, b.ends_with_blank_line, b.size) == ([], eol, blank, len(raw))
    assert b.terms == TEXTS


@pytest.mark.parametrize("raw, problem", [
    (b"1 1\r\n2 11\n3 3\r\n", "b385331.txt mixes CRLF and LF line endings"),
    (b"1 1\r\n2 1\r1\r\n", "b385331.txt has a carriage return that is not part of a line ending"),
    (b"1 1\n2  11\n", "b385331.txt line 2 is not `n value`"),
    (b"1 1\n2 11 # note\n", "b385331.txt line 2 is not `n value`"),
    (b"# A385331\n1 1\n", "b385331.txt line 1 is not `n value`"),
    (b"1 1\n2 1,1\n", "b385331.txt line 2 is not `n value`"),
    (b"1 1\n\n2 11\n", "b385331.txt line 2 is not `n value`"),
    (b"1 1\n 2 11\n", "b385331.txt line 2 is not `n value`"),
    (b"1 1\n2 +11\n", "b385331.txt line 2 is not `n value`"),
    (b"1 1\n2 011\n", "b385331.txt line 2 writes a number in a form that is not canonical"),
    (b"1 1\n02 11\n", "b385331.txt line 2 writes a number in a form that is not canonical"),
    (b"1 1\n2 -0\n", "b385331.txt line 2 writes a number in a form that is not canonical"),
    (b"-0 1\n1 2\n", "b385331.txt line 1 writes a number in a form that is not canonical"),
    (b"1 1\n2 00\n", "b385331.txt line 2 writes a number in a form that is not canonical"),
    (b"1 1\n2 11\n2 12\n", "b385331.txt gives a(2) twice"),
    (b"1 1\n3 3\n", "b385331.txt skips an index between a(1) and a(3)"),
    (b"2 11\n1 1\n", "b385331.txt is not in index order"),
    (b"", "b385331.txt holds no terms"),
    (b"\r\n\r\n", "b385331.txt holds no terms"),
    ("1 1\n2 1¹\n".encode(), "b385331.txt is not plain ASCII"),
    ("1 1\n2 ١١\n".encode(), "b385331.txt is not plain ASCII"),
    (b"\xef\xbb\xbf1 1\n", "b385331.txt is not plain ASCII"),
])
def test_anything_that_is_not_our_own_bfile_is_a_problem(folder, raw, problem):
    (folder / "b385331.txt").write_bytes(raw)
    b = submission.read_bfile(folder, A)
    assert problem in b.problems
    assert card(folder)["blocked"][0] == b.problems[0] and card(folder)["bfile"]["terms"] == 0
    with pytest.raises(submission.NotSubmittable):
        submission.download(*rows(), folder, "lf")


def test_a_file_that_is_one_empty_line_does_not_end_with_a_blank_line_after_data(folder):
    for raw in (b"\n", b"\r\n", b"\n\n"):
        (folder / "b385331.txt").write_bytes(raw)
        b = submission.read_bfile(folder, A)
        assert b.ends_with_blank_line is (raw == b"\n\n") and b.problems == ["b385331.txt holds no terms"]


def test_zero_and_negative_terms_are_canonical(folder):
    (folder / "b385331.txt").write_bytes(b"-1 0\n0 -5\n1 10\n")
    b = submission.read_bfile(folder, A)
    assert b.problems == [] and b.terms == {-1: "0", 0: "-5", 1: "10"}


def test_a_missing_bfile_a_missing_folder_and_a_directory_in_its_place_are_said(folder):
    (folder / "b385331.txt").unlink()
    assert submission.read_bfile(folder, A).problems == ["b385331.txt is not in the artifact folder"]
    (folder / "b385331.txt").mkdir()
    assert submission.read_bfile(folder, A).problems == ["b385331.txt is not in the artifact folder"]
    assert submission.read_bfile(None, A).problems == ["the artifact folder was not found"]
    assert submission.read_bfile(folder / "gone", A).problems == ["b385331.txt is not in the artifact folder"]


def test_a_seven_digit_a_number_names_its_bfile(tmp_path):
    (tmp_path / "b1234567.txt").write_bytes(b"0 1\n1 2\n")
    assert submission.read_bfile(tmp_path, "A1234567").terms == {0: "1", 1: "2"}


# ---- the DATA line ---------------------------------------------------------------------------------------

def test_data_is_cut_at_a_term_boundary_inside_the_guide():
    values = texts(1, 40)                                    # 10 digits each: 12 characters after the first
    d = submission.data_line(values, known_count=10)
    assert (d["state"], d["included"], d["chars"]) == ("cut", 21, 21 * 10 + 20 * 2) and d["chars"] == 250
    assert d["text"] == ", ".join(str(values[n]) for n in range(1, 22)) and len(d["text"]) == 250
    assert (d["total"], d["new_total"], d["new_included"], d["published_chars"]) == (40, 30, 11, 118)


@pytest.mark.parametrize("digits, state", [(260, "fits"), (261, "over_guide"), (500, "over_guide"), (501, "none")])
def test_the_guide_and_the_limit_are_reached_and_not_passed_by_a_single_term(digits, state):
    """One term and nothing before it: no separator is counted for the first term."""
    d = submission.data_line({0: "7" * digits}, known_count=0)
    assert d["state"] == state
    assert (d["chars"], d["text"]) == ((digits, "7" * digits) if state != "none" else (0, None))


@pytest.mark.parametrize("second, state", [(257, "fits"), (258, "over_guide")])
def test_the_separator_counts_toward_the_guide(second, state):
    d = submission.data_line({0: "7", 1: "8" * second}, known_count=1)       # "7, " + the second term
    assert d["state"] == state and d["new_included"] == 1 and d["chars"] == 3 + second


def test_a_new_term_that_crosses_the_guide_is_offered_as_over_the_guide():
    """Six published 40-digit terms are 250 characters; the new one makes 292. That is how an entry with
    large terms is published, and "do not change DATA" would be wrong: the line is offered and labelled."""
    values = texts(1, 7, digits=40)
    d = submission.data_line(values, known_count=6)
    assert d["published_chars"] == 250
    assert (d["state"], d["included"], d["new_included"], d["chars"]) == ("over_guide", 7, 1, 292)
    assert d["text"] == ", ".join(str(values[n]) for n in range(1, 8))


def test_over_the_guide_stops_at_the_limit_and_keeps_every_published_term():
    values = texts(1, 30, digits=40)                         # 10 published: 418 characters
    d = submission.data_line(values, known_count=10)
    assert d["published_chars"] == 418
    assert (d["state"], d["included"], d["new_included"], d["chars"]) == ("over_guide", 11, 1, 460)
    assert d["chars"] + 42 > 500


def test_when_no_new_term_fits_under_the_limit_there_is_no_data_line_to_paste():
    values = texts(1, 30, digits=40)
    d = submission.data_line(values, known_count=12)         # 12 published: 502 characters, past the limit
    assert (d["state"], d["text"], d["chars"], d["included"], d["new_included"]) == ("none", None, 0, 0, 0)
    assert (d["total"], d["new_total"], d["published_chars"]) == (30, 18, 502)
    d = submission.data_line(values, known_count=11)         # 460 published, the next would be 502
    assert d["state"] == "none"


@pytest.mark.parametrize("limit_chars, state", [(500, "over_guide"), (501, "none")])
def test_the_limit_is_reached_and_not_passed(limit_chars, state):
    d = submission.data_line({0: "7" * 300, 1: "8" * (limit_chars - 302)}, known_count=1)
    assert d["state"] == state and (d["chars"] == 500) is (state == "over_guide")


def test_data_is_never_suggested_shorter_than_what_is_published():
    for known in range(0, 31):
        d = submission.data_line(texts(1, 30, digits=40), known_count=known)
        assert d["text"] is None or d["included"] > known or d["state"] == "fits"
        assert d["state"] != "none" or d["text"] is None


def test_negative_terms_keep_their_sign_and_count_it():
    d = submission.data_line({0: "-1", 1: "2", 2: "-30"}, known_count=1)
    assert d["text"] == "-1, 2, -30" and d["chars"] == 10 and d["state"] == "fits"


def test_the_extensions_line_names_only_the_terms_data_gains(folder):
    """An extensions line is about DATA. Cut DATA, and the line that claimed every new term would be
    wrong about the entry; the b-file's link line covers the rest."""
    (folder / "b385331.txt").write_bytes(artifact_bytes(texts(1, 40)))                  # DATA holds 21 of these 40
    c = card(folder, review__first_new_index=11, review__last_new_index=40, attempt__known_terms=10,
             attempt__new_terms=30, sequence__data_terms=10)
    assert c["blocked"] == [] and c["data_line"]["new_included"] == 11 and c["data_line"]["state"] == "cut"
    assert c["e_line"] == "a(11)-a(21) from _Your Name_, Sep 08 2026"
    assert c["h_line"].endswith("Table of n, a(n) for n = 1..40</a>") and c["bfile"]["same_terms_as_data"] is False
    c = card(folder, review__first_new_index=21, review__last_new_index=40, attempt__known_terms=20,
             attempt__new_terms=20, sequence__data_terms=20)
    assert c["e_line"].startswith("a(21) from _")                                        # exactly one fits
    (folder / "b385331.txt").write_bytes(artifact_bytes(texts(1, 30, digits=40)))
    c = card(folder, review__first_new_index=13, review__last_new_index=30, attempt__known_terms=12,
             attempt__new_terms=18, sequence__data_terms=12)
    assert c["blocked"] == [] and c["data_line"]["state"] == "none" and c["e_line"] is None
    assert c["h_line"] is not None and len(c["new_terms"]) == 18


# ---- what blocks the card -----------------------------------------------------------------------------------

@pytest.mark.parametrize("changes, reason", [
    ({"review__status": "submitted"}, "this review is `submitted`, not waiting to be submitted"),
    ({"review__status": "rejected"}, "this review is `rejected`, not waiting to be submitted"),
    ({"review__status": None}, "this review is `None`, not waiting to be submitted"),
    ({"attempt__outcome": "verified"}, "the run behind this review is recorded as `verified`, not `extended`"),
    ({"attempt__extra": json.dumps({"review_refused": "x"})}, "the run behind this review was refused a review"),
    ({"attempt__a_number": "A000001"}, "the review is for A385331 and its run is for A000001"),
    ({"review__last_new_index": 41}, "the review's last new term is a(41) and the b-file ends at a(42)"),
    ({"review__last_new_index": 43}, "the review's last new term is a(43) and the b-file ends at a(42)"),
    ({"review__first_new_index": 1}, "the review's new terms a(1)..a(42) do not follow known terms from a(1)"),
    ({"review__first_new_index": 43}, "the review's new terms a(43)..a(42) do not follow known terms from a(1)"),
    ({"attempt__new_terms": 17}, "the run recorded 17 new terms and the review covers 18"),
    ({"attempt__known_terms": 23}, "the run reproduced 23 known terms and the b-file holds 24 before the new ones"),
    ({"sequence__offset": 0}, "the entry's offset is 0 and the b-file starts at a(1)"),
    ({"sequence__offset": None}, "the entry's offset is None and the b-file starts at a(1)"),
    ({"review__attempt_id": 140}, "the artifact folder is `attempt-139`, not `attempt-140`"),
    ({"attempt__artifact_path": "artifacts\\A385331\\attempt-140"}, "the review and its run name different artifact folders"),
    ({"attempt__artifact_path": None}, "the review and its run name different artifact folders"),
    ({"attempt__strategy": "python:model"}, "program.py is not in the artifact folder, so there is nothing to read"),
    ({"attempt__strategy": "wolfram:x"}, "the run's strategy `wolfram:x` does not say which program to read"),
    ({"attempt__strategy": None}, "the run's strategy `None` does not say which program to read"),
    ({"review__first_new_index": "25"}, "the review row's indices are not whole numbers"),
    ({"review__first_new_index": 2.5}, "the review row's indices are not whole numbers"),
    ({"review__last_new_index": None}, "the review row's indices are not whole numbers"),
    ({"review__last_new_index": b"42"}, "the review row's indices are not whole numbers"),
    ({"review__attempt_id": True}, "the review row's indices are not whole numbers"),
])
def test_a_disagreement_between_the_rows_and_the_folder_blocks(folder, changes, reason):
    c = card(folder, **changes)
    assert reason in c["blocked"]
    assert c["data_line"] is None and c["e_line"] is None and c["h_line"] is None and c["new_terms"] == []
    assert c["bfile"]["downloads"] is None
    with pytest.raises(submission.NotSubmittable):
        submission.download(*rows(**changes), folder, "crlf")
    assert submission.assemble(*rows(**changes), folder, today=TODAY)[1] == {}


def test_the_two_folder_names_are_compared_as_paths_not_as_text(folder):
    assert card(folder, attempt__artifact_path="artifacts/A385331/attempt-139/")["blocked"] == []
    assert card(folder, attempt__artifact_path="ARTIFACTS\\a385331\\attempt-139")["blocked"] == []


def test_a_reviewing_row_is_still_open(folder):
    assert card(folder, review__status="reviewing")["blocked"] == []


@pytest.mark.parametrize("changes, last", [
    ({"sequence__data_terms": 25}, 25),                     # someone published a(25)
    ({"sequence__data_terms": 42}, 42),
    ({"sequence__data_terms": 50}, 50),                     # ... or went past everything this run found
    ({"sequence__bfile_last_index": 30}, 30),
    ({"sequence__data_terms": "x", "sequence__bfile_last_index": 30}, 30),
])
def test_terms_the_mirror_already_has_block_the_lines(folder, changes, last):
    """Until 2026-11-25 this was only a flag, and the card went on offering a DATA line that would have
    overwritten terms someone else had published since the run."""
    c = card(folder, **changes)
    assert c["blocked"] == [f"the local mirror already has terms up to a({last}), and this result's new terms "
                            "start at a(25): some or all of them are published, and the lines here would "
                            "overwrite them"]
    assert c["data_line"] is None and c["e_line"] is None
    with pytest.raises(submission.NotSubmittable, match="already has terms up to"):
        submission.download(*rows(**changes), folder, "crlf")


@pytest.mark.parametrize("changes", [
    {"sequence__data_terms": 24}, {"sequence__bfile_last_index": 24}, {"sequence__data_terms": None},
    {"sequence__bfile_last_index": "x"}, {"sequence__data_terms": 2.0},
])
def test_a_mirror_that_ends_before_the_new_terms_or_says_nothing_blocks_nothing(folder, changes):
    assert card(folder, **changes)["blocked"] == []


def test_no_folder_blocks_and_still_names_the_review():
    c = submission.build(*rows(), None, today=TODAY)
    assert c["blocked"] == ["the artifact folder was not found",
                            "the program is not in the artifact folder, so there is nothing to read"]
    assert c["a_number"] == A and c["program"] is None and c["urls"]["entry"].endswith("/A385331")


def test_no_program_blocks_because_there_is_nothing_to_read(folder):
    (folder / "program.gp").unlink()
    assert card(folder)["blocked"] == ["program.gp is not in the artifact folder, so there is nothing to read"]
    (folder / "program.gp").mkdir()
    assert card(folder)["blocked"] == ["program.gp is not in the artifact folder, so there is nothing to read"]


def test_the_program_shown_is_the_one_the_run_names_whatever_else_is_in_the_folder(folder):
    (folder / "program.py").write_text("def a(n): return n\n")
    assert card(folder)["program"]["file"] == "program.gp"
    c = card(folder, attempt__strategy="python:model")
    assert c["blocked"] == [] and c["program"]["file"] == "program.py" and c["program"]["language"] == "python"
    (folder / "program.gp").unlink()
    assert card(folder)["blocked"] == ["program.gp is not in the artifact folder, so there is nothing to read"]


def test_a_folder_left_incomplete_blocks(folder):
    (folder / ".incomplete").touch()
    assert card(folder)["blocked"] == ["the artifact folder was left incomplete by an interrupted write"]


@pytest.mark.parametrize("bad", ["A38/../x", "A38533", "A38533100", "a385331", "A385331\n",
                                 "A٣٨٥٣٣١", "A３８５３３１",
                                 None, 385331, "A385331‮"])
def test_something_that_is_not_an_a_number_builds_no_url_and_looks_for_no_file(folder, bad):
    c = card(folder, review__a_number=bad, attempt__a_number=bad)
    assert c["urls"] is None and "is not an A-number" in c["blocked"][0]
    assert c["e_line"] is None and c["h_line"] is None and c["bfile"]["name"] == ""
    assert "‮" not in json.dumps(c, ensure_ascii=False)


def test_an_entry_missing_from_the_local_table_is_flagged_not_blocked(folder):
    review, attempt, _ = rows()
    c = submission.build(review, attempt, None, folder, today=TODAY)
    assert c["blocked"] == [] and kinds(c) == ["entry_unknown"] and c["name"] is None


def test_a_review_whose_run_is_gone_gets_a_card_that_says_so(folder):
    review, _, sequence = rows()
    c = submission.build(review, {}, sequence, folder, today=TODAY)
    assert "the run behind this review is recorded as `None`, not `extended`" in c["blocked"]
    assert c["program"] is None and c["data_line"] is None


# ---- flags: said first, and never a block -------------------------------------------------------------------

def test_the_runs_own_warnings_become_flags_and_block_nothing(folder):
    extra = {"weak_verification": True, "rewrites": ["print loop renumbered"],
             "below_published_bound": {"bound": 10 ** 6, "quote": "no more terms below 10^6", "indices": [25, 26]}}
    (folder / "program.py").write_text("def a(n): return n\n")
    c = card(folder, attempt__extra=json.dumps(extra), attempt__strategy="python:model")
    assert kinds(c) == ["below_bound", "weak_verification", "rewritten", "model_program"]
    assert c["blocked"] == [] and c["data_line"]["text"] == DATA
    by = {f["kind"]: f for f in c["flags"]}
    assert "a(25), a(26)" in by["below_bound"]["text"] and "(1000000)" in by["below_bound"]["text"]
    assert by["below_bound"]["quote"] == "no more terms below 10^6"
    assert "no more terms below" not in by["below_bound"]["text"]          # the entry's words stay in their own field
    assert "only 24 known terms" in by["weak_verification"]["text"]
    assert by["rewritten"]["text"].endswith("print loop renumbered")


def test_text_from_an_entry_cannot_reorder_or_hide_a_warning(folder):
    """A right-to-left override in an entry's comment came through intact and reordered the rest of the
    sentence it was put into."""
    extra = {"rewrites": ["renumbered‮ to hide​ this"],
             "below_published_bound": {"bound": "10^6‮", "quote": "\"><script>‮x</script>", "indices": [25]}}
    c = card(folder, attempt__extra=json.dumps(extra))
    whole = json.dumps(c["flags"], ensure_ascii=False)
    assert "‮" not in whole and "​" not in whole
    assert "\\\\u202e" in whole and "\\\\u200b" in whole               # shown, as written-out escapes
    assert c["flags"][0]["quote"] == "\"><script>\\u202ex</script>"    # left as text: the page shows text nodes


@pytest.mark.parametrize("stored", ["{not json", "[1, 2]", "3", json.dumps({"rewrites": 5}),
                                    json.dumps({"rewrites": "abc"}), json.dumps({"rewrites": [1, 2]}),
                                    json.dumps({"rewrites": True})])
def test_a_record_that_cannot_be_read_is_said_rather_than_read_as_clean(folder, stored):
    c = card(folder, attempt__extra=stored)
    assert kinds(c) == ["record_unreadable"] and c["blocked"] == []


@pytest.mark.parametrize("below", [True, {"indices": 7}, {"indices": "abc", "quote": "q"}, {"indices": [25]},
                                   {"indices": [25.5], "quote": "q"}, {"indices": [[25]], "quote": "q"}, "x", 5])
def test_a_below_bound_record_of_another_shape_is_still_flagged_and_never_crashes(folder, below):
    c = card(folder, attempt__extra=json.dumps({"below_published_bound": below}))
    assert kinds(c) == ["below_bound"] and "quote" not in c["flags"][0]
    assert c["flags"][0]["text"].endswith("see the artifact's README.")


def test_an_empty_record_is_a_clean_one(folder):
    assert card(folder, attempt__extra=None)["flags"] == [] and card(folder, attempt__extra="")["flags"] == []


def test_a_long_list_of_indices_or_rewrites_is_cut(folder):
    extra = {"rewrites": [f"r{i}" for i in range(30)],
             "below_published_bound": {"bound": "9", "quote": "q" * 1000, "indices": list(range(25, 60))}}
    c = card(folder, attempt__extra=json.dumps(extra))
    assert kinds(c) == ["below_bound"] + ["rewritten"] * 10
    assert c["flags"][0]["text"].count("a(") == 20 and "a(44) ..." in c["flags"][0]["text"]
    assert len(c["flags"][0]["quote"]) == 403 and c["flags"][0]["quote"].endswith("...")


def test_an_entry_that_lost_more_is_flagged(folder):
    assert kinds(card(folder, sequence__keywords="nonn,base")) == ["not_more"]
    assert kinds(card(folder, sequence__keywords="nonn,nomore")) == ["not_more"]
    assert kinds(card(folder, sequence__keywords=None)) == ["not_more"]


@pytest.mark.parametrize("changes", [{"attempt__known_source": "bfile"}, {"sequence__bfile_status": "present"},
                                     {"attempt__known_source": "bfile", "sequence__bfile_status": "present",
                                      "sequence__bfile_last_index": 24, "sequence__data_terms": 20}])
def test_an_entry_that_already_has_a_bfile_is_flagged(folder, changes):
    """Uploading replaces the entry's b-file, and its link line is edited, not duplicated."""
    c = card(folder, **changes)
    assert kinds(c) == ["entry_has_bfile"] and c["blocked"] == []
    assert "replaces it" in c["flags"][0]["text"] and "not joined by a second one" in c["flags"][0]["text"]


def test_a_term_longer_than_oeis_likes_is_flagged(folder):
    (folder / "b385331.txt").write_bytes(artifact_bytes({**VALUES, 42: "1" + "0" * 1000}))      # 1001 digits
    c = card(folder)
    assert kinds(c) == ["long_terms"] and "a(42)" in c["flags"][0]["text"] and c["blocked"] == []
    (folder / "b385331.txt").write_bytes(artifact_bytes({**VALUES, 42: "-" + "9" * 1000}))      # 1000 and a sign
    assert kinds(card(folder)) == []


def test_a_program_that_disclaims_itself_is_flagged(folder):
    """The class behind both false wins (reviews #2 and #3): the author's own comment says conjectured."""
    (folder / "program.gp").write_text("\\\\ conjectured to be exact for all n\na(n) = n;\n")
    c = card(folder)
    assert kinds(c) == ["conjectural"] and c["blocked"] == []
    assert "in program.gp say `conjectured`" in c["flags"][0]["text"]
    (folder / "program.gp").write_text("conjecture(n) = n; a(n) = conjecture(n);\n")       # live GP code, not prose
    assert kinds(card(folder)) == []


def test_a_python_program_is_searched_whole_for_the_word(folder):
    (folder / "program.py").write_text("# a heuristic search\ndef a(n): return n\n")
    c = card(folder, attempt__strategy="python:test")
    assert kinds(c) == ["conjectural"] and "`heuristic`" in c["flags"][0]["text"]
    (folder / "program.py").write_text("def a(n): return n\n")
    assert kinds(card(folder, attempt__strategy="python:test")) == []


def test_the_executed_file_is_checked_too_and_is_not_needed(folder):
    assert kinds(card(folder)) == []                                                         # no executed.gp: nothing said
    (folder / "executed.gp").write_text(PROGRAM + "\\\\ driver: unproven shortcut​\n", encoding="utf-8")
    c = card(folder)
    assert kinds(c) == ["conjectural", "odd_characters", "not_ascii"]
    assert all("the executed file" in f["text"].lower() for f in c["flags"]) and c["blocked"] == []
    assert c["program"]["text"] == PROGRAM                                                   # the page shows program.gp


@pytest.mark.parametrize("text, expected, named", [
    ("a(n) = n; \\\\ ‮evil‬\n", ["odd_characters", "not_ascii"], "U+202E RIGHT-TO-LEFT OVERRIDE"),
    ("a(n) = n;​\n", ["odd_characters", "not_ascii"], "U+200B ZERO WIDTH SPACE"),
    ("a(n) = n;\x07\n", ["odd_characters"], "U+0007 control character"),
    ("a(n) = n; \\\\ René\n", ["not_ascii"], None),
    ("a(n) =\tn;\r\n", [], None),
])
def test_characters_that_do_not_show_are_flagged(folder, text, expected, named):
    (folder / "program.gp").write_bytes(text.encode("utf-8"))
    c = card(folder)
    assert kinds(c) == expected and c["blocked"] == []
    if named:
        assert named in c["flags"][0]["text"]


def test_odd_characters_are_named_once_each_in_order_and_the_list_is_cut_at_five(folder):
    assert submission.odd_characters("a​b‮c​\x00") == [
        "U+200B ZERO WIDTH SPACE", "U+202E RIGHT-TO-LEFT OVERRIDE", "U+0000 control character"]
    (folder / "program.gp").write_bytes("a(n)=n;\x01\x02\x03\x04\x05\x06\n".encode())
    text = card(folder)["flags"][0]["text"]
    assert "U+0005 control character ..." in text and "U+0006" not in text
    (folder / "program.gp").write_bytes("a(n)=n;\x01\x02\x03\x04\x05\n".encode())
    assert "U+0005 control character." in card(folder)["flags"][0]["text"]


def test_visible_shows_what_text_holds():
    assert submission.visible("a‮b\x00c d") == "a\\u202eb\\u0000c\\u2028d"
    assert submission.visible("x" * 10, limit=4) == "xxxx..." and submission.visible("xxxx", limit=4) == "xxxx"
    assert submission.visible(None) == "None" and submission.visible(b"\x00") == "b'\\x00'"
    assert submission.visible("René 中") == "René 中"


# ---- rows of the wrong shape never crash the card ---------------------------------------------------------------

@pytest.mark.parametrize("changes", [
    {"sequence__name": b"\xff\xfe"}, {"sequence__name": 5}, {"review__note": b"x"}, {"attempt__detail": 3.5},
    {"attempt__program_origin": b"x"}, {"sequence__keywords": 5}, {"sequence__bfile_last_index": 1e999},
    {"attempt__known_terms": "24"}, {"attempt__new_terms": None}, {"attempt__extra": b"{}"},
    {"attempt__extra": 5}, {"review__id": None}, {"attempt__failure_mode": b"x"},
])
def test_a_hand_edited_row_gives_a_card_not_an_error(folder, changes):
    c = card(folder, **changes)
    json.dumps(c)                                            # and the card is still something JSON can carry
    for key in ("name", "note"):
        assert c[key] is None or isinstance(c[key], str)


# ---- the name ---------------------------------------------------------------------------------------------

@pytest.mark.parametrize("content, name", [
    ("Grant Example\n", "Grant Example"),
    ("﻿  J. R. O'Neil-Smith (Jr.), III  \r\nsecond line\n", "J. R. O'Neil-Smith (Jr.), III"),
    ("René Müller", "René Müller"),
    ("José García", "José García"),          # decomposed accents: composed, then accepted
    ("O’Brien", "O’Brien"),                              # the apostrophe a word processor types
    ("G" * 80, "G" * 80),
])
def test_a_name_is_read_from_the_first_line(tmp_path, content, name):
    path = tmp_path / "oeis_name.txt"
    path.write_text(content, encoding="utf-8")
    assert submission.read_name(path) == (name, None) and submission.oeis_name(path) == name


@pytest.mark.parametrize("content, problem", [
    ("", "is empty"), ("\n", "is empty"), ("   \n", "is empty"),
    ("_Grant_", "something other than a name"), ("Grant_Example", "something other than a name"),
    ("<b>Grant</b>", "something other than a name"), ("Grant]] [[x", "something other than a name"),
    ("Grant\tExample", "something other than a name"), ("-Grant", "something other than a name"),
    ("Grant‮", "something other than a name"), ("Grant＿X", "something other than a name"),
    ("G" * 81, "more than 80 characters"),
])
def test_a_file_that_holds_no_usable_name_says_why(tmp_path, content, problem):
    path = tmp_path / "oeis_name.txt"
    path.write_text(content, encoding="utf-8")
    name, said = submission.read_name(path)
    assert name is None and problem in said and said.startswith("oeis_name.txt ")
    assert submission.oeis_name(path) is None


def test_no_name_file_is_no_name_and_no_problem(tmp_path):
    assert submission.read_name(tmp_path / "absent.txt") == (None, None)
    (tmp_path / "dir.txt").mkdir()
    assert submission.read_name(tmp_path / "dir.txt") == (None, None)


def test_a_name_saved_as_utf16_is_read_and_other_bytes_are_said(tmp_path):
    path = tmp_path / "oeis_name.txt"
    path.write_bytes("Grant Example\r\n".encode("utf-16"))             # Notepad's "Unicode", a PowerShell redirect
    assert submission.read_name(path) == ("Grant Example", None)
    path.write_bytes(b"\x80\x81Grant")
    assert submission.read_name(path) == (None, "oeis_name.txt is not text in UTF-8")


def test_the_name_is_the_only_thing_of_the_users_in_a_copied_line(folder):
    c = card(folder, name="O’Brien (Jr.)")
    assert c["e_line"] == "a(25)-a(42) from _O’Brien (Jr.)_, Sep 08 2026"
    for line in (c["e_line"], c["h_line"], c["data_line"]["text"], *c["urls"].values()):
        assert "\n" not in line and "\r" not in line


# ---- invariant 1 -----------------------------------------------------------------------------------------------

def test_nothing_in_the_module_can_make_a_request():
    """Invariant 1: the card is for a person to paste from. No HTTP client, no socket, no `http_get`."""
    import ast
    import inspect
    tree = ast.parse(inspect.getsource(submission))
    imported = {a.name.split(".")[0] for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names}
    imported |= {(n.module or "").split(".")[0] for n in ast.walk(tree) if isinstance(n, ast.ImportFrom) if n.level == 0}
    assert imported == {"__future__", "hashlib", "json", "re", "unicodedata", "dataclasses", "datetime", "pathlib",
                        "typing"}
    relative = {a.name for n in ast.walk(tree) if isinstance(n, ast.ImportFrom) and n.level for a in n.names}
    assert relative == {"config", "pari"}       # pari: only for the words a program disclaims itself with
    assert not {"http_get", "urlopen", "socket", "requests", "httpx"} & {
        n.attr if isinstance(n, ast.Attribute) else n.id
        for n in ast.walk(tree) if isinstance(n, (ast.Attribute, ast.Name))}


def test_importing_the_module_loads_nothing_that_talks_to_a_network():
    """The check above reads this module's own imports; this one asks a fresh interpreter what importing
    it actually loaded, so that a later import inside `strategies.pari` is seen too."""
    code = ("import sys; import oeisbot.submission; "
            "bad = sorted(m for m in sys.modules if m.split('.')[0] in "
            "('socket', 'ssl', 'http', 'urllib3', 'requests', 'httpx', 'ftplib', 'smtplib') "
            "or m in ('urllib.request', 'oeisbot.ingest.bfile', 'oeisbot.ingest.oeisdata', 'oeisbot.attempt')); "
            "print(bad)")
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=60)
    assert out.returncode == 0 and out.stdout.strip() == "[]", out.stdout + out.stderr


# ---- the stored live check on the card (slice 2) ---------------------------------------------------------------

NOON = datetime(2026, 11, 26, 12, 0, tzinfo=timezone.utc)


def live_card(folder, state, last=None, checked="2026-11-26T03:00:00+00:00", now=NOON, **changes):
    review, attempt, sequence = rows(**changes)
    review.update(live_state=state, live_last_index=last, live_checked_at=checked)
    return submission.build(review, attempt, sequence, folder, today=TODAY, now=now)


def test_a_review_never_checked_has_no_live_answer_and_is_not_blocked_for_it(folder):
    c = card(folder)
    assert c["live"] is None and c["blocked"] == []
    assert live_card(folder, None)["live"] is None
    assert live_card(folder, "accepted")["live"] is None           # not one of the four: not an answer


def test_still_new_is_shown_and_blocks_nothing(folder):
    c = live_card(folder, "still_new")
    assert c["live"] == {"state": "still_new", "last_index": None, "checked_at": "2026-11-26T03:00:00+00:00",
                         "stale": False}
    assert c["blocked"] == [] and c["data_line"]["text"] == DATA


@pytest.mark.parametrize("state, last, said", [
    ("disagrees", None, "found a live term that differs from this result, or a changed offset: check again"),
    ("live", 42, "found every new term of this result already published"),
    ("partly_live", 30, "already published (up to a(30)): the lines here were written for all of them"),
    ("partly_live", None, "already published: the lines here were written for all of them"),
])
def test_what_oeis_was_seen_to_hold_blocks_the_lines(folder, state, last, said):
    c = live_card(folder, state, last)
    assert len(c["blocked"]) == 1 and said in c["blocked"][0] and c["live"]["state"] == state
    assert c["data_line"] is None and c["e_line"] is None and c["bfile"]["downloads"] is None
    review, attempt, sequence = rows()
    review.update(live_state=state, live_last_index=last, live_checked_at="2026-11-26T03:00:00+00:00")
    with pytest.raises(submission.NotSubmittable):
        submission.download(review, attempt, sequence, folder, "crlf")


@pytest.mark.parametrize("checked, now, stale", [
    ("2026-11-25T12:00:00+00:00", NOON, False),              # exactly a day: not yet stale
    ("2026-11-25T11:59:59+00:00", NOON, True),
    ("2026-11-25T11:59:59", NOON, True),                     # a time with no zone is read as UTC
    ("2026-11-26T03:00:00+00:00", None, None),               # no clock given: not judged
    ("yesterday", NOON, None), (None, NOON, None), (5, NOON, None),
])
def test_an_answer_more_than_a_day_old_is_marked_and_holds_the_card_back(folder, checked, now, stale):
    """`still_new` is a promise only while it is fresh. Stale, or with a time that cannot be read, the
    card is blocked until someone checks again; with no clock given (a caller that is not the page)
    nothing is judged."""
    c = live_card(folder, "still_new", checked=checked, now=now)
    assert c["live"]["stale"] is stale and c["live_available"] is True
    assert c["live"]["checked_at"] == (checked if isinstance(checked, str) else None)
    fresh = stale is False
    assert c["live_fresh"] is fresh
    if fresh or now is None:
        assert c["blocked"] == []
    else:
        assert c["blocked"] == ["this result has not been checked against oeis.org within the last day: check "
                                "now, so that what is submitted is known to be unpublished"]
        assert c["data_line"] is None and c["bfile"]["downloads"] is None


def test_a_check_dated_in_the_future_is_not_a_fresh_one(folder):
    assert live_card(folder, "still_new", checked="2026-11-26T12:04:00+00:00")["live_fresh"] is True
    c = live_card(folder, "still_new", checked="2026-11-26T12:06:00+00:00")
    assert c["live"]["stale"] is True and c["live_fresh"] is False and len(c["blocked"]) == 1
    assert live_card(folder, "still_new", checked="2027-01-01T00:00:00+00:00")["live_fresh"] is False


def test_a_review_never_checked_is_held_back_where_a_check_can_be_stored(folder):
    """A database that has the live columns and no answer in them: the page may not call the result
    unpublished, and the download is refused with the same reason. A database from before the migration
    cannot hold an answer, says so (`live_available`), and is left to the mirror's own block."""
    review, attempt, sequence = rows()
    review.update(live_state=None, live_last_index=None, live_checked_at=None)
    c = submission.build(review, attempt, sequence, folder, today=TODAY, now=NOON)
    assert (c["live"], c["live_available"], c["live_fresh"]) == (None, True, False)
    assert c["blocked"] == ["this result has not been checked against oeis.org yet: check now, so that what is "
                            "submitted is known to be unpublished"]
    with pytest.raises(submission.NotSubmittable, match="has not been checked against oeis.org yet"):
        submission.download(review, attempt, sequence, folder, "crlf", now=NOON)
    old = submission.build(*rows(), folder, today=TODAY, now=NOON)                # no live columns at all
    assert (old["live"], old["live_available"], old["live_fresh"], old["blocked"]) == (None, False, False, [])
    closed = dict(review, status="rejected")                                     # not open: one reason is enough
    assert submission.build(closed, attempt, sequence, folder, today=TODAY, now=NOON)["blocked"] == [
        "this review is `rejected`, not waiting to be submitted"]


def test_a_fresh_still_new_is_the_one_answer_that_lets_the_card_through(folder):
    review, attempt, sequence = rows()
    review.update(live_state="still_new", live_last_index=None, live_checked_at="2026-11-26T03:00:00+00:00")
    c = submission.build(review, attempt, sequence, folder, today=TODAY, now=NOON)
    assert c["blocked"] == [] and c["live_fresh"] is True
    assert submission.download(review, attempt, sequence, folder, "crlf", now=NOON) == artifact_bytes() + b"\r\n"
    for state, last in (("live", 42), ("partly_live", 30), ("disagrees", None)):
        review.update(live_state=state, live_last_index=last)
        assert submission.build(review, attempt, sequence, folder, today=TODAY, now=NOON)["live_fresh"] is False


def test_a_live_index_of_the_wrong_shape_is_dropped_not_shown(folder):
    assert live_card(folder, "partly_live", last="30")["live"]["last_index"] is None


def test_the_cards_live_states_are_the_tables():
    from oeisbot import db
    assert submission.LIVE_STATES == db.LIVE_STATES


# ---- item 59: real arithmetic, and a run that ended on an error --------------------------------------------

def test_a_program_that_rounds_a_real_blocks_the_card(folder):
    """A block, not a flag: review #7's program rounded a real at gp's default precision, reproduced every
    known term and put a wrong a(37) into the card's DATA line and both downloads."""
    (folder / "program.gp").write_text("a(n) = round(Pi*n^2);\n")
    c = card(folder)
    assert len(c["blocked"]) == 1
    assert c["blocked"][0].startswith("program.gp makes integers in a program that computes with real numbers "
                                      "(it uses `round`, and computes with `Pi`): ")
    assert "before anything is submitted" in c["blocked"][0]
    assert c["data_line"] is None and c["e_line"] is None and c["bfile"]["downloads"] is None
    assert kinds(c) == []                                    # the block says it; no second notice


def test_the_executed_file_alone_can_block_for_rounding(folder):
    (folder / "executed.gp").write_text(PROGRAM + "\nfor(n=1, +oo, oeisbot_emit(floor(n*1.5)));\n")
    c = card(folder)
    assert len(c["blocked"]) == 1
    assert c["blocked"][0].startswith("the executed file makes integers in a program that computes with real "
                                      "numbers (it uses `floor`, and computes with a decimal literal): ")


def test_real_arithmetic_with_nothing_rounded_is_flagged_and_blocks_nothing(folder):
    (folder / "program.gp").write_text("a(n) = if(sqrt(n) > 2.5, 1, 0);\n")
    c = card(folder)
    assert kinds(c) == ["real_arithmetic"] and c["blocked"] == [] and c["data_line"] is not None
    assert "(a decimal literal, `sqrt`)" in c["flags"][0]["text"]


def test_only_a_gp_program_is_read_for_real_arithmetic(folder):
    """`pari.real_arithmetic` reads GP. A Python program is the model's, and carries its own flag."""
    (folder / "program.py").write_text("import math\ndef a(n): return round(math.pi * n + 0.5)\n")
    c = card(folder, attempt__strategy="python:test")
    assert c["blocked"] == [] and kinds(c) == []


def test_review_ones_own_program_is_exact(folder):
    from oeisbot.strategies import pari
    assert pari.real_arithmetic(PROGRAM) == [] and card(folder)["blocked"] == []


def test_a_run_that_ended_on_an_error_is_flagged(folder):
    c = card(folder, attempt__failure_mode="ended_in_error",
             attempt__detail="program stopped on an error after verification: *** binomial: the PARI stack overflows !")
    assert kinds(c) == ["ended_in_error"] and c["blocked"] == []
    assert c["stopped"] == {"mode": "ended_in_error",
                            "detail": "program stopped on an error after verification: "
                                      "*** binomial: the PARI stack overflows !"}
    assert "PARI stack" not in c["flags"][0]["text"]         # the program's words stay in `stopped`
    assert kinds(card(folder, attempt__failure_mode="finished")) == []


def test_a_run_we_stopped_after_the_program_had_failed_is_flagged_too(folder):
    """The stop keeps its own name there; `verify` appends fixed words to the detail, and the card reads
    them. The two modules spell the words separately (this one imports nothing that runs a program)."""
    from oeisbot import verify
    assert submission.ALREADY_FAILED_NOTE == verify.ALREADY_FAILED_NOTE
    c = card(folder, attempt__failure_mode="max_new_terms",
             attempt__detail="reached 200 new terms" + verify.ALREADY_FAILED_NOTE)
    assert kinds(c) == ["ended_in_error"] and c["blocked"] == []
    assert kinds(card(folder, attempt__failure_mode="max_new_terms", attempt__detail="reached 200 new terms")) == []
    assert kinds(card(folder, attempt__detail=None)) == []
