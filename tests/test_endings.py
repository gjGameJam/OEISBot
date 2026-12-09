"""How a run's ending is named (item 59), driven in memory through `Harness._result`. No sandbox.

These were first written into tests/test_verify.py, whose module mark skips every test when the sandbox
runtime is not set up; the mutation check runs on a copy that has none, and 25 mutants of the code
these tests are for survived it for that reason alone.
"""
from __future__ import annotations

import textwrap

import pytest

from oeisbot import verify
from oeisbot.config import Budgets
from oeisbot.sandbox import RunResult, Status
from oeisbot.terms import KnownTerms, Program
from oeisbot.verify import Harness, Stop

FAST = Budgets(verify_wall_s=20, extend_wall_s=5, max_new_terms=5)


def fib(n):
    a, b = 0, 1
    for _ in range(n):
        a, b = b, a + b
    return a


FIB_KNOWN = KnownTerms("A000045", 0, {n: fib(n) for n in range(0, 31)}, "bfile")
FIB_OK = Program("python", textwrap.dedent("""
    def terms(work):
        a, b, n = 0, 1, 0
        while True:
            yield n, a
            work(1)
            a, b, n = b, a + b, n + 1
"""), origin="test", strategy="python:test")


def ended(stderr: str, *, status: Status = Status.EXITED, exit_code: int | None = 0) -> RunResult:
    """A finished sandbox run, for driving Harness._result in memory."""
    return RunResult(status, exit_code=exit_code, wall_s=1.0, cpu_s=1.0, peak_mem_bytes=0, mem_cap_bytes=0,
                     stderr_tail=stderr)


# ---- item 59: a run that ends on an error after verification is not `finished` ---------------------------

# what attempt #741 (A331877) and attempt #886 (A379152) left on stderr, both with exit code 0
GP_PRECISION = ("  ***   at top-level: for(n=1,+oo,oeisbot_emit(round(C*intnum(x=2,10\n"
                "  ***                                          ^---------------------\n"
                "  *** round: precision too low in roundr (precision loss in truncation).\n"
                "... skipping file 'program.gp'\n")
GP_STACK = ("  ***   at top-level: ...bot_n=0,+oo,my(oeisbot_v=a(oeisbot_n));if(type\n"
            "  ***                                             ^---------------------\n"
            "  *** binomial: the PARI stack overflows !\n"
            "  current stack size: 5153960768 (4915.200 Mbytes)\n"
            "  [hint] you can increase 'parisizemax' using default()\n"
            "\n"
            "... skipping file 'program.gp'\n")
GP_FIB = Program("gp", "a(n) = fibonacci(n)", origin="test", strategy="pari:a(n)")


def past_verification(program: Program = GP_FIB, new: int = 2) -> Harness:
    """A harness that has taken every known term and `new` more, in memory."""
    h = Harness(program, FIB_KNOWN, FAST)
    for n in range(31 + new):
        assert h.on_line(f"@T {n} {fib(n)} {n * 1000} {n} 8000000", n * 0.01) is None
    assert h.verified_at is not None and h.stop is None
    return h


@pytest.mark.parametrize("stderr, said", [(GP_STACK, "binomial: the PARI stack overflows !"),
                                          ("  *** a: user error: too slow\n... skipping file 'program.gp'\n",
                                           "user error: too slow")])
def test_a_gp_run_that_errors_after_verification_ended_in_error_not_finished(stderr, said):
    """gp exits 0 after an error, and until item 59 that was recorded as `finished: program ended after
    verification`, which read as a clean end. The terms before the error keep their standing (the
    outcome is still `extended`); what the row says about the ending is now true."""
    r = past_verification()._result(ended(stderr), None)
    assert r.stop is Stop.ENDED_IN_ERROR and r.run.exit_code == 0
    assert r.outcome == "extended" and r.verified and len(r.new_terms) == 2
    assert r.detail.startswith("program stopped on an error after verification: ") and said in r.detail


@pytest.mark.parametrize("stderr", [
    "",
    "  *** Warning: increasing stack size to 16000000.\n",
    "  *** binomial: Warning: increasing stack size to 32000000.\n",
    "  ***   user warning: about to print a lot\n",
    "  ***                 ^--------------\n",          # a rule alone says nothing
    "the program wrote this itself\n",
])
def test_a_gp_run_that_ends_cleanly_is_still_finished(stderr):
    r = past_verification()._result(ended(stderr), None)
    assert r.stop is Stop.FINISHED and r.detail == "program ended after verification"


def test_either_sign_of_a_gp_error_is_enough():
    """The stderr tail is bounded, so the line that abandons the file or the starred lines may be gone."""
    assert verify.gp_error(ended("... skipping file 'program.gp'\n"))
    assert verify.gp_error(ended("  *** round: precision too low in roundr (precision loss in truncation).\n"))
    assert not verify.gp_error(ended("  *** Warning: increasing stack size to 16000000.\n"))
    assert not verify.gp_error(ended(""))


def test_a_python_run_that_fails_after_verification_ended_in_error_too():
    r = past_verification(FIB_OK)._result(ended("Traceback (most recent call last):\nBoom: late\n", exit_code=1), None)
    assert r.stop is Stop.ENDED_IN_ERROR and r.outcome == "extended"
    assert r.detail == ("program stopped on an error after verification: "
                        "Traceback (most recent call last): | Boom: late")
    silent = past_verification(FIB_OK)._result(ended("", exit_code=3), None)
    assert silent.detail == "program stopped on an error after verification: exit code 3"
    told = past_verification(FIB_OK)
    told.child_error = "MemoryError: late"
    assert told._result(ended(""), None).detail.endswith("after verification: MemoryError: late")
    # gp's stderr shapes mean nothing in a Python program's output: only gp is read that way
    assert past_verification(FIB_OK)._result(ended(GP_PRECISION), None).stop is Stop.FINISHED


def test_an_error_before_verification_and_a_stop_of_our_own_are_as_they_were():
    """Only the ending the program chose after verification changed. Before it, gp's error is still
    `incomplete` with the tail; and a stop the harness decided keeps its name whatever stderr holds."""
    early = Harness(GP_FIB, FIB_KNOWN, FAST)._result(ended(GP_PRECISION), None)
    assert early.stop is Stop.INCOMPLETE and "precision too low" in early.detail
    ours = past_verification(new=4)
    ours.on_line(f"@T 35 {fib(35)} 35000 35 8000000", 0.35)       # the fifth new term: FAST allows five
    assert ours.stop is Stop.MAX_NEW_TERMS
    assert ours._result(ended(GP_STACK, status=Status.STOPPED), None).stop is Stop.MAX_NEW_TERMS


def test_ended_in_error_is_no_deterministic_failure():
    """Like `finished` it is no deterministic failure: the terms before the error were verified. (Since
    2026-12-08 `db.is_dead_end` has a clause of its own for a verified one with nothing new, at budgets
    no larger than the run's: tests/test_followup.py.)"""
    from oeisbot import db
    assert Stop.ENDED_IN_ERROR.value == "ended_in_error"
    assert Stop.ENDED_IN_ERROR.value not in db.DETERMINISTIC_FAILURES
    assert Stop.ENDED_IN_ERROR not in verify._TAIL_STOPS        # its detail already carries the tail


# ---- item 59, after its first review ---------------------------------------------------------------------

def test_a_precision_error_voids_every_new_term_whatever_stopped_the_run():
    """gp refusing to round is the one error that says the terms before it are suspect: attempt #741 had
    emitted a wrong a(37) three terms before gp gave up at a(40). None of the run's new terms is kept, so
    it is `verified`, not `extended`, and no review opens. A stack overflow says no such thing."""
    r = past_verification()._result(ended(GP_PRECISION), None)
    assert r.stop is Stop.ENDED_IN_ERROR and r.outcome == "verified" and r.verified and r.new_terms == []
    assert [rec.kind for rec in r.records] == ["known"] * 31 + ["void", "void"]
    assert r.detail == ("program stopped on an error after verification: "
                        "*** round: precision too low in roundr (precision loss in truncation).; "
                        + verify.PRECISION_VOID_NOTE)
    stack = past_verification()._result(ended(GP_STACK), None)
    assert stack.outcome == "extended" and len(stack.new_terms) == 2

    # a stop of ours that came first does not save the terms: the readers drain after a halt, so the
    # program can have died before the harness reached the line that halted it
    ours = past_verification(new=4)
    ours.on_line(f"@T 35 {fib(35)} 35000 35 8000000", 0.35)
    assert ours.stop is Stop.MAX_NEW_TERMS
    r = ours._result(ended(GP_PRECISION, status=Status.STOPPED, exit_code=1), None)
    assert r.stop is Stop.ENDED_IN_ERROR and r.outcome == "verified" and r.new_terms == []
    capped = past_verification()._result(ended(GP_PRECISION, status=Status.TIMEOUT, exit_code=None), None)
    assert capped.stop is Stop.ENDED_IN_ERROR and capped.new_terms == []
    # a Python program writing gp's words on stderr is not gp
    assert len(past_verification(FIB_OK)._result(ended(GP_PRECISION), None).new_terms) == 2


@pytest.mark.parametrize("line", ["  *** truncate: precision too low in truncr (precision loss in truncation).",
                                  "  *** floor: precision too low in floorr (precision loss in truncation).",
                                  "  ***   precision too low in roundr (precision loss in truncation)."])
def test_each_shape_of_the_precision_error_is_read(line):
    assert verify.gp_lost_precision(ended(line + "\n... skipping file 'program.gp'\n"))


@pytest.mark.parametrize("stderr", [
    GP_STACK,
    "  *** Warning: precision too low in a place gp only warns about\n",
    "*** precision too low in something a program printed at the margin\n",
    "  *** Warning: increasing prec in intnum\n",
    "",
])
def test_what_is_not_a_precision_error(stderr):
    assert not verify.gp_lost_precision(ended(stderr))


def test_the_detail_names_the_error_and_not_only_what_followed_it():
    """A stack overflow is followed by two more lines and the one that abandons the file, so the last
    three lines of stderr do not say what happened; the detail starts at the line that does."""
    r = past_verification()._result(ended(GP_STACK), None)
    assert r.detail == ("program stopped on an error after verification: "
                        "*** binomial: the PARI stack overflows ! | "
                        "current stack size: 5153960768 (4915.200 Mbytes) | "
                        "[hint] you can increase 'parisizemax' using default()")
    # an abandoned file with no error line left in the tail: the tail is all there is
    bare = past_verification()._result(ended("... skipping file 'program.gp'\n"), None)
    assert bare.detail == "program stopped on an error after verification: ... skipping file 'program.gp'"


def test_a_stop_of_our_own_says_when_the_program_had_already_failed():
    """The stop keeps its name (it decides what the row means to `db.is_dead_end`); the detail gains fixed
    words, never the program's, because a detail of these stops can reach a model prompt."""
    ours = past_verification(new=4)
    ours.on_line(f"@T 35 {fib(35)} 35000 35 8000000", 0.35)
    r = ours._result(ended(GP_STACK, status=Status.STOPPED, exit_code=1), None)
    assert r.stop is Stop.MAX_NEW_TERMS and r.outcome == "extended"
    assert r.detail == "reached 5 new terms" + verify.ALREADY_FAILED_NOTE
    assert "stack" not in r.detail
    clean = past_verification(new=4)
    clean.on_line(f"@T 35 {fib(35)} 35000 35 8000000", 0.35)
    assert clean._result(ended("", status=Status.STOPPED, exit_code=1), None).detail == "reached 5 new terms"
    # an error ending already says so, and a Python run is not read for gp's signs
    assert verify.ALREADY_FAILED_NOTE not in past_verification()._result(ended(GP_STACK), None).detail
    py_run = past_verification(FIB_OK, new=4)
    py_run.on_line(f"@T 35 {fib(35)} 35000 35 8000000", 0.35)
    assert py_run._result(ended(GP_STACK, status=Status.STOPPED, exit_code=1), None).detail == "reached 5 new terms"


@pytest.mark.parametrize("stderr", [
    "  *** matrix: collecting garbage in matrix.\n",         # debugmem raised by the program
    "*** Changing sub factor base\n",                        # debug output starts at the margin
    "*** p = 7\n",
])
def test_gps_debug_output_is_not_an_error(stderr):
    assert not verify.gp_error(ended(stderr))
    assert past_verification()._result(ended(stderr), None).stop is Stop.FINISHED


def test_which_reason_an_error_ending_gives_and_in_which_order():
    """What the runner reported, then what the sandbox said when it stopped the program itself, then gp's
    error, then the stderr tail, then the bare exit code."""
    both = past_verification(FIB_OK)
    both.child_error = "RuntimeError: out of ideas"
    r = both._result(ended("Traceback (most recent call last):\nRuntimeError: out of ideas\n", exit_code=3), None)
    assert r.detail == "program stopped on an error after verification: RuntimeError: out of ideas"
    killed = ended("", status=Status.STOPPED, exit_code=1)
    killed.stop_reason = "tried to start a child process"
    r = past_verification(FIB_OK)._result(killed, None)
    assert r.stop is Stop.ENDED_IN_ERROR and r.detail.endswith("after verification: tried to start a child process")
    # gp with a non-zero exit and nothing on stderr; and an exit code the system could not give
    assert past_verification()._result(ended("", exit_code=5), None).detail.endswith("verification: exit code 5")
    assert past_verification()._result(ended("", exit_code=None), None).stop is Stop.FINISHED


def test_a_sandbox_stop_after_verification_keeps_its_name_over_an_error_on_stderr():
    r = past_verification()._result(ended(GP_STACK, status=Status.MEMORY_CAP, exit_code=None), None)
    assert r.stop is Stop.MEMORY_CAP and r.detail.endswith(verify.ALREADY_FAILED_NOTE)


def test_a_verified_run_that_ended_in_error_is_a_dead_end_only_under_its_own_budgets(tmp_path):
    """The user's answer of 2026-12-08 to the question this test used to record as open: a verified run
    that ended on an error with nothing new retires its program at budgets no larger than its own, and
    `finished` still retires nothing."""
    from oeisbot import db
    conn = db.connect(tmp_path / "t.sqlite3")
    conn.execute("INSERT INTO sequences(a_number, name, offset, keywords, data_terms, program_langs, more_credits,"
                 " synced_at) VALUES ('A999999', 'x', 0, 'more', 31, 'pari', 0, '2026-12-01T00:00:00+00:00')")
    for mode, sha in (("ended_in_error", "sha"), ("finished", "other")):
        conn.execute("""INSERT INTO attempts(a_number, strategy, program_sha, started_at, verified, known_terms,
                                             new_terms, runtime_s, cpu_s, outcome, failure_mode, detail, extra)
                        VALUES ('A999999', 'pari:a(n)', ?, '2026-12-01T00:00:00+00:00', 1, 31, 0, 5.0, 5.0,
                                'verified', ?, 'd', '{"extend_wall_s": 99999, "mem_cap_bytes": 99999999999}')""",
                     (sha, mode))
    assert db.is_dead_end(conn, "A999999", "sha", 31, FAST)["failure_mode"] == "ended_in_error"
    assert db.is_dead_end(conn, "A999999", "other", 31, FAST) is None
    from dataclasses import replace
    assert db.is_dead_end(conn, "A999999", "sha", 31, replace(FAST, extend_wall_s=100000)) is None
    conn.close()
