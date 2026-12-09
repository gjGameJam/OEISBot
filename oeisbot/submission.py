"""What the dashboard's "To submit" card holds for one review (item 58, Part B).

Everything here is assembled on request from the `reviews` / `attempts` / `sequences` rows and the
review's artifact folder. Nothing is written anywhere, and nothing is sent anywhere: the card gives a
person the lines to paste into oeis.org's own forms, and that person submits. Invariant 1 ("nothing
submits") is why there is no function in this module that makes a request.

`build` returns three kinds of statement about a result, and the page treats them differently:

* `flags`: what should make a person hesitate (a weak verification, a rewritten program, a term below a
  published bound, an AI-generated program, a program whose own comments call it conjectural, an entry
  that already has a b-file). Shown first, before anything that can be copied. A flag never disables
  anything: deciding is the person's job.
* `blocked`: what makes the card's own text unsafe to paste, because the folder and the database rows
  disagree, the b-file is not a b-file, or the local mirror already holds terms where the new ones
  start. While there is one, the copy buttons, the downloads and Submit stay disabled whatever is
  ticked. Nothing here is a judgment about the mathematics.
* the lines themselves (DATA, extensions, the link to the b-file) and the b-file's bytes.

Three rules the code keeps, each from a review finding of 2026-11-25:

* **The folder is read once.** `assemble` parses the b-file and returns the card together with the
  terms it checked; the download is made from those terms and from nothing else, and the card carries
  the SHA-256 of each download so the page can ask for exactly what it described.
* **A term is never turned into a number.** Its text is checked to be one canonical decimal integer and
  then carried as text: the cost of `int()` and `str()` grows with the square of the digits, the server
  has one thread for all of it, and a browser's numbers stop at 2**53 anyway. Files and fields have
  size caps for the same reason.
* **Text that came from an entry, a model or a hand-edited row is made visible before it is put into a
  sentence** (`visible`): control and format characters are written as `\\uXXXX`, so a right-to-left
  override in an entry's comment cannot reorder a warning.
"""
from __future__ import annotations

import hashlib
import json
import re
import unicodedata
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Mapping

from . import config
from .strategies import pari

DATA_GUIDE_CHARS = 260          # the OEIS style sheet: about three screen lines, "maybe 260 characters"
DATA_LIMIT_CHARS = 500          # ... and to stay under this (as read for data/review1/SUBMISSION.md, 2026-09-28)
MAX_TERM_DIGITS = 1000          # https://oeis.org/SubmitB.html: terms of more than about 1000 digits are discouraged
MAX_VALUE_DIGITS = 10_000       # past this the b-file is not offered here at all
MAX_INDEX_DIGITS = 12
MAX_BFILE_BYTES = 4 * 1024 * 1024
MAX_PROGRAM_BYTES = 256 * 1024
MAX_NEW_TERMS_SHOWN = 500       # the card lists this many; `Budgets.max_new_terms` is 200
PLACEHOLDER_NAME = "Your Name"
NAME_FILE = "oeis_name.txt"     # under config.DATA: one line, the user's name as OEIS shows it
MAX_NAME_CHARS = 80
EOL = {"crlf": b"\r\n", "lf": b"\n"}
OPEN_FOR_SUBMISSION = ("new", "reviewing")
LIVE_STATES = ("still_new", "partly_live", "live", "disagrees")     # db.LIVE_STATES; not imported
LIVE_CHECK_STALE = timedelta(days=1)
LIVE_CHECK_CLOCK_SLACK = timedelta(minutes=5)
MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")
PROGRAM_OF = {"pari": ("program.gp", "executed.gp", "gp"), "python": ("program.py", "executed.py", "python")}
INCOMPLETE = ".incomplete"      # artifact.INCOMPLETE; not imported, to keep this module's imports few

_A_NUMBER = re.compile(r"A[0-9]{6,7}")       # ASCII digits: it goes into URLs and a file name
# one canonical decimal integer: no leading zero, no `-0`
_INDEX = rf"(?:0|-?[1-9][0-9]{{0,{MAX_INDEX_DIGITS - 1}}})"
_BFILE_LINE = re.compile(rf"({_INDEX}) (0|-?[1-9][0-9]*)")
_LOOSE_LINE = re.compile(r"-?[0-9]+ -?[0-9]+")
# A name goes between underscores in a line OEIS reads as markup, and into nothing else. Letters, digits,
# spaces and the punctuation real names carry; never an underscore, an angle bracket or a line break.
_NAME = re.compile(r"[^\W_](?:[^\W_]|[ .,'’\-()])*")


class NotSubmittable(ValueError):
    """The b-file was asked for while something blocks the card. The message is the first reason."""


def visible(value: object, limit: int = 200) -> str:
    """`value` as text that shows everything it holds: control and format characters (the bidirectional
    overrides, zero-width marks) become `\\uXXXX`, and it is cut at `limit` characters."""
    text = value if isinstance(value, str) else repr(value)
    out = "".join(f"\\u{ord(ch):04x}" if unicodedata.category(ch) in ("Cc", "Cf", "Zl", "Zp") else ch
                  for ch in text[:limit])
    return out + ("..." if len(text) > limit else "")


def read_name(path: Path | None = None) -> tuple[str | None, str | None]:
    """(name, problem). The name for the signature lines is the first line of `data/oeis_name.txt`. When
    the file is absent both are None; when it is there and holds nothing usable, the problem says so,
    because a card that silently went back to the placeholder would look as if the file had not been
    read. Read on every request: the user sets the name by editing one file."""
    path = path or config.DATA / NAME_FILE
    try:
        raw = path.read_bytes()[:4096]
    except OSError:
        return None, None
    encoding = "utf-16" if raw[:2] in (b"\xff\xfe", b"\xfe\xff") else "utf-8-sig"
    try:
        lines = raw.decode(encoding).splitlines()
    except UnicodeDecodeError:
        return None, f"{NAME_FILE} is not text in UTF-8"
    name = unicodedata.normalize("NFC", lines[0].strip()) if lines else ""
    if not name:
        return None, f"{NAME_FILE} is empty"
    if len(name) > MAX_NAME_CHARS:
        return None, f"{NAME_FILE} holds more than {MAX_NAME_CHARS} characters on its first line"
    if not _NAME.fullmatch(name):
        return None, (f"{NAME_FILE} holds something other than a name: letters, digits, spaces and . , ' - ( ) "
                      "only, starting with a letter or digit")
    return name, None


def oeis_name(path: Path | None = None) -> str | None:
    return read_name(path)[0]


def oeis_date(day: date) -> str:
    """`Sep 28 2026`: the form OEIS signatures carry, the day always two digits, the month in English
    whatever the machine's locale is (`strftime('%b')` would follow the locale)."""
    return f"{MONTHS[day.month - 1]} {day.day:02d} {day.year}"


@dataclass
class ArtifactBFile:
    """The b-file in an artifact folder, read strictly: it is our own output, so anything but canonical
    `n value` lines, in order, is a problem and not something to be tolerant about. `terms` maps an index
    to the term's text, exactly as the file has it."""
    name: str
    terms: dict[int, str] = field(default_factory=dict)
    problems: list[str] = field(default_factory=list)
    eol: str | None = None          # 'crlf' | 'lf' | 'mixed' | None (no line ending seen)
    ends_with_blank_line: bool = False
    size: int = 0


def read_bfile(folder: Path | None, a_number: str) -> ArtifactBFile:
    name = f"b{a_number[1:]}.txt"
    b = ArtifactBFile(name)
    if folder is None:
        b.problems.append("the artifact folder was not found")
        return b
    path = folder / name
    try:
        if not path.is_file():
            b.problems.append(f"{name} is not in the artifact folder")
            return b
        b.size = path.stat().st_size
        if b.size > MAX_BFILE_BYTES:
            b.problems.append(f"{name} is {b.size:,} bytes, more than the {MAX_BFILE_BYTES:,} this page reads")
            return b
        raw = path.read_bytes()
    except OSError:
        b.problems.append(f"{name} could not be read")
        return b
    b.size = len(raw)
    try:
        text = raw.decode("ascii")
    except UnicodeDecodeError:
        b.problems.append(f"{name} is not plain ASCII")
        return b
    crlf = text.count("\r\n")
    lone = text.count("\n") - crlf
    if text.count("\r") != crlf:
        b.problems.append(f"{name} has a carriage return that is not part of a line ending")
    b.eol = "mixed" if crlf and lone else "crlf" if crlf else "lf" if lone else None
    if b.eol == "mixed":
        b.problems.append(f"{name} mixes CRLF and LF line endings")
    lines = text.replace("\r\n", "\n").split("\n")
    # "a\n" splits to ["a", ""]; a blank line after the last data line gives ["a", "", ""]
    b.ends_with_blank_line = len(lines) >= 3 and lines[-1] == "" and lines[-2] == ""
    while lines and lines[-1] == "":
        lines.pop()
    for i, line in enumerate(lines, 1):
        if len(b.problems) >= 5:
            b.problems.append(f"{name} has more problems than are listed here")
            break
        m = _BFILE_LINE.fullmatch(line)
        if not m:
            b.problems.append(f"{name} line {i} " + ("writes a number in a form that is not canonical"
                                                     if _LOOSE_LINE.fullmatch(line) else "is not `n value`"))
            continue
        n, value = int(m.group(1)), m.group(2)
        if len(value.lstrip("-")) > MAX_VALUE_DIGITS:
            b.problems.append(f"{name} line {i} holds a term of more than {MAX_VALUE_DIGITS:,} digits")
            continue
        if n in b.terms:
            b.problems.append(f"{name} gives a({n}) twice")
            continue
        b.terms[n] = value
    if not b.terms and not b.problems:
        b.problems.append(f"{name} holds no terms")
    if b.terms:
        first, last = min(b.terms), max(b.terms)
        if len(b.terms) != last - first + 1:
            b.problems.append(f"{name} skips an index between a({first}) and a({last})")
        elif list(b.terms) != list(range(first, last + 1)):
            b.problems.append(f"{name} is not in index order")
    return b


def bfile_bytes(terms: Mapping[int, object], eol: str) -> bytes:
    """A b-file as OEIS asks for it (https://oeis.org/SubmitB.html): `n a(n)` lines from the first index,
    then one blank line, which that page requires in capitals because the last data line may otherwise
    be ignored. `eol` is 'crlf' or 'lf'. Bytes, so that no layer between here and the download gets to
    translate a line ending."""
    nl = EOL[eol]
    return b"".join(f"{n} {terms[n]}".encode("ascii") + nl for n in sorted(terms)) + nl


def _longest_run(texts: list[str], limit: int) -> tuple[int, int]:
    """(how many terms from the first, their length joined with ", ") without passing `limit`."""
    kept, length = 0, 0
    for t in texts:
        longer = length + len(t) + (2 if kept else 0)
        if longer > limit:
            break
        kept, length = kept + 1, longer
    return kept, length


def data_line(terms: Mapping[int, object], known_count: int) -> dict:
    """The suggested DATA field: terms from the first index, joined with ", " as the edit form shows them.

    `state` says which of four things `text` is, because the style sheet's 260 characters are a guide and
    not a rule, and an entry whose terms are large is published with a longer DATA than that:

    * `fits`: every term, known and new, inside the guide.
    * `cut`: the longest run from the first term that stays inside the guide, and it reaches at least
      one new term.
    * `over_guide`: no new term fits inside the guide (the published terms alone come to it, or the
      first new term crosses it), so the run is taken up to the style sheet's upper limit instead. The
      page says so and the person decides how much of it DATA should gain.
    * `none`: not one new term fits under the limit either. `text` is None: DATA is not to be changed,
      and the new terms go in the b-file only.

    DATA is never suggested shorter than what is published: every state but `none` holds all the known
    terms, and `none` offers nothing to paste."""
    texts = [str(terms[n]) for n in sorted(terms)]
    known_count = max(0, min(known_count, len(texts)))
    published = len(", ".join(texts[:known_count]))
    kept, length = _longest_run(texts, DATA_GUIDE_CHARS)
    if kept == len(texts):
        state = "fits"
    elif kept > known_count:
        state = "cut"
    else:
        kept, length = _longest_run(texts, DATA_LIMIT_CHARS)
        state = "over_guide" if kept > known_count else "none"
    if state == "none":
        kept, length = 0, 0
    return {"state": state, "text": ", ".join(texts[:kept]) if kept else None, "chars": length,
            "included": kept, "total": len(texts), "new_included": max(0, kept - known_count),
            "new_total": len(texts) - known_count, "published_chars": published,
            "guide_chars": DATA_GUIDE_CHARS, "limit_chars": DATA_LIMIT_CHARS}


def extensions_line(first_new: int, new_in_data: int, signed: str, today: date) -> str | None:
    """`a(25)-a(42) from _Name_, Sep 28 2026`: the terms DATA gains, which is what an extensions line is
    about. When DATA was cut it names only those that fit, and when none fits there is no line: the rest
    are in the b-file, which the link line covers."""
    if new_in_data <= 0:
        return None
    last = first_new + new_in_data - 1
    span = f"a({first_new})" if last == first_new else f"a({first_new})-a({last})"
    return f"{span} from _{signed}_, {oeis_date(today)}"


def odd_characters(text: str) -> list[str]:
    """Names of the characters in a program that a reader cannot see or cannot trust the look of:
    controls other than tab and line endings, and Unicode format characters (the bidirectional overrides
    and zero-width marks that make source read differently from what runs). Each named once, in order."""
    seen: list[str] = []
    for ch in text:
        if ch in "\t\n\r":
            continue
        if unicodedata.category(ch) in ("Cc", "Cf"):
            label = f"U+{ord(ch):04X} {unicodedata.name(ch, 'control character')}"
            if label not in seen:
                seen.append(label)
    return seen


def disclaimer(text: str, language: str) -> str | None:
    """The word with which a program calls itself conjectural, or None. A GP program is read by the
    pipeline's own rule (`pari.conjectural`: in a comment or a string, never in live code). Any other
    language is searched whole: here a false alarm costs a person one look, and a miss is the class of
    result behind both false wins this project has had (reviews #2 and #3, item 45)."""
    if language == "gp":
        return pari.conjectural(text)
    m = pari._CONJECTURAL.search(text)
    return m.group(0).lower() if m else None


# verify.ALREADY_FAILED_NOTE, spelled again because this module imports nothing that can start a program
# or make a request (two tests pin its imports); tests/test_submission.py holds the two to one spelling
ALREADY_FAILED_NOTE = "; the program had already stopped on an error of its own"


def _real_marker(marker: str) -> str:
    """A marker from `pari.real_arithmetic` as it reads in a sentence: a name in backticks, a phrase as
    words. The markers are fixed lists, so nothing from the program's own text passes through here."""
    return marker if marker in pari.REAL_PHRASES else f"`{marker}`"


def _whole(value: object) -> int | None:
    """`value` if it is a whole number as SQLite stores one; None for anything else (text, a float, a
    blob, NULL, a bool), so that a hand-edited row is said to be unreadable instead of being guessed at."""
    return value if isinstance(value, int) and not isinstance(value, bool) else None


def _text(value: object) -> str | None:
    return value if isinstance(value, str) else None


def _extra(attempt: Mapping) -> tuple[dict, bool]:
    stored = attempt.get("extra")
    if stored is None or stored == "":
        return {}, True
    try:
        extra = json.loads(stored)
    except (TypeError, ValueError):
        return {}, False
    return (extra, True) if isinstance(extra, dict) else ({}, False)


def _read_text(path: Path) -> tuple[str | None, str | None]:
    """(text, problem) for a program file: absent is (None, None)."""
    try:
        if not path.is_file():
            return None, None
        size = path.stat().st_size
        if size > MAX_PROGRAM_BYTES:
            return None, f"{path.name} is {size:,} bytes, too large to show here"
        return path.read_text(encoding="utf-8", errors="replace"), None
    except OSError:
        return None, f"{path.name} could not be read"


def _program(folder: Path | None, strategy: object, blocked: list[str]) -> tuple[dict | None, str | None]:
    """The program that ran, chosen by the run's own strategy and never by which file happens to be in
    the folder; and the text of `executed.*` beside it (driver included), for the checks only."""
    family = str(strategy or "").partition(":")[0]
    if family not in PROGRAM_OF:
        blocked.append(f"the run's strategy `{visible(strategy, 40)}` does not say which program to read")
        return None, None
    name, executed_name, language = PROGRAM_OF[family]
    if folder is None:
        blocked.append("the program is not in the artifact folder, so there is nothing to read")
        return None, None
    text, problem = _read_text(folder / name)
    if text is None:
        blocked.append(problem or f"{name} is not in the artifact folder, so there is nothing to read")
        return None, None
    executed, _ = _read_text(folder / executed_name)
    return {"file": name, "language": language, "text": text}, executed


def inbox_warnings(attempt: Mapping, folder: Path | None) -> dict:
    """The card's two item-59 warnings as two facts, for the Review inbox (2026-12-08, the user's
    decision: a result is not to be read there without them). `ended_in_error`: the run's program
    stopped on an error of its own after its last term, by the same test `_flags` makes.
    `real_arithmetic`: the fixed markers `pari.real_arithmetic` finds in a gp program (never the
    program's own text), empty for any other program or one that cannot be read. `rounds_real`: the
    program also makes an integer from a real, which is what blocks its card. Reads the folder; makes no
    request and never raises for a row or a folder of the wrong shape."""
    ended = (attempt.get("failure_mode") == "ended_in_error"
             or str(attempt.get("detail") or "").endswith(ALREADY_FAILED_NOTE))
    program, _ = _program(folder, attempt.get("strategy"), [])
    reals: list[str] = []
    rounds = False
    if program is not None and program["language"] == "gp":
        reals = [_real_marker(m) for m in pari.real_arithmetic(program["text"])]
        rounds = pari.rounds_a_real(program["text"]) is not None
    return {"ended_in_error": bool(ended), "real_arithmetic": reals, "rounds_real": rounds}


def _mirror_last_index(sequence: Mapping) -> int | None:
    """The last index the local mirror knows for the entry: from DATA, or the b-file if it has one."""
    offset, count, b_last = (_whole(sequence.get(k)) for k in ("offset", "data_terms", "bfile_last_index"))
    known = [x for x in (offset + count - 1 if offset is not None and count is not None else None, b_last)
             if x is not None]
    return max(known) if known else None


def _flags(attempt: Mapping, extra: dict, extra_ok: bool, sequence: Mapping | None, terms: Mapping[int, str],
           program: dict | None, executed: str | None) -> list[dict]:
    flags: list[dict] = []

    def flag(kind: str, text: str, **more) -> None:
        flags.append({"kind": kind, "text": text, **more})

    rewrites = extra.get("rewrites") or []
    if not (isinstance(rewrites, list) and all(isinstance(r, str) for r in rewrites)):
        extra_ok, rewrites = False, []
    below = extra.get("below_published_bound")
    indices = below.get("indices") if isinstance(below, dict) else None
    below_ok = (isinstance(below, dict) and isinstance(indices, list) and all(_whole(n) is not None for n in indices)
                and isinstance(below.get("quote"), str))
    if not extra_ok:
        flag("record_unreadable", "The run's own record could not be read in full, so its warnings (weak "
                                  "verification, a rewritten program, a term below a published bound) may be "
                                  "missing here. Read the artifact folder's README before trusting this result.")
    if below_ok:
        listed = ", ".join(f"a({n})" for n in indices[:20]) + (" ..." if len(indices) > 20 else "")
        # the entry's own words go in their own field, shown as a quotation, never into the sentence
        flag("below_bound", f"New terms land below a published bound ({visible(below.get('bound'), 60)}): {listed}. "
                            "Either that search or this program is wrong; find out which before submitting.",
             quote=visible(below["quote"], 400))
    elif below:
        flag("below_bound", "The run recorded a new term below a published bound; see the artifact's README.")
    if extra.get("weak_verification"):
        flag("weak_verification", f"Weak verification: only {visible(attempt.get('known_terms'), 20)} known terms "
                                  "were available to check the program against.")
    for note in rewrites[:10]:
        flag("rewritten", f"The program was rewritten before it ran: {visible(note, 300)}")
    if str(attempt.get("strategy") or "").startswith("python:model"):
        flag("model_program", "AI-generated program. OEIS does not accept programs the submitter does not "
                              "understand: treat this as a lead, not a result, and read the executed file too, "
                              "where the driver sits.")
    if (attempt.get("failure_mode") == "ended_in_error"
            or str(attempt.get("detail") or "").endswith(ALREADY_FAILED_NOTE)):
        # the stderr text itself is in `stopped.detail`, shown beside this; it is the program's own words.
        # The second case is a run we stopped after the program had already failed (verify.ALREADY_FAILED_NOTE).
        flag("ended_in_error", "The program stopped on an error of its own after its last term. A resource limit "
                               "(a stack overflow) leaves the terms before it as they were; any other error is a "
                               "reason to doubt the last of them. Read why it stopped, and `stderr_tail` in the "
                               "artifact's `run.json`, before trusting them.")
    if program is not None and program["language"] == "gp":
        # only where the block in `assemble` does not already say more: real arithmetic with no rounding
        reals = pari.real_arithmetic(program["text"])
        if reals and pari.rounds_a_real(program["text"]) is None:
            flag("real_arithmetic", f"The program computes with real numbers ({', '.join(map(_real_marker, reals))}). "
                                    "gp works at a fixed precision (38 digits unless the program sets more), and "
                                    "reproducing the known terms does not show that a comparison, a test or a "
                                    "loop bound taken from a real came out right for the new ones.")
    if program is not None:
        for label, text in ((program["file"], program["text"]), ("the executed file", executed)):
            if text is None:
                continue
            word = disclaimer(text, program["language"])
            if word:
                flag("conjectural", f"The comments in {label} say `{word}`: if its author calls the method "
                                    "conjectural or heuristic, its values are conjecture, not terms.")
            odd = odd_characters(text)
            if odd:
                flag("odd_characters", f"{label[0].upper()}{label[1:]} holds characters that do not show, or that "
                                       f"change how the text reads: {'; '.join(odd[:5])}{' ...' if len(odd) > 5 else ''}. "
                                       "What you read may not be what ran.")
            if not text.isascii():
                flag("not_ascii", f"{label[0].upper()}{label[1:]} is not plain ASCII; look for letters that only "
                                  "resemble the ones you expect.")
    if sequence is None:
        flag("entry_unknown", "The entry is not in the local table, so its name, its offset and whether it still "
                              "wants more terms could not be checked here.")
    else:
        if "more" not in str(sequence.get("keywords") or "").split(","):
            flag("not_more", "In the local mirror the entry no longer carries the keyword `more`: it may have "
                             "been extended since this run.")
        if attempt.get("known_source") == "bfile" or sequence.get("bfile_status") == "present":
            flag("entry_has_bfile", "The entry already has a b-file. Uploading this one replaces it, and the "
                                    "entry's existing \"Table of n, a(n)\" link line is to be edited, not joined "
                                    "by a second one. The DATA suggested here may also hold terms that so far "
                                    "were only in that b-file.")
    long = [n for n in sorted(terms) if len(terms[n].lstrip("-")) > MAX_TERM_DIGITS]
    if long:
        flag("long_terms", f"{len(long)} term(s) have more than {MAX_TERM_DIGITS} digits (the first is a({long[0]})); "
                           "OEIS asks that b-files avoid terms that long.")
    return flags


def live_summary(review: Mapping, now: datetime | None) -> dict | None:
    """The stored live check (oeisbot.livecheck) as the card shows it, or None when the review has never
    been checked or its database has no place to keep the answer yet. `stale` says the answer is more
    than a day old (None when `now` was not given or the time cannot be read): the page marks it, and a
    stale `still_new` is not much of a promise."""
    state = review.get("live_state")
    if state not in LIVE_STATES:
        return None
    checked_at, stale = _text(review.get("live_checked_at")), None
    if now is not None and checked_at:
        try:
            when = datetime.fromisoformat(checked_at)
            age = now - (when if when.tzinfo else when.replace(tzinfo=timezone.utc))
            # a time in the future is not a recent check: a clock was wrong, and the answer is not trusted
            stale = age > LIVE_CHECK_STALE or age < -LIVE_CHECK_CLOCK_SLACK
        except ValueError:
            stale = None
    return {"state": state, "last_index": _whole(review.get("live_last_index")), "checked_at": checked_at,
            "stale": stale}


def _same_folder(a: object, b: object) -> bool:
    def norm(p: object) -> str:
        return str(p or "").replace("\\", "/").rstrip("/").lower()
    return norm(a) == norm(b)


def assemble(review: Mapping, attempt: Mapping, sequence: Mapping | None, folder: Path | None, *,
             today: date, name: str | None = None, name_problem: str | None = None,
             now: datetime | None = None) -> tuple[dict, dict[int, str]]:
    """The card for one review, and the b-file terms it checked ({} when anything blocks it). `review`,
    `attempt` and `sequence` are the rows as mappings (`sequence` may be None, `attempt` may be empty),
    `folder` the artifact folder or None when it could not be found, `name` the user's OEIS name or
    None. Raises nothing for a result that is broken: what is wrong is said in `blocked`."""
    a = review.get("a_number")
    blocked: list[str] = []
    a_ok = isinstance(a, str) and bool(_A_NUMBER.fullmatch(a))
    if not a_ok:
        blocked.append(f"{visible(a, 40)!r} is not an A-number")
    status = _text(review.get("status"))
    first_new, last_new = _whole(review.get("first_new_index")), _whole(review.get("last_new_index"))
    attempt_id = _whole(review.get("attempt_id"))
    if first_new is None or last_new is None or attempt_id is None:
        blocked.append("the review row's indices are not whole numbers")
    extra, extra_ok = _extra(attempt)

    b = read_bfile(folder, a) if a_ok else ArtifactBFile("", problems=["no b-file was looked for"])
    blocked += b.problems
    terms = b.terms if not b.problems else {}
    if status not in OPEN_FOR_SUBMISSION:
        blocked.append(f"this review is `{visible(status, 40)}`, not waiting to be submitted")
    if attempt.get("outcome") != "extended":
        blocked.append(f"the run behind this review is recorded as `{visible(attempt.get('outcome'), 40)}`, "
                       "not `extended`")
    if extra.get("review_refused"):
        blocked.append("the run behind this review was refused a review")
    if attempt.get("a_number") != a:
        blocked.append(f"the review is for {visible(a, 40)} and its run is for {visible(attempt.get('a_number'), 40)}")
    if folder is not None:
        if attempt_id is not None and folder.name != f"attempt-{attempt_id}":
            blocked.append(f"the artifact folder is `{visible(folder.name, 60)}`, not `attempt-{attempt_id}`")
        if not _same_folder(review.get("artifact_path"), attempt.get("artifact_path")):
            blocked.append("the review and its run name different artifact folders")
        try:
            if (folder / INCOMPLETE).exists():
                blocked.append("the artifact folder was left incomplete by an interrupted write")
        except OSError:
            blocked.append("the artifact folder could not be looked at")
    mirror_last = _mirror_last_index(sequence) if sequence is not None else None
    if terms and first_new is not None and last_new is not None:
        first, last = min(terms), max(terms)
        if last_new != last:
            blocked.append(f"the review's last new term is a({last_new}) and the b-file ends at a({last})")
        if not first < first_new <= last_new:
            blocked.append(f"the review's new terms a({first_new})..a({last_new}) do not follow known terms "
                           f"from a({first})")
        if attempt.get("new_terms") != last_new - first_new + 1:
            blocked.append(f"the run recorded {visible(attempt.get('new_terms'), 20)} new terms and the review "
                           f"covers {last_new - first_new + 1}")
        if attempt.get("known_terms") != first_new - first:
            blocked.append(f"the run reproduced {visible(attempt.get('known_terms'), 20)} known terms and the "
                           f"b-file holds {first_new - first} before the new ones")
        if sequence is not None and sequence.get("offset") != first:
            blocked.append(f"the entry's offset is {visible(sequence.get('offset'), 20)} and the b-file starts "
                           f"at a({first})")
    if mirror_last is not None and first_new is not None and mirror_last >= first_new:
        # the guard that needs no request, and the only one on a database that cannot store a live check
        # yet: pasting the DATA line below would overwrite terms someone else has published since the run
        blocked.append(f"the local mirror already has terms up to a({mirror_last}), and this result's new terms "
                       f"start at a({first_new}): some or all of them are published, and the lines here would "
                       "overwrite them")
    live = live_summary(review, now)
    # Whether this database can hold a live check at all (a `reviews` table from before the migration
    # has no such columns, and its rows arrive without the key), and whether the answer it holds is one
    # the page may repeat as "not yet published": `still_new`, and checked within the last day. The rule
    # is made here, on the server, so that it is not a line of the page's own code.
    live_available = "live_state" in review
    live_fresh = bool(live and live["state"] == "still_new" and live["stale"] is False)
    if (live_available and now is not None and status in OPEN_FOR_SUBMISSION and not live_fresh
            and (live is None or live["state"] == "still_new")):
        blocked.append("this result has not been checked against oeis.org "
                       + ("yet" if live is None else "within the last day")
                       + ": check now, so that what is submitted is known to be unpublished")
    if live is not None and first_new is not None and last_new is not None:
        # what oeis.org itself was seen to hold, the last time it was asked
        if live["state"] == "disagrees":
            blocked.append("the last check against oeis.org found a live term that differs from this result, or a "
                           "changed offset: check again (an entry can be corrected), and find out which is wrong "
                           "before anything is submitted")
        elif live["state"] == "live":
            blocked.append("the last check against oeis.org found every new term of this result already published: "
                           "there is nothing left to submit, and the review can be closed")
        elif live["state"] == "partly_live":
            reach = live["last_index"]
            blocked.append("the last check against oeis.org found some of this result's new terms already published"
                           + (f" (up to a({reach}))" if reach is not None else "")
                           + ": the lines here were written for all of them and would claim terms that are not new")
    program, executed = _program(folder, attempt.get("strategy"), blocked)
    # A block and not a flag, on a reviewer's evidence (item 59): review #7's program rounded a real at
    # gp's default precision, reproduced all 15 known terms and carried a wrong a(37) into this card's
    # DATA line and both downloads. The pipeline refuses such a program now (`pari.rounds_a_real`), and a
    # result made before that is not offered for pasting either.
    if program is not None and program["language"] == "gp":
        for label, text in ((program["file"], program["text"]), ("the executed file", executed)):
            if text is not None and (found := pari.rounds_a_real(text)) is not None:
                blocked.append(f"{label} makes integers in a program that computes with real numbers (it uses "
                               f"{pari.real_rounding_words(found)}): gp computes with reals at a fixed precision, "
                               "and reproducing the known terms does not show that a new term was rounded the "
                               "right way. Recompute the new terms exactly, or at a much higher precision, "
                               "before anything is submitted")
                break

    usable = bool(terms) and not blocked
    signed = name or PLACEHOLDER_NAME
    card = {
        "id": review.get("id"), "a_number": a if a_ok else visible(a, 40), "status": status,
        "note": _text(review.get("note")),
        "name": _text(sequence.get("name")) if sequence else None,
        "attempt_id": attempt_id, "first_new_index": first_new, "last_new_index": last_new,
        "flags": _flags(attempt, extra, extra_ok, sequence, terms, program, executed),
        "blocked": blocked,
        "live": live, "live_available": live_available, "live_fresh": live_fresh,
        "stopped": {"mode": _text(attempt.get("failure_mode")), "detail": _text(attempt.get("detail"))},
        "program": ({**program, "origin": _text(attempt.get("program_origin")),
                     "strategy": _text(attempt.get("strategy"))} if program else None),
        "oeis_name": name, "name_is_placeholder": name is None, "name_problem": name_problem,
        "urls": ({"entry": f"{config.OEIS_URL}/{a}", "edit": f"{config.OEIS_URL}/edit?seq={a}",
                  "bfile_help": f"{config.OEIS_URL}/SubmitB.html"} if a_ok else None),
        "offset": None, "known_count": None, "new_terms": [], "new_terms_total": 0, "data_line": None,
        "e_line": None, "h_line": None,
        "bfile": {"name": b.name, "artifact_eol": b.eol, "artifact_ends_with_blank_line": b.ends_with_blank_line,
                  "artifact_bytes": b.size, "first_index": None, "last_index": None, "terms": len(terms),
                  "same_terms_as_data": None, "downloads": None},
    }
    if not usable:
        return card, {}
    first, last = min(terms), max(terms)
    known_count = first_new - first
    data = data_line(terms, known_count)
    shown = range(first_new, min(last_new, first_new + MAX_NEW_TERMS_SHOWN - 1) + 1)
    card.update({
        "offset": first, "known_count": known_count,
        "new_terms": [[n, terms[n]] for n in shown], "new_terms_total": last_new - first_new + 1,
        "data_line": data,
        "e_line": extensions_line(first_new, data["new_included"], signed, today),
        "h_line": f'_{signed}_, <a href="/{a}/{b.name}">Table of n, a(n) for n = {first}..{last}</a>',
    })
    downloads = {}
    for eol in EOL:
        body = bfile_bytes(terms, eol)
        downloads[eol] = {"bytes": len(body), "sha256": hashlib.sha256(body).hexdigest()}
    card["bfile"].update({"first_index": first, "last_index": last, "downloads": downloads,
                          "same_terms_as_data": data["state"] == "fits"})
    return card, dict(terms)


def build(review: Mapping, attempt: Mapping, sequence: Mapping | None, folder: Path | None, *,
          today: date, name: str | None = None, name_problem: str | None = None,
          now: datetime | None = None) -> dict:
    return assemble(review, attempt, sequence, folder, today=today, name=name, name_problem=name_problem,
                    now=now)[0]


def download(review: Mapping, attempt: Mapping, sequence: Mapping | None, folder: Path | None, eol: str,
             expect: str | None = None, now: datetime | None = None) -> bytes:
    """The b-file's bytes, from the one read of the folder that also checked them. `NotSubmittable` when
    anything blocks the card, and when `expect` (the SHA-256 the card gave for this download) is not
    what these bytes hash to: the folder changed after the card was shown."""
    card, terms = assemble(review, attempt, sequence, folder, today=date(2000, 1, 1), now=now)
    if card["blocked"] or not terms:
        raise NotSubmittable(card["blocked"][0] if card["blocked"] else "the b-file holds no terms")
    body = bfile_bytes(terms, eol)
    if expect is not None and hashlib.sha256(body).hexdigest() != expect:
        raise NotSubmittable("the b-file in the artifact folder is not the one this page described; reload the page")
    return body
